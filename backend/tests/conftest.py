"""Shared test setup.

Everything here runs offline against throwaway state:

- A temporary SQLite database and temporary profile/application/log dirs
  (never backend/data/jobs.db or the real config/applications folders).
- Fake env values set BEFORE `app.config` is imported: config.py appends a
  generated JWT secret to backend/.env when none is set, and load_dotenv()
  never overrides variables that already exist in the environment.
- Both AI providers are replaced with a stub that raises, so no test can
  reach Ollama or Anthropic by accident. Tests that need an AI answer use
  the `fake_ai` fixture, which stubs the provider call in app/ai/client.py
  so the real JSON extraction and fallback logic still run.
- The Playwright applier, the LinkedIn feed scraper, the JobSpy and Quick
  Gigs scrapers, `httpx.get` (GitHub sync, liveness checks) and the `jobspy`
  import are replaced with stubs that fail loudly if anything reaches them.
"""
import json
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path

import httpx
import pytest

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="job-apply-tests-"))

os.environ["JWT_SECRET_KEY"] = "fake-test-only-jwt-secret-not-a-real-key"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"  # unreachable on purpose
os.environ["ADMIN_PHONE"] = "fake-bootstrap-admin"
os.environ["ADMIN_PASSWORD"] = "fake-bootstrap-password"
os.environ["LINKEDIN_DEBUG_CAPTURE"] = ""  # never write LinkedIn page snapshots

from app import config  # noqa: E402  (must follow the env setup above)

config.DATA_DIR = _TMP_ROOT / "data"
config.PROFILES_DIR = _TMP_ROOT / "config" / "profiles"
config.APPLICATIONS_DIR = _TMP_ROOT / "applications"
config.LOGS_DIR = _TMP_ROOT / "logs"
config.BROWSER_PROFILE_DIR = _TMP_ROOT / "browser_profile"
config.LINKEDIN_BROWSER_PROFILE_DIR = _TMP_ROOT / "browser_profile_linkedin"
for _d in (config.DATA_DIR, config.PROFILES_DIR, config.APPLICATIONS_DIR, config.LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
config.DATABASE_URL = f"sqlite:///{(config.DATA_DIR / 'test.db').as_posix()}"

from app import auth  # noqa: E402
from app.ai import client as ai_client  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Application, Job, Profile, User  # noqa: E402
from app.services import applier, gig_scraper, linkedin_scraper, scraper  # noqa: E402

assert str(engine.url).endswith("/test.db"), "tests must never use the real database"

FAKE_PASSWORD = "fake-password-123"
# bcrypt is deliberately slow; hash the shared fake password once per session.
_FAKE_PASSWORD_HASH = auth.hash_password(FAKE_PASSWORD)

FAKE_RESUME_TEXT = (
    "FAKE SAMPLE RESUME - TEST DATA ONLY - NOT A REAL PERSON\n"
    "Test Candidate, Software Engineer with 4 years of experience.\n"
    "Skills: Python, FastAPI, React, SQL, Docker, AWS.\n"
    "Built REST APIs and dashboards for fictional companies.\n"
)


def pytest_sessionfinish(session, exitstatus):
    # Close file log handlers first so Windows can delete the temp log file.
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, logging.FileHandler):
            handler.close()
            logging.getLogger().removeHandler(handler)
    engine.dispose()
    shutil.rmtree(_TMP_ROOT, ignore_errors=True)


@pytest.fixture(autouse=True)
def _fresh_state():
    """Every test starts from empty tables and empty profile/application dirs."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    for directory in (config.PROFILES_DIR, config.APPLICATIONS_DIR):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True, exist_ok=True)
    yield


@pytest.fixture(autouse=True)
def _offline_guards(monkeypatch):
    def _no_network(*args, **kwargs):
        raise RuntimeError("AI provider calls are disabled in tests")

    def _no_browser(*args, **kwargs):
        raise AssertionError("the Playwright applier must never launch in tests")

    def _no_scrape(*args, **kwargs):
        raise AssertionError("job-board scraping must never run in tests")

    def _no_http(*args, **kwargs):
        raise AssertionError("real HTTP requests must never be made in tests")

    monkeypatch.setattr(ai_client, "_call_ollama", _no_network)
    monkeypatch.setattr(ai_client, "_call_anthropic", _no_network)
    monkeypatch.setattr(ai_client.config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(applier, "open_review_session", _no_browser)
    monkeypatch.setattr(scraper, "scrape_for_profile", _no_scrape)
    monkeypatch.setattr(gig_scraper, "scrape_gigs_for_profile", _no_scrape)
    monkeypatch.setattr(linkedin_scraper, "scrape_posts_for_profile", _no_browser)
    monkeypatch.setattr(httpx, "get", _no_http)
    monkeypatch.setitem(sys.modules, "jobspy", None)  # any `import jobspy` fails


class FakeAI:
    """Stands in for the Ollama HTTP call inside app/ai/client.py."""

    def __init__(self):
        self.response: object = None
        self.calls: list[dict] = []

    def respond(self, payload) -> None:
        """dict/list -> JSON text; str -> raw model text; Exception -> raised."""
        self.response = payload

    def _call(self, system, user, max_tokens, *, json_format):
        self.calls.append({"system": system, "user": user, "json_format": json_format})
        if isinstance(self.response, Exception):
            raise self.response
        if isinstance(self.response, (dict, list)):
            return json.dumps(self.response)
        return str(self.response)


@pytest.fixture
def fake_ai(monkeypatch) -> FakeAI:
    fake = FakeAI()
    monkeypatch.setattr(ai_client, "_call_ollama", fake._call)
    return fake


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    # Not used as a context manager on purpose: that would fire the startup
    # event and start the real APScheduler thread.
    return TestClient(app)


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def auth_headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.create_token(user)}"}


@pytest.fixture
def make_user(db):
    def _make(phone: str, role: str = "user") -> User:
        user = User(phone=phone, password_hash=_FAKE_PASSWORD_HASH, display_name=f"Fake {phone}", role=role)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    return _make


@pytest.fixture
def make_profile(db):
    def _make(
        user: User,
        name: str = "Fake Profile",
        *,
        active: bool = True,
        status: str = "confirmed",
        personal_info: dict | None = None,
        settings: dict | None = None,
        resume_text: str = FAKE_RESUME_TEXT,
    ) -> Profile:
        from app.schemas import ExtractedProfile, PersonalInfo, ProfileSettings

        profile = Profile(
            user_id=user.id,
            name=name,
            is_active=active,
            status=status,
            resume_filename="resume.pdf",
            resume_text=resume_text,
        )
        profile.profile = ExtractedProfile(detected_field="software engineering", summary="Fake summary").model_dump()
        profile.personal_info = PersonalInfo(**(personal_info or {})).model_dump()
        profile.settings = ProfileSettings(**(settings or {})).model_dump()
        db.add(profile)
        db.commit()
        db.refresh(profile)
        return profile

    return _make


@pytest.fixture
def make_job(db):
    def _make(
        profile: Profile,
        title: str = "Fake Backend Engineer",
        *,
        company: str = "Fake Company Ltd",
        status: str = "shortlisted",
        category: str = "remote_intl",
        match_score: int | None = 80,
        description: str = "Fake job description for tests.",
    ) -> Job:
        job = Job(
            profile_id=profile.id,
            title=title,
            company=company,
            location="Remote",
            job_url="https://jobs.example.invalid/fake",
            description=description,
            source_site="linkedin",
            target_category=category,
            status=status,
            match_score=match_score,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

    return _make


@pytest.fixture
def make_application(db):
    def _make(job: Job, cover_letter: str = "Fake cover letter", answers: dict | None = None) -> Application:
        application = Application(job_id=job.id, profile_id=job.profile_id, cover_letter=cover_letter)
        application.answers = answers or {"why_this_role": "Fake reason"}
        db.add(application)
        db.commit()
        db.refresh(application)
        return application

    return _make
