"""Resume text extraction (PDF/DOCX) and AI profile analysis."""
import logging
import re
from pathlib import Path

from ..ai import prompts
from ..ai.client import AIUnavailableError, complete_json
from ..schemas import ExtractedProfile

logger = logging.getLogger("resume_parser")

# Resume text sent to the model is capped to keep requests fast and cheap;
# 15k chars comfortably covers a 4-5 page resume.
MAX_RESUME_CHARS = 15_000


class ResumeParseError(Exception):
    pass


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = _extract_pdf(path)
    elif suffix in (".docx", ".doc"):
        text = _extract_docx(path)
    else:
        raise ResumeParseError(f"Unsupported file type: {suffix}. Upload a PDF or DOCX.")

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 100:
        raise ResumeParseError(
            "Could not extract readable text from this file. If it is a scanned/"
            "image-only PDF, export a text-based version and re-upload."
        )
    return text


def _extract_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_docx(path: Path) -> str:
    import docx

    document = docx.Document(str(path))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


def analyze_resume(resume_text: str) -> tuple[ExtractedProfile, str, str]:
    """Return (profile, provider, warning). Falls back to a heuristic pass
    (with a warning) if no AI provider is reachable, so upload never hard-fails."""
    user_prompt = prompts.RESUME_ANALYSIS_USER.format(
        resume_text=resume_text[:MAX_RESUME_CHARS]
    )
    try:
        data, provider = complete_json(
            prompts.RESUME_ANALYSIS_SYSTEM, user_prompt, smart=True, max_tokens=2500
        )
        return _coerce_profile(data), provider, ""
    except AIUnavailableError as exc:
        logger.warning("AI unavailable for resume analysis: %s", exc)
        warning = (
            "No AI provider available (set ANTHROPIC_API_KEY in backend/.env or start "
            "Ollama). A basic keyword extraction was used instead — review carefully "
            "and use 'Re-analyze' once AI is configured."
        )
        return _heuristic_profile(resume_text), "heuristic", warning


def _coerce_profile(data: dict) -> ExtractedProfile:
    """Validate/clean AI output; tolerate minor shape drift from weaker models."""
    def as_list(value) -> list[str]:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return []

    try:
        years = float(data.get("years_of_experience") or 0)
    except (TypeError, ValueError):
        years = 0

    seniority = str(data.get("seniority", "")).lower()
    if seniority not in ("junior", "mid", "senior"):
        seniority = "junior" if years < 3 else "mid" if years <= 6 else "senior"

    return ExtractedProfile(
        detected_field=str(data.get("detected_field", "")).strip(),
        detected_roles=as_list(data.get("detected_roles")),
        search_keywords=[k.lower() for k in as_list(data.get("search_keywords"))][:15],
        seniority=seniority,
        years_of_experience=years,
        top_skills=as_list(data.get("top_skills"))[:20],
        certifications=as_list(data.get("certifications")),
        summary=str(data.get("summary", "")).strip(),
    )


def _heuristic_profile(resume_text: str) -> ExtractedProfile:
    """Crude no-AI fallback: frequency of known terms + a years-of-experience regex.
    Only meant to give the user something editable, never silently trusted."""
    text = resume_text.lower()

    known_terms = [
        # software
        "python", "javascript", "typescript", "react", "next.js", "node.js", "fastapi",
        "django", "flask", "java", "c#", ".net", "sql", "postgresql", "mongodb", "aws",
        "azure", "docker", "kubernetes", "devops", "machine learning", "data analysis",
        "flutter", "react native", "php", "laravel", "angular", "vue",
        # business / finance / marketing
        "accounting", "bookkeeping", "financial analysis", "budgeting", "sales",
        "business development", "marketing", "seo", "digital marketing", "hr",
        "recruitment", "supply chain", "procurement", "project management",
        "customer service", "operations", "quickbooks", "excel", "power bi", "tableau",
    ]
    # \b avoids false positives like "java" matching inside "javascript"
    found = [t for t in known_terms if re.search(rf"\b{re.escape(t)}\b", text)]

    years = 0.0
    match = re.search(r"(\d{1,2})(?:\+)?\s*(?:years?|yrs?)", text)
    if match:
        years = float(match.group(1))

    software_signals = {"python", "javascript", "react", "sql", "docker", "aws", "java"}
    is_software = len(software_signals.intersection(found)) >= 2
    field = "software engineering" if is_software else "general / needs review"

    keywords = [f"{skill} developer" if is_software else skill for skill in found[:10]]

    return ExtractedProfile(
        detected_field=field,
        detected_roles=[],
        search_keywords=keywords,
        seniority="junior" if years < 3 else "mid" if years <= 6 else "senior",
        years_of_experience=years,
        top_skills=found[:20],
        certifications=[],
        summary="(AI unavailable — heuristic extraction only. Please edit this profile.)",
    )
