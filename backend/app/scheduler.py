"""APScheduler-backed daily auto-scrape — multi-user.

Each user's active profile can have its own schedule now, so instead of one
APScheduler job tracking a single "the active profile", a single tick runs
every minute and checks every confirmed profile's own settings fresh. This
also means there's no explicit reschedule step needed when a profile's
schedule changes — the next tick just picks it up. `reschedule()` is kept as
a no-op so existing call sites don't need to change.
"""
import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from .database import SessionLocal
from .logging_setup import log_event
from .models import Profile
from .services import matcher, scraper

logger = logging.getLogger("scheduler")

_scheduler = BackgroundScheduler()
_TICK_JOB_ID = "scheduler_tick"


def start() -> None:
    if not _scheduler.running:
        _scheduler.start()
    if not _scheduler.get_job(_TICK_JOB_ID):
        _scheduler.add_job(_tick, trigger=IntervalTrigger(seconds=60), id=_TICK_JOB_ID)


def shutdown() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)


def reschedule() -> None:
    """No-op — every tick reads current settings fresh, so there's nothing
    to rebuild. Kept so existing call sites don't need to change."""


def _tick() -> None:
    """Runs in the scheduler's own thread once a minute — needs its own DB
    session. Fires a profile's scrape exactly once on the minute its
    scrape_hour:scrape_minute matches "now"."""
    now = datetime.now()
    db = SessionLocal()
    try:
        # Ownerless profiles (left by older versions) are skipped: no one can
        # see or switch off their schedule.
        profiles = (
            db.query(Profile).filter(Profile.status == "confirmed", Profile.user_id.is_not(None)).all()
        )
        for profile in profiles:
            settings = profile.settings
            if not settings.get("scheduler_enabled"):
                continue
            if settings.get("scrape_hour", 9) != now.hour or settings.get("scrape_minute", 0) != now.minute:
                continue
            try:
                scraper.scrape_for_profile(db, profile)
                matcher.match_jobs_for_profile(db, profile)
            except Exception as exc:
                logger.exception("scheduled scrape failed for profile %d", profile.id)
                log_event("scrape", f"Scheduled scrape crashed for profile {profile.id}", str(exc), level="ERROR")
    finally:
        db.close()
