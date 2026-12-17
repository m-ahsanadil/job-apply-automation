"""Cover letter + application-answers generator (Phase 3).

Only "why this role/company" genuinely needs AI reasoning about the specific
job. Salary, notice period, and visa/relocation answers must come verbatim
from the user's own personal_info — never let the model invent numbers —
so those are template-filled deterministically instead.
"""
import json
import re
from pathlib import Path

from .. import config
from ..ai import prompts
from ..ai.client import complete_json
from ..models import Application, Job, Profile
from . import github_enricher

MAX_RESUME_CHARS = 4000
MAX_DESCRIPTION_CHARS = 6000

VISA_REQUIRED_CATEGORIES = {"saudi", "other_intl"}
ONSITE_CATEGORIES = {"karachi", "saudi", "other_intl"}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip()).strip("_").lower()
    return slug or "unknown"


def _salary_answer(job: Job, info: dict) -> str:
    if job.target_category == "karachi":
        value = info.get("expected_salary_pkr", "")
        label = "PKR"
    else:
        value = info.get("expected_salary_usd", "")
        label = "USD"
    if not value:
        return f"[Expected salary ({label}) not set — add it in Personal Info before sending]"
    return f"My expected salary is {value} {label}."


def _notice_period_answer(info: dict) -> str:
    notice = info.get("notice_period", "")
    if not notice:
        return "[Notice period not set — add it in Personal Info before sending]"
    return f"My notice period is {notice}."


def _visa_answer(job: Job, info: dict) -> str:
    if job.target_category == "remote_intl":
        return "This is a remote position, so visa sponsorship is not applicable."
    if job.target_category == "karachi":
        return "I am based in Karachi, so visa sponsorship is not applicable."
    needs_visa = bool(info.get("needs_visa_sponsorship"))
    return (
        "I will require visa sponsorship to work in this role."
        if needs_visa
        else "I do not require visa sponsorship for this role."
    )


def _relocation_answer(job: Job, info: dict) -> str:
    if job.target_category not in ONSITE_CATEGORIES:
        return "Not applicable for a remote position."
    willing = bool(info.get("willing_to_relocate"))
    return (
        "I am willing to relocate for this position."
        if willing
        else "I am not able to relocate for this position."
    )


def build_deterministic_answers(job: Job, profile: Profile) -> dict[str, str]:
    info = profile.personal_info
    return {
        "salary_expectation": _salary_answer(job, info),
        "notice_period": _notice_period_answer(info),
        "visa_sponsorship": _visa_answer(job, info),
        "relocation": _relocation_answer(job, info),
    }


def _application_dir(profile_id: int, company: str, job_id: int) -> Path:
    directory = config.APPLICATIONS_DIR / str(profile_id) / f"{_slugify(company)}_{job_id}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def write_application_files(profile_id: int, company: str, job_id: int, cover_letter: str, answers: dict) -> None:
    """Mirror an Application row to applications/{profile_id}/{company}_{job_id}/ on disk."""
    directory = _application_dir(profile_id, company, job_id)
    (directory / "cover_letter.txt").write_text(cover_letter, encoding="utf-8")
    (directory / "answers.json").write_text(json.dumps(answers, indent=2, ensure_ascii=False), encoding="utf-8")


def generate_for_job(db, profile: Profile, job: Job) -> Application:
    """Generate (or regenerate) the cover letter + answers for one job. Commits itself."""
    extracted = profile.profile
    user_prompt = prompts.COVER_LETTER_USER.format(
        resume_text=profile.resume_text[:MAX_RESUME_CHARS],
        summary=extracted.get("summary", ""),
        github_projects_section=github_enricher.format_projects_section(profile.github_projects),
        title=job.title,
        company=job.company,
        location=job.location,
        description=(job.description or "")[:MAX_DESCRIPTION_CHARS],
    )
    data, provider = complete_json(prompts.COVER_LETTER_SYSTEM, user_prompt, smart=True, max_tokens=900)

    answers = build_deterministic_answers(job, profile)
    answers["why_this_role"] = str(data.get("why_this_role", "")).strip()
    answers["why_this_company"] = str(data.get("why_this_company", "")).strip()
    cover_letter = str(data.get("cover_letter", "")).strip()

    application = db.query(Application).filter(Application.job_id == job.id).first()
    if application is None:
        application = Application(job_id=job.id, profile_id=profile.id)
        db.add(application)

    application.cover_letter = cover_letter
    application.answers = answers
    application.ai_provider = provider
    db.commit()

    write_application_files(profile.id, job.company, job.id, cover_letter, answers)
    return application
