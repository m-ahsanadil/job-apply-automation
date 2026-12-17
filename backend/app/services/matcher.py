"""AI job matcher: scores each 'new' job against the active profile's resume.

Auto-reject rule (per spec): for saudi/other_intl categories, if the AI finds
no visa-sponsorship signal in the posting, the job is rejected outright
regardless of score — those categories are onsite-only-with-visa by design.
Small tasks/freelance gigs are explicitly wanted, never rejected for it.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import prompts
from ..ai.client import AIUnavailableError, complete_json
from ..logging_setup import log_event
from ..models import Job, Profile
from . import github_enricher

logger = logging.getLogger("matcher")

VISA_REQUIRED_CATEGORIES = {"saudi", "other_intl"}
MAX_DESCRIPTION_CHARS = 6000
MAX_RESUME_CHARS = 4000


def _as_bool(value) -> bool:
    """Weaker models sometimes return JSON strings like "false" instead of
    booleans, and bool("false") is True — which would skip the visa
    auto-reject. Only explicit true-like strings count as True; anything
    else ("maybe", "", "unknown") is False, which fails safe: no clear visa
    signal means auto-reject."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


def _as_str_list(value) -> list[str]:
    """A single string is one item; iterating it would split it into characters."""
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(r) for r in (value or [])]


def _match_job(job: Job, profile: Profile) -> dict:
    extracted = profile.profile
    user_prompt = prompts.JOB_MATCH_USER.format(
        detected_field=extracted.get("detected_field", ""),
        seniority=extracted.get("seniority", ""),
        years_of_experience=extracted.get("years_of_experience", ""),
        top_skills=", ".join(extracted.get("top_skills", [])[:15]),
        summary=extracted.get("summary", ""),
        resume_text=profile.resume_text[:MAX_RESUME_CHARS],
        github_projects_section=github_enricher.format_projects_section(profile.github_projects),
        title=job.title,
        company=job.company,
        location=job.location,
        target_category=job.target_category,
        description=(job.description or "")[:MAX_DESCRIPTION_CHARS],
    )
    data, _provider = complete_json(prompts.JOB_MATCH_SYSTEM, user_prompt, smart=False, max_tokens=800)

    try:
        score = max(0, min(100, int(data.get("match_score", 0))))
    except (TypeError, ValueError):
        score = 0
    reasons = _as_str_list(data.get("reasons"))[:6]
    red_flags = _as_str_list(data.get("red_flags"))[:6]
    visa = _as_bool(data.get("visa_sponsorship_likely", False))
    freelance = _as_bool(data.get("is_small_task_or_freelance", False))
    return {
        "match_score": score,
        "reasons": reasons,
        "red_flags": red_flags,
        "visa_sponsorship_likely": visa,
        "is_small_task_or_freelance": freelance,
    }


def _apply_decision(job: Job, result: dict, threshold: int) -> str:
    """Mutates `job` in place; returns the resulting status."""
    job.match_score = result["match_score"]
    job.match_reasons = result["reasons"]
    job.red_flags = result["red_flags"]
    job.visa_sponsorship_likely = result["visa_sponsorship_likely"]
    job.is_small_task_or_freelance = result["is_small_task_or_freelance"]

    if job.target_category in VISA_REQUIRED_CATEGORIES and not result["visa_sponsorship_likely"]:
        job.status = "rejected"
        job.red_flags = [*job.red_flags, "No visa sponsorship signal found — auto-rejected"]
    elif result["is_small_task_or_freelance"]:
        job.status = "shortlisted"  # wanted regardless of score, per spec
    elif result["match_score"] >= threshold:
        job.status = "shortlisted"
    else:
        job.status = "rejected"
    return job.status


def match_jobs_for_profile(db: Session, profile: Profile) -> dict:
    settings = profile.settings
    threshold = settings.get("match_threshold", 70)
    limit = settings.get("max_matches_per_run", 30)

    jobs = (
        db.execute(
            select(Job)
            .where(Job.profile_id == profile.id, Job.status == "new")
            .order_by(Job.date_scraped.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )

    stats = {"evaluated": 0, "shortlisted": 0, "rejected": 0, "errors": []}

    for job in jobs:
        try:
            result = _match_job(job, profile)
        except AIUnavailableError as exc:
            msg = f"job {job.id} ('{job.title}'): {exc}"
            logger.warning(msg)
            stats["errors"].append(msg)
            continue  # leave status "new" so it's retried next run
        except Exception as exc:  # one bad job must never abort the run
            msg = f"job {job.id} ('{job.title}'): unexpected error: {exc}"
            logger.exception("matcher failed on job %d", job.id)
            stats["errors"].append(msg)
            continue

        status = _apply_decision(job, result, threshold)
        stats["evaluated"] += 1
        if status == "shortlisted":
            stats["shortlisted"] += 1
        elif status == "rejected":
            stats["rejected"] += 1
        db.commit()

    remaining = db.execute(
        select(Job).where(Job.profile_id == profile.id, Job.status == "new")
    ).scalars().all()
    stats["remaining_new"] = len(remaining)

    log_event(
        "match",
        f"Match run finished for profile {profile.id} ('{profile.name}')",
        f"evaluated={stats['evaluated']} shortlisted={stats['shortlisted']} "
        f"rejected={stats['rejected']} remaining_new={stats['remaining_new']} "
        f"errors={len(stats['errors'])}",
    )
    return stats
