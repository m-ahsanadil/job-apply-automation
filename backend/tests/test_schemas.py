"""Request validation: tests the contract the schemas actually define.

Note: ProfileSettings declares types only (e.g. `match_threshold: int`), with
no range limits, so out-of-range values are not asserted here; only
wrong-type input is part of the real contract.
"""
import pytest

from app.models import Profile
from app.schemas import PersonalInfo, ProfileSettings
from conftest import auth_headers


@pytest.fixture
def owned(make_user, make_profile):
    user = make_user("fake-schema-user")
    return user, make_profile(user, "Fake Schema Profile")


def test_profile_settings_defaults():
    settings = ProfileSettings()
    assert settings.match_threshold == 70
    assert settings.daily_apply_limit == 20
    assert settings.auto_submit is False
    assert settings.scheduler_enabled is False
    assert set(settings.targets) == {"remote_intl", "karachi", "saudi", "other_intl"}


def test_personal_info_defaults_are_safe():
    info = PersonalInfo()
    assert info.needs_visa_sponsorship is False
    assert info.willing_to_relocate is False
    assert info.expected_salary_usd == ""


@pytest.mark.parametrize(
    "settings",
    [
        {"match_threshold": "seventy"},
        {"match_threshold": 70.5},
        {"match_threshold": None},
        {"daily_apply_limit": "many"},
        {"scrape_hour": [9]},
        {"auto_submit": "maybe"},
        {"targets": "all"},
    ],
)
def test_invalid_settings_are_rejected_and_not_saved(client, db, owned, settings):
    user, profile = owned
    response = client.put(f"/profiles/{profile.id}", json={"settings": settings}, headers=auth_headers(user))

    assert response.status_code == 422
    db.expire_all()
    assert db.get(Profile, profile.id).settings == ProfileSettings().model_dump()


def test_valid_settings_are_saved(client, db, owned):
    user, profile = owned
    response = client.put(
        f"/profiles/{profile.id}", json={"settings": {"match_threshold": 55}}, headers=auth_headers(user)
    )
    assert response.status_code == 200
    assert response.json()["settings"]["match_threshold"] == 55
    db.expire_all()
    assert db.get(Profile, profile.id).settings["match_threshold"] == 55


@pytest.mark.parametrize(
    "payload",
    [
        {"needs_visa_sponsorship": "perhaps"},
        {"willing_to_relocate": [True]},
        {"years_of_experience": "ten"},
        {"name": 123},
    ],
)
def test_invalid_personal_info_is_rejected(client, db, owned, payload):
    user, profile = owned
    response = client.put(f"/profiles/{profile.id}/personal-info", json=payload, headers=auth_headers(user))
    assert response.status_code == 422
    db.expire_all()
    assert db.get(Profile, profile.id).personal_info == PersonalInfo().model_dump()


def test_invalid_extracted_profile_is_rejected(client, owned):
    user, profile = owned
    response = client.put(
        f"/profiles/{profile.id}",
        json={"profile": {"years_of_experience": "lots", "top_skills": "python"}},
        headers=auth_headers(user),
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", "/auth/login", {"phone": "fake"}),
        ("POST", "/auth/login", {"password": "fake"}),
        ("POST", "/auth/login", "not-json-object"),
        ("PATCH", "/jobs/1/status", {}),
        ("POST", "/apply/1/confirm", {"fields": "not-a-dict"}),
        ("PUT", "/jobs/1/application", {"answers": {"why_this_role": 5}}),
    ],
)
def test_malformed_bodies_are_422(client, make_user, method, path, body):
    user = make_user("fake-body-user")
    response = client.request(method, path, json=body, headers=auth_headers(user))
    assert response.status_code == 422


def test_jobs_limit_is_bounded(client, owned):
    user, _profile = owned
    assert client.get("/jobs?limit=1001", headers=auth_headers(user)).status_code == 422
    assert client.get("/jobs?offset=-1", headers=auth_headers(user)).status_code == 422
    assert client.get("/jobs?limit=1000", headers=auth_headers(user)).status_code == 200
