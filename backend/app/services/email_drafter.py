"""Drafts an outreach email for a LinkedIn lead and packages it as a .eml
file with the resume attached — opens directly in the user's own mail
client (Outlook/Thunderbird/Mail) as a pre-filled draft. Nothing in this
module ever sends anything; the human reviews and hits Send themselves.
"""
from email.message import EmailMessage
from pathlib import Path

from .. import config
from ..ai import prompts
from ..ai.client import complete_json
from ..models import LinkedInLead, Profile
from . import github_enricher

MAX_RESUME_CHARS = 4000
MAX_POST_CHARS = 3000
DEFAULT_SUBJECT = "Application"


def _single_line(text: str) -> str:
    """Email header values must be one line. The subject is AI output based
    on an untrusted post, so collapse any CR/LF/whitespace runs rather than
    let them break the header (EmailMessage rejects them, which made the
    .eml download fail)."""
    return " ".join(text.split())


def draft_email(lead: LinkedInLead, profile: Profile) -> tuple[str, str, str]:
    """Returns (subject, body, ai_provider). Does not save — caller persists."""
    extracted = profile.profile
    user_prompt = prompts.LINKEDIN_LEAD_EMAIL_USER.format(
        resume_text=profile.resume_text[:MAX_RESUME_CHARS],
        summary=extracted.get("summary", ""),
        github_projects_section=github_enricher.format_projects_section(profile.github_projects),
        author_name=lead.author_name or "the poster",
        post_text=(lead.post_text or "")[:MAX_POST_CHARS],
    )
    data, provider = complete_json(
        prompts.LINKEDIN_LEAD_EMAIL_SYSTEM, user_prompt, smart=True, max_tokens=600
    )
    subject = _single_line(str(data.get("subject", ""))) or DEFAULT_SUBJECT
    body = str(data.get("body", "")).strip()
    return subject, body, provider


def build_eml(lead: LinkedInLead, profile: Profile) -> bytes:
    """Builds a standard .eml file: To (detected email), Subject, Body, and
    the profile's resume as an attachment. The user's own mail client opens
    this as an editable draft — nothing is sent from the backend."""
    msg = EmailMessage()
    msg["To"] = lead.detected_email
    # Also normalised here for subjects stored before drafting sanitised them.
    msg["Subject"] = _single_line(lead.email_subject or "") or DEFAULT_SUBJECT
    msg.set_content(lead.email_body or "")

    resume_path = config.profile_dir(profile.id) / profile.resume_filename
    if resume_path.exists():
        data = resume_path.read_bytes()
        suffix = resume_path.suffix.lower()
        if suffix == ".pdf":
            maintype, subtype = "application", "pdf"
        elif suffix in (".doc", ".docx"):
            maintype, subtype = "application", "vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            maintype, subtype = "application", "octet-stream"
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=resume_path.name)

    return bytes(msg)
