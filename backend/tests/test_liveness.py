"""Expired-listing cleanup: deletes only confidently expired jobs of the given
profile, never applied ones, and never fetches local or private addresses.
HTTP and DNS are faked."""
import ipaddress
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.models import Application, Job
from app.services import liveness

PUBLIC_IP = "93.184.215.14"  # documentation-style public address, never contacted


@pytest.fixture
def web(monkeypatch):
    """Fake web: url -> (status, body, extra headers). Records requested URLs.
    Every hostname resolves to PUBLIC_IP unless listed in `dns`."""
    state = {"pages": {}, "dns": {}, "requested": []}

    def fake_get(url, *, headers=None, timeout=None, follow_redirects=None, **kwargs):
        state["requested"].append(str(url))
        page = state["pages"].get(str(url), (200, "Fake live job page", {}))
        if isinstance(page, Exception):
            raise page
        status, body, extra = page
        return httpx.Response(status, text=body, headers=extra, request=httpx.Request("GET", url))

    def fake_resolve(host):
        if host in state["dns"]:
            return state["dns"][host]
        try:
            return [str(ipaddress.ip_address(host.strip("[]")))]
        except ValueError:
            return [PUBLIC_IP]

    monkeypatch.setattr(liveness.httpx, "get", fake_get)
    monkeypatch.setattr(liveness, "_resolve", fake_resolve, raising=False)
    return state


@pytest.fixture
def profile(make_user, make_profile):
    return make_profile(make_user("fake-liveness-user"))


def _job(make_job, profile, url, *, site="indeed", status="shortlisted", title="Fake job"):
    job = make_job(profile, title, status=status)
    job.job_url = url
    job.source_site = site
    return job


def _ids(db):
    db.expire_all()
    return {j.id for j in db.query(Job).all()}


@pytest.mark.parametrize("status_code", [404, 410])
def test_gone_status_deletes_job_and_its_application(db, web, profile, make_job, make_application, status_code):
    job = _job(make_job, profile, "https://jobs.example.invalid/gone")
    make_application(job)
    db.commit()
    web["pages"]["https://jobs.example.invalid/gone"] = (status_code, "", {})

    stats = liveness.cleanup_expired_jobs(db, profile)

    assert stats == {"checked": 1, "removed": 1}
    assert _ids(db) == set()
    assert db.query(Application).count() == 0


def test_site_specific_expired_phrase_deletes(db, web, profile, make_job):
    gone = _job(make_job, profile, "https://www.indeed.example.invalid/1", site="indeed")
    other_site = _job(make_job, profile, "https://www.glassdoor.example.invalid/2", site="glassdoor")
    db.commit()
    text = "<h1>This job is no longer available</h1>"
    web["pages"][gone.job_url] = (200, text, {})
    web["pages"][other_site.job_url] = (200, text, {})  # not a glassdoor phrase

    liveness.cleanup_expired_jobs(db, profile)

    assert _ids(db) == {other_site.id}


@pytest.mark.parametrize(
    "page",
    [
        (200, "Fake live job page", {}),
        (200, "Please verify you are human. This job is no longer available", {}),
        (403, "", {}),
        (500, "", {}),
        (429, "", {}),
        httpx.ConnectTimeout("fake timeout"),
    ],
)
def test_live_or_inconclusive_results_keep_the_job(db, web, profile, make_job, page):
    job = _job(make_job, profile, "https://jobs.example.invalid/x")
    db.commit()
    web["pages"][job.job_url] = page

    stats = liveness.cleanup_expired_jobs(db, profile)

    assert stats == {"checked": 1, "removed": 0}
    assert _ids(db) == {job.id}
    assert db.get(Job, job.id).liveness_checked_at is not None


def test_applied_jobs_and_other_profiles_are_never_checked(db, web, profile, make_user, make_profile, make_job):
    applied = _job(make_job, profile, "https://jobs.example.invalid/applied", status="applied")
    other = _job(make_job, make_profile(make_user("fake-liveness-other")), "https://jobs.example.invalid/other")
    db.commit()
    for url in (applied.job_url, other.job_url):
        web["pages"][url] = (404, "", {})

    stats = liveness.cleanup_expired_jobs(db, profile)

    assert stats == {"checked": 0, "removed": 0}
    assert web["requested"] == []
    assert _ids(db) == {applied.id, other.id}


def test_never_checked_jobs_go_first_and_run_is_bounded(db, web, profile, make_job):
    checked = _job(make_job, profile, "https://jobs.example.invalid/checked")
    checked.liveness_checked_at = datetime.now(timezone.utc) - timedelta(days=1)
    fresh = [_job(make_job, profile, f"https://jobs.example.invalid/new{i}") for i in range(2)]
    db.commit()

    stats = liveness.cleanup_expired_jobs(db, profile, limit=2)

    assert stats["checked"] == 2
    assert sorted(web["requested"]) == sorted(j.job_url for j in fresh)


# --- Never fetch local/private addresses (SSRF) -----------------------------------------
@pytest.mark.parametrize(
    "url,dns",
    [
        ("http://127.0.0.1:8000/admin/users", {}),
        ("http://localhost:11434/api/tags", {"localhost": ["127.0.0.1"]}),
        ("http://169.254.169.254/latest/meta-data/", {}),
        ("http://10.0.0.5/router", {}),
        ("http://192.168.1.1/", {}),
        ("http://[::1]:8000/", {}),
        ("http://intranet.example.invalid/", {"intranet.example.invalid": ["10.1.2.3"]}),
        ("http://mixed.example.invalid/", {"mixed.example.invalid": [PUBLIC_IP, "127.0.0.1"]}),
        ("file:///C:/Windows/win.ini", {}),
        ("ftp://jobs.example.invalid/listing", {}),
    ],
)
def test_local_private_and_non_http_urls_are_never_requested(db, web, profile, make_job, url, dns):
    job = _job(make_job, profile, url)
    db.commit()
    web["dns"].update(dns)
    web["pages"][url] = (404, "", {})

    stats = liveness.cleanup_expired_jobs(db, profile)

    assert web["requested"] == []
    assert stats["removed"] == 0
    assert _ids(db) == {job.id}


def test_redirect_to_a_private_address_is_not_followed(db, web, profile, make_job):
    start = "https://jobs.example.invalid/redirecting"
    job = _job(make_job, profile, start)
    db.commit()
    web["pages"][start] = (302, "", {"location": "http://10.0.0.5/internal"})
    web["pages"]["http://10.0.0.5/internal"] = (404, "", {})

    stats = liveness.cleanup_expired_jobs(db, profile)

    assert web["requested"] == [start]
    assert stats["removed"] == 0
    assert _ids(db) == {job.id}


def test_public_redirects_are_followed(db, web, profile, make_job):
    start = "https://jobs.example.invalid/old"
    job = _job(make_job, profile, start)
    db.commit()
    web["pages"][start] = (301, "", {"location": "/new"})
    web["pages"]["https://jobs.example.invalid/new"] = (404, "", {})

    stats = liveness.cleanup_expired_jobs(db, profile)

    assert web["requested"] == [start, "https://jobs.example.invalid/new"]
    assert stats["removed"] == 1
    assert _ids(db) == set()
    assert job.id not in _ids(db)
