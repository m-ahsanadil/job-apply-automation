import csv
import io
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..logging_setup import log_event
from ..models import Application, Job, Profile, User
from ..schemas import ScrapeResult
from ..services import gig_scraper
from .jobs import _get_active_profile, _to_out
from .profiles import get_profile_or_404

router = APIRouter(tags=["gigs"])
logger = logging.getLogger("gigs")

# Quick Gigs are Job rows tagged with this target_category — same table as
# the resume-matched Jobs pipeline, just a distinct, never-mixed-in category
# so the two lists can't bleed into each other.
CATEGORY = gig_scraper.TARGET_CATEGORY


@router.post("/gigs/scrape", response_model=ScrapeResult)
def run_gig_scrape(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Scrape generic small remote/freelance tasks for the active profile.
    Not resume-matched — these are shown to any field/degree level as-is."""
    profile = _get_active_profile(db, user)
    try:
        stats = gig_scraper.scrape_gigs_for_profile(db, profile)
    except Exception as exc:
        logger.exception("gig scrape failed")
        log_event("gigs", f"Quick Gigs scrape crashed for profile {profile.id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Quick Gigs scrape failed: {exc}")
    return ScrapeResult(
        profile_id=profile.id,
        total_found=stats["total_found"],
        new_jobs=stats["new_jobs"],
        duplicates=stats["duplicates"],
        by_category={CATEGORY: stats["new_jobs"]},
        errors=stats["errors"],
        jobs_removed_onsite=stats["skipped_onsite"],
        jobs_removed_senior_level=stats["skipped_senior"],
    )


@router.get("/gigs", response_model=list)
def list_gigs(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    status: str | None = None,
    search_location: str | None = Query(None, description="Country this gig was searched under"),
    search: str | None = Query(None, description="Case-insensitive match against title or company"),
    limit: int = Query(20, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)

    stmt = select(Job).where(Job.profile_id == profile.id, Job.target_category == CATEGORY)
    if status:
        stmt = stmt.where(Job.status == status)
    if search_location:
        stmt = stmt.where(Job.search_location == search_location)
    if search:
        like = f"%{search}%"
        stmt = stmt.where((Job.title.ilike(like)) | (Job.company.ilike(like)))
    stmt = stmt.order_by(
        Job.date_posted.is_(None).asc(), Job.date_posted.desc(), Job.date_scraped.desc()
    ).offset(offset).limit(limit)

    return [_to_out(j) for j in db.execute(stmt).scalars().all()]


@router.get("/gigs-count")
def count_gigs(
    profile_id: int | None = Query(None),
    status: str | None = None,
    search_location: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)
    stmt = select(func.count()).select_from(Job).where(Job.profile_id == profile.id, Job.target_category == CATEGORY)
    if status:
        stmt = stmt.where(Job.status == status)
    if search_location:
        stmt = stmt.where(Job.search_location == search_location)
    if search:
        like = f"%{search}%"
        stmt = stmt.where((Job.title.ilike(like)) | (Job.company.ilike(like)))
    return {"count": db.execute(stmt).scalar_one()}


@router.delete("/gigs")
def delete_all_gigs(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    include_applied: bool = Query(False, description="Also delete gigs marked 'applied' (off by default — that's your application history)"),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Bulk-clears scraped Quick Gigs for a profile. Same convention as the
    main Jobs page's delete-all button — applied gigs are preserved unless
    include_applied=true, and it never touches the resume-matched Jobs list."""
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)

    stmt = select(Job.id).where(Job.profile_id == profile.id, Job.target_category == CATEGORY)
    if not include_applied:
        stmt = stmt.where(Job.status != "applied")
    job_ids = [row[0] for row in db.execute(stmt).all()]

    if job_ids:
        db.query(Application).filter(Application.job_id.in_(job_ids)).delete(synchronize_session=False)
        db.query(Job).filter(Job.id.in_(job_ids)).delete(synchronize_session=False)
        db.commit()

    log_event(
        "gigs",
        f"Bulk-deleted {len(job_ids)} gig(s) for profile {profile.id} ('{profile.name}')",
        f"include_applied={include_applied}",
    )
    return {"deleted": len(job_ids)}


@router.get("/gigs-locations")
def list_gig_locations(
    profile_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)
    rows = (
        db.execute(
            select(Job.search_location)
            .where(Job.profile_id == profile.id, Job.target_category == CATEGORY, Job.search_location.is_not(None))
            .distinct()
            .order_by(Job.search_location)
        )
        .scalars()
        .all()
    )
    return {"locations": [r for r in rows if r]}


@router.get("/export/gigs.csv")
def export_gigs_csv(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    status: str | None = None,
    search_location: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)

    stmt = select(Job).where(Job.profile_id == profile.id, Job.target_category == CATEGORY)
    if status:
        stmt = stmt.where(Job.status == status)
    if search_location:
        stmt = stmt.where(Job.search_location == search_location)
    stmt = stmt.order_by(
        Job.date_posted.is_(None).asc(), Job.date_posted.desc(), Job.date_scraped.desc()
    )
    gigs = db.execute(stmt).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Title", "Company", "Location", "Country searched", "Work mode", "Salary",
                      "Posted", "Status", "Source site", "Job URL"])
    for g in gigs:
        writer.writerow([
            g.title, g.company, g.location, g.search_location or "", g.work_mode or "unknown",
            g.salary_text, g.date_posted.isoformat() if g.date_posted else "", g.status,
            g.source_site, g.job_url,
        ])

    log_event("gigs", f"Exported {len(gigs)} gigs to CSV for profile {profile.id} ('{profile.name}')")
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="quick_gigs.csv"'},
    )
