"""Quick Gigs: generic small remote/freelance tasks — data entry, virtual
assistant, social media management, Excel/Word work, content writing, etc.
Deliberately NOT matched against the resume or scoped to the profile's field:
any undergraduate/graduate in any discipline can do these. Remote-only by
design (never onsite), entry-level-only (no senior/expert postings), recent-
only (default last 10 days), and tagged with the searched country so results
can be filtered without mixing with the resume-driven Jobs pipeline.

Reuses services/scraper.py's proven JobSpy helpers (site selection, NaN
cleanup, salary formatting, resilient per-site retry) rather than
duplicating them — this is a different keyword source and target_category,
not a different scraping mechanism.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log_event
from ..models import Application, Job, Profile
from . import scraper

logger = logging.getLogger("gig_scraper")

TARGET_CATEGORY = "gigs"
HOURS_OLD = 240  # 10 days — "recent enough to still have a shot at it"
RESULTS_PER_SEARCH = 15

# Generic, field-agnostic small-task keywords — intentionally nothing
# CS/software-specific here, so this section stays usable by any
# undergraduate/graduate regardless of what their resume says.
GIG_KEYWORDS = [
    "data entry remote",
    "virtual assistant remote",
    "social media manager remote",
    "content writer remote freelance",
    "online tutor remote",
    "customer support remote part time",
    "transcription freelance remote",
    "administrative assistant remote",
    "excel data entry online",
    "graphic design freelance remote",
]

# Sites reasonably likely to carry small/part-time/freelance postings across
# many countries at once. Bayt/Naukri are skipped here (too regionally
# narrow for a "any country" generic gig search); ZipRecruiter is US/Canada-
# leaning so only useful for some of the default countries.
GIG_SITES = ["linkedin", "indeed", "glassdoor", "google", "zip_recruiter"]

# Explicit, high-precision phrases only — a false positive here wrongly
# excludes a genuinely remote/entry-level posting, so err toward leaving
# ambiguous cases in (classified "unknown") rather than guessing.
ONSITE_PHRASES = [
    "on-site position", "onsite position", "on-site role", "onsite role",
    "on-site only", "onsite only", "in-office only", "office based only",
    "must be located in", "must reside in", "must live in",
    "relocation required", "willing to relocate", "candidates must relocate",
    "work from our office", "based in our office", "5 days in office",
    "4 days in office", "3 days a week in office", "this is not a remote",
    "not a remote position", "no remote work", "not eligible for remote",
    "in-person only", "local candidates only", "must commute",
    "hybrid role", "hybrid position",
]
REMOTE_PHRASES = [
    "remote", "work from home", "wfh", "telecommute", "work from anywhere",
]
SENIOR_PHRASES = [
    "senior ", "sr.", " sr ", "lead ", "principal ", "staff engineer",
    "architect", "expert level", "director of", "head of", "vp of", "chief ",
    "5+ years", "6+ years", "7+ years", "8+ years", "9+ years", "10+ years",
    "5-7 years", "6-8 years", "7-10 years", "minimum 5 years", "minimum 6 years",
    "minimum 7 years", "extensive experience required", "deep expertise",
    "proven track record of", "advanced level", "advanced proficiency",
]


def _classify_work_mode(title: str, description: str, is_remote_flag) -> str:
    """"remote" | "onsite" | "unknown". JobSpy's own is_remote flag (computed
    per-site from title/description/location keywords) is trusted when True;
    otherwise fall back to our own phrase scan so an unset flag doesn't get
    mislabeled as onsite."""
    text = f"{title} {description}".lower()
    if is_remote_flag:
        return "remote"
    if any(p in text for p in ONSITE_PHRASES):
        return "onsite"
    if any(p in text for p in REMOTE_PHRASES):
        return "remote"
    return "unknown"


def _is_senior_level(title: str, description: str) -> bool:
    text = f"{title} {description}".lower()
    return any(p in text for p in SENIOR_PHRASES)


def _country_variants(countries: list[str]) -> list[dict]:
    """One variant per country, plus one fully global (no country filter) pass."""
    variants = [{"location": None, "is_remote": True, "country_indeed": "usa", "search_location": "Global"}]
    for country in countries:
        variants.append(
            {
                "location": country,
                "is_remote": True,
                "country_indeed": scraper._country_indeed_for(country),
                "search_location": country,
            }
        )
    return variants


def purge_unsuitable_backlog(db: Session, profile: Profile) -> dict:
    """One-time-per-job cleanup: classify any already-scraped gig that
    predates this filtering (work_mode is NULL) and remove ones that are
    confidently onsite or senior-level. Ambiguous ones are kept, tagged
    "unknown" — never guess at a removal."""
    rows = db.execute(
        select(Job).where(
            Job.profile_id == profile.id,
            Job.target_category == TARGET_CATEGORY,
            Job.work_mode.is_(None),
        )
    ).scalars().all()

    removed_onsite = 0
    removed_senior = 0
    to_delete_ids = []
    for job in rows:
        if _is_senior_level(job.title, job.description):
            to_delete_ids.append(job.id)
            removed_senior += 1
            continue
        mode = _classify_work_mode(job.title, job.description, None)
        if mode == "onsite":
            to_delete_ids.append(job.id)
            removed_onsite += 1
            continue
        job.work_mode = mode

    if to_delete_ids:
        db.query(Application).filter(Application.job_id.in_(to_delete_ids)).delete(synchronize_session=False)
        db.query(Job).filter(Job.id.in_(to_delete_ids)).delete(synchronize_session=False)
    db.commit()
    return {"removed_onsite": removed_onsite, "removed_senior": removed_senior}


def scrape_gigs_for_profile(db: Session, profile: Profile) -> dict:
    from jobspy import scrape_jobs  # lazy import: heavy dependency, only needed here

    backfill = purge_unsuitable_backlog(db, profile)

    settings = profile.settings
    countries = settings.get("gigs_countries") or ["Pakistan", "Saudi Arabia", "United Kingdom", "United States"]
    variants = _country_variants(countries)

    existing_urls, existing_title_company = scraper._existing_keys(db, profile.id)

    stats = {
        "total_found": 0,
        "new_jobs": 0,
        "duplicates": 0,
        "skipped_onsite": backfill["removed_onsite"],
        "skipped_senior": backfill["removed_senior"],
        "by_location": {},
        "errors": [],
    }

    for variant in variants:
        loc_label = variant["search_location"]
        sites = GIG_SITES
        if "glassdoor" in sites:
            try:
                from jobspy.model import Country

                glassdoor_ok = len(Country.from_string(variant["country_indeed"]).value) == 3
            except Exception:
                glassdoor_ok = False
            sites = [s for s in sites if s != "glassdoor" or glassdoor_ok]
        stats["by_location"].setdefault(loc_label, 0)

        for keyword in GIG_KEYWORDS:
            df, call_errors = scraper._scrape_one(
                scrape_jobs, sites, keyword, variant, RESULTS_PER_SEARCH, hours_old=HOURS_OLD
            )
            for msg in call_errors:
                logger.warning("[gigs/%s] %s", loc_label, msg)
                stats["errors"].append(f"[gigs/{loc_label}] {msg}")

            if df is None or df.empty:
                continue

            for row in df.to_dict("records"):
                stats["total_found"] += 1
                job_url = scraper._clean(row.get("job_url")) or ""
                title = (scraper._clean(row.get("title")) or "").strip()
                company = (scraper._clean(row.get("company")) or "").strip()
                description = str(scraper._clean(row.get("description")) or "")

                if job_url and job_url in existing_urls:
                    stats["duplicates"] += 1
                    continue
                key = (title.lower(), company.lower())
                if title and company and key in existing_title_company:
                    stats["duplicates"] += 1
                    continue

                if _is_senior_level(title, description):
                    stats["skipped_senior"] += 1
                    continue
                work_mode = _classify_work_mode(title, description, scraper._clean(row.get("is_remote")))
                if work_mode == "onsite":
                    stats["skipped_onsite"] += 1
                    continue

                job = Job(
                    profile_id=profile.id,
                    title=title,
                    company=company,
                    location=str(scraper._clean(row.get("location")) or ""),
                    job_url=job_url,
                    description=description,
                    source_site=str(scraper._clean(row.get("site")) or ""),
                    target_category=TARGET_CATEGORY,
                    search_location=loc_label,
                    salary_text=scraper._salary_text(row),
                    date_posted=scraper._clean(row.get("date_posted")),
                    # "shortlisted" (not "new") so cover-letter generation and
                    # the semi-auto applier — both gated on that status — work
                    # immediately. Gigs deliberately skip the AI matcher (any
                    # field/degree qualifies), so there's no separate scoring
                    # step to promote them out of "new" the way regular jobs get.
                    status="shortlisted",
                    is_small_task_or_freelance=True,
                    work_mode=work_mode,
                )
                db.add(job)
                if job_url:
                    existing_urls.add(job_url)
                if title and company:
                    existing_title_company.add(key)
                stats["new_jobs"] += 1
                stats["by_location"][loc_label] += 1

        db.commit()

    log_event(
        "gigs",
        f"Quick Gigs scrape finished for profile {profile.id} ('{profile.name}')",
        f"found={stats['total_found']} new={stats['new_jobs']} dup={stats['duplicates']} "
        f"skipped_onsite={stats['skipped_onsite']} skipped_senior={stats['skipped_senior']} "
        f"by_location={stats['by_location']} errors={len(stats['errors'])}",
    )
    return stats
