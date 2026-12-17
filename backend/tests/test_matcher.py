"""AI job matcher: score shape/range, visa auto-reject, freelance flag,
threshold boundary, and safe handling of malformed AI output. The AI
provider is faked at the HTTP-call level in app/ai/client.py."""
import pytest

from app.models import Job
from app.services import matcher
from conftest import auth_headers


def _ai(score=80, visa=False, freelance=False, reasons=None, red_flags=None):
    return {
        "match_score": score,
        "reasons": reasons if reasons is not None else ["Fake reason"],
        "red_flags": red_flags if red_flags is not None else [],
        "visa_sponsorship_likely": visa,
        "is_small_task_or_freelance": freelance,
    }


@pytest.fixture
def setup(db, make_user, make_profile, make_job):
    user = make_user("fake-matcher-user")

    def _setup(category="remote_intl", threshold=70, **profile_settings):
        profile = make_profile(user, settings={"match_threshold": threshold, **profile_settings})
        job = make_job(profile, status="new", category=category, match_score=None)
        return profile, job

    return _setup


def _run(db, profile, job):
    stats = matcher.match_jobs_for_profile(db, profile)
    db.expire_all()
    return stats, db.get(Job, job.id)


def test_result_shape_and_stored_fields(db, setup, fake_ai):
    profile, job = setup()
    fake_ai.respond(_ai(score=85, reasons=["Fake skill overlap"], red_flags=["Fake flag"]))

    stats, job = _run(db, profile, job)

    assert stats == {"evaluated": 1, "shortlisted": 1, "rejected": 0, "errors": [], "remaining_new": 0}
    assert job.match_score == 85
    assert job.status == "shortlisted"
    assert job.match_reasons == ["Fake skill overlap"]
    assert job.red_flags == ["Fake flag"]
    assert job.visa_sponsorship_likely is False
    assert job.is_small_task_or_freelance is False
    assert fake_ai.calls and fake_ai.calls[0]["json_format"] is True


@pytest.mark.parametrize("raw,stored", [(150, 100), (100, 100), (0, 0), (-20, 0), ("88", 88), (72.9, 72)])
def test_score_is_clamped_to_0_100(db, setup, fake_ai, raw, stored):
    profile, job = setup()
    fake_ai.respond(_ai(score=raw))
    _stats, job = _run(db, profile, job)
    assert job.match_score == stored
    assert 0 <= job.match_score <= 100


@pytest.mark.parametrize("score,expected", [(70, "shortlisted"), (69, "rejected"), (71, "shortlisted")])
def test_threshold_boundary(db, setup, fake_ai, score, expected):
    profile, job = setup(threshold=70)
    fake_ai.respond(_ai(score=score))
    _stats, job = _run(db, profile, job)
    assert job.status == expected


def test_threshold_comes_from_profile_settings(db, setup, fake_ai):
    profile, job = setup(threshold=90)
    fake_ai.respond(_ai(score=85))
    _stats, job = _run(db, profile, job)
    assert job.status == "rejected"


@pytest.mark.parametrize("category", ["saudi", "other_intl"])
def test_visa_required_category_without_sponsorship_is_auto_rejected(db, setup, fake_ai, category):
    profile, job = setup(category=category)
    fake_ai.respond(_ai(score=99, visa=False))
    _stats, job = _run(db, profile, job)
    assert job.status == "rejected"
    assert any("visa" in flag.lower() for flag in job.red_flags)


@pytest.mark.parametrize("category", ["saudi", "other_intl"])
def test_visa_required_category_with_sponsorship_is_scored_normally(db, setup, fake_ai, category):
    profile, job = setup(category=category)
    fake_ai.respond(_ai(score=80, visa=True))
    _stats, job = _run(db, profile, job)
    assert job.status == "shortlisted"


@pytest.mark.parametrize("category", ["remote_intl", "karachi"])
def test_no_visa_needed_categories_are_not_auto_rejected(db, setup, fake_ai, category):
    profile, job = setup(category=category)
    fake_ai.respond(_ai(score=80, visa=False))
    _stats, job = _run(db, profile, job)
    assert job.status == "shortlisted"


def test_freelance_gig_is_shortlisted_even_below_threshold(db, setup, fake_ai):
    profile, job = setup(threshold=70)
    fake_ai.respond(_ai(score=10, freelance=True))
    _stats, job = _run(db, profile, job)
    assert job.status == "shortlisted"
    assert job.is_small_task_or_freelance is True


def test_visa_rule_wins_over_freelance_flag(db, setup, fake_ai):
    profile, job = setup(category="saudi")
    fake_ai.respond(_ai(score=95, freelance=True, visa=False))
    _stats, job = _run(db, profile, job)
    assert job.status == "rejected"


# --- Malformed AI output ------------------------------------------------------
@pytest.mark.parametrize("bad_score", ["high", None, [], {}, "85.5"])
def test_non_numeric_score_becomes_zero_and_rejects(db, setup, fake_ai, bad_score):
    profile, job = setup()
    fake_ai.respond(_ai(score=bad_score))
    stats, job = _run(db, profile, job)
    assert job.match_score == 0
    assert job.status == "rejected"
    assert stats["errors"] == []


def test_missing_keys_default_safely(db, setup, fake_ai):
    profile, job = setup()
    fake_ai.respond({})
    _stats, job = _run(db, profile, job)
    assert job.match_score == 0
    assert job.status == "rejected"
    assert job.match_reasons == []


def test_json_wrapped_in_prose_and_code_fence_is_accepted(db, setup, fake_ai):
    profile, job = setup()
    fake_ai.respond('Sure! Here you go:\n```json\n{"match_score": 77, "reasons": ["Fake"]}\n```\nThanks.')
    _stats, job = _run(db, profile, job)
    assert job.match_score == 77
    assert job.status == "shortlisted"


@pytest.mark.parametrize("garbage", ["I cannot help with that.", "{not valid json", "", "}{"])
def test_unparseable_ai_output_leaves_job_new_for_retry(db, setup, fake_ai, garbage):
    profile, job = setup()
    fake_ai.respond(garbage)
    stats, job = _run(db, profile, job)
    assert job.status == "new"
    assert job.match_score is None
    assert stats["evaluated"] == 0
    assert stats["remaining_new"] == 1
    assert len(stats["errors"]) == 1


def test_ai_unavailable_leaves_job_new_and_reports_error(db, setup):
    # No fake_ai: the autouse guard makes every provider call fail.
    profile, job = setup()
    stats, job = _run(db, profile, job)
    assert job.status == "new"
    assert stats["remaining_new"] == 1
    assert len(stats["errors"]) == 1


@pytest.mark.parametrize("category", ["saudi", "other_intl"])
@pytest.mark.parametrize("value", ["false", "False", "no", "0", "", "maybe", "unknown"])
def test_string_false_visa_flag_still_auto_rejects(db, setup, fake_ai, category, value):
    """Weaker local models sometimes emit JSON strings instead of booleans.
    "false" must not be read as truthy and bypass the visa auto-reject.
    Unrecognised strings ("maybe", "") count as False on purpose: fail safe,
    a job with no clear visa signal is auto-rejected."""
    profile, job = setup(category=category)
    fake_ai.respond(_ai(score=95, visa=value))
    _stats, job = _run(db, profile, job)
    assert job.visa_sponsorship_likely is False
    assert job.status == "rejected"


@pytest.mark.parametrize("value", ["false", "False", "no", "0", "", "maybe", "unknown"])
def test_string_false_freelance_flag_does_not_force_shortlist(db, setup, fake_ai, value):
    profile, job = setup(threshold=70)
    fake_ai.respond(_ai(score=10, freelance=value))
    _stats, job = _run(db, profile, job)
    assert job.is_small_task_or_freelance is False
    assert job.status == "rejected"


@pytest.mark.parametrize("value", ["true", "True", "yes", "1", " TRUE "])
def test_string_true_flags_are_honoured(db, setup, fake_ai, value):
    profile, job = setup(category="saudi")
    fake_ai.respond(_ai(score=80, visa=value))
    _stats, job = _run(db, profile, job)
    assert job.visa_sponsorship_likely is True
    assert job.status == "shortlisted"


def test_reasons_given_as_a_single_string_are_not_split_into_characters(db, setup, fake_ai):
    profile, job = setup()
    fake_ai.respond(_ai(score=80, reasons="Fake strong Python overlap", red_flags="Fake flag"))
    _stats, job = _run(db, profile, job)
    assert job.match_reasons == ["Fake strong Python overlap"]
    assert job.red_flags == ["Fake flag"]


# --- Run-level behaviour --------------------------------------------------------
def test_only_new_jobs_of_this_profile_are_evaluated_and_run_is_bounded(
    db, make_user, make_profile, make_job, fake_ai
):
    user = make_user("fake-run-user")
    other_user = make_user("fake-other-user")
    profile = make_profile(user, settings={"max_matches_per_run": 2})
    other_profile = make_profile(other_user)
    new_jobs = [make_job(profile, f"Fake new {i}", status="new", match_score=None) for i in range(3)]
    already_done = make_job(profile, "Fake done", status="applied", match_score=50)
    foreign = make_job(other_profile, "Fake foreign", status="new", match_score=None)
    fake_ai.respond(_ai(score=90))

    stats = matcher.match_jobs_for_profile(db, profile)

    assert stats["evaluated"] == 2
    assert stats["remaining_new"] == 1
    db.expire_all()
    assert sorted(db.get(Job, j.id).status for j in new_jobs) == ["new", "shortlisted", "shortlisted"]
    assert db.get(Job, already_done.id).status == "applied"
    assert db.get(Job, foreign.id).status == "new"


def test_match_endpoint_runs_on_own_active_profile(client, make_user, make_profile, make_job, fake_ai):
    user = make_user("fake-endpoint-user")
    profile = make_profile(user)
    make_job(profile, status="new", match_score=None)
    fake_ai.respond(_ai(score=75))

    response = client.post("/match", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json() == {
        "profile_id": profile.id,
        "evaluated": 1,
        "shortlisted": 1,
        "rejected": 0,
        "remaining_new": 0,
        "errors": [],
    }
