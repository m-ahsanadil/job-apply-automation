"""Resume parsing: heuristic fallback without AI, garbage/empty input, and the
upload endpoint never hard-failing just because no AI provider is reachable."""
import io

import docx
import pytest

from app import config
from app.models import Profile
from app.services import resume_parser
from conftest import FAKE_RESUME_TEXT, auth_headers


def _docx_bytes(text: str) -> bytes:
    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


# --- analyze_resume -------------------------------------------------------------
def test_analyze_falls_back_to_heuristic_when_no_ai():
    # No fake_ai: the autouse guard makes every provider call fail.
    profile, provider, warning = resume_parser.analyze_resume(FAKE_RESUME_TEXT)

    assert provider == "heuristic"
    assert "No AI provider available" in warning
    assert profile.detected_field == "software engineering"
    assert {"python", "fastapi", "react", "sql", "docker", "aws"} <= set(profile.top_skills)
    assert profile.years_of_experience == 4
    assert profile.seniority == "mid"
    assert all(k.endswith(" developer") for k in profile.search_keywords)


def test_heuristic_does_not_match_java_inside_javascript():
    profile = resume_parser._heuristic_profile("FAKE: JavaScript and TypeScript only.")
    assert "javascript" in profile.top_skills
    assert "java" not in profile.top_skills


@pytest.mark.parametrize("text", ["", "   ", "%%%% ~~~~ 0101 ####", "\x00\x01\x02", "ñandú 中文 ✓✓✓"])
def test_heuristic_handles_empty_and_garbage_text(text):
    profile = resume_parser._heuristic_profile(text)
    assert profile.detected_field == "general / needs review"
    assert profile.top_skills == []
    assert profile.search_keywords == []
    assert profile.years_of_experience == 0
    assert profile.seniority == "junior"


def test_analyze_uses_ai_output_when_available(fake_ai):
    fake_ai.respond(
        {
            "detected_field": "software engineering",
            "detected_roles": ["Fake Backend Engineer"],
            "search_keywords": ["Fake Python Developer"],
            "seniority": "mid",
            "years_of_experience": 4,
            "top_skills": ["Python"],
            "certifications": [],
            "summary": "Fake summary",
        }
    )
    profile, provider, warning = resume_parser.analyze_resume(FAKE_RESUME_TEXT)
    assert provider == "ollama"
    assert warning == ""
    assert profile.search_keywords == ["fake python developer"]  # normalised to lowercase


def test_analyze_tolerates_badly_shaped_ai_output(fake_ai):
    fake_ai.respond(
        {
            "detected_roles": "Fake Role A, Fake Role B",
            "search_keywords": None,
            "seniority": "wizard",
            "years_of_experience": "lots",
            "top_skills": 42,
        }
    )
    profile, provider, _warning = resume_parser.analyze_resume(FAKE_RESUME_TEXT)
    assert provider == "ollama"
    assert profile.detected_roles == ["Fake Role A", "Fake Role B"]
    assert profile.search_keywords == []
    assert profile.top_skills == []
    assert profile.years_of_experience == 0
    assert profile.seniority == "junior"


def test_analyze_falls_back_when_ai_returns_no_json(fake_ai):
    fake_ai.respond("I am a language model and cannot do that.")
    _profile, provider, warning = resume_parser.analyze_resume(FAKE_RESUME_TEXT)
    assert provider == "heuristic"
    assert warning


# --- extract_text -----------------------------------------------------------------
def test_extract_text_rejects_too_short_text(tmp_path):
    path = tmp_path / "resume.docx"
    path.write_bytes(_docx_bytes("FAKE short"))
    with pytest.raises(resume_parser.ResumeParseError):
        resume_parser.extract_text(path)


def test_extract_text_rejects_unsupported_type(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text(FAKE_RESUME_TEXT)
    with pytest.raises(resume_parser.ResumeParseError):
        resume_parser.extract_text(path)


# --- Upload endpoint ----------------------------------------------------------------
def test_upload_without_ai_succeeds_with_heuristic_profile(client, db, make_user):
    user = make_user("fake-upload-user")
    response = client.post(
        "/profiles/upload",
        files={"file": ("fake_resume.docx", _docx_bytes(FAKE_RESUME_TEXT), DOCX_MIME)},
        data={"name": "Fake Uploaded"},
        headers=auth_headers(user),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["warning"]
    assert body["profile"]["ai_provider"] == "heuristic"
    assert body["profile"]["status"] == "draft"
    assert body["profile"]["is_active"] is True  # first profile becomes active
    assert "python" in body["profile"]["profile"]["top_skills"]
    # Stored under the temporary test dir, never the real backend/config folder.
    assert (config.PROFILES_DIR / str(body["profile"]["id"]) / "resume.docx").exists()


def test_upload_rejects_unsupported_extension(client, db, make_user):
    user = make_user("fake-upload-user")
    response = client.post(
        "/profiles/upload",
        files={"file": ("resume.txt", FAKE_RESUME_TEXT.encode(), "text/plain")},
        headers=auth_headers(user),
    )
    assert response.status_code == 400
    assert db.query(Profile).count() == 0


def test_upload_with_empty_document_is_422_and_leaves_nothing_behind(client, db, make_user):
    user = make_user("fake-upload-user")
    response = client.post(
        "/profiles/upload",
        files={"file": ("empty.docx", _docx_bytes(""), DOCX_MIME)},
        headers=auth_headers(user),
    )
    assert response.status_code == 422
    assert db.query(Profile).count() == 0


def test_upload_with_corrupt_file_fails_cleanly(client, db, make_user):
    user = make_user("fake-upload-user")
    response = client.post(
        "/profiles/upload",
        files={"file": ("corrupt.pdf", b"FAKE not really a pdf \x00\xff garbage", "application/pdf")},
        headers=auth_headers(user),
    )
    assert response.status_code >= 400
    assert db.query(Profile).count() == 0
    assert list(config.PROFILES_DIR.iterdir()) == []  # temp profile folder removed
