"""Scheduled auto-scrape: which profiles a scheduler tick picks up.
The clock, the scraper and the matcher are all faked."""
from datetime import datetime

import pytest

from app import scheduler
from app.models import Profile

FIXED_NOW = datetime(2026, 6, 15, 9, 30)  # local wall-clock time, as the tick uses


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW


@pytest.fixture
def scraped(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(scheduler, "datetime", _FixedDatetime)
    monkeypatch.setattr(scheduler.scraper, "scrape_for_profile", lambda db, profile: calls.append(profile.id))
    monkeypatch.setattr(scheduler.matcher, "match_jobs_for_profile", lambda db, profile: None)
    return calls


DUE = {"scheduler_enabled": True, "scrape_hour": 9, "scrape_minute": 30}


def test_tick_scrapes_due_profiles_only(make_user, make_profile, scraped):
    user = make_user("fake-scheduled-user")
    due = make_profile(user, "Fake Due", settings=DUE)
    make_profile(user, "Fake Disabled", settings={**DUE, "scheduler_enabled": False})
    make_profile(user, "Fake Other Time", settings={**DUE, "scrape_minute": 31})
    make_profile(user, "Fake Draft", status="draft", settings=DUE)

    scheduler._tick()

    assert scraped == [due.id]


def test_tick_skips_profiles_without_an_owner(db, make_user, make_profile, scraped):
    """Defence in depth: ownerless rows from older versions must not keep
    being scraped on a schedule nobody can see or turn off."""
    user = make_user("fake-scheduled-user")
    owned = make_profile(user, "Fake Owned", settings=DUE)
    ownerless = make_profile(user, "Fake Ownerless", settings=DUE)
    ownerless.user_id = None
    db.commit()

    scheduler._tick()

    assert scraped == [owned.id]
    assert db.get(Profile, ownerless.id) is not None  # skipped, not deleted
