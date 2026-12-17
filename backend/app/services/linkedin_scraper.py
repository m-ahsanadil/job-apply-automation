"""Best-effort LinkedIn FEED POST scraper (feature branch).

Distinct from services/scraper.py (JobSpy), which only covers LinkedIn's
structured Jobs section. This drives a real, logged-in browser session,
under its OWN persistent profile (config.LINKEDIN_BROWSER_PROFILE_DIR,
separate from the Phase 4 applier's) — deliberately isolated so this more
experimental automation never touches the user's primary LinkedIn login. On
first run the browser opens blank; log in manually once (ideally with a
secondary account) and it persists from then on.

Reliability caveats, stated plainly:
- LinkedIn's feed DOM is not a stable public API; class names and structure
  change over time. Selectors here use the more durable `data-urn` post-id
  attribute where possible, with broad text-based fallbacks, but this WILL
  need occasional maintenance as LinkedIn changes its markup.
- Running it often or scraping aggressively risks LinkedIn flagging the
  logged-in account for unusual activity — keep scrape frequency and scroll
  depth conservative.
- Coverage is inherently partial: only a heuristic subset of posts will look
  like genuine hiring posts (see HIRING_INTENT_PHRASES).
"""
import logging
import os
import re
import time
from urllib.parse import quote

from .. import config
from . import applier
from ..models import LinkedInLead, Profile

logger = logging.getLogger("linkedin_scraper")

MAX_KEYWORDS_PER_SCRAPE = 3
MAX_POSTS_PER_KEYWORD = 20
# Debugging aid for tuning selectors against real LinkedIn markup: saves a
# screenshot + HTML snapshot of the first search result page each scrape to
# logs/linkedin_debug/. Off unless LINKEDIN_DEBUG_CAPTURE=1: the snapshots are
# full logged-in pages holding other people's names and posts, and nothing
# ever deletes them.
DEBUG_CAPTURE = os.getenv("LINKEDIN_DEBUG_CAPTURE", "").strip() == "1"
SCROLL_ITERATIONS = 6
MAX_LEADS_TO_RECHECK = 25

HIRING_INTENT_PHRASES = [
    "hiring", "we're looking for", "we are looking for", "job opening",
    "vacancy", "send your cv", "send your resume", "send resume", "send cv",
    "urgently required", "apply now", "dm me", "walk-in interview",
    "job alert", "we are hiring", "looking to hire", "open position",
]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


def _search_url(keyword: str) -> str:
    """LinkedIn content-search URL for '<keyword> hiring'. The query is
    percent-encoded: a raw '#' (e.g. 'c#') would start a URL fragment and
    '&' would start a new parameter, silently cutting the search short."""
    return "https://www.linkedin.com/search/results/content/?keywords=" + quote(f"{keyword} hiring", safe="")


def _looks_like_hiring_post(text: str) -> bool:
    lowered = text.lower()
    return any(phrase in lowered for phrase in HIRING_INTENT_PHRASES)


def _capture_debug_snapshot(page, keyword: str) -> None:
    """Saves a screenshot + HTML snapshot so selector mismatches can be
    diagnosed from disk instead of guessing. See DEBUG_CAPTURE."""
    try:
        debug_dir = config.LOGS_DIR / "linkedin_debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        safe_keyword = re.sub(r"[^a-zA-Z0-9]+", "_", keyword)[:40]
        base = debug_dir / f"{stamp}_{safe_keyword}"
        page.screenshot(path=str(base.with_suffix(".png")), full_page=True)
        base.with_suffix(".html").write_text(page.content(), encoding="utf-8")
        logger.info("Saved LinkedIn debug snapshot: %s.png / .html", base)
    except Exception as exc:
        logger.warning("Failed to save debug snapshot: %s", exc)


def _extract_posts(page) -> list[dict]:
    """One search-results page's worth of posts, after scrolling. Best-effort:
    tries a `data-urn`-based post container first (more stable across
    LinkedIn's redesigns than a specific class name), falls back to broad
    <article>/role=article containers if none match."""
    containers = page.locator("[data-urn*='urn:li:activity']")
    count = containers.count()
    if count == 0:
        containers = page.locator("article")
        count = containers.count()

    posts = []
    for i in range(count):
        el = containers.nth(i)
        try:
            urn = el.get_attribute("data-urn") or ""
            text = (el.inner_text() or "").strip()
        except Exception:
            continue
        if not text:
            continue

        post_url = f"https://www.linkedin.com/feed/update/{urn}/" if urn else ""
        # Author name: first non-empty line is usually the actor's name in
        # LinkedIn's feed card layout. Not guaranteed — best effort only.
        first_line = next((line.strip() for line in text.split("\n") if line.strip()), "")
        posts.append({"post_url": post_url, "author_name": first_line, "post_text": text})
    return posts


def _urn_from_url(url: str) -> str:
    match = re.search(r"urn:li:activity:\d+", url)
    return match.group(0) if match else ""


def _check_post_deleted(page, post_url: str) -> bool | None:
    """True = confidently deleted, False = still live, None = inconclusive
    (leave alone — never delete a lead just because a check was ambiguous).
    Signal used: LinkedIn redirects away from the specific activity URN when
    a post no longer exists, landing on the generic feed instead."""
    urn = _urn_from_url(post_url)
    if not urn:
        return None
    try:
        page.goto(post_url, wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(1500)
        return urn not in page.url
    except Exception as exc:
        logger.info("liveness recheck inconclusive for %s: %s", post_url, exc)
        return None


def scrape_posts_for_profile(profile: Profile, existing_lead_urls: list[str] | None = None) -> dict:
    """Runs synchronously (blocks the calling thread) — bounded by
    MAX_KEYWORDS_PER_SCRAPE x SCROLL_ITERATIONS, typically well under two
    minutes. Returns raw extracted posts; caller handles DB dedupe/save so
    this module stays browser-only and easy to reason about.

    If `existing_lead_urls` is given, also rechecks up to
    MAX_LEADS_TO_RECHECK of them in the same browser session (avoids opening
    a second session) and reports which ones are confirmed deleted."""
    if not applier.try_acquire_browser_lock():
        raise RuntimeError(
            "A browser session is already open (an apply session or another scrape) — "
            "finish or close it before starting another."
        )

    keywords = (profile.profile.get("search_keywords") or [])[:MAX_KEYWORDS_PER_SCRAPE]
    if not keywords:
        applier.release_browser_lock()
        raise ValueError("Profile has no search keywords — review and save the profile first.")

    all_posts: list[dict] = []
    deleted_urls: list[str] = []
    errors: list[str] = []

    try:
        from playwright.sync_api import sync_playwright

        config.LINKEDIN_BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(config.LINKEDIN_BROWSER_PROFILE_DIR),
                headless=False,
                viewport={"width": 1280, "height": 900},
            )
            page = context.pages[0] if context.pages else context.new_page()

            for idx, keyword in enumerate(keywords):
                url = _search_url(keyword)
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(2000)

                    if DEBUG_CAPTURE and idx == 0:
                        _capture_debug_snapshot(page, keyword)

                    for _ in range(SCROLL_ITERATIONS):
                        page.mouse.wheel(0, 2000)
                        page.wait_for_timeout(1200)

                    posts = _extract_posts(page)[:MAX_POSTS_PER_KEYWORD]
                    for post in posts:
                        post["matched_keyword"] = keyword
                    all_posts.extend(posts)
                except Exception as exc:
                    msg = f"'{keyword}': {exc}"
                    logger.warning(msg)
                    errors.append(msg)

            for post_url in (existing_lead_urls or [])[:MAX_LEADS_TO_RECHECK]:
                try:
                    if _check_post_deleted(page, post_url):
                        deleted_urls.append(post_url)
                except Exception as exc:
                    msg = f"recheck '{post_url}': {exc}"
                    logger.warning(msg)
                    errors.append(msg)

            context.close()
    except Exception as exc:
        errors.append(f"browser session failed: {exc}")
        logger.exception("linkedin scrape session failed")
    finally:
        applier.release_browser_lock()

    return {"posts": all_posts, "deleted_urls": deleted_urls, "errors": errors}


def save_leads(db, profile: Profile, posts: list[dict]) -> dict:
    """Filters to hiring-looking posts, dedupes by post_url, saves new leads."""
    existing_urls = {
        r[0]
        for r in db.query(LinkedInLead.post_url).filter(LinkedInLead.profile_id == profile.id).all()
        if r[0]
    }

    stats = {"posts_found": len(posts), "new_leads": 0, "duplicates": 0, "with_email": 0}
    all_keywords = profile.profile.get("search_keywords") or []

    for post in posts:
        text = post.get("post_text", "")
        if not _looks_like_hiring_post(text):
            continue

        post_url = post.get("post_url", "")
        if post_url and post_url in existing_urls:
            stats["duplicates"] += 1
            continue

        email_match = EMAIL_RE.search(text)
        detected_email = email_match.group(0) if email_match else ""
        matched = [kw for kw in all_keywords if kw.lower() in text.lower()]

        lead = LinkedInLead(
            profile_id=profile.id,
            post_url=post_url,
            author_name=post.get("author_name", "")[:300],
            post_text=text[:5000],
            detected_email=detected_email,
            status="new",
        )
        lead.matched_keywords = matched or [post.get("matched_keyword", "")]
        db.add(lead)
        if post_url:
            existing_urls.add(post_url)
        stats["new_leads"] += 1
        if detected_email:
            stats["with_email"] += 1

    db.commit()
    return stats


def remove_deleted_leads(db, profile: Profile, deleted_urls: list[str]) -> int:
    """Deletes leads whose post was confirmed gone during this scrape's
    recheck pass. Only ever called with URLs `_check_post_deleted` returned
    True for — never on inconclusive/timeout results."""
    if not deleted_urls:
        return 0
    result = (
        db.query(LinkedInLead)
        .filter(LinkedInLead.profile_id == profile.id, LinkedInLead.post_url.in_(deleted_urls))
        .delete(synchronize_session=False)
    )
    db.commit()
    return result
