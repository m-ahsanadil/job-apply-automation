"""JobSpy-backed scraper: runs per target category, dedupes, writes to the jobs table.

One bad site/keyword must never abort the whole run — every JobSpy call is
wrapped so a single failure is logged and skipped.
"""
import logging
import math

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log_event
from ..models import Job, Profile

logger = logging.getLogger("scraper")

CATEGORY_ORDER = ["remote_intl", "karachi", "saudi", "other_intl"]

# JobSpy supports exactly 8 sites total (jobspy.model.Site) — no more, no less.
# Curated per category by geographic relevance: Bayt is Gulf-focused (great for
# Saudi and UAE specifically), Naukri covers South Asia (useful alongside
# Karachi/Lahore/Islamabad), ZipRecruiter is effectively US/Canada-only so
# it's reserved for remote_intl, and BDJobs (Bangladesh) doesn't fit any of
# our four categories so it's left unused. Glassdoor is included for
# other_intl since most of its default countries (Canada/Germany/UK/
# Australia) support it — _sites_for_category still drops it per-country for
# ones that don't (e.g. UAE).
CATEGORY_SITES = {
    "remote_intl": ["linkedin", "indeed", "glassdoor", "google", "zip_recruiter"],
    "karachi": ["linkedin", "indeed", "google", "naukri"],
    "saudi": ["linkedin", "indeed", "google", "bayt"],
    "other_intl": ["linkedin", "indeed", "glassdoor", "google", "bayt"],
}


def _sites_for_category(category: str, country_indeed: str) -> list[str]:
    """JobSpy scrapes all requested sites in one call and lets ANY site's
    exception abort the whole call — including sites that would've succeeded.
    Glassdoor only supports a subset of countries (no Pakistan/Saudi Arabia/UAE
    for example), so drop it up front for countries it doesn't cover instead of
    losing every other site's results to its exception."""
    sites = CATEGORY_SITES.get(category, ["linkedin", "indeed", "google"])
    if "glassdoor" not in sites:
        return sites
    try:
        from jobspy.model import Country

        glassdoor_supported = len(Country.from_string(country_indeed).value) == 3
    except Exception:
        glassdoor_supported = False
    return sites if glassdoor_supported else [s for s in sites if s != "glassdoor"]


def _clean(value):
    """NaN / NaT -> None; everything else passed through."""
    if value is None:
        return None
    try:
        if isinstance(value, float) and math.isnan(value):
            return None
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


# JobSpy's country_indeed expects specific strings matching its own Country
# enum (jobspy.model.Country) — not just any spelling of the country name.
COUNTRY_INDEED_BY_NAME = {
    "canada": "canada",
    "germany": "germany",
    "united kingdom": "uk",
    "uk": "uk",
    "australia": "australia",
    "united arab emirates": "united arab emirates",
    "uae": "united arab emirates",
}


def _country_indeed_for(location_name: str) -> str:
    """Best-effort mapping from a free-typed country name (settings are
    user-editable) to the string JobSpy's country_indeed param expects.
    Falls back to lowercasing the input — JobSpy will raise a clear error
    itself (caught and logged per-call) if that guess is wrong."""
    return COUNTRY_INDEED_BY_NAME.get(location_name.strip().lower(), location_name.strip().lower())


def _category_location_variants(category: str, settings: dict) -> list[dict]:
    """One dict per (location, country_indeed) to search under this category.
    Multiple variants for karachi/other_intl means multiple cities/countries
    get searched — more coverage, proportionally more scrape calls."""
    target_locations = settings.get("target_locations", {})

    if category == "remote_intl":
        return [{"location": None, "is_remote": True, "country_indeed": "usa"}]

    if category == "karachi":
        cities = settings.get("karachi_cities") or [target_locations.get("karachi", "Karachi, Pakistan")]
        return [{"location": city, "is_remote": False, "country_indeed": "pakistan"} for city in cities]

    if category == "saudi":
        return [
            {
                "location": target_locations.get("saudi", "Saudi Arabia"),
                "is_remote": False,
                "country_indeed": "saudi arabia",
            }
        ]

    if category == "other_intl":
        countries = settings.get("other_intl_countries") or [
            target_locations.get("other_intl", "United Arab Emirates")
        ]
        return [
            {"location": country, "is_remote": False, "country_indeed": _country_indeed_for(country)}
            for country in countries
        ]

    raise ValueError(f"unknown target category: {category}")


def _salary_text(row: dict) -> str:
    # JobSpy leaves these as pandas NaN (not None) when absent, and NaN is
    # truthy in Python — `_clean()` normalizes NaN/NaT to None so `not lo`
    # actually works below instead of producing "nan-nan" salary text.
    lo, hi = _clean(row.get("min_amount")), _clean(row.get("max_amount"))
    currency, interval = _clean(row.get("currency")), _clean(row.get("interval"))
    if not lo and not hi:
        return ""
    currency = currency or ""
    interval = f"/{interval}" if interval else ""
    if lo and hi and lo != hi:
        return f"{currency} {lo:.0f}-{hi:.0f}{interval}".strip()
    return f"{currency} {(lo or hi):.0f}{interval}".strip()


def _existing_keys(db: Session, profile_id: int) -> tuple[set[str], set[tuple[str, str]]]:
    rows = db.execute(select(Job.job_url, Job.title, Job.company).where(Job.profile_id == profile_id)).all()
    urls = {r[0] for r in rows if r[0]}
    title_company = {((r[1] or "").strip().lower(), (r[2] or "").strip().lower()) for r in rows}
    return urls, title_company


def _scrape_one(scrape_jobs, sites: list[str], keyword: str, params: dict, results_wanted: int, hours_old: int = 72):
    """Try all sites in one concurrent call (fast path). If JobSpy's internal
    executor raises (one bad site kills the whole batch — see _sites_for_category),
    fall back to isolated per-site calls so a single flaky site only loses its
    own results instead of every other site's too. Returns (dataframe_or_None, errors)."""
    try:
        return scrape_jobs(
            site_name=sites,
            search_term=keyword,
            google_search_term=f"{keyword} jobs {params.get('location') or 'remote'}",
            location=params["location"],
            is_remote=params["is_remote"],
            results_wanted=results_wanted,
            country_indeed=params["country_indeed"],
            hours_old=hours_old,
            verbose=0,
        ), []

    except Exception as batch_exc:
        if len(sites) == 1:
            return None, [f"'{keyword}' on {sites[0]}: {batch_exc}"]

        errors = [f"'{keyword}' batch call failed ({batch_exc}); retrying sites individually"]
        frames = []
        for site in sites:
            try:
                df = scrape_jobs(
                    site_name=[site],
                    search_term=keyword,
                    google_search_term=f"{keyword} jobs {params.get('location') or 'remote'}",
                    location=params["location"],
                    is_remote=params["is_remote"],
                    results_wanted=results_wanted,
                    country_indeed=params["country_indeed"],
                    hours_old=hours_old,
                    verbose=0,
                )
                if df is not None and not df.empty:
                    frames.append(df)
            except Exception as site_exc:
                errors.append(f"'{keyword}' on {site}: {site_exc}")
        if not frames:
            return None, errors
        return pd.concat(frames, ignore_index=True), errors


def scrape_for_profile(db: Session, profile: Profile) -> dict:
    from jobspy import scrape_jobs  # lazy import: heavy dependency, only needed here

    extracted = profile.profile
    settings = profile.settings
    keywords = (extracted.get("search_keywords") or [])[: settings.get("max_keywords_per_scrape", 5)]
    targets = settings.get("targets", {})
    results_wanted = settings.get("results_per_search", 20)

    if not keywords:
        raise ValueError("Profile has no search keywords — review and save the profile first.")

    existing_urls, existing_title_company = _existing_keys(db, profile.id)

    stats = {
        "total_found": 0,
        "new_jobs": 0,
        "duplicates": 0,
        "by_category": {c: 0 for c in CATEGORY_ORDER},
        "errors": [],
    }

    for category in CATEGORY_ORDER:
        if not targets.get(category, False):
            continue
        variants = _category_location_variants(category, settings)

        for params in variants:
            sites = _sites_for_category(category, params["country_indeed"])

            for keyword in keywords:
                df, call_errors = _scrape_one(scrape_jobs, sites, keyword, params, results_wanted)
                for msg in call_errors:
                    logger.warning("[%s/%s] %s", category, params.get("location") or "remote", msg)
                    stats["errors"].append(f"[{category}/{params.get('location') or 'remote'}] {msg}")

                if df is None or df.empty:
                    continue

                for row in df.to_dict("records"):
                    stats["total_found"] += 1
                    job_url = _clean(row.get("job_url")) or ""
                    title = (_clean(row.get("title")) or "").strip()
                    company = (_clean(row.get("company")) or "").strip()

                    if job_url and job_url in existing_urls:
                        stats["duplicates"] += 1
                        continue
                    key = (title.lower(), company.lower())
                    if title and company and key in existing_title_company:
                        stats["duplicates"] += 1
                        continue

                    job = Job(
                        profile_id=profile.id,
                        title=title,
                        company=company,
                        location=str(_clean(row.get("location")) or ""),
                        job_url=job_url,
                        description=str(_clean(row.get("description")) or ""),
                        source_site=str(_clean(row.get("site")) or ""),
                        target_category=category,
                        search_location=params.get("location") or "Remote",
                        salary_text=_salary_text(row),
                        date_posted=_clean(row.get("date_posted")),
                        status="new",
                    )
                    db.add(job)
                    if job_url:
                        existing_urls.add(job_url)
                    if title and company:
                        existing_title_company.add(key)
                    stats["new_jobs"] += 1
                    stats["by_category"][category] += 1

            db.commit()

    log_event(
        "scrape",
        f"Scrape finished for profile {profile.id} ('{profile.name}')",
        f"found={stats['total_found']} new={stats['new_jobs']} dup={stats['duplicates']} "
        f"by_category={stats['by_category']} errors={len(stats['errors'])}",
    )
    return stats
