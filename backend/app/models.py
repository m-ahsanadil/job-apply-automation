import json
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """A login. Admin-created only — no self-signup. Each user's profiles/jobs
    are private to them; only an admin can create or remove accounts."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str] = mapped_column(String(200), default="")
    # "admin" | "user" — admins can create/reset/delete other accounts.
    role: Mapped[str] = mapped_column(String(20), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Profile(Base):
    """One uploaded resume = one profile, owned by one user. Exactly one
    profile is active at a time PER USER (not globally)."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Nullable only so `ensure_columns()` can ALTER TABLE this onto the
    # existing table without a migration tool; startup backfills any NULL
    # rows to the bootstrap admin, so in practice this is always set.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    # "draft" until the user reviews and saves the AI-extracted profile
    status: Mapped[str] = mapped_column(String(20), default="draft")

    resume_filename: Mapped[str] = mapped_column(String(400), default="")
    resume_text: Mapped[str] = mapped_column(Text, default="")

    # JSON blobs (SQLite-friendly). See schemas.py for their shapes.
    profile_json: Mapped[str] = mapped_column(Text, default="{}")        # AI-extracted profile
    personal_info_json: Mapped[str] = mapped_column(Text, default="{}")  # contact/salary/visa info
    settings_json: Mapped[str] = mapped_column(Text, default="{}")       # search + automation settings

    # Which AI provider produced profile_json: "anthropic" | "ollama" | "heuristic"
    ai_provider: Mapped[str] = mapped_column(String(30), default="")

    # Public GitHub repos fetched via services/github_enricher.py, used as
    # extra matching/cover-letter context alongside the resume. Nullable so
    # ensure_columns() can ALTER TABLE this onto the existing profiles table.
    github_projects_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    github_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    # -- JSON helpers -------------------------------------------------------
    @property
    def profile(self) -> dict:
        return json.loads(self.profile_json or "{}")

    @profile.setter
    def profile(self, value: dict) -> None:
        self.profile_json = json.dumps(value, ensure_ascii=False)

    @property
    def github_projects(self) -> list[dict]:
        return json.loads(self.github_projects_json or "[]")

    @github_projects.setter
    def github_projects(self, value: list[dict]) -> None:
        self.github_projects_json = json.dumps(value, ensure_ascii=False)

    @property
    def personal_info(self) -> dict:
        return json.loads(self.personal_info_json or "{}")

    @personal_info.setter
    def personal_info(self, value: dict) -> None:
        self.personal_info_json = json.dumps(value, ensure_ascii=False)

    @property
    def settings(self) -> dict:
        return json.loads(self.settings_json or "{}")

    @settings.setter
    def settings(self, value: dict) -> None:
        self.settings_json = json.dumps(value, ensure_ascii=False)


class Job(Base):
    """A scraped job posting, tagged to the profile whose keywords found it."""

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_profile_url", "profile_id", "job_url"),
        Index("ix_jobs_profile_status", "profile_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)

    title: Mapped[str] = mapped_column(String(300), default="")
    company: Mapped[str] = mapped_column(String(300), default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    job_url: Mapped[str] = mapped_column(String(1000), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    source_site: Mapped[str] = mapped_column(String(50), default="")
    # remote_intl | karachi | saudi | other_intl
    target_category: Mapped[str] = mapped_column(String(30), default="")
    # The exact city/country searched to find this job (e.g. "Lahore,
    # Pakistan", "Germany") — distinct from `location`, which is whatever
    # free-text the posting itself shows. Lets the Jobs page filter by the
    # specific place searched instead of just the broad target_category.
    search_location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    salary_text: Mapped[str] = mapped_column(String(200), default="")

    date_posted: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_scraped: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    # new | shortlisted | rejected | applied | skipped | needs_manual
    status: Mapped[str] = mapped_column(String(30), default="new", index=True)

    # Populated by the Phase 2 matcher; None means "not yet evaluated".
    match_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    visa_sponsorship_likely: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_small_task_or_freelance: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    match_reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    red_flags_json: Mapped[str] = mapped_column(Text, default="[]")

    # Populated by the Phase 4 applier. Nullable/no-default so `ensure_columns()`
    # can ALTER TABLE these onto the existing jobs table without a migration tool.
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    applied_snapshot_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    filled_fields_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    unrecognized_fields_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    needs_manual_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)

    # When this job's URL was last checked for still being live. Nullable —
    # never-checked jobs (NULL) are prioritized first so a big existing
    # backlog gets cycled through gradually across scrape runs instead of
    # ignored in favor of repeatedly re-checking the same recent jobs.
    liveness_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Best-effort remote/onsite classification for Quick Gigs (see
    # services/gig_scraper.py) — "remote" | "onsite" | "unknown". Nullable so
    # ensure_columns() can ALTER TABLE this onto the existing jobs table;
    # also simply unused/None for the resume-matched Jobs pipeline.
    work_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)

    @property
    def applied_snapshot(self) -> dict:
        return json.loads(self.applied_snapshot_json or "{}")

    @applied_snapshot.setter
    def applied_snapshot(self, value: dict) -> None:
        self.applied_snapshot_json = json.dumps(value, ensure_ascii=False)

    @property
    def filled_fields(self) -> list[str]:
        return json.loads(self.filled_fields_json or "[]")

    @filled_fields.setter
    def filled_fields(self, value: list[str]) -> None:
        self.filled_fields_json = json.dumps(value, ensure_ascii=False)

    @property
    def unrecognized_fields(self) -> list[str]:
        return json.loads(self.unrecognized_fields_json or "[]")

    @unrecognized_fields.setter
    def unrecognized_fields(self, value: list[str]) -> None:
        self.unrecognized_fields_json = json.dumps(value, ensure_ascii=False)

    @property
    def match_reasons(self) -> list[str]:
        return json.loads(self.match_reasons_json or "[]")

    @match_reasons.setter
    def match_reasons(self, value: list[str]) -> None:
        self.match_reasons_json = json.dumps(value, ensure_ascii=False)

    @property
    def red_flags(self) -> list[str]:
        return json.loads(self.red_flags_json or "[]")

    @red_flags.setter
    def red_flags(self, value: list[str]) -> None:
        self.red_flags_json = json.dumps(value, ensure_ascii=False)


class Application(Base):
    """Generated cover letter + application answers for one shortlisted job.
    One-to-one with Job; regenerating overwrites this row (and its files)."""

    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), unique=True, index=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)

    cover_letter: Mapped[str] = mapped_column(Text, default="")
    answers_json: Mapped[str] = mapped_column(Text, default="{}")
    ai_provider: Mapped[str] = mapped_column(String(30), default="")

    generated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    @property
    def answers(self) -> dict:
        return json.loads(self.answers_json or "{}")

    @answers.setter
    def answers(self, value: dict) -> None:
        self.answers_json = json.dumps(value, ensure_ascii=False)


class LinkedInLead(Base):
    """A LinkedIn feed post that looks like a hiring post (not a formal Jobs
    listing — JobSpy already covers those). Best-effort: extracted via a
    logged-in browser session, so DOM structure/detection is fragile and
    coverage is never complete."""

    __tablename__ = "linkedin_leads"
    __table_args__ = (Index("ix_linkedin_leads_profile_url", "profile_id", "post_url"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"), index=True)

    post_url: Mapped[str] = mapped_column(String(1000), default="")
    author_name: Mapped[str] = mapped_column(String(300), default="")
    post_text: Mapped[str] = mapped_column(Text, default="")
    detected_email: Mapped[str] = mapped_column(String(300), default="")
    matched_keywords_json: Mapped[str] = mapped_column(Text, default="[]")

    # new | drafted | sent | skipped — "sent" is set manually by the user
    # after they review and send the .eml themselves; nothing here ever sends.
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)

    email_subject: Mapped[str] = mapped_column(Text, default="")
    email_body: Mapped[str] = mapped_column(Text, default="")
    ai_provider: Mapped[str] = mapped_column(String(30), default="")

    date_scraped: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    @property
    def matched_keywords(self) -> list[str]:
        return json.loads(self.matched_keywords_json or "[]")

    @matched_keywords.setter
    def matched_keywords(self, value: list[str]) -> None:
        self.matched_keywords_json = json.dumps(value, ensure_ascii=False)


class LogEntry(Base):
    """Application event log mirrored to the DB so the dashboard can show it."""

    __tablename__ = "logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    level: Mapped[str] = mapped_column(String(10), default="INFO")
    category: Mapped[str] = mapped_column(String(40), default="general")  # scrape|match|apply|profile|error
    message: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
