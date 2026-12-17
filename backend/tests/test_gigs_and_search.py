"""Quick Gigs, multi-city search and bulk delete. JobSpy is replaced by a fake
module whose scrape_jobs returns fixture DataFrames, so nothing is scraped."""
import csv
import io
import sys
import types
from datetime import date

import pandas as pd
import pytest

from app.models import Application, Job
from app.schemas import ProfileSettings
from app.services import gig_scraper, scraper
from conftest import auth_headers

# Captured at import time, before the autouse guards replace them per test.
REAL_SCRAPE_FOR_PROFILE = scraper.scrape_for_profile
REAL_SCRAPE_GIGS = gig_scraper.scrape_gigs_for_profile


@pytest.fixture
def fake_jobspy(monkeypatch):
    """Installs a fake `jobspy` module. `rows` maps a search location (None
    for remote) to the fixture rows returned; every call is recorded."""
    state = {"calls": [], "rows": {}}

    def scrape_jobs(**kwargs):
        state["calls"].append(kwargs)
        rows = state["rows"].get(kwargs.get("location"), [])
        return pd.DataFrame(rows)

    module = types.ModuleType("jobspy")
    module.scrape_jobs = scrape_jobs
    monkeypatch.setitem(sys.modules, "jobspy", module)
    return state


def _row(title, *, company="Fake Co", url=None, description="Fake remote work from home task", is_remote=None, **extra):
    return {
        "title": title,
        "company": company,
        "job_url": url or f"https://jobs.example.invalid/{title.replace(' ', '-').lower()}",
        "description": description,
        "location": "Remote",
        "site": "indeed",
        "is_remote": is_remote,
        "date_posted": date(2026, 6, 1),
        "min_amount": float("nan"),
        "max_amount": float("nan"),
        "currency": float("nan"),
        "interval": float("nan"),
        **extra,
    }


# --- Multi-city search parameters ----------------------------------------------------------
def test_default_settings_search_several_cities_and_countries():
    variants = {c: scraper._category_location_variants(c, ProfileSettings().model_dump()) for c in scraper.CATEGORY_ORDER}

    assert variants["remote_intl"] == [{"location": None, "is_remote": True, "country_indeed": "usa"}]
    assert [v["location"] for v in variants["karachi"]] == [
        "Karachi, Pakistan",
        "Lahore, Pakistan",
        "Islamabad, Pakistan",
    ]
    assert {v["country_indeed"] for v in variants["karachi"]} == {"pakistan"}
    assert variants["saudi"] == [{"location": "Saudi Arabia", "is_remote": False, "country_indeed": "saudi arabia"}]
    assert [(v["location"], v["country_indeed"]) for v in variants["other_intl"]] == [
        ("Canada", "canada"),
        ("Germany", "germany"),
        ("United Kingdom", "uk"),
        ("Australia", "australia"),
        ("United Arab Emirates", "united arab emirates"),
    ]


def test_custom_city_and_country_lists_are_used():
    settings = {**ProfileSettings().model_dump(), "karachi_cities": ["Fake City, Pakistan"], "other_intl_countries": ["UAE", " Fakeland "]}
    assert [v["location"] for v in scraper._category_location_variants("karachi", settings)] == ["Fake City, Pakistan"]
    assert [v["country_indeed"] for v in scraper._category_location_variants("other_intl", settings)] == [
        "united arab emirates",
        "fakeland",
    ]


def test_legacy_settings_without_city_lists_fall_back_to_target_locations():
    legacy = {"target_locations": {"karachi": "Fake Legacy City", "other_intl": "Germany"}}
    assert [v["location"] for v in scraper._category_location_variants("karachi", legacy)] == ["Fake Legacy City"]
    assert [v["location"] for v in scraper._category_location_variants("other_intl", legacy)] == ["Germany"]


def test_unknown_category_is_rejected():
    with pytest.raises(ValueError):
        scraper._category_location_variants("mars", {})


def test_scrape_tags_each_job_with_the_searched_location(db, make_user, make_profile, fake_jobspy):
    user = make_user("fake-multicity")
    profile = make_profile(
        user,
        settings={
            "targets": {"remote_intl": False, "karachi": True, "saudi": False, "other_intl": False},
            "karachi_cities": ["Fake A, Pakistan", "Fake B, Pakistan"],
            "max_keywords_per_scrape": 1,
        },
    )
    profile.profile = {**profile.profile, "search_keywords": ["fake developer"]}
    db.commit()
    fake_jobspy["rows"] = {
        "Fake A, Pakistan": [_row("Fake A job")],
        "Fake B, Pakistan": [_row("Fake B job"), _row("Fake A job")],  # same title+company: duplicate
    }

    stats = REAL_SCRAPE_FOR_PROFILE(db, profile)

    assert [c["location"] for c in fake_jobspy["calls"]] == ["Fake A, Pakistan", "Fake B, Pakistan"]
    assert all(c["search_term"] == "fake developer" for c in fake_jobspy["calls"])
    assert (stats["new_jobs"], stats["duplicates"]) == (2, 1)
    tags = {j.title: (j.search_location, j.target_category, j.status) for j in db.query(Job).all()}
    assert tags == {
        "Fake A job": ("Fake A, Pakistan", "karachi", "new"),
        "Fake B job": ("Fake B, Pakistan", "karachi", "new"),
    }


# --- Quick Gigs parsing -----------------------------------------------------------------------
@pytest.mark.parametrize(
    "title,description,is_remote,expected",
    [
        ("Fake data entry", "Fully remote role", None, "remote"),
        ("Fake data entry", "This is an on-site position", None, "onsite"),
        ("Fake data entry", "This is an on-site position", True, "remote"),  # JobSpy flag wins
        ("Fake data entry", "Details on request", None, "unknown"),
    ],
)
def test_work_mode_classification(title, description, is_remote, expected):
    assert gig_scraper._classify_work_mode(title, description, is_remote) == expected


@pytest.mark.parametrize(
    "title,description,senior",
    [
        ("Senior virtual assistant", "", True),
        ("Fake VA", "Requires 5+ years of experience", True),
        ("Data entry clerk", "Entry level, training provided", False),
    ],
)
def test_senior_level_detection(title, description, senior):
    assert gig_scraper._is_senior_level(title, description) is senior


def test_gig_scrape_keeps_remote_entry_level_and_skips_the_rest(db, make_user, make_profile, fake_jobspy):
    user = make_user("fake-gigs")
    profile = make_profile(user, settings={"gigs_countries": ["Fakeland"]})
    fake_jobspy["rows"] = {
        None: [_row("Fake remote data entry", is_remote=True)],
        "Fakeland": [
            _row("Fake senior assistant", description="Senior role, 8+ years"),
            _row("Fake office clerk", description="On-site only, must commute"),
            _row("Fake transcriber", description="Work from home"),
            _row("Fake remote data entry", is_remote=True),  # duplicate of the global result
        ],
    }

    stats = REAL_SCRAPE_GIGS(db, profile)

    variants = {c["location"] for c in fake_jobspy["calls"]}
    assert variants == {None, "Fakeland"}
    assert len(fake_jobspy["calls"]) == 2 * len(gig_scraper.GIG_KEYWORDS)
    assert all("glassdoor" not in c["site_name"] for c in fake_jobspy["calls"])  # country support unknown
    # Each keyword returns the same rows, so later keywords only add duplicates.
    assert stats["new_jobs"] == 2
    assert stats["skipped_senior"] >= 1 and stats["skipped_onsite"] >= 1
    gigs = {j.title: j for j in db.query(Job).all()}
    assert set(gigs) == {"Fake remote data entry", "Fake transcriber"}
    assert gigs["Fake remote data entry"].search_location == "Global"
    assert gigs["Fake transcriber"].search_location == "Fakeland"
    for gig in gigs.values():
        assert (gig.target_category, gig.status, gig.is_small_task_or_freelance, gig.work_mode) == (
            "gigs",
            "shortlisted",
            True,
            "remote",
        )


def test_backlog_purge_removes_onsite_and_senior_gigs_of_this_profile_only(
    db, make_user, make_profile, make_job, make_application
):
    profile = make_profile(make_user("fake-purge"))
    other = make_profile(make_user("fake-purge-other"))
    senior = make_job(profile, "Senior fake assistant", category="gigs")
    onsite = make_job(profile, "Fake clerk", category="gigs", description="In-office only, local candidates only")
    keep = make_job(profile, "Fake typist", category="gigs", description="Remote typing")
    foreign = make_job(other, "Senior foreign gig", category="gigs")
    make_application(senior)
    keep_id, foreign_id, onsite_id = keep.id, foreign.id, onsite.id

    result = gig_scraper.purge_unsuitable_backlog(db, profile)

    assert result == {"removed_onsite": 1, "removed_senior": 1}
    db.expire_all()
    remaining = {j.id for j in db.query(Job).all()}
    assert remaining == {keep_id, foreign_id}
    assert onsite_id not in remaining
    assert db.get(Job, keep_id).work_mode == "remote"
    assert db.query(Application).count() == 0


# --- Gigs routes, Jobs list separation, bulk delete -------------------------------------------
@pytest.fixture
def world(make_user, make_profile, make_job, make_application):
    a, b = make_user("fake-gig-a"), make_user("fake-gig-b")
    a_profile, b_profile = make_profile(a, "Fake A"), make_profile(b, "Fake B")
    a_job = make_job(a_profile, "Fake A job")
    a_applied = make_job(a_profile, "Fake A applied job", status="applied")
    a_gig = make_job(a_profile, "Fake A gig", category="gigs")
    a_gig.search_location = "Fakeland"
    a_applied_gig = make_job(a_profile, "Fake A applied gig", category="gigs", status="applied")
    make_application(a_job)
    b_job = make_job(b_profile, "Fake B job")
    b_gig = make_job(b_profile, "Fake B gig", category="gigs")
    return {
        "a": a, "b": b, "a_profile": a_profile,
        "ids": {k: v.id for k, v in {
            "a_job": a_job, "a_applied": a_applied, "a_gig": a_gig,
            "a_applied_gig": a_applied_gig, "b_job": b_job, "b_gig": b_gig,
        }.items()},
    }


def _job_ids(db):
    db.expire_all()
    return {j.id for j in db.query(Job).all()}


GIG_ROUTES = [
    ("POST", "/gigs/scrape"),
    ("GET", "/gigs"),
    ("GET", "/gigs-count"),
    ("GET", "/gigs-locations"),
    ("DELETE", "/gigs"),
    ("GET", "/export/gigs.csv"),
    ("GET", "/jobs-locations"),
    ("DELETE", "/jobs"),
]


@pytest.mark.parametrize("method,path", GIG_ROUTES)
def test_gig_and_bulk_routes_require_a_token(client, method, path):
    assert client.request(method, path).status_code == 401


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/gigs?profile_id={pid}"),
        ("GET", "/gigs-count?profile_id={pid}"),
        ("GET", "/gigs-locations?profile_id={pid}"),
        ("GET", "/export/gigs.csv?profile_id={pid}"),
        ("GET", "/jobs-locations?profile_id={pid}"),
        ("DELETE", "/gigs?profile_id={pid}&include_applied=true"),
        ("DELETE", "/jobs?profile_id={pid}&include_applied=true"),
    ],
)
def test_cannot_read_or_delete_another_users_jobs_or_gigs(client, db, world, method, path):
    before = _job_ids(db)
    response = client.request(method, path.format(pid=world["a_profile"].id), headers=auth_headers(world["b"]))
    assert response.status_code == 404
    assert "Fake A" not in response.text
    assert _job_ids(db) == before


def test_gig_list_count_locations_and_csv_show_only_own_gigs(client, world):
    headers = auth_headers(world["a"])
    gigs = client.get("/gigs", headers=headers).json()
    assert {g["title"] for g in gigs} == {"Fake A gig", "Fake A applied gig"}
    assert client.get("/gigs-count", headers=headers).json() == {"count": 2}
    assert client.get("/gigs-locations", headers=headers).json() == {"locations": ["Fakeland"]}
    assert [g["title"] for g in client.get("/gigs?search_location=Fakeland", headers=headers).json()] == ["Fake A gig"]

    response = client.get("/export/gigs.csv", headers=headers)
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0][0] == "Title"
    assert {r[0] for r in rows[1:]} == {"Fake A gig", "Fake A applied gig"}


def test_main_job_list_count_and_export_exclude_gigs(client, world):
    headers = auth_headers(world["a"])
    titles = {j["title"] for j in client.get("/jobs", headers=headers).json()}
    assert titles == {"Fake A job", "Fake A applied job"}
    assert client.get("/jobs-count", headers=headers).json() == {"count": 2}
    gigs_only = client.get("/jobs?target_category=gigs", headers=headers).json()
    assert {j["title"] for j in gigs_only} == {"Fake A gig", "Fake A applied gig"}


def test_bulk_delete_jobs_keeps_applied_gigs_and_other_users(client, db, world):
    ids = world["ids"]
    response = client.delete("/jobs", headers=auth_headers(world["a"]))
    assert response.json() == {"deleted": 1}
    assert _job_ids(db) == {ids["a_applied"], ids["a_gig"], ids["a_applied_gig"], ids["b_job"], ids["b_gig"]}
    assert db.query(Application).count() == 0  # the deleted job's application went with it


def test_bulk_delete_jobs_including_applied(client, db, world):
    ids = world["ids"]
    response = client.delete("/jobs?include_applied=true", headers=auth_headers(world["a"]))
    assert response.json() == {"deleted": 2}
    assert _job_ids(db) == {ids["a_gig"], ids["a_applied_gig"], ids["b_job"], ids["b_gig"]}


def test_bulk_delete_gigs_keeps_applied_jobs_and_other_users(client, db, world):
    ids = world["ids"]
    response = client.delete("/gigs", headers=auth_headers(world["a"]))
    assert response.json() == {"deleted": 1}
    assert _job_ids(db) == {ids["a_job"], ids["a_applied"], ids["a_applied_gig"], ids["b_job"], ids["b_gig"]}
