import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..logging_setup import log_event
from ..models import LinkedInLead, Profile, User
from ..schemas import LinkedInLeadOut, LinkedInLeadStatusUpdate, LinkedInScrapeResult
from ..services import email_drafter, linkedin_scraper
from .jobs import _get_active_profile
from .profiles import get_profile_or_404

router = APIRouter(prefix="/linkedin", tags=["linkedin"])
logger = logging.getLogger("linkedin")


def _get_lead_or_404(lead_id: int, db: Session, user: User) -> LinkedInLead:
    lead = db.get(LinkedInLead, lead_id)
    if not lead:
        raise HTTPException(404, f"Lead {lead_id} not found")
    profile = db.get(Profile, lead.profile_id)
    if not profile or profile.user_id != user.id:
        raise HTTPException(404, f"Lead {lead_id} not found")
    return lead


def _to_out(lead: LinkedInLead) -> LinkedInLeadOut:
    return LinkedInLeadOut(
        id=lead.id,
        profile_id=lead.profile_id,
        post_url=lead.post_url,
        author_name=lead.author_name,
        post_text=lead.post_text,
        detected_email=lead.detected_email,
        matched_keywords=lead.matched_keywords,
        status=lead.status,
        email_subject=lead.email_subject,
        email_body=lead.email_body,
        ai_provider=lead.ai_provider,
        date_scraped=lead.date_scraped,
        updated_at=lead.updated_at,
    )


@router.post("/scrape", response_model=LinkedInScrapeResult)
def run_linkedin_scrape(db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Best-effort scrape of LinkedIn feed posts that look like hiring posts.
    Drives your own logged-in browser session — see services/linkedin_scraper.py
    for reliability caveats. Blocks until done (usually well under 2 minutes)."""
    profile = _get_active_profile(db, user)
    if profile.status != "confirmed":
        raise HTTPException(422, "Review and save the active profile before scraping.")

    # Recheck existing not-yet-resolved leads in the SAME browser session as
    # the search, so deleted posts get cleaned up without a second session.
    existing_urls = [
        r[0]
        for r in db.query(LinkedInLead.post_url)
        .filter(LinkedInLead.profile_id == profile.id, LinkedInLead.status.in_(["new", "drafted"]))
        .all()
        if r[0]
    ]

    try:
        raw = linkedin_scraper.scrape_posts_for_profile(profile, existing_urls)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(429, str(exc))
    except Exception as exc:
        logger.exception("linkedin scrape failed")
        log_event("linkedin", f"Scrape crashed for profile {profile.id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Scrape failed: {exc}")

    stats = linkedin_scraper.save_leads(db, profile, raw["posts"])
    stats["removed_leads"] = linkedin_scraper.remove_deleted_leads(db, profile, raw["deleted_urls"])
    stats["errors"] = raw["errors"]

    log_event(
        "linkedin",
        f"LinkedIn scrape finished for profile {profile.id} ('{profile.name}')",
        f"found={stats['posts_found']} new={stats['new_leads']} with_email={stats['with_email']} "
        f"removed={stats['removed_leads']} errors={len(stats['errors'])}",
    )
    return LinkedInScrapeResult(profile_id=profile.id, **stats)


@router.get("/leads", response_model=list[LinkedInLeadOut])
def list_leads(
    profile_id: int | None = Query(None, description="Defaults to the active profile"),
    status: str | None = None,
    limit: int = Query(20, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)
    stmt = select(LinkedInLead).where(LinkedInLead.profile_id == profile.id)
    if status:
        stmt = stmt.where(LinkedInLead.status == status)
    stmt = stmt.order_by(LinkedInLead.date_scraped.desc()).offset(offset).limit(limit)
    return [_to_out(lead) for lead in db.execute(stmt).scalars().all()]


@router.get("/leads-count")
def count_leads(
    profile_id: int | None = Query(None),
    status: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    from sqlalchemy import func

    profile = get_profile_or_404(profile_id, db, user) if profile_id is not None else _get_active_profile(db, user)
    stmt = select(func.count()).select_from(LinkedInLead).where(LinkedInLead.profile_id == profile.id)
    if status:
        stmt = stmt.where(LinkedInLead.status == status)
    return {"count": db.execute(stmt).scalar_one()}


@router.post("/leads/{lead_id}/draft", response_model=LinkedInLeadOut)
def draft_lead_email(lead_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    lead = _get_lead_or_404(lead_id, db, user)
    profile = db.get(Profile, lead.profile_id)
    try:
        subject, body, provider = email_drafter.draft_email(lead, profile)
    except Exception as exc:
        logger.exception("email draft failed for lead %d", lead_id)
        log_event("linkedin", f"Email draft failed for lead {lead_id}", str(exc), level="ERROR")
        raise HTTPException(500, f"Draft failed: {exc}")

    lead.email_subject = subject
    lead.email_body = body
    lead.ai_provider = provider
    if lead.status == "new":
        lead.status = "drafted"
    db.commit()

    log_event("linkedin", f"Drafted email for lead {lead_id}")
    return _to_out(lead)


@router.get("/leads/{lead_id}/email.eml")
def download_lead_email(lead_id: int, db: Session = Depends(get_db), user: User = Depends(auth.get_current_user)):
    """Downloads a .eml file — opens as an editable draft (with resume
    attached) in the user's own mail client. Never sent from here."""
    lead = _get_lead_or_404(lead_id, db, user)
    if not lead.email_body:
        raise HTTPException(422, "Draft the email first (POST /linkedin/leads/{id}/draft).")
    if not lead.detected_email:
        raise HTTPException(
            422, "No email address was detected in this post — reach out manually (DM/comment) instead."
        )
    profile = db.get(Profile, lead.profile_id)

    eml_bytes = email_drafter.build_eml(lead, profile)
    log_event("linkedin", f"Downloaded email draft for lead {lead_id}")
    return Response(
        content=eml_bytes,
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="lead_{lead_id}.eml"'},
    )


@router.patch("/leads/{lead_id}/status", response_model=LinkedInLeadOut)
def update_lead_status(
    lead_id: int,
    payload: LinkedInLeadStatusUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(auth.get_current_user),
):
    """Manual status update — e.g. mark 'sent' after you've actually sent the
    email yourself, or 'skipped' to dismiss a lead."""
    lead = _get_lead_or_404(lead_id, db, user)
    lead.status = payload.status
    db.commit()
    log_event("linkedin", f"Lead {lead_id} status set to '{payload.status}'")
    return _to_out(lead)
