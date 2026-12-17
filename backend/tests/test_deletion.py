"""Deleting a profile, or a whole user, removes everything they own:
database rows and on-disk folders. Other users' data is never touched."""
import pytest

from app import config
from app.models import Application, Job, LinkedInLead, Profile, User
from conftest import auth_headers


def _seed_files(profile_id: int) -> None:
    profile_dir = config.profile_dir(profile_id)
    (profile_dir / "resume.pdf").write_bytes(b"FAKE resume bytes")
    (profile_dir / "personal_info.json").write_text('{"name": "Fake"}', encoding="utf-8")
    application_dir = config.APPLICATIONS_DIR / str(profile_id) / f"fake_company_{profile_id}"
    application_dir.mkdir(parents=True)
    (application_dir / "cover_letter.txt").write_text("Fake letter", encoding="utf-8")


def _has_files(profile_id: int) -> bool:
    return (config.PROFILES_DIR / str(profile_id)).exists() or (config.APPLICATIONS_DIR / str(profile_id)).exists()


@pytest.fixture
def seeded(db, make_user, make_profile, make_job, make_application):
    """Owner with two profiles (each with a job, an application, a LinkedIn
    lead and files), plus a bystander user with the same.
    Items are (profile, job, application, lead) ids."""

    def _owned(user, name, active):
        profile = make_profile(user, name, active=active)
        job = make_job(profile, f"{name} job")
        application = make_application(job)
        lead = LinkedInLead(profile_id=profile.id, post_url=f"https://www.linkedin.com/feed/update/{name}/")
        db.add(lead)
        db.commit()
        _seed_files(profile.id)
        return profile.id, job.id, application.id, lead.id

    owner = make_user("fake-owner")
    bystander = make_user("fake-bystander")
    return {
        "owner": owner,
        "bystander": bystander,
        "owner_items": [_owned(owner, "Fake Owner One", True), _owned(owner, "Fake Owner Two", False)],
        "bystander_items": [_owned(bystander, "Fake Bystander", True)],
    }


def _assert_intact(db, items):
    db.expire_all()
    for profile_id, job_id, application_id, lead_id in items:
        assert db.get(Profile, profile_id) is not None
        assert db.get(Job, job_id) is not None
        assert db.get(Application, application_id) is not None
        assert db.get(LinkedInLead, lead_id) is not None
        assert _has_files(profile_id)


def _assert_gone(db, items):
    db.expire_all()
    for profile_id, job_id, application_id, lead_id in items:
        assert db.get(Profile, profile_id) is None
        assert db.get(Job, job_id) is None
        assert db.get(Application, application_id) is None
        assert db.get(LinkedInLead, lead_id) is None
        assert not _has_files(profile_id)


def test_deleting_a_profile_removes_its_rows_and_files_only(client, db, seeded):
    first, second = seeded["owner_items"]
    response = client.delete(f"/profiles/{first[0]}", headers=auth_headers(seeded["owner"]))

    assert response.status_code == 200
    _assert_gone(db, [first])
    _assert_intact(db, [second, *seeded["bystander_items"]])
    assert db.get(Profile, second[0]).is_active is True  # active profile falls back


def test_deleting_a_user_removes_all_their_data_and_reports_counts(client, db, make_user, seeded):
    admin = make_user("fake-admin", role="admin")
    owner_id = seeded["owner"].id

    response = client.delete(f"/admin/users/{owner_id}", headers=auth_headers(admin))

    assert response.status_code == 200
    assert response.json() == {"ok": True, "deleted": {"profiles": 2, "jobs": 2, "applications": 2, "linkedin_leads": 2}}
    db.expire_all()
    assert db.get(User, owner_id) is None
    _assert_gone(db, seeded["owner_items"])
    _assert_intact(db, seeded["bystander_items"])
    assert db.query(Profile).filter(Profile.user_id.is_(None)).count() == 0  # nothing left ownerless


def test_deleting_a_user_without_profiles_reports_zero(client, make_user):
    admin = make_user("fake-admin", role="admin")
    lonely = make_user("fake-lonely")
    response = client.delete(f"/admin/users/{lonely.id}", headers=auth_headers(admin))
    assert response.status_code == 200
    assert response.json() == {"ok": True, "deleted": {"profiles": 0, "jobs": 0, "applications": 0, "linkedin_leads": 0}}


def test_deleting_unknown_user_is_404_and_removes_nothing(client, db, make_user, seeded):
    admin = make_user("fake-admin", role="admin")
    assert client.delete("/admin/users/99999", headers=auth_headers(admin)).status_code == 404
    _assert_intact(db, seeded["owner_items"] + seeded["bystander_items"])
