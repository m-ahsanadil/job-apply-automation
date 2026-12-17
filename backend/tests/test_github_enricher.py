"""GitHub project enrichment: username parsing, the single public API call
(faked here), error handling, and the profile sync route."""
import httpx
import pytest

from app.models import Profile
from app.services import github_enricher
from conftest import auth_headers


def _repo(name, stars=0, fork=False, archived=False, pushed="2026-01-01T00:00:00Z", **extra):
    return {
        "name": name,
        "description": f"Fake {name}",
        "language": "Python",
        "topics": ["fake"],
        "stargazers_count": stars,
        "pushed_at": pushed,
        "html_url": f"https://github.com/fake-user/{name}",
        "fork": fork,
        "archived": archived,
        **extra,
    }


@pytest.fixture
def github(monkeypatch):
    """Fakes httpx.get as used by github_enricher; records every request."""
    state = {"calls": [], "response": (200, [])}

    def fake_get(url, *, params=None, headers=None, timeout=None, **kwargs):
        state["calls"].append({"url": url, "params": params, "headers": dict(headers or {}), "kwargs": kwargs})
        response = state["response"]
        if isinstance(response, Exception):
            raise response
        status, body = response
        request = httpx.Request("GET", url)
        if isinstance(body, (bytes, str)):
            return httpx.Response(status, content=body, request=request)
        return httpx.Response(status, json=body, request=request)

    monkeypatch.setattr(github_enricher.httpx, "get", fake_get)
    return state


@pytest.mark.parametrize(
    "url,username",
    [
        ("https://github.com/fake-user/", "fake-user"),
        ("github.com/fake-user", "fake-user"),
        ("https://www.github.com/Fake-User-2/some-repo", "Fake-User-2"),
        ("", ""),
        ("https://gitlab.com/fake-user", ""),
        ("https://github.com/../../admin", ""),
    ],
)
def test_extract_username(url, username):
    assert github_enricher.extract_username(url) == username


def test_fetch_calls_only_the_public_github_api_without_credentials(github):
    github["response"] = (200, [_repo("one")])
    github_enricher.fetch_projects("https://github.com/fake-user")

    assert len(github["calls"]) == 1
    call = github["calls"][0]
    assert httpx.URL(call["url"]).host == "api.github.com"
    assert call["url"] == "https://api.github.com/users/fake-user/repos"
    assert not any(k.lower() in ("authorization", "cookie") for k in call["headers"])
    assert "auth" not in call["kwargs"]


def test_a_crafted_url_still_only_reaches_api_github_com(github):
    github["response"] = (200, [])
    github_enricher.fetch_projects("https://evil.example.invalid/?next=github.com/fake-user")
    assert [httpx.URL(c["url"]).host for c in github["calls"]] == ["api.github.com"]


def test_projects_skip_forks_and_archived_and_sort_by_stars(github):
    repos = [_repo("low", stars=1), _repo("fork", stars=99, fork=True), _repo("old", stars=50, archived=True)]
    repos += [_repo(f"r{i}", stars=10 + i) for i in range(12)]
    github["response"] = (200, repos)

    projects = github_enricher.fetch_projects("https://github.com/fake-user")

    assert len(projects) == github_enricher.MAX_PROJECTS
    assert [p["name"] for p in projects][:2] == ["r11", "r10"]
    assert not {"fork", "old", "low"} & {p["name"] for p in projects}
    assert projects[0] == {
        "name": "r11",
        "description": "Fake r11",
        "language": "Python",
        "topics": ["fake"],
        "stars": 21,
        "url": "https://github.com/fake-user/r11",
    }


@pytest.mark.parametrize(
    "response,message",
    [
        ((404, {"message": "Not Found"}), "not found"),
        ((403, {"message": "API rate limit exceeded"}), "rate limit"),
        ((500, {}), "returned 500"),
        (httpx.ConnectTimeout("fake timeout"), "Could not reach GitHub"),
    ],
)
def test_fetch_errors_become_user_facing_messages(github, response, message):
    github["response"] = response
    with pytest.raises(github_enricher.GithubEnrichError, match=message):
        github_enricher.fetch_projects("https://github.com/fake-user")


def test_missing_username_makes_no_request(github):
    with pytest.raises(github_enricher.GithubEnrichError):
        github_enricher.fetch_projects("")
    assert github["calls"] == []


@pytest.mark.parametrize("body", [{"message": "unexpected object"}, b"<html>not json</html>", [1, "x"]])
def test_unexpected_success_body_is_a_clean_error(github, body):
    github["response"] = (200, body)
    with pytest.raises(github_enricher.GithubEnrichError):
        github_enricher.fetch_projects("https://github.com/fake-user")


def test_format_projects_section():
    assert github_enricher.format_projects_section([]) == ""
    section = github_enricher.format_projects_section(
        [{"name": "fake-repo", "language": "Go", "description": "Fake tool", "topics": ["cli"]}]
    )
    assert section == "\nCANDIDATE'S GITHUB PROJECTS:\n- fake-repo (Go) — Fake tool [cli]\n"


# --- Sync route -------------------------------------------------------------------------
def test_sync_stores_projects_on_own_profile(client, db, make_user, make_profile, github):
    user = make_user("fake-gh-owner")
    profile = make_profile(user, personal_info={"github_url": "https://github.com/fake-user"})
    github["response"] = (200, [_repo("fake-repo", stars=3)])

    response = client.post(f"/profiles/{profile.id}/sync-github", headers=auth_headers(user))

    assert response.status_code == 200
    assert [p["name"] for p in response.json()["github_projects"]] == ["fake-repo"]
    assert response.json()["github_synced_at"] is not None
    db.expire_all()
    assert db.get(Profile, profile.id).github_projects[0]["name"] == "fake-repo"


def test_sync_of_another_users_profile_is_404_and_makes_no_request(client, make_user, make_profile, github):
    owner = make_user("fake-gh-a")
    intruder = make_user("fake-gh-b")
    profile = make_profile(owner, personal_info={"github_url": "https://github.com/fake-user"})

    response = client.post(f"/profiles/{profile.id}/sync-github", headers=auth_headers(intruder))

    assert response.status_code == 404
    assert github["calls"] == []


def test_sync_error_is_422(client, make_user, make_profile, github):
    user = make_user("fake-gh-err")
    profile = make_profile(user, personal_info={"github_url": "https://github.com/fake-user"})
    github["response"] = (403, {"message": "rate limited"})
    response = client.post(f"/profiles/{profile.id}/sync-github", headers=auth_headers(user))
    assert response.status_code == 422
    assert "rate limit" in response.json()["detail"]


def test_rate_limit_message_does_not_suggest_an_unsupported_token(github):
    """No code reads a GITHUB_TOKEN, so the message must not tell users to set one."""
    github["response"] = (403, {"message": "API rate limit exceeded"})
    with pytest.raises(github_enricher.GithubEnrichError) as excinfo:
        github_enricher.fetch_projects("https://github.com/fake-user")
    assert "GITHUB_TOKEN" not in str(excinfo.value)
