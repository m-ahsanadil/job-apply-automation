import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..logging_setup import log_event
from ..models import Application, Job, Profile, User
from ..schemas import (
    ApplicationOut,
    ApplicationUpdate,
    DashboardStats,
    JobOut,
    JobStatusUpdate,
    MatchResult,
    ScrapeResult,
)
from ..services import exporter, generator, liveness, matcher, scraper
from .profiles import get_profile_or_404

router = APIRouter(tags=["jobs"])
logger = logging.getLogger("jobs")

# Must match services/gig_scraper.TARGET_CATEGORY. Kept as a literal (not an
# import) to avoid a routes/jobs.py <-> routes/gigs.py import cycle (gigs.py
# already imports helpers from this module).
gigs_category = "gigs"


def _get_active_profile(db: Session, user: User) -> Profile:
    profile = db.query(Profile).filter(Profile.user_id == user.id, Profile.is_active.is_(True)).first()
    if not profile:
        raise HTTPException(404, "No active profile. Upload a resume first.")
    return profile


def _get_job_or_404(job_id: int, db: Session, user: User) -> Job:
    """Scoped to the requesting user via the job's owning profile — a job
    belonging to someone else 404s exactly like one that doesn't exist."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, f"Job {job_id} not found")
    profile = db.get(Profile, job.profile_id)
    if not profile or profile.user_id != user.id:
        raise HTTPException(404, f"Job {job_id} not found")
    return job


def _to_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        profile_id=job.profile_id,
        title=job.title,
        company=job.company,
        location=job.location,
        job_url=job.job_url,
        description=job.description,
        source_site=job.source_site,
        target_category=job.target_category,
        search_location=job.search_location,
        salary_text=job.salary_text,
        date_posted=job.date_posted.isoformat() if job.date_posted else None,
        date_scraped=job.date_scraped,
        status=job.status,
        match_score=job.match_score,
        visa_sponsorship_likely=job.visa_sponsorship_likely,
        is_small_task_or_freelance=job.is_small_task_or_freelance,
        work_mode=job.work_mode,
        match_reasons=job.match_reasons,
        red_flags=job.red_flags,
        applied_at=job.applied_at,
        filled_fields=job.filled_fields,
        unrecognized_fields=job.unrecognized_fields,
        needs_manual_reason=job.needs_manual_reason,
    )


@router.post("/scrape", response_model=ScrapeResult)
def run_scrape(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Scrape jobs for the active profile across all its enabled target categories."""
    profile = _get_active_profile(db, user)
    if profile.status != "confirmed":
        raise HTTPException(422, "Review and save the active profile before scraping.")
    try:
        stats = scraper.scrape_for_profile(db, profile)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception as exc:
        logger.exception("scrape failed")
        log_event("scrape", f"Scrape crashed for profile {profile.id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Scrape failed: {exc}")

    match_result = None
    try:
        match_stats = matcher.match_jobs_for_profile(db, profile)
        match_result = MatchResult(profile_id=profile.id, **match_stats)
    except Exception as exc:  # matching failure must not hide a successful scrape
        logger.exception("auto-match after scrape failed")
        log_event("match", f"Auto-match after scrape failed for profile {profile.id}", str(exc), level="ERROR")

    expiry_checked, expiry_removed = 0, 0
    try:
        expiry_stats = liveness.cleanup_expired_jobs(db, profile)
        expiry_checked, expiry_removed = expiry_stats["checked"], expiry_stats["removed"]
    except Exception as exc:  # cleanup failure must not hide a successful scrape
        logger.exception("expired-job cleanup after scrape failed")
        log_event("liveness", f"Cleanup failed for profile {profile.id}", str(exc), level="ERROR")

    return ScrapeResult(
        profile_id=profile.id,
        match=match_result,
        jobs_checked_for_expiry=expiry_checked,
        jobs_removed_expired=expiry_removed,
        **stats,
    )


@router.post("/match", response_model=MatchResult)
def run_match(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Manually (re-)run the AI matcher over the active profile's 'new' jobs."""
    profile = _get_active_profile(db, user)
    try:
        stats = matcher.match_jobs_for_profile(db, profile)
    except Exception as exc:
        logger.exception("match failed")
        log_event("match", f"Match run crashed for profile {profile.id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Match failed: {exc}")
    return MatchResult(profile_id=profile.id, **stats)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    status: str | None = None,
    target_category: str | None = None,
    search_location: str | None = Query(None, description="Exact match against the searched city/country"),
    min_score: int | None = None,
    source_site: str | None = None,
    is_small_task_or_freelance: bool | None = None,
    search: str | None = Query(None, description="Case-insensitive match against title or company"),
    limit: int = Query(20, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)

    stmt = select(Job).where(Job.profile_id == profile.id)
    if target_category:
        stmt = stmt.where(Job.target_category == target_category)
    else:
        # Quick Gigs are a deliberately separate section (see routes/gigs.py)
        # — never mix its non-resume-matched postings into the main Jobs
        # list unless someone explicitly asks for that category.
        stmt = stmt.where(Job.target_category != gigs_category)
    if status:
        stmt = stmt.where(Job.status == status)
    if search_location:
        stmt = stmt.where(Job.search_location == search_location)
    if min_score is not None:
        stmt = stmt.where(Job.match_score >= min_score)
    if source_site:
        stmt = stmt.where(Job.source_site == source_site)
    if is_small_task_or_freelance is not None:
        stmt = stmt.where(Job.is_small_task_or_freelance == is_small_task_or_freelance)
    if search:
        like = f"%{search}%"
        stmt = stmt.where((Job.title.ilike(like)) | (Job.company.ilike(like)))
    # Freshest posting first. JobSpy's date_posted is day-granularity only (no
    # timestamp), so this can't distinguish "posted 2 minutes ago" from
    # "posted this morning" — it's the closest honest approximation of that.
    # date_scraped (full timestamp) breaks ties within the same posted date.
    stmt = stmt.order_by(
        Job.date_posted.is_(None).asc(), Job.date_posted.desc(), Job.date_scraped.desc()
    ).offset(offset).limit(limit)

    return [_to_out(j) for j in db.execute(stmt).scalars().all()]


@router.get("/jobs-count")
def count_jobs(
    profile_id: int | None = Query(None),
    status: str | None = None,
    target_category: str | None = None,
    search_location: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    from sqlalchemy import func

    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)
    stmt = select(func.count()).select_from(Job).where(Job.profile_id == profile.id)
    if target_category:
        stmt = stmt.where(Job.target_category == target_category)
    else:
        stmt = stmt.where(Job.target_category != gigs_category)
    if status:
        stmt = stmt.where(Job.status == status)
    if search_location:
        stmt = stmt.where(Job.search_location == search_location)
    if search:
        like = f"%{search}%"
        stmt = stmt.where((Job.title.ilike(like)) | (Job.company.ilike(like)))
    return {"count": db.execute(stmt).scalar_one()}


@router.get("/jobs-locations")
def list_search_locations(
    profile_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Distinct city/country values actually scraped for this profile, to
    populate the Jobs page's location filter dropdown dynamically — it
    reflects whatever's really in the data, not a hardcoded list."""
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)
    rows = (
        db.execute(
            select(Job.search_location)
            .where(
                Job.profile_id == profile.id,
                Job.target_category != gigs_category,
                Job.search_location.is_not(None),
            )
            .distinct()
            .order_by(Job.search_location)
        )
        .scalars()
        .all()
    )
    return {"locations": [r for r in rows if r]}


@router.delete("/jobs")
def delete_all_jobs(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    include_applied: bool = Query(False, description="Also delete jobs marked 'applied' (off by default — that's your application history)"),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Bulk-clears scraped jobs for a profile. Applied jobs are preserved by
    default since they're a permanent record, same principle as the
    liveness-cleanup pass never touching them — pass include_applied=true to
    override that. Quick Gigs are a separate section (see routes/gigs.py) and
    are never affected by this button."""
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)

    stmt = select(Job.id).where(Job.profile_id == profile.id, Job.target_category != gigs_category)
    if not include_applied:
        stmt = stmt.where(Job.status != "applied")
    job_ids = [row[0] for row in db.execute(stmt).all()]

    if job_ids:
        db.query(Application).filter(Application.job_id.in_(job_ids)).delete(synchronize_session=False)
        db.query(Job).filter(Job.id.in_(job_ids)).delete(synchronize_session=False)
        db.commit()

    log_event(
        "jobs",
        f"Bulk-deleted {len(job_ids)} job(s) for profile {profile.id} ('{profile.name}')",
        f"include_applied={include_applied}",
    )
    return {"deleted": len(job_ids)}


@router.get("/stats", response_model=DashboardStats)
def dashboard_stats(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Server-computed dashboard numbers — deliberately not derived from a
    paginated jobs list on the frontend, which would only reflect one page."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func

    profile = _get_active_profile(db, user)
    now = datetime.now(timezone.utc)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_week = start_of_day - timedelta(days=start_of_day.weekday())

    scraped_today = db.execute(
        select(func.count())
        .select_from(Job)
        .where(
            Job.profile_id == profile.id,
            Job.target_category != gigs_category,
            Job.date_scraped >= start_of_day,
        )
    ).scalar_one()

    shortlisted = db.execute(
        select(func.count())
        .select_from(Job)
        .where(
            Job.profile_id == profile.id,
            Job.target_category != gigs_category,
            Job.status == "shortlisted",
        )
    ).scalar_one()

    applied_today = db.execute(
        select(func.count())
        .select_from(Job)
        .where(
            Job.profile_id == profile.id,
            Job.status == "applied",
            Job.applied_at.is_not(None),
            Job.applied_at >= start_of_day,
        )
    ).scalar_one()

    applied_this_week = db.execute(
        select(func.count())
        .select_from(Job)
        .where(
            Job.profile_id == profile.id,
            Job.status == "applied",
            Job.applied_at.is_not(None),
            Job.applied_at >= start_of_week,
        )
    ).scalar_one()

    by_category = {}
    for category in ("remote_intl", "karachi", "saudi", "other_intl"):
        by_category[category] = db.execute(
            select(func.count())
            .select_from(Job)
            .where(
                Job.profile_id == profile.id,
                Job.target_category == category,
                Job.date_scraped >= start_of_day,
            )
        ).scalar_one()

    settings = profile.settings
    return DashboardStats(
        profile_id=profile.id,
        scraped_today=scraped_today,
        shortlisted=shortlisted,
        applied_today=applied_today,
        applied_this_week=applied_this_week,
        daily_apply_limit=settings.get("daily_apply_limit", 20),
        by_category=by_category,
        scheduler_enabled=settings.get("scheduler_enabled", False),
        scrape_hour=settings.get("scrape_hour", 9),
        scrape_minute=settings.get("scrape_minute", 0),
    )


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    return _to_out(_get_job_or_404(job_id, db, user))


@router.patch("/jobs/{job_id}/status", response_model=JobOut)
def update_job_status(
    job_id: int, payload: JobStatusUpdate, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)
):
    job = _get_job_or_404(job_id, db, user)
    job.status = payload.status
    db.commit()
    log_event("jobs", f"Job {job_id} status set to '{payload.status}'")
    return _to_out(job)


def _application_out(app: Application) -> ApplicationOut:
    return ApplicationOut(
        job_id=app.job_id,
        profile_id=app.profile_id,
        cover_letter=app.cover_letter,
        answers=app.answers,
        ai_provider=app.ai_provider,
        generated_at=app.generated_at,
        updated_at=app.updated_at,
    )


@router.post("/jobs/{job_id}/generate", response_model=ApplicationOut)
def generate_application(job_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Generate (or regenerate) the cover letter + answers for a shortlisted job."""
    job = _get_job_or_404(job_id, db, user)
    if job.status != "shortlisted":
        raise HTTPException(422, "Only shortlisted jobs can have a cover letter generated.")
    profile = db.get(Profile, job.profile_id)

    try:
        application = generator.generate_for_job(db, profile, job)
    except Exception as exc:
        logger.exception("generation failed for job %d", job_id)
        log_event("generate", f"Cover letter generation failed for job {job_id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Generation failed: {exc}")

    log_event("generate", f"Generated application for job {job_id} ('{job.title}' @ {job.company})")
    return _application_out(application)


@router.get("/export/jobs.xlsx")
def export_jobs(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    status: str | None = None,
    target_category: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Export jobs (+ any generated cover letters/answers) to an Excel workbook —
    everything a client needs to go apply themselves, without dashboard access."""
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)

    stmt = select(Job).where(Job.profile_id == profile.id)
    if target_category:
        stmt = stmt.where(Job.target_category == target_category)
    else:
        stmt = stmt.where(Job.target_category != gigs_category)
    if status:
        stmt = stmt.where(Job.status == status)
    stmt = stmt.order_by(Job.match_score.desc().nulls_last(), Job.date_scraped.desc())
    jobs = db.execute(stmt).scalars().all()

    applications = db.query(Application).filter(Application.profile_id == profile.id).all()
    applications_by_job_id = {a.job_id: a for a in applications}

    workbook_bytes = exporter.build_workbook(profile, jobs, applications_by_job_id)
    safe_name = re.sub(r"[^a-zA-Z0-9]+", "_", profile.name).strip("_").lower() or "profile"
    filename = f"{safe_name}_jobs.xlsx"

    log_event("export", f"Exported {len(jobs)} jobs to Excel for profile {profile.id} ('{profile.name}')")
    return Response(
        content=workbook_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/jobs/{job_id}/application", response_model=ApplicationOut)
def get_application(job_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    _get_job_or_404(job_id, db, user)  # ownership check
    application = db.query(Application).filter(Application.job_id == job_id).first()
    if not application:
        raise HTTPException(404, "No generated application for this job yet.")
    return _application_out(application)


@router.put("/jobs/{job_id}/application", response_model=ApplicationOut)
def update_application(
    job_id: int, payload: ApplicationUpdate, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)
):
    """Manually edit a generated cover letter and/or answers."""
    job = _get_job_or_404(job_id, db, user)  # ownership check
    application = db.query(Application).filter(Application.job_id == job_id).first()
    if not application:
        raise HTTPException(404, "No generated application for this job yet.")

    if payload.cover_letter is not None:
        application.cover_letter = payload.cover_letter
    if payload.answers is not None:
        application.answers = {**application.answers, **payload.answers}
    db.commit()

    generator.write_application_files(
        application.profile_id, job.company, job.id, application.cover_letter, application.answers
    )

    log_event("generate", f"Application for job {job_id} edited manually")
    return _application_out(application)
