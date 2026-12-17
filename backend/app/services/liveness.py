"""Checks whether previously-scraped jobs are still live, and removes ones
that confidently are not. Deliberately conservative: a job is only ever
deleted on a strong, specific signal (HTTP 404/410, or a well-known "this
listing has expired" phrase for that site). Timeouts, connection errors,
CAPTCHA/block pages, or anything else ambiguous leave the job untouched —
never guess a job is gone just because we couldn't confirm either way.
"""
import ipaddress
import logging
import socket
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log_event
from ..models import Application, Job, Profile

logger = logging.getLogger("liveness")

MAX_JOBS_PER_RUN = 30
REQUEST_TIMEOUT = 10
MAX_REDIRECTS = 5

# Per-site phrases that reliably mean "this specific listing is gone" (not
# just "we couldn't load the page"). Checked case-insensitively against the
# response body. Kept short and specific on purpose — a broad/generic phrase
# risks false positives on a page that loaded fine but happens to mention
# "no longer available" in an unrelated context (e.g. a similar-jobs widget).
EXPIRED_PHRASES: dict[str, list[str]] = {
    "indeed": ["this job is no longer available", "job no longer available"],
    "linkedin": ["no longer accepting applications", "this job is no longer available"],
    "glassdoor": ["this job listing has expired", "job listing has expired"],
    "zip_recruiter": ["this job is no longer available", "job has expired"],
    "google": ["this job is no longer available"],
}

# Signals the response is a block/CAPTCHA page, not a real result either way
# — must NOT be read as "still live" or "expired", just inconclusive.
BLOCK_SIGNALS = ["verify you are human", "unusual traffic", "captcha", "access denied"]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}


def _resolve(host: str) -> list[str]:
    """Every IP address the host name resolves to."""
    return [info[4][0] for info in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)]


def _is_public_http_url(url: str) -> bool:
    """Scraped job URLs are untrusted input, and this check runs on the
    user's own machine: only plain http(s) URLs whose host resolves solely
    to public addresses may be fetched, never localhost, the LAN, link-local
    cloud metadata or other schemes. Resolution failures count as not public.
    (The connection resolves the name again, so DNS rebinding is not fully
    excluded; this stops the direct and redirect cases.)"""
    try:
        parsed = httpx.URL(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.host:
        return False
    try:
        addresses = _resolve(parsed.host)
    except Exception:
        return False
    try:
        return bool(addresses) and all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses)
    except ValueError:
        return False


def _fetch(url: str) -> httpx.Response | None:
    """GET with redirects followed by hand, so every hop is checked by
    _is_public_http_url. None = blocked or too many redirects."""
    for _ in range(MAX_REDIRECTS + 1):
        if not _is_public_http_url(url):
            return None
        resp = httpx.get(url, headers=_HEADERS, timeout=REQUEST_TIMEOUT, follow_redirects=False)
        location = resp.headers.get("location")
        if resp.status_code not in (301, 302, 303, 307, 308) or not location:
            return resp
        url = str(resp.url.join(location))
    return None


def _is_expired(job: Job) -> bool | None:
    """True = confidently gone, False = confidently still live, None = inconclusive."""
    if not job.job_url:
        return None
    try:
        resp = _fetch(job.job_url)
    except Exception as exc:
        logger.info("liveness check inconclusive for job %d: %s", job.id, exc)
        return None
    if resp is None:
        logger.info("liveness check skipped for job %d: URL is not a public http(s) address", job.id)
        return None

    if resp.status_code in (404, 410):
        return True

    if resp.status_code >= 400:
        return None  # ambiguous — could be a transient block, not proof of expiry

    body_lower = resp.text.lower()
    if any(signal in body_lower for signal in BLOCK_SIGNALS):
        return None

    phrases = EXPIRED_PHRASES.get(job.source_site, [])
    if any(phrase in body_lower for phrase in phrases):
        return True

    return False


def cleanup_expired_jobs(db: Session, profile: Profile, limit: int = MAX_JOBS_PER_RUN) -> dict:
    """Checks up to `limit` jobs (oldest-checked-first), deleting confidently
    expired ones. Never touches 'applied' jobs — those are a permanent
    record regardless of whether the original posting still exists."""
    jobs = (
        db.execute(
            select(Job)
            .where(Job.profile_id == profile.id, Job.status != "applied")
            .order_by(Job.liveness_checked_at.is_(None).desc(), Job.liveness_checked_at.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )

    stats = {"checked": 0, "removed": 0}
    now = datetime.now(timezone.utc)

    for job in jobs:
        stats["checked"] += 1
        expired = _is_expired(job)
        job.liveness_checked_at = now

        if expired:
            db.query(Application).filter(Application.job_id == job.id).delete(synchronize_session=False)
            db.delete(job)
            stats["removed"] += 1

        db.commit()

    if stats["removed"]:
        log_event(
            "liveness",
            f"Removed {stats['removed']} expired job(s) for profile {profile.id} ('{profile.name}')",
            f"checked={stats['checked']}",
        )
    return stats
