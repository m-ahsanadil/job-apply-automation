"""Central configuration: paths and environment settings."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BACKEND_DIR / ".env"
load_dotenv(ENV_PATH)


def _persistent_secret(env_var: str) -> str:
    """Get a secret from .env, generating and persisting one on first run if
    missing — so JWTs don't get invalidated (logging everyone out) on every
    server restart just because no one set one explicitly."""
    value = os.getenv(env_var, "").strip()
    if value:
        return value
    generated = secrets.token_hex(32)
    with ENV_PATH.open("a", encoding="utf-8") as f:
        f.write(f"\n{env_var}={generated}\n")
    os.environ[env_var] = generated
    return generated

# --- Directories (created on import so the app never trips on a missing dir) ---
CONFIG_DIR = BACKEND_DIR / "config"
PROFILES_DIR = CONFIG_DIR / "profiles"
APPLICATIONS_DIR = BACKEND_DIR / "applications"
DATA_DIR = BACKEND_DIR / "data"
LOGS_DIR = BACKEND_DIR / "logs"

for _d in (PROFILES_DIR, APPLICATIONS_DIR, DATA_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{(DATA_DIR / 'jobs.db').as_posix()}"

# --- AI providers ---
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
# Smart model: resume analysis + cover letters. Fast model: bulk job matching.
ANTHROPIC_MODEL_SMART = os.getenv("ANTHROPIC_MODEL_SMART", "claude-sonnet-5")
ANTHROPIC_MODEL_FAST = os.getenv("ANTHROPIC_MODEL_FAST", "claude-haiku-4-5-20251001")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
# Ollama is tried first (free); if a call takes longer than this, treat it as
# "too slow" and fall back to Anthropic (if configured) rather than wait.
OLLAMA_TIMEOUT_SECONDS = int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "45"))

# --- App behaviour defaults (per-profile overrides live in profile settings) ---
DEFAULT_MATCH_THRESHOLD = int(os.getenv("MATCH_THRESHOLD", "70"))
DEFAULT_DAILY_APPLY_LIMIT = int(os.getenv("DAILY_APPLY_LIMIT", "20"))
DEFAULT_SCRAPE_HOUR = int(os.getenv("SCRAPE_HOUR", "9"))
DEFAULT_SCRAPE_MINUTE = int(os.getenv("SCRAPE_MINUTE", "0"))

FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")

# --- Auth (Phase 5: multi-user accounts, admin-created only) ---
JWT_SECRET_KEY = _persistent_secret("JWT_SECRET_KEY")
JWT_ALGORITHM = "HS256"
JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "168"))  # 7 days

# Used only to bootstrap the very first admin account when no users exist yet.
ADMIN_PHONE = os.getenv("ADMIN_PHONE", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()


# Persistent Playwright/Chromium profile used by the Phase 4 applier — the
# user's real, primary identity (LinkedIn/Indeed logins used when actually
# applying to jobs).
BROWSER_PROFILE_DIR = BACKEND_DIR / "browser_profile"

# Separate persistent profile for the LinkedIn feed-post scraper, deliberately
# isolated from BROWSER_PROFILE_DIR — scraping the feed is a higher-risk,
# more experimental automation than filling a single application form, so it
# runs under its own (optionally secondary) LinkedIn login rather than risking
# the user's main account. First run opens a blank browser; log in manually
# once and it persists like BROWSER_PROFILE_DIR does.
LINKEDIN_BROWSER_PROFILE_DIR = BACKEND_DIR / "browser_profile_linkedin"


def profile_dir(profile_id: int) -> Path:
    """Per-profile config folder: config/profiles/{id}/"""
    d = PROFILES_DIR / str(profile_id)
    d.mkdir(parents=True, exist_ok=True)
    return d
