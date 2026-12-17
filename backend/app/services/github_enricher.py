"""Pulls a candidate's public GitHub repos as extra matching/cover-letter
context alongside their resume — real projects often show skills a resume
undersells. Public data only, no OAuth: GitHub's public REST API allows
unauthenticated reads (60 req/hour), which is plenty for occasional syncs.
"""
import logging
import re

import httpx

logger = logging.getLogger("github_enricher")

MAX_PROJECTS = 10
REQUEST_TIMEOUT = 15
_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "job-apply-automation"}


def extract_username(github_url: str) -> str:
    """'https://github.com/m-ahsanadil/' -> 'm-ahsanadil'. Empty string if unparseable."""
    if not github_url:
        return ""
    match = re.search(r"github\.com/([A-Za-z0-9-]+)", github_url)
    return match.group(1) if match else ""


class GithubEnrichError(Exception):
    pass


def fetch_projects(github_url: str) -> list[dict]:
    """Raises GithubEnrichError with a user-facing message on failure —
    caller decides how to surface it (this never silently returns partial
    data pretending it's complete)."""
    username = extract_username(github_url)
    if not username:
        raise GithubEnrichError("Could not find a GitHub username in the profile's GitHub URL.")

    try:
        resp = httpx.get(
            f"https://api.github.com/users/{username}/repos",
            params={"sort": "updated", "per_page": 100},
            headers=_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
    except Exception as exc:
        raise GithubEnrichError(f"Could not reach GitHub: {exc}")

    if resp.status_code == 404:
        raise GithubEnrichError(f"GitHub user '{username}' not found.")
    if resp.status_code == 403:
        raise GithubEnrichError("GitHub API rate limit hit (60 unauthenticated requests per hour) — try again later.")
    if resp.status_code != 200:
        raise GithubEnrichError(f"GitHub API returned {resp.status_code}.")

    try:
        body = resp.json()
    except ValueError:
        body = None
    if not isinstance(body, list) or not all(isinstance(r, dict) for r in body):
        raise GithubEnrichError("GitHub API returned an unexpected response.")

    repos = [r for r in body if not r.get("fork") and not r.get("archived")]
    repos.sort(key=lambda r: (r.get("stargazers_count", 0), r.get("pushed_at", "")), reverse=True)

    projects = []
    for repo in repos[:MAX_PROJECTS]:
        projects.append(
            {
                "name": repo.get("name", ""),
                "description": repo.get("description") or "",
                "language": repo.get("language") or "",
                "topics": repo.get("topics") or [],
                "stars": repo.get("stargazers_count", 0),
                "url": repo.get("html_url", ""),
            }
        )
    return projects


def format_projects_for_prompt(projects: list[dict]) -> str:
    """Compact text block for AI prompts (matcher/generator). Empty string
    if no projects, so callers can conditionally include a section header."""
    if not projects:
        return ""
    lines = []
    for p in projects:
        parts = [p["name"]]
        if p.get("language"):
            parts.append(f"({p['language']})")
        if p.get("description"):
            parts.append(f"— {p['description']}")
        if p.get("topics"):
            parts.append(f"[{', '.join(p['topics'][:6])}]")
        lines.append(" ".join(parts))
    return "\n".join(f"- {line}" for line in lines)


def format_projects_section(projects: list[dict]) -> str:
    """Ready-to-embed prompt block, including header, or "" if no projects
    — lets callers drop it into a template with a bare {github_projects_section}
    placeholder without conditional logic at the call site."""
    body = format_projects_for_prompt(projects)
    if not body:
        return ""
    return f"\nCANDIDATE'S GITHUB PROJECTS:\n{body}\n"
