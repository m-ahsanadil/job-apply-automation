"""Object-level authorization: user B must never read or change user A's data
by guessing ids. Someone else's object must 404 exactly like a missing one,
and must stay unchanged in the database afterwards."""
from dataclasses import dataclass

import pytest

from app.models import Application, Job, Profile, User
from conftest import auth_headers


@dataclass
class World:
    a_profile: Profile
    a_job: Job
    a_application: Application
    b_profile: Profile
    b_job: Job
    a_headers: dict
    b_headers: dict


@pytest.fixture
def world(make_user, make_profile, make_job, make_application) -> World:
    user_a = make_user("fake-user-a")
    user_b = make_user("fake-user-b")
    a_profile = make_profile(
        user_a,
        "Fake A Profile",
        personal_info={"name": "Fake A Person", "expected_salary_usd": "1111 (fake)"},
    )
    a_job = make_job(a_profile, "Fake A Job", company="Fake A Corp")
    a_application = make_application(a_job, cover_letter="Fake A letter", answers={"why_this_role": "Fake A"})
    b_profile = make_profile(user_b, "Fake B Profile", personal_info={"name": "Fake B Person"})
    b_job = make_job(b_profile, "Fake B Job", company="Fake B Corp")
    return World(a_profile, a_job, a_application, b_profile, b_job, auth_headers(user_a), auth_headers(user_b))


def _fresh(db, model, pk):
    db.expire_all()
    return db.get(model, pk)


# --- Profiles -----------------------------------------------------------------
@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/profiles/{pid}", None),
        ("GET", "/profiles/{pid}/personal-info", None),
        ("GET", "/jobs?profile_id={pid}", None),
        ("GET", "/jobs-count?profile_id={pid}", None),
        ("GET", "/export/jobs.xlsx?profile_id={pid}", None),
    ],
)
def test_cannot_read_other_users_profile_data(client, world, method, path, body):
    pid = world.a_profile.id
    response = client.request(method, path.format(pid=pid), json=body, headers=world.b_headers)

    assert response.status_code == 404
    assert response.json()["detail"] == f"Profile {pid} not found"
    assert "Fake A" not in response.text


def test_other_users_profile_404s_like_a_missing_one(client, world):
    foreign = client.get(f"/profiles/{world.a_profile.id}", headers=world.b_headers)
    missing = client.get("/profiles/99999", headers=world.b_headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["detail"].replace(str(world.a_profile.id), "N") == missing.json()["detail"].replace(
        "99999", "N"
    )


def test_owner_can_read_own_profile(client, world):
    """Positive control: the 404s above come from ownership, not a broken route."""
    assert client.get(f"/profiles/{world.a_profile.id}", headers=world.a_headers).status_code == 200
    assert client.get(f"/jobs?profile_id={world.a_profile.id}", headers=world.a_headers).status_code == 200


def test_cannot_update_other_users_profile(client, db, world):
    response = client.put(
        f"/profiles/{world.a_profile.id}",
        json={"name": "Hijacked", "settings": {"match_threshold": 1}},
        headers=world.b_headers,
    )
    assert response.status_code == 404
    profile = _fresh(db, Profile, world.a_profile.id)
    assert profile.name == "Fake A Profile"
    assert profile.settings["match_threshold"] == 70


def test_cannot_update_other_users_personal_info(client, db, world):
    response = client.put(
        f"/profiles/{world.a_profile.id}/personal-info",
        json={"name": "Hijacked", "expected_salary_usd": "1"},
        headers=world.b_headers,
    )
    assert response.status_code == 404
    info = _fresh(db, Profile, world.a_profile.id).personal_info
    assert info["name"] == "Fake A Person"
    assert info["expected_salary_usd"] == "1111 (fake)"


def test_cannot_activate_other_users_profile(client, db, world):
    response = client.post(f"/profiles/{world.a_profile.id}/activate", headers=world.b_headers)
    assert response.status_code == 404
    # B's own active profile must not have been switched off either.
    assert _fresh(db, Profile, world.b_profile.id).is_active is True
    assert _fresh(db, Profile, world.a_profile.id).is_active is True


def test_cannot_reanalyze_other_users_profile(client, db, world, fake_ai):
    response = client.post(f"/profiles/{world.a_profile.id}/reanalyze", headers=world.b_headers)
    assert response.status_code == 404
    assert fake_ai.calls == []
    assert _fresh(db, Profile, world.a_profile.id).status == "confirmed"


def test_cannot_delete_other_users_profile(client, db, world):
    response = client.delete(f"/profiles/{world.a_profile.id}", headers=world.b_headers)
    assert response.status_code == 404
    assert _fresh(db, Profile, world.a_profile.id) is not None
    assert _fresh(db, Job, world.a_job.id) is not None
    assert _fresh(db, Application, world.a_application.id) is not None


def test_profile_list_only_shows_own_profiles(client, world):
    response = client.get("/profiles", headers=world.b_headers)
    assert response.status_code == 200
    assert [p["id"] for p in response.json()] == [world.b_profile.id]


# --- Jobs / applications ------------------------------------------------------
@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/jobs/{jid}", None),
        ("GET", "/jobs/{jid}/application", None),
        ("GET", "/apply/{jid}/preview", None),
    ],
)
def test_cannot_read_other_users_job(client, world, method, path, body):
    jid = world.a_job.id
    response = client.request(method, path.format(jid=jid), json=body, headers=world.b_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == f"Job {jid} not found"
    assert "Fake A" not in response.text


def test_owner_can_read_own_job_and_application(client, world):
    """Positive control for the job-level 404s."""
    assert client.get(f"/jobs/{world.a_job.id}", headers=world.a_headers).status_code == 200
    assert client.get(f"/jobs/{world.a_job.id}/application", headers=world.a_headers).status_code == 200


def test_cannot_change_other_users_job_status(client, db, world):
    response = client.patch(f"/jobs/{world.a_job.id}/status", json={"status": "skipped"}, headers=world.b_headers)
    assert response.status_code == 404
    assert _fresh(db, Job, world.a_job.id).status == "shortlisted"


def test_cannot_edit_other_users_application(client, db, world):
    response = client.put(
        f"/jobs/{world.a_job.id}/application",
        json={"cover_letter": "Hijacked", "answers": {"why_this_role": "Hijacked"}},
        headers=world.b_headers,
    )
    assert response.status_code == 404
    application = _fresh(db, Application, world.a_application.id)
    assert application.cover_letter == "Fake A letter"
    assert application.answers == {"why_this_role": "Fake A"}


def test_cannot_generate_for_other_users_job(client, world, fake_ai):
    fake_ai.respond({"cover_letter": "should never be generated"})
    response = client.post(f"/jobs/{world.a_job.id}/generate", headers=world.b_headers)
    assert response.status_code == 404
    assert fake_ai.calls == []


def test_cannot_confirm_apply_for_other_users_job(client, world):
    # The autouse guard makes open_review_session raise if it is ever reached.
    response = client.post(f"/apply/{world.a_job.id}/confirm", json={"fields": {}}, headers=world.b_headers)
    assert response.status_code == 404


def test_cannot_mark_other_users_job_applied(client, db, world):
    response = client.post(f"/jobs/{world.a_job.id}/mark-applied", headers=world.b_headers)
    assert response.status_code == 404
    job = _fresh(db, Job, world.a_job.id)
    assert job.status == "shortlisted"
    assert job.applied_at is None


def test_default_job_list_count_and_stats_are_scoped_to_own_active_profile(client, world):
    jobs = client.get("/jobs", headers=world.b_headers).json()
    assert [j["id"] for j in jobs] == [world.b_job.id]
    assert client.get("/jobs-count", headers=world.b_headers).json() == {"count": 1}
    stats = client.get("/stats", headers=world.b_headers).json()
    assert stats["profile_id"] == world.b_profile.id
    assert stats["shortlisted"] == 1


# --- Deleted accounts ---------------------------------------------------------
def _create_user_via_admin(client, admin_headers, phone):
    response = client.post("/admin/users", json={"phone": phone}, headers=admin_headers)
    assert response.status_code == 200, response.text
    return response.json()["user"]["id"]


def test_new_user_does_not_inherit_a_deleted_users_profiles(client, db, make_user, make_profile):
    """SQLite reuses the highest rowid after it is deleted, so a newly created
    account can receive the id of the account that was just deleted. The
    deleted account's profiles must not become visible to that new account."""
    admin = make_user("fake-admin", role="admin")
    admin_headers = auth_headers(admin)

    old_id = _create_user_via_admin(client, admin_headers, "fake-leaving-user")
    make_profile(db.get(User, old_id), "Fake Private Profile Of Deleted User")
    assert client.delete(f"/admin/users/{old_id}", headers=admin_headers).status_code == 200

    new_id = _create_user_via_admin(client, admin_headers, "fake-new-user")
    assert new_id == old_id  # precondition: the id really was reused

    new_headers = auth_headers(db.get(User, new_id))
    assert client.get("/profiles", headers=new_headers).json() == []
    assert client.get("/profiles/active", headers=new_headers).status_code == 404


def test_deleted_users_token_does_not_authenticate_as_a_new_user_with_the_same_id(client, db, make_user):
    admin = make_user("fake-admin", role="admin")
    admin_headers = auth_headers(admin)

    old_id = _create_user_via_admin(client, admin_headers, "fake-leaving-user")
    old_headers = auth_headers(db.get(User, old_id))
    assert client.delete(f"/admin/users/{old_id}", headers=admin_headers).status_code == 200
    new_id = _create_user_via_admin(client, admin_headers, "fake-new-user")
    assert new_id == old_id

    assert client.get("/auth/me", headers=old_headers).status_code == 401


def test_deleted_users_token_cannot_act_as_a_new_admin_with_the_same_id(client, db, make_user):
    """Privilege escalation variant: the reused id now belongs to an admin."""
    admin = make_user("fake-admin", role="admin")
    admin_headers = auth_headers(admin)

    old_id = _create_user_via_admin(client, admin_headers, "fake-regular-user")
    old_headers = auth_headers(db.get(User, old_id))
    assert client.get("/admin/users", headers=old_headers).status_code == 403  # control: not an admin yet
    assert client.delete(f"/admin/users/{old_id}", headers=admin_headers).status_code == 200

    response = client.post("/admin/users", json={"phone": "fake-new-admin", "role": "admin"}, headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["user"]["id"] == old_id  # precondition: the id really was reused

    assert client.get("/admin/users", headers=old_headers).status_code == 401
    assert client.get("/auth/me", headers=old_headers).status_code == 401
