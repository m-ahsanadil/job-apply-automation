from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Extracted resume profile (what the AI produces, user-editable before saving)
# ---------------------------------------------------------------------------
class ExtractedProfile(BaseModel):
    detected_field: str = ""
    detected_roles: list[str] = Field(default_factory=list)
    search_keywords: list[str] = Field(default_factory=list)
    seniority: str = ""  # junior | mid | senior
    years_of_experience: float = 0
    top_skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    summary: str = ""


class PersonalInfo(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    years_of_experience: Optional[float] = None
    expected_salary_pkr: str = ""
    expected_salary_usd: str = ""
    notice_period: str = ""
    willing_to_relocate: bool = False
    needs_visa_sponsorship: bool = False
    work_authorization: str = ""
    remote_preference: str = ""


class ProfileSettings(BaseModel):
    """Per-profile search + automation settings (used from Phase 1 onward)."""
    targets: dict = Field(
        default_factory=lambda: {
            "remote_intl": True,
            "karachi": True,
            "saudi": True,
            "other_intl": True,
        }
    )
    # Editable per-category search locations (remote_intl has none — it's global).
    # "karachi" here is only a legacy fallback now — see karachi_cities below.
    target_locations: dict = Field(
        default_factory=lambda: {
            "karachi": "Karachi, Pakistan",
            "saudi": "Saudi Arabia",
            "other_intl": "United Arab Emirates",
        }
    )
    # Multiple Pakistani cities searched under the "karachi" category (kept as
    # that category's internal name for backward compat with existing scraped
    # jobs/UI labels, even though it now covers more than just Karachi).
    karachi_cities: list[str] = Field(
        default_factory=lambda: ["Karachi, Pakistan", "Lahore, Pakistan", "Islamabad, Pakistan"]
    )
    # Multiple countries searched under "other_intl" (onsite, visa-sponsored-only).
    other_intl_countries: list[str] = Field(
        default_factory=lambda: ["Canada", "Germany", "United Kingdom", "Australia", "United Arab Emirates"]
    )
    match_threshold: int = 70
    daily_apply_limit: int = 20
    scrape_hour: int = 9
    scrape_minute: int = 0
    scheduler_enabled: bool = False
    auto_submit: bool = False
    results_per_search: int = 20
    # How many of the profile's search_keywords to actually run per scrape
    # (each keyword = one JobSpy call per enabled category; keep this small).
    max_keywords_per_scrape: int = 5
    # How many "new" jobs to AI-match per matcher run (bounds a single request's
    # runtime; call POST /match again to keep clearing the backlog).
    max_matches_per_run: int = 30

    # --- Quick Gigs (separate section — generic small remote/freelance tasks,
    # not matched against the resume; any field, any country, remote-only) ---
    gigs_countries: list[str] = Field(
        default_factory=lambda: ["Pakistan", "Saudi Arabia", "United Kingdom", "United States"]
    )


# ---------------------------------------------------------------------------
# Jobs (Phase 1)
# ---------------------------------------------------------------------------
class JobOut(BaseModel):
    id: int
    profile_id: int
    title: str
    company: str
    location: str
    job_url: str
    description: str
    source_site: str
    target_category: str
    search_location: Optional[str] = None
    salary_text: str
    date_posted: Optional[str] = None
    date_scraped: datetime
    status: str
    match_score: Optional[int] = None
    visa_sponsorship_likely: Optional[bool] = None
    is_small_task_or_freelance: Optional[bool] = None
    work_mode: Optional[str] = None
    match_reasons: list[str] = Field(default_factory=list)
    red_flags: list[str] = Field(default_factory=list)
    applied_at: Optional[datetime] = None
    filled_fields: list[str] = Field(default_factory=list)
    unrecognized_fields: list[str] = Field(default_factory=list)
    needs_manual_reason: Optional[str] = None


class JobStatusUpdate(BaseModel):
    status: str


class ScrapeResult(BaseModel):
    profile_id: int
    total_found: int
    new_jobs: int
    duplicates: int
    by_category: dict[str, int]
    errors: list[str] = Field(default_factory=list)
    # Populated when matching auto-runs after the scrape.
    match: Optional["MatchResult"] = None
    # Stale-listing cleanup that runs after every scrape (see services/liveness.py).
    jobs_checked_for_expiry: int = 0
    jobs_removed_expired: int = 0
    # Quick Gigs only (see services/gig_scraper.py): postings confidently
    # identified as onsite/in-person or requiring senior-level experience,
    # skipped/removed rather than shown — always 0 for the main Jobs scrape.
    jobs_removed_onsite: int = 0
    jobs_removed_senior_level: int = 0


class MatchResult(BaseModel):
    profile_id: int
    evaluated: int
    shortlisted: int
    rejected: int
    remaining_new: int
    errors: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Applications (Phase 3)
# ---------------------------------------------------------------------------
class ApplicationOut(BaseModel):
    job_id: int
    profile_id: int
    cover_letter: str
    answers: dict[str, str]
    ai_provider: str
    generated_at: datetime
    updated_at: datetime


class ApplicationUpdate(BaseModel):
    cover_letter: Optional[str] = None
    answers: Optional[dict[str, str]] = None


# ---------------------------------------------------------------------------
# Semi-auto applier (Phase 4)
# ---------------------------------------------------------------------------
class ApplyPreview(BaseModel):
    job_id: int
    fields: dict[str, str]
    resume_filename: str
    can_proceed: bool
    blocked_reason: str = ""
    daily_count: int
    daily_limit: int


class ApplyConfirmRequest(BaseModel):
    fields: dict[str, str]


class ApplyConfirmResult(BaseModel):
    job_id: int
    filled_fields: list[str]
    unrecognized_fields: list[str]
    needs_manual: bool
    warning: str = ""


class ApplyStatus(BaseModel):
    browser_busy: bool
    daily_count: int
    daily_limit: int
    min_gap_minutes: int


# ---------------------------------------------------------------------------
# API payloads
# ---------------------------------------------------------------------------
class GithubProject(BaseModel):
    name: str
    description: str = ""
    language: str = ""
    topics: list[str] = Field(default_factory=list)
    stars: int = 0
    url: str = ""


class ProfileOut(BaseModel):
    id: int
    name: str
    is_active: bool
    status: str
    resume_filename: str
    ai_provider: str
    profile: ExtractedProfile
    personal_info: PersonalInfo
    settings: ProfileSettings
    resume_text_preview: str = ""
    github_projects: list[GithubProject] = Field(default_factory=list)
    github_synced_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    profile: Optional[ExtractedProfile] = None
    settings: Optional[ProfileSettings] = None


class UploadResult(BaseModel):
    profile: ProfileOut
    warning: str = ""


class DashboardStats(BaseModel):
    profile_id: int
    scraped_today: int
    shortlisted: int
    applied_today: int
    applied_this_week: int
    daily_apply_limit: int
    by_category: dict[str, int]
    scheduler_enabled: bool
    scrape_hour: int
    scrape_minute: int


# ---------------------------------------------------------------------------
# Auth / users (Phase 5) — admin-created accounts only, no self-signup
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    phone: str
    password: str


class UserOut(BaseModel):
    id: int
    phone: str
    display_name: str
    role: str
    created_at: datetime


class LoginResponse(BaseModel):
    token: str
    user: UserOut


class CreateUserRequest(BaseModel):
    phone: str
    display_name: str = ""
    role: str = "user"


class CreateUserResult(BaseModel):
    user: UserOut
    password: str


# ---------------------------------------------------------------------------
# LinkedIn post leads (feature branch — best-effort feed scraping)
# ---------------------------------------------------------------------------
class LinkedInLeadOut(BaseModel):
    id: int
    profile_id: int
    post_url: str
    author_name: str
    post_text: str
    detected_email: str
    matched_keywords: list[str]
    status: str
    email_subject: str
    email_body: str
    ai_provider: str
    date_scraped: datetime
    updated_at: datetime


class LinkedInScrapeResult(BaseModel):
    profile_id: int
    posts_found: int
    new_leads: int
    duplicates: int
    with_email: int
    removed_leads: int = 0
    errors: list[str] = Field(default_factory=list)


class LinkedInLeadStatusUpdate(BaseModel):
    status: str
