"""LinkedIn feed-post leads: route auth and per-user isolation, lead parsing,
the AI email drafter and the .eml download. The browser scraper itself is
never run; its output is faked."""
import email
from email import policy

import pytest

from app.models import LinkedInLead
from app.services import email_drafter, linkedin_scraper
from conftest import auth_headers

FAKE_POST = (
    "Fake Poster Name\n"
    "We are hiring a Python developer! Send your CV to fake.recruiter@example.invalid\n"
    "FAKE TEST POST - NOT REAL"
)


@pytest.fixture
def make_lead(db):
    def _make(
        profile,
        *,
        post_url="https://www.linkedin.com/feed/update/urn:li:activity:1/",
        detected_email="fake.recruiter@example.invalid",
        **fields,
    ) -> LinkedInLead:
        lead = LinkedInLead(
            profile_id=profile.id,
            post_url=post_url,
            author_name="Fake Poster",
            post_text=FAKE_POST,
            detected_email=detected_email,
            **fields,
        )
        lead.matched_keywords = ["python developer"]
        db.add(lead)
        db.commit()
        db.refresh(lead)
        return lead

    return _make


@pytest.fixture
def two_users(make_user, make_profile, make_lead):
    a = make_user("fake-li-a")
    b = make_user("fake-li-b")
    a_profile = make_profile(a, "Fake LI A")
    b_profile = make_profile(b, "Fake LI B")
    a_lead = make_lead(a_profile, email_subject="Fake A subject", email_body="Fake A body", status="drafted")
    b_lead = make_lead(b_profile, post_url="https://www.linkedin.com/feed/update/urn:li:activity:2/")
    return {"a": a, "b": b, "a_profile": a_profile, "a_lead": a_lead, "b_lead": b_lead}


# --- Auth ---------------------------------------------------------------------------
LINKEDIN_ROUTES = [
    ("POST", "/linkedin/scrape", None),
    ("GET", "/linkedin/leads", None),
    ("GET", "/linkedin/leads-count", None),
    ("POST", "/linkedin/leads/1/draft", None),
    ("GET", "/linkedin/leads/1/email.eml", None),
    ("PATCH", "/linkedin/leads/1/status", {"status": "skipped"}),
]


@pytest.mark.parametrize("method,path,body", LINKEDIN_ROUTES)
def test_linkedin_routes_require_a_token(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401
    bad = {"Authorization": "Bearer fake.invalid.token"}
    assert client.request(method, path, json=body, headers=bad).status_code == 401


# --- Isolation ------------------------------------------------------------------------
@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", "/linkedin/leads/{lid}/draft", None),
        ("GET", "/linkedin/leads/{lid}/email.eml", None),
        ("PATCH", "/linkedin/leads/{lid}/status", {"status": "skipped"}),
    ],
)
def test_cannot_touch_another_users_lead(client, db, two_users, fake_ai, method, path, body):
    lead_id = two_users["a_lead"].id
    fake_ai.respond({"subject": "Hijack", "body": "Hijack"})

    response = client.request(method, path.format(lid=lead_id), json=body, headers=auth_headers(two_users["b"]))

    assert response.status_code == 404
    assert response.json()["detail"] == f"Lead {lead_id} not found"
    assert fake_ai.calls == []
    db.expire_all()
    lead = db.get(LinkedInLead, lead_id)
    assert (lead.status, lead.email_subject) == ("drafted", "Fake A subject")


@pytest.mark.parametrize("path", ["/linkedin/leads?profile_id={pid}", "/linkedin/leads-count?profile_id={pid}"])
def test_cannot_list_another_users_leads(client, two_users, path):
    pid = two_users["a_profile"].id
    response = client.get(path.format(pid=pid), headers=auth_headers(two_users["b"]))
    assert response.status_code == 404


def test_lead_list_and_count_are_scoped_to_own_active_profile(client, two_users):
    headers = auth_headers(two_users["b"])
    leads = client.get("/linkedin/leads", headers=headers).json()
    assert [lead["id"] for lead in leads] == [two_users["b_lead"].id]
    assert client.get("/linkedin/leads-count", headers=headers).json() == {"count": 1}


def test_owner_can_update_own_lead_status(client, two_users):
    lead_id = two_users["a_lead"].id
    response = client.patch(
        f"/linkedin/leads/{lead_id}/status", json={"status": "sent"}, headers=auth_headers(two_users["a"])
    )
    assert response.status_code == 200
    assert response.json()["status"] == "sent"


def test_scrape_requires_a_confirmed_active_profile(client, make_user, make_profile):
    user = make_user("fake-li-draft")
    make_profile(user, status="draft")
    # The autouse guard would fail the request if the browser scraper ran.
    assert client.post("/linkedin/scrape", headers=auth_headers(user)).status_code == 422


def test_scrape_route_saves_only_hiring_posts_for_own_profile(client, db, make_user, make_profile, monkeypatch):
    user = make_user("fake-li-scraper")
    profile = make_profile(user)
    seen_existing = []

    def fake_scrape(profile_arg, existing_urls):
        seen_existing.append((profile_arg.id, list(existing_urls)))
        return {
            "posts": [
                {"post_url": "https://www.linkedin.com/feed/update/urn:li:activity:10/", "author_name": "Fake",
                 "post_text": FAKE_POST, "matched_keyword": "python"},
                {"post_url": "https://www.linkedin.com/feed/update/urn:li:activity:11/", "author_name": "Fake",
                 "post_text": "FAKE holiday photos, nothing to see", "matched_keyword": "python"},
            ],
            "deleted_urls": [],
            "errors": [],
        }

    monkeypatch.setattr(linkedin_scraper, "scrape_posts_for_profile", fake_scrape)
    response = client.post("/linkedin/scrape", headers=auth_headers(user))

    assert response.status_code == 200, response.text
    assert response.json()["new_leads"] == 1
    assert response.json()["with_email"] == 1
    assert seen_existing == [(profile.id, [])]
    lead = db.query(LinkedInLead).one()
    assert lead.profile_id == profile.id
    assert lead.detected_email == "fake.recruiter@example.invalid"


def test_scrape_route_maps_busy_browser_to_429(client, make_user, make_profile, monkeypatch):
    user = make_user("fake-li-busy")
    make_profile(user)

    def busy(*args, **kwargs):
        raise RuntimeError("A browser session is already open")

    monkeypatch.setattr(linkedin_scraper, "scrape_posts_for_profile", busy)
    assert client.post("/linkedin/scrape", headers=auth_headers(user)).status_code == 429


# --- Lead parsing (no browser) ------------------------------------------------------------
def test_save_leads_filters_dedupes_and_extracts_email(db, make_user, make_profile):
    profile = make_profile(make_user("fake-li-parse"))
    url = "https://www.linkedin.com/feed/update/urn:li:activity:20/"
    posts = [
        {"post_url": url, "author_name": "Fake", "post_text": FAKE_POST},
        {"post_url": url, "author_name": "Fake", "post_text": FAKE_POST},  # duplicate in the same batch
        {"post_url": "u2", "author_name": "Fake", "post_text": "We're looking for a designer, DM me"},
        {"post_url": "u3", "author_name": "Fake", "post_text": "FAKE: just sharing my weekend"},
    ]

    stats = linkedin_scraper.save_leads(db, profile, posts)

    assert stats == {"posts_found": 4, "new_leads": 2, "duplicates": 1, "with_email": 1}
    emails = sorted(lead.detected_email for lead in db.query(LinkedInLead).all())
    assert emails == ["", "fake.recruiter@example.invalid"]


def test_remove_deleted_leads_only_touches_this_profile(db, make_user, make_profile, make_lead):
    mine = make_profile(make_user("fake-li-mine"))
    other = make_profile(make_user("fake-li-other"))
    url = "https://www.linkedin.com/feed/update/urn:li:activity:30/"
    make_lead(mine, post_url=url)
    other_lead = make_lead(other, post_url=url)

    assert linkedin_scraper.remove_deleted_leads(db, mine, [url]) == 1
    db.expire_all()
    assert [lead.id for lead in db.query(LinkedInLead).all()] == [other_lead.id]


def test_search_url_encodes_the_keyword():
    url = linkedin_scraper._search_url("c# & .net developer")
    assert url.startswith("https://www.linkedin.com/search/results/content/?keywords=")
    assert "#" not in url and " " not in url and "&." not in url
    assert url.endswith("keywords=c%23%20%26%20.net%20developer%20hiring")


def test_debug_page_capture_is_off_by_default():
    """Snapshots of logged-in LinkedIn pages hold other people's posts; they
    must only be written when explicitly switched on."""
    assert linkedin_scraper.DEBUG_CAPTURE is False


# --- Email drafter ----------------------------------------------------------------------
def test_draft_route_uses_ai_and_marks_drafted(client, db, make_user, make_profile, make_lead, fake_ai):
    user = make_user("fake-li-drafter")
    lead = make_lead(make_profile(user))
    fake_ai.respond({"subject": "Fake Python role", "body": "Fake body.\n\nThanks."})

    response = client.post(f"/linkedin/leads/{lead.id}/draft", headers=auth_headers(user))

    assert response.status_code == 200
    body = response.json()
    assert (body["email_subject"], body["email_body"], body["status"]) == (
        "Fake Python role",
        "Fake body.\n\nThanks.",
        "drafted",
    )
    assert "FAKE TEST POST" in fake_ai.calls[0]["user"]


def test_draft_falls_back_to_a_default_subject(make_user, make_profile, make_lead, fake_ai):
    profile = make_profile(make_user("fake-li-default"))
    fake_ai.respond({"body": "Fake body"})
    subject, body, provider = email_drafter.draft_email(make_lead(profile), profile)
    assert (subject, body, provider) == ("Application", "Fake body", "ollama")


def test_draft_without_ai_is_500_and_lead_unchanged(client, db, make_user, make_profile, make_lead):
    user = make_user("fake-li-noai")
    lead = make_lead(make_profile(user))
    assert client.post(f"/linkedin/leads/{lead.id}/draft", headers=auth_headers(user)).status_code == 500
    db.expire_all()
    assert db.get(LinkedInLead, lead.id).status == "new"


def test_ai_subject_cannot_inject_email_headers(client, make_user, make_profile, make_lead, fake_ai):
    """The subject comes from an AI that read an untrusted post. Line breaks
    in it must not add headers (e.g. Bcc) or crash the .eml download."""
    user = make_user("fake-li-inject")
    lead = make_lead(make_profile(user))
    fake_ai.respond({"subject": "Fake role\r\nBcc: attacker@example.invalid", "body": "Fake body"})
    headers = auth_headers(user)

    drafted = client.post(f"/linkedin/leads/{lead.id}/draft", headers=headers)
    assert drafted.status_code == 200
    assert "\n" not in drafted.json()["email_subject"] and "\r" not in drafted.json()["email_subject"]

    response = client.get(f"/linkedin/leads/{lead.id}/email.eml", headers=headers)
    assert response.status_code == 200
    message = email.message_from_bytes(response.content, policy=policy.default)
    assert message["Bcc"] is None
    assert message["To"] == "fake.recruiter@example.invalid"


def test_eml_download_has_recipient_subject_and_resume(client, make_user, make_profile, make_lead):
    from app import config

    user = make_user("fake-li-eml")
    profile = make_profile(user)
    (config.profile_dir(profile.id) / "resume.pdf").write_bytes(b"%PDF-FAKE")
    lead = make_lead(profile, email_subject="Fake subject", email_body="Fake body", status="drafted")

    response = client.get(f"/linkedin/leads/{lead.id}/email.eml", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("message/rfc822")
    message = email.message_from_bytes(response.content, policy=policy.default)
    assert message["Subject"] == "Fake subject"
    attachments = list(message.iter_attachments())
    assert [a.get_filename() for a in attachments] == ["resume.pdf"]
    assert attachments[0].get_content() == b"%PDF-FAKE"


@pytest.mark.parametrize(
    "fields,detail",
    [({"email_body": ""}, "Draft the email first"), ({"email_body": "x", "detected_email": ""}, "No email address")],
)
def test_eml_download_requires_draft_and_address(client, make_user, make_profile, make_lead, fields, detail):
    user = make_user("fake-li-eml-422")
    lead = make_lead(make_profile(user), **fields)
    response = client.get(f"/linkedin/leads/{lead.id}/email.eml", headers=auth_headers(user))
    assert response.status_code == 422
    assert detail in response.json()["detail"]
