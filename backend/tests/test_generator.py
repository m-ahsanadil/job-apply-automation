"""Cover letter + answers generator: salary/notice/visa/relocation answers
must come verbatim from Personal Info, never from the AI response."""
import json

import pytest

from app import config
from app.models import Application
from conftest import auth_headers

PERSONAL_INFO = {
    "name": "Fake Candidate",
    "expected_salary_pkr": "350,000 (fake)",
    "expected_salary_usd": "4,000 (fake)",
    "notice_period": "1 month (fake)",
    "needs_visa_sponsorship": True,
    "willing_to_relocate": True,
}

# The AI tries to answer every question itself, with conflicting values.
CONFLICTING_AI_RESPONSE = {
    "cover_letter": "Fake AI cover letter.",
    "why_this_role": "Fake AI role reason.",
    "why_this_company": "Fake AI company reason.",
    "salary_expectation": "AI-INVENTED 999,999 USD",
    "notice_period": "AI-INVENTED immediately",
    "visa_sponsorship": "AI-INVENTED no sponsorship needed",
    "relocation": "AI-INVENTED not willing",
}


@pytest.fixture
def owner(make_user):
    return make_user("fake-generator-user")


def _generate(client, owner, make_profile, make_job, *, category, personal_info=PERSONAL_INFO):
    profile = make_profile(owner, personal_info=personal_info)
    job = make_job(profile, category=category, status="shortlisted")
    response = client.post(f"/jobs/{job.id}/generate", headers=auth_headers(owner))
    assert response.status_code == 200, response.text
    return job, response.json()


def _no_ai_values(answers: dict) -> None:
    for key in ("salary_expectation", "notice_period", "visa_sponsorship", "relocation"):
        assert "AI-INVENTED" not in answers[key], key


def test_onsite_visa_category_answers_come_from_personal_info(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    _job, body = _generate(client, owner, make_profile, make_job, category="saudi")
    answers = body["answers"]

    _no_ai_values(answers)
    assert answers["salary_expectation"] == "My expected salary is 4,000 (fake) USD."
    assert answers["notice_period"] == "My notice period is 1 month (fake)."
    assert answers["visa_sponsorship"] == "I will require visa sponsorship to work in this role."
    assert answers["relocation"] == "I am willing to relocate for this position."
    # The genuinely AI-written parts do come from the AI.
    assert body["cover_letter"] == "Fake AI cover letter."
    assert answers["why_this_role"] == "Fake AI role reason."
    assert answers["why_this_company"] == "Fake AI company reason."
    assert body["ai_provider"] == "ollama"


def test_karachi_jobs_use_pkr_salary(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    _job, body = _generate(client, owner, make_profile, make_job, category="karachi")
    answers = body["answers"]
    _no_ai_values(answers)
    assert answers["salary_expectation"] == "My expected salary is 350,000 (fake) PKR."
    assert answers["visa_sponsorship"] == "I am based in Karachi, so visa sponsorship is not applicable."


def test_remote_jobs_have_not_applicable_visa_and_relocation(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    _job, body = _generate(client, owner, make_profile, make_job, category="remote_intl")
    answers = body["answers"]
    _no_ai_values(answers)
    assert answers["salary_expectation"] == "My expected salary is 4,000 (fake) USD."
    assert answers["visa_sponsorship"] == "This is a remote position, so visa sponsorship is not applicable."
    assert answers["relocation"] == "Not applicable for a remote position."


def test_negative_personal_info_flags(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    info = {**PERSONAL_INFO, "needs_visa_sponsorship": False, "willing_to_relocate": False}
    _job, body = _generate(client, owner, make_profile, make_job, category="other_intl", personal_info=info)
    answers = body["answers"]
    assert answers["visa_sponsorship"] == "I do not require visa sponsorship for this role."
    assert answers["relocation"] == "I am not able to relocate for this position."


def test_missing_personal_info_gives_placeholders_not_ai_values(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    _job, body = _generate(client, owner, make_profile, make_job, category="saudi", personal_info={})
    answers = body["answers"]
    _no_ai_values(answers)
    assert answers["salary_expectation"].startswith("[Expected salary (USD) not set")
    assert answers["notice_period"].startswith("[Notice period not set")


def test_generated_application_is_stored_and_mirrored_to_temp_files(
    client, db, owner, make_profile, make_job, fake_ai
):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    job, body = _generate(client, owner, make_profile, make_job, category="saudi")

    stored = db.query(Application).filter(Application.job_id == job.id).one()
    assert stored.answers == body["answers"]
    files = list(config.APPLICATIONS_DIR.rglob("answers.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text(encoding="utf-8")) == body["answers"]


def test_only_shortlisted_jobs_can_be_generated(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    profile = make_profile(owner, personal_info=PERSONAL_INFO)
    job = make_job(profile, status="rejected")
    response = client.post(f"/jobs/{job.id}/generate", headers=auth_headers(owner))
    assert response.status_code == 422
    assert fake_ai.calls == []


def test_generation_without_ai_fails_without_storing_anything(client, db, owner, make_profile, make_job):
    profile = make_profile(owner, personal_info=PERSONAL_INFO)
    job = make_job(profile, status="shortlisted")
    response = client.post(f"/jobs/{job.id}/generate", headers=auth_headers(owner))
    assert response.status_code == 500
    assert db.query(Application).count() == 0


def test_manual_edit_merges_answers(client, owner, make_profile, make_job, fake_ai):
    fake_ai.respond(CONFLICTING_AI_RESPONSE)
    job, _body = _generate(client, owner, make_profile, make_job, category="saudi")
    response = client.put(
        f"/jobs/{job.id}/application",
        json={"answers": {"notice_period": "Fake edited notice"}},
        headers=auth_headers(owner),
    )
    assert response.status_code == 200
    answers = response.json()["answers"]
    assert answers["notice_period"] == "Fake edited notice"
    assert answers["salary_expectation"] == "My expected salary is 4,000 (fake) USD."
