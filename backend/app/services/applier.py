"""Semi-auto Playwright applier (Phase 4).

Hard rules, matching the spec exactly:
- Never clicks Submit. Ever. Not even if `auto_submit` is set — that flag is
  reserved for a possible future phase; this module has no code path that
  submits a form.
- Never touches checkboxes/radios (e.g. "I agree to terms") — too risky to
  guess; those are always left for the human.
- Unrecognized fields are left EMPTY, never guessed at.
- One browser session at a time, enforced by a module-level lock.
"""
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import config
from ..models import Job, Profile

logger = logging.getLogger("applier")

MIN_MINUTES_BETWEEN_APPLIES = 2

# (field_key, keywords to match against label/placeholder/name/id/aria-label, element kinds)
TEXT_FIELD_MATCHERS: list[tuple[str, list[str]]] = [
    ("email", ["email", "e-mail"]),
    ("phone", ["phone", "mobile", "cell number", "contact number"]),
    ("first_name", ["first name", "given name"]),
    ("last_name", ["last name", "surname", "family name"]),
    ("linkedin_url", ["linkedin"]),
    ("github_url", ["github"]),
    ("portfolio_url", ["portfolio", "personal website", "personal site"]),
    ("city", ["city", "current location", "based in"]),
    ("notice_period", ["notice period", "availability date", "start date"]),
    ("salary_expectation", ["salary", "compensation", "pay expectation"]),
    ("why_this_company", ["why do you want to work", "why this company", "why us"]),
    ("why_this_role", ["why are you interested", "why this role", "why do you want this job"]),
    ("cover_letter", ["cover letter", "additional information", "message to hiring"]),
    # Generic "name" is last and lowest-priority — many unrelated fields
    # contain the word "name" (company name, school name, reference name).
    ("full_name", ["full name", "your name", "applicant name"]),
]

SELECT_FIELD_MATCHERS: list[tuple[str, list[str]]] = [
    ("visa_sponsorship_bool", ["visa", "sponsorship", "authorized to work", "work authorization"]),
    ("relocation_bool", ["relocate", "relocation"]),
]

_EXCLUDED_INPUT_TYPES = {"checkbox", "radio", "hidden", "submit", "button", "reset", "image"}

_session_lock = threading.Lock()
_browser_busy = False


def is_browser_busy() -> bool:
    return _browser_busy


def try_acquire_browser_lock() -> bool:
    """For other features (e.g. the LinkedIn post scraper) that also drive a
    real browser against BROWSER_PROFILE_DIR and must not run concurrently
    with an apply session — or with each other. Returns False if busy."""
    global _browser_busy
    with _session_lock:
        if _browser_busy:
            return False
        _browser_busy = True
        return True


def release_browser_lock() -> None:
    global _browser_busy
    with _session_lock:
        _browser_busy = False


def check_safety(db, profile: Profile) -> str:
    """Returns an error message if an apply attempt should be blocked, else ''."""
    if _browser_busy:
        return "A browser session is already open — finish or close it before starting another."

    settings = profile.settings
    daily_limit = settings.get("daily_apply_limit", 20)

    now = datetime.now(timezone.utc)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)

    from sqlalchemy import select

    applied_today = db.execute(
        select(Job).where(
            Job.profile_id == profile.id,
            Job.status == "applied",
            Job.applied_at.is_not(None),
            Job.applied_at >= start_of_day,
        )
    ).scalars().all()
    if len(applied_today) >= daily_limit:
        return f"Daily application limit reached ({len(applied_today)}/{daily_limit}). Try again tomorrow."

    last_applied = db.execute(
        select(Job)
        .where(Job.profile_id == profile.id, Job.status == "applied", Job.applied_at.is_not(None))
        .order_by(Job.applied_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if last_applied and last_applied.applied_at:
        applied_at = last_applied.applied_at
        if applied_at.tzinfo is None:
            applied_at = applied_at.replace(tzinfo=timezone.utc)
        elapsed = now - applied_at
        gap = timedelta(minutes=MIN_MINUTES_BETWEEN_APPLIES)
        if elapsed < gap:
            wait_s = int((gap - elapsed).total_seconds())
            return f"Please wait {wait_s}s — minimum {MIN_MINUTES_BETWEEN_APPLIES} minutes between applications."

    return ""


def build_preview_fields(profile: Profile, job: Job, application) -> dict[str, str]:
    """The editable snapshot shown on the pre-fill review screen. Currency
    rule: Karachi -> PKR, everything else -> USD (matches the generator)."""
    info = profile.personal_info
    salary_value = info.get("expected_salary_pkr" if job.target_category == "karachi" else "expected_salary_usd", "")
    salary_currency = "PKR" if job.target_category == "karachi" else "USD"

    fields = {
        "name": info.get("name", ""),
        "email": info.get("email", ""),
        "phone": info.get("phone", ""),
        "city": info.get("city", ""),
        "linkedin_url": info.get("linkedin_url", ""),
        "github_url": info.get("github_url", ""),
        "portfolio_url": info.get("portfolio_url", ""),
        "salary_expectation": salary_value,
        "salary_currency": salary_currency,
        "notice_period": info.get("notice_period", ""),
    }
    if application:
        fields["cover_letter"] = application.cover_letter
        fields["why_this_role"] = application.answers.get("why_this_role", "")
        fields["why_this_company"] = application.answers.get("why_this_company", "")
    return fields


def _signature(el) -> str:
    """Combine label/placeholder/name/id/aria-label into one lowercase string to match against."""
    try:
        return (
            el.evaluate(
                """el => {
                    const id = el.id;
                    const label = id ? document.querySelector(`label[for="${CSS.escape(id)}"]`) : el.closest('label');
                    return [
                        label ? label.innerText : '',
                        el.getAttribute('placeholder') || '',
                        el.getAttribute('name') || '',
                        el.getAttribute('id') || '',
                        el.getAttribute('aria-label') || '',
                    ].join(' ').toLowerCase();
                }"""
            )
            or ""
        )
    except Exception:
        return ""


def _highlight(el) -> None:
    try:
        el.evaluate(
            "el => { el.style.setProperty('background-color', '#fef08a', 'important'); "
            "el.style.setProperty('border', '2px solid #ca8a04', 'important'); }"
        )
    except Exception:
        pass


def _inject_banner(page) -> None:
    page.evaluate(
        """() => {
            const banner = document.createElement('div');
            banner.textContent = '⚠ Auto-filled fields are highlighted YELLOW — review every field carefully. '
                + 'This tool will NEVER submit the form for you. Review, then submit manually.';
            banner.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;'
                + 'background:#facc15;color:#111;padding:12px;font-family:system-ui,sans-serif;'
                + 'font-weight:700;text-align:center;font-size:14px;box-shadow:0 2px 8px rgba(0,0,0,.35)';
            document.documentElement.prepend(banner);
            document.body.style.marginTop = (banner.offsetHeight + 8) + 'px';
        }"""
    )


def _fill_form(page, fields: dict[str, str], profile: Profile, resume_path: Path | None) -> tuple[list[str], list[str]]:
    """Best-effort heuristic filling. Returns (filled_field_keys, unrecognized_known_keys)."""
    info = profile.personal_info
    text_values = {
        "email": fields.get("email", ""),
        "phone": fields.get("phone", ""),
        "first_name": (fields.get("name", "").split(" ", 1) or [""])[0],
        "last_name": (fields.get("name", "").split(" ", 1)[1] if " " in fields.get("name", "") else ""),
        "linkedin_url": fields.get("linkedin_url", ""),
        "github_url": fields.get("github_url", ""),
        "portfolio_url": fields.get("portfolio_url", ""),
        "city": fields.get("city", ""),
        "notice_period": fields.get("notice_period", ""),
        "salary_expectation": (
            f"{fields.get('salary_expectation', '')} {fields.get('salary_currency', '')}".strip()
            if fields.get("salary_expectation")
            else ""
        ),
        "why_this_company": fields.get("why_this_company", ""),
        "why_this_role": fields.get("why_this_role", ""),
        "cover_letter": fields.get("cover_letter", ""),
        "full_name": fields.get("name", ""),
    }

    elements = page.query_selector_all("input, textarea, select")
    usable = []
    for el in elements:
        tag = el.evaluate("el => el.tagName.toLowerCase()")
        input_type = (el.get_attribute("type") or "text").lower() if tag == "input" else tag
        if tag == "input" and input_type in _EXCLUDED_INPUT_TYPES:
            continue
        try:
            if not el.is_visible():
                continue
        except Exception:
            continue
        usable.append((el, tag, input_type, _signature(el)))

    claimed_elements: set = set()
    filled: list[str] = []

    for key, keywords in TEXT_FIELD_MATCHERS:
        value = text_values.get(key, "")
        if not value:
            continue
        match = None
        for el, tag, input_type, sig in usable:
            if id(el) in claimed_elements:
                continue
            if tag not in ("input", "textarea"):
                continue
            if any(kw in sig for kw in keywords):
                match = el
                break
        if match is not None:
            try:
                match.fill(value)
                _highlight(match)
                claimed_elements.add(id(match))
                filled.append(key)
            except Exception as exc:
                logger.warning("failed to fill field %s: %s", key, exc)

    # Yes/No selects (visa sponsorship, relocation) — filled from known booleans,
    # not guessed: we know the true answer, we're only guessing which dropdown it is.
    select_bool_values = {
        "visa_sponsorship_bool": bool(info.get("needs_visa_sponsorship")),
        "relocation_bool": bool(info.get("willing_to_relocate")),
    }
    for key, keywords in SELECT_FIELD_MATCHERS:
        match = None
        for el, tag, input_type, sig in usable:
            if id(el) in claimed_elements or tag != "select":
                continue
            if any(kw in sig for kw in keywords):
                match = el
                break
        if match is not None:
            wants_yes = select_bool_values[key]
            try:
                options = match.evaluate(
                    "el => Array.from(el.options).map(o => o.label || o.textContent)"
                )
                target = next(
                    (o for o in options if o.strip().lower() in (("yes", "y") if wants_yes else ("no", "n"))),
                    None,
                )
                if target:
                    match.select_option(label=target)
                    _highlight(match)
                    claimed_elements.add(id(match))
                    filled.append(key)
            except Exception as exc:
                logger.warning("failed to fill select %s: %s", key, exc)

    # Resume attachment: first visible file input, regardless of label wording.
    if resume_path and resume_path.exists():
        for el, tag, input_type, sig in usable:
            if tag == "input" and input_type == "file" and id(el) not in claimed_elements:
                try:
                    el.set_input_files(str(resume_path))
                    _highlight(el)
                    claimed_elements.add(id(el))
                    filled.append("resume_file")
                except Exception as exc:
                    logger.warning("failed to attach resume: %s", exc)
                break

    # A known field only counts as "unrecognized" (vs. simply not applicable)
    # if we actually had a value worth filling for it.
    known_keys = [k for k, _ in TEXT_FIELD_MATCHERS] + [k for k, _ in SELECT_FIELD_MATCHERS] + ["resume_file"]
    unrecognized = [
        k
        for k in known_keys
        if k not in filled
        and ((k == "resume_file" and resume_path) or (k in select_bool_values) or text_values.get(k))
    ]
    return filled, unrecognized


def open_review_session(
    job_url: str, fields: dict[str, str], profile: Profile, resume_path: Path | None
) -> tuple[list[str], list[str], str]:
    """Launches a headed, persistent-profile browser, fills what it can,
    highlights it, injects a review banner, and NEVER submits.

    Playwright's sync API is bound to a single thread for the lifetime of a
    given browser/page — every call on it (launch, goto, fill, wait_for_event,
    close) must happen on the same thread that started it. So the whole
    session — launch, fill, AND the long wait until the user closes the
    window — runs in one background thread. A threading.Event signals back to
    this function the moment filling is done (a few seconds), so the HTTP
    caller gets results quickly without blocking on how long the human takes
    to review and close the browser. Only that background thread holds the
    one-session-at-a-time lock, released when the window actually closes.

    Raises if the browser itself fails to launch. Returns (filled, unrecognized, warning)."""
    global _browser_busy

    profile_dir = config.BROWSER_PROFILE_DIR
    profile_dir.mkdir(parents=True, exist_ok=True)

    with _session_lock:
        _browser_busy = True

    ready = threading.Event()
    result: dict = {"filled": [], "unrecognized": [], "warning": "", "launch_error": None}

    def _run():
        global _browser_busy
        from playwright.sync_api import sync_playwright

        try:
            with sync_playwright() as p:
                try:
                    context = p.chromium.launch_persistent_context(
                        user_data_dir=str(profile_dir),
                        headless=False,
                        viewport={"width": 1280, "height": 900},
                    )
                except Exception as exc:
                    result["launch_error"] = exc
                    return  # `finally` below releases the lock; `ready` set there too

                page = context.pages[0] if context.pages else context.new_page()
                try:
                    page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(1000)  # let client-rendered forms settle
                    _inject_banner(page)
                    result["filled"], result["unrecognized"] = _fill_form(page, fields, profile, resume_path)
                except Exception as exc:
                    result["warning"] = f"Opened the browser but couldn't fully process the page: {exc}"
                    logger.warning(result["warning"])

                ready.set()  # unblock the HTTP caller now — filling is done

                try:
                    page.wait_for_event("close", timeout=0)
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass
        finally:
            with _session_lock:
                _browser_busy = False
            ready.set()  # in case launch itself failed before the earlier set()

    threading.Thread(target=_run, daemon=True).start()

    if not ready.wait(timeout=40):
        # Launch/fill is hung; don't leave the caller waiting forever.
        raise RuntimeError("Timed out waiting for the browser to open and fill the form.")
    if result["launch_error"] is not None:
        raise result["launch_error"]
    return result["filled"], result["unrecognized"], result["warning"]
