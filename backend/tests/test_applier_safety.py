"""Applier safety rails: one browser session at a time, the per-profile daily
limit, and the minimum gap between applications. The clock is fixed and the
browser is always stubbed; nothing here launches Playwright."""
from datetime import datetime, timedelta, timezone

import pytest

from app.routes import apply as apply_routes
from app.services import applier
from conftest import auth_headers

FIXED_NOW = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW if tz else FIXED_NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(applier, "datetime", _FixedDatetime)
    monkeypatch.setattr(apply_routes, "datetime", _FixedDatetime)


@pytest.fixture
def owner(make_user):
    return make_user("fake-applier-user")


def _applied(db, make_job, profile, minutes_ago):
    job = make_job(profile, f"Fake applied {minutes_ago}m ago", status="applied")
    job.applied_at = FIXED_NOW - timedelta(minutes=minutes_ago)
    db.commit()
    return job


def test_nothing_blocks_a_fresh_profile(db, owner, make_profile):
    assert applier.check_safety(db, make_profile(owner)) == ""


def test_open_browser_session_blocks(db, owner, make_profile, monkeypatch):
    monkeypatch.setattr(applier, "_browser_busy", True)
    assert "already open" in applier.check_safety(db, make_profile(owner))


def test_daily_limit_blocks_at_the_limit(db, owner, make_profile, make_job):
    profile = make_profile(owner, settings={"daily_apply_limit": 2})
    _applied(db, make_job, profile, 30)
    assert applier.check_safety(db, profile) == ""  # 1 of 2
    _applied(db, make_job, profile, 20)
    assert applier.check_safety(db, profile) == "Daily application limit reached (2/2). Try again tomorrow."


def test_applications_from_yesterday_do_not_count(db, owner, make_profile, make_job):
    profile = make_profile(owner, settings={"daily_apply_limit": 1})
    _applied(db, make_job, profile, 12 * 60 + 1)  # 23:59 the previous day (UTC)
    assert applier.check_safety(db, profile) == ""


def test_other_profiles_do_not_count_towards_the_limit(db, owner, make_user, make_profile, make_job):
    profile = make_profile(owner, settings={"daily_apply_limit": 1})
    other = make_profile(make_user("fake-other-applier"), settings={"daily_apply_limit": 1})
    _applied(db, make_job, other, 30)
    assert applier.check_safety(db, profile) == ""


@pytest.mark.parametrize("minutes_ago,blocked", [(0, True), (1, True), (2, False), (5, False)])
def test_minimum_gap_between_applications(db, owner, make_profile, make_job, minutes_ago, blocked):
    profile = make_profile(owner)
    _applied(db, make_job, profile, minutes_ago)
    message = applier.check_safety(db, profile)
    if blocked:
        assert message.startswith("Please wait ")
    else:
        assert message == ""


# --- Through the endpoints ----------------------------------------------------
@pytest.fixture
def ready_job(db, owner, make_profile, make_job, make_application):
    profile = make_profile(owner, settings={"daily_apply_limit": 1})
    job = make_job(profile, "Fake Ready Job", status="shortlisted")
    make_application(job)
    return profile, job


def test_preview_reports_the_limit_without_opening_a_browser(client, db, owner, make_job, ready_job):
    profile, job = ready_job
    _applied(db, make_job, profile, 30)

    response = client.get(f"/apply/{job.id}/preview", headers=auth_headers(owner))

    assert response.status_code == 200
    body = response.json()
    assert body["can_proceed"] is False
    assert body["daily_count"] == 1
    assert body["daily_limit"] == 1
    assert "Daily application limit reached" in body["blocked_reason"]


def test_confirm_is_refused_with_429_when_blocked(client, db, owner, make_job, ready_job):
    profile, job = ready_job
    _applied(db, make_job, profile, 30)
    # The autouse guard would turn any browser launch into a 500, not a 429.
    response = client.post(f"/apply/{job.id}/confirm", json={"fields": {}}, headers=auth_headers(owner))
    assert response.status_code == 429


def test_confirm_uses_the_stubbed_browser_and_never_marks_applied(client, db, owner, ready_job, monkeypatch):
    _profile, job = ready_job
    calls = []

    def fake_session(job_url, fields, profile, resume_path):
        calls.append(fields)
        return ["email"], ["salary_expectation"], ""

    monkeypatch.setattr(applier, "open_review_session", fake_session)
    response = client.post(
        f"/apply/{job.id}/confirm", json={"fields": {"email": "fake@example.invalid"}}, headers=auth_headers(owner)
    )

    assert response.status_code == 200
    assert calls == [{"email": "fake@example.invalid"}]
    assert response.json()["needs_manual"] is False
    db.expire_all()
    assert db.get(type(job), job.id).status == "shortlisted"  # only mark-applied changes this
