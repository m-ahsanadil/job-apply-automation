import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, config
from ..database import get_db
from ..logging_setup import log_event
from ..models import Application, Job, Profile, User
from ..schemas import ApplyConfirmRequest, ApplyConfirmResult, ApplyPreview, ApplyStatus, JobOut
from ..services import applier
from .jobs import _get_active_profile, _get_job_or_404, _to_out

router = APIRouter(tags=["apply"])
logger = logging.getLogger("apply")

# Above this many unrecognized-but-expected fields, don't leave the job looking
# "ready" — flag it so the human knows this posting needs manual handling.
NEEDS_MANUAL_UNRECOGNIZED_THRESHOLD = 4


def _daily_count(db: Session, profile: Profile) -> int:
    start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return len(
        db.execute(
            select(Job).where(
                Job.profile_id == profile.id,
                Job.status == "applied",
                Job.applied_at.is_not(None),
                Job.applied_at >= start_of_day,
            )
        )
        .scalars()
        .all()
    )


@router.get("/apply/status", response_model=ApplyStatus)
def apply_status(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    profile = _get_active_profile(db, user)
    return ApplyStatus(
        browser_busy=applier.is_browser_busy(),
        daily_count=_daily_count(db, profile),
        daily_limit=profile.settings.get("daily_apply_limit", 20),
        min_gap_minutes=applier.MIN_MINUTES_BETWEEN_APPLIES,
    )


@router.get("/apply/{job_id}/preview", response_model=ApplyPreview)
def apply_preview(job_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Step 1 of the review workflow — the field-by-field preview shown
    BEFORE any browser opens. Nothing here touches Playwright."""
    job = _get_job_or_404(job_id, db, user)
    if job.status != "shortlisted":
        raise HTTPException(422, "Only shortlisted jobs can be applied to.")

    profile = db.get(Profile, job.profile_id)
    application = db.query(Application).filter(Application.job_id == job_id).first()
    if not application:
        raise HTTPException(422, "Generate a cover letter for this job first (Job detail page).")

    fields = applier.build_preview_fields(profile, job, application)
    blocked_reason = applier.check_safety(db, profile)

    return ApplyPreview(
        job_id=job_id,
        fields=fields,
        resume_filename=profile.resume_filename,
        can_proceed=not blocked_reason,
        blocked_reason=blocked_reason,
        daily_count=_daily_count(db, profile),
        daily_limit=profile.settings.get("daily_apply_limit", 20),
    )


@router.post("/apply/{job_id}/confirm", response_model=ApplyConfirmResult)
def apply_confirm(
    job_id: int, payload: ApplyConfirmRequest, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)
):
    """Step 2 — 'Confirm & Open Browser'. Uses EXACTLY the fields the user
    reviewed/edited on the preview screen, not whatever is currently in the DB,
    so an edit made on the review screen can never be silently discarded."""
    job = _get_job_or_404(job_id, db, user)
    if job.status != "shortlisted":
        raise HTTPException(422, "Only shortlisted jobs can be applied to.")

    profile = db.get(Profile, job.profile_id)
    blocked_reason = applier.check_safety(db, profile)
    if blocked_reason:
        raise HTTPException(429, blocked_reason)

    resume_path = config.profile_dir(profile.id) / profile.resume_filename
    resume_path = resume_path if resume_path.exists() else None

    try:
        filled, unrecognized, warning = applier.open_review_session(
            job.job_url, payload.fields, profile, resume_path
        )
    except Exception as exc:
        logger.exception("failed to open browser for job %d", job_id)
        log_event("apply", f"Failed to open browser for job {job_id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Could not open the browser: {exc}")

    job.filled_fields = filled
    job.unrecognized_fields = unrecognized
    job.applied_snapshot = {
        "fields": payload.fields,
        "filled_fields": filled,
        "unrecognized_fields": unrecognized,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
    }

    needs_manual = len(unrecognized) >= NEEDS_MANUAL_UNRECOGNIZED_THRESHOLD
    if needs_manual:
        job.status = "needs_manual"
        job.needs_manual_reason = (
            f"{len(unrecognized)} expected fields could not be auto-filled: {', '.join(unrecognized)}"
        )
    db.commit()

    log_event(
        "apply",
        f"Browser opened for job {job_id} ('{job.title}' @ {job.company})",
        f"filled={filled} unrecognized={unrecognized}",
    )
    return ApplyConfirmResult(
        job_id=job_id,
        filled_fields=filled,
        unrecognized_fields=unrecognized,
        needs_manual=needs_manual,
        warning=warning,
    )


@router.post("/jobs/{job_id}/mark-applied", response_model=JobOut)
def mark_applied(job_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Step 3 — the human submitted the form manually in the browser and
    confirms it here. Never triggered automatically; this is the only thing
    that flips a job to 'applied'."""
    job = _get_job_or_404(job_id, db, user)

    job.status = "applied"
    job.applied_at = datetime.now(timezone.utc)
    if not job.applied_snapshot_json:
        job.applied_snapshot = {"note": "Marked applied without a recorded confirm step."}
    db.commit()

    log_event("apply", f"Job {job_id} ('{job.title}' @ {job.company}) marked applied")
    return _to_out(job)
