# Job Apply Automation

A local, **resume-driven** job application automation tool. Upload any
resume/CV and the tool extracts the person's profile (field, skills,
keywords, seniority) and automatically searches, scores, and semi-auto
applies to matching jobs. Swap the resume and the whole tool re-targets
itself — no code changes needed per user. Everything runs on your own
machine; nothing is hosted.

## How it works

1. **Upload a resume** (PDF/DOCX) → AI extracts a job-search profile
   (field, target roles, search keywords, seniority, top skills) → you
   review/edit it → confirm. Multiple resumes = multiple named profiles;
   exactly one is "active" at a time and drives everything below.
2. **Scrape** — [JobSpy](https://github.com/speedyapply/JobSpy) searches
   LinkedIn, Indeed, Glassdoor, Google, ZipRecruiter, Bayt, Naukri and
   BDJobs across four target categories: remote (international), Karachi
   (onsite), Saudi Arabia (onsite, visa-sponsored only), and other
   international (onsite, visa-sponsored only).
3. **Match** — an AI pass scores every new job 0–100 against the active
   profile's resume, flags visa-sponsorship signals and freelance/small-task
   gigs, and auto-shortlists/rejects accordingly.
4. **Generate** — a tailored cover letter (≤250 words, no clichés) plus
   application answers per shortlisted job. Salary/notice/visa/relocation
   answers come verbatim from your Personal Info — never AI-invented.
5. **Apply** — a review-first, semi-automated Playwright flow: every field
   is shown to you and editable *before* any browser opens, the real headed
   browser highlights every field it filled in yellow, and the tool **never
   clicks Submit** — you review and submit manually, then click "Mark as
   Applied".
6. **Export** — pull everything (job details + generated cover letters/
   answers + your contact info) into an Excel workbook, e.g. to hand off to
   a client whose resume you processed so they can apply themselves.
7. **Multi-user** — an admin creates a login (phone + generated password) for
   each person; everyone's profiles/jobs/applications are private to their
   own account. No self-signup.
8. **Quick Gigs** — a separate list of small remote/freelance tasks (data
   entry, virtual assistant, writing, tutoring, …) scraped with JobSpy for a
   set of countries plus a global pass. Not matched against the resume;
   senior-level and clearly onsite postings are skipped. Kept apart from the
   main Jobs list, with its own CSV export and bulk delete.
9. **LinkedIn feed leads** — searches LinkedIn *posts* (not the Jobs section)
   for informal hiring posts using a logged-in browser session, saves the
   ones that look like hiring posts as leads (with any email address found
   in the post), and drafts a short outreach email per lead with AI. The
   draft downloads as a `.eml` file with your resume attached that opens in
   your own mail client; nothing is ever sent by the tool. See
   [LinkedIn feed scraper — read before using](#linkedin-feed-scraper--read-before-using).
10. **GitHub projects** — pulls your public GitHub repositories (from the
    GitHub URL in Personal Info, via GitHub's public API, no login) and adds
    them as context for matching, cover letters and lead emails.
11. **Housekeeping** — after every scrape, up to 30 older listings are
    re-checked and removed when the site clearly says they are gone (HTTP
    404/410 or a known "no longer available" message). Applied jobs are never
    removed. Jobs can be searched across several Pakistani cities and
    international countries, filtered by the place searched, sorted by
    posting date, and bulk-deleted.

See [Build phases](#build-phases) below for what's implemented today.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router) + Tailwind CSS — `localhost:3001` |
| Backend | FastAPI (Python) — `localhost:8000`, docs at `/docs` |
| Database | SQLite via SQLAlchemy (`backend/data/jobs.db`) |
| Job scraping | [JobSpy](https://github.com/speedyapply/JobSpy) |
| Browser automation | Playwright (Python), headed, persistent profile — Phase 4 |
| Scheduler | APScheduler, embedded in the FastAPI process |
| AI | Anthropic API (preferred) → local Ollama (fallback) → heuristic keyword extraction (last resort, resume upload never hard-fails) |

## Prerequisites

- **Windows** (these instructions are Windows/PowerShell-specific; the app
  itself is plain Python + Node so it will run on macOS/Linux with the
  obvious shell-syntax changes)
- **Python 3.11+** on PATH (tested on 3.13)
- **Node.js 18+** on PATH (tested on Node 22)
- One AI option:
  - an [Anthropic API key](https://console.anthropic.com) (separate
    product/billing from a claude.ai Pro subscription — Pro does **not**
    include API credit), **or**
  - [Ollama](https://ollama.com/download/windows) installed locally (free),
    **or** neither — the app still works with a basic heuristic fallback

## Setup (first time)

### 1. Clone and enter the repo

```powershell
git clone <this-repo-url>
cd job-apply
```

### 2. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# JobSpy pins numpy==1.26.3, which has no prebuilt wheel for Python 3.13.
# Install its other dependencies with modern versions first, then JobSpy
# itself with --no-deps so it doesn't try to force the old numpy pin:
.venv\Scripts\pip install numpy pandas "beautifulsoup4>=4.12" "markdownify>=0.13.1" "pydantic>=2.3" regex requests tls-client
.venv\Scripts\pip install --no-deps python-jobspy

.venv\Scripts\playwright install chromium   # needed from Phase 4 (applier)
copy .env.example .env
```

Edit `backend\.env` and choose **one** AI path:

- Paste your key into `ANTHROPIC_API_KEY=...`, **or**
- Leave it empty and install Ollama, then pull a model:
  ```powershell
  ollama pull llama3.2
  ```
  Ollama serves on `localhost:11434` automatically once installed — no
  further config needed. `llama3.2` (~2GB) is the default in `.env.example`;
  it's noticeably faster to pull and run than the larger `llama3` (~4.7GB)
  while still handling resume parsing / job matching / cover letters fine.

> **Slow or flaky connection?** Large model pulls (`ollama pull ...`) can
> drop partway through on an unstable connection — Ollama resumes from
> where it left off, so just re-run the same `ollama pull` command again
> if it fails. It may take 2–3 attempts on a bad connection.

### 3. Frontend

```powershell
cd frontend
npm install
```

### 4. Run both servers (two terminals, both from the repo root)

Terminal 1 — backend:
```powershell
cd backend
.venv\Scripts\uvicorn app.main:app --port 8000
```

Terminal 2 — frontend:
```powershell
cd frontend
npm run dev
```

Open **http://localhost:3001** (`npm run dev` uses port 3001). The backend must be running for the
dashboard to load any data; API docs/Swagger UI are at
**http://localhost:8000/docs**.

### 5. First login

On its very first startup, the backend creates an admin account automatically
and logs the credentials to its console (and `backend/logs/app.log`):

```
Created first admin account (no users existed yet):
  phone:    admin
  password: <randomly generated>
```

Use `ADMIN_PHONE`/`ADMIN_PASSWORD` in `backend\.env` to set these explicitly
instead of a random password, if you'd rather choose them upfront (only takes
effect on that very first run, before any user exists). Log in with these at
`http://localhost:3001/login`, then create accounts for other people from the
**Admin** page (sidebar, admin-only) — it generates a password for each new
user that you share with them once; there's no self-signup.

### 6. First-time job board logins (needed for the applier)

The applier opens a **persistent** Chromium profile (stored in
`backend/browser_profile/`), so logins survive between sessions. Before your
first application run, you'll need to log in to LinkedIn/Indeed manually
once in that opened browser window; future sessions reuse those logins.

## Running tests

The backend tests run offline: a temporary SQLite database, fake AI
responses, no scraping and no browser. After the backend setup above:

```powershell
cd backend
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## Using the tool

0. **Log in** (`/login`) with an admin-issued phone + password. Everything
   below is scoped to your own account — your profiles, jobs, and
   applications are private to you.
1. **Profiles page** → upload a resume (PDF/DOCX). The AI extracts a profile
   (field, roles, keywords, seniority, skills, summary).
2. Review the extracted fields — add/remove keywords as chips, edit anything
   — then **Save profile** to confirm it. AI suggests, you confirm; nothing
   downstream runs off an unconfirmed profile.
3. Fill in **Personal Info** (salary expectations in PKR/USD, notice period,
   visa/relocation, remote preference, etc.) — used later to fill
   application forms.
4. Set a profile **Active** (the first profile you ever upload becomes active
   automatically). All scraping/matching/applying uses whichever profile is
   active *for your account*. Upload more resumes to create more profiles —
   useful for different job fields, or (if you're processing someone else's
   resume as a service) give them their own login instead so their data
   stays separate from yours.
5. **Settings page** → per-profile target categories on/off + locations,
   match threshold, scrape schedule (+ daily auto-scrape toggle), daily
   apply limit, scrape/match tuning.
7. **Jobs page** → **Run scraper now** to pull fresh postings for the active
   profile, then review/filter/search the results table (search matches
   title or company; filters for status/category; visa column; salary
   column shows what each posting revealed, blank is normal — not every
   listing shows pay). Matching runs automatically right after every scrape
   (and can be re-triggered manually via `POST /match` to work through a
   backlog).
8. **Job detail page** → **Generate** a cover letter + answers once a job is
   shortlisted, edit them inline, then **Start application** → review every
   field on the pre-fill screen (fully editable) → **Confirm & Open
   Browser**. A real Chromium window opens with your fields filled and
   highlighted yellow — review it, submit the form yourself, then click
   **Mark as Applied** back in the dashboard.
9. **Applied page** → history of everything you've marked applied, with an
   expandable data-snapshot viewer showing exactly which fields were
   auto-filled vs. left for you at the time.
10. **Export to Excel** (Jobs page) → downloads a workbook with a Candidate
    Info sheet (your contact/salary/visa info) and a Jobs sheet (every job's
    details + generated cover letter/answers) — enough for someone else to
    go apply without needing dashboard access.
11. **Admin page** (admin accounts only) → create/reset-password/delete user
    accounts.
12. **Quick Gigs page** → **Run scraper now**, filter by country, export to
    CSV, or delete all gigs (applied gigs are always kept from this button;
    `DELETE /gigs?include_applied=true` removes them too). Countries are set
    on the Settings page.
13. **LinkedIn page** → **Scrape LinkedIn now** (opens a browser window; see
    the note below), review leads, **Draft email**, download the `.eml`,
    send it yourself, then mark the lead *sent* or *skipped*.
14. **Profiles page** → **Sync GitHub projects** to refresh your public projects.

### LinkedIn feed scraper — read before using

- It drives a real Chromium window with **your own logged-in LinkedIn
  session**, kept in its own browser profile (`backend/browser_profile_linkedin/`,
  gitignored). On the first run the window opens logged out; log in once
  by hand. The tool never stores your LinkedIn password.
- It is meant for **personal use** at low volume. LinkedIn's User Agreement
  prohibits scraping and automated access, and LinkedIn may restrict or
  ban accounts it detects doing this. Use it at your own risk; a secondary
  account is safer than your main one.
- Saved leads contain **other people's data** (their name, post text and any
  email address in the post). Keep only what you need: skip or delete leads
  you will not use. Leads are deleted with their profile or user, and leads
  whose post was deleted on LinkedIn are removed on a later scrape.
- `LINKEDIN_DEBUG_CAPTURE=1` saves a screenshot and the HTML of the first
  search page per scrape to `backend/logs/linkedin_debug/` for selector
  debugging. It is off by default; delete those files when you are done.
- The browser profile is shared by every account on this installation, so
  any user who runs the scrape uses whichever LinkedIn account is logged in
  there.

## Configuration reference (`backend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(empty)* | If set, used for all AI calls (resume analysis uses the "smart" model; job matching uses the "fast" model) |
| `ANTHROPIC_MODEL_SMART` | `claude-sonnet-5` | Used for resume analysis & cover letters |
| `ANTHROPIC_MODEL_FAST` | `claude-haiku-4-5-20251001` | Used for bulk job matching |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama server |
| `OLLAMA_MODEL` | `llama3.2` | Local model to use when no Anthropic key is set |
| `MATCH_THRESHOLD` | `70` | Default match-score cutoff for auto-shortlisting (per-profile override in settings) |
| `DAILY_APPLY_LIMIT` | `20` | Default max applications/day |
| `SCRAPE_HOUR` / `SCRAPE_MINUTE` | `9` / `0` | Default daily auto-scrape time |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | CORS allow-origin |
| `JWT_SECRET_KEY` | *(auto-generated)* | Signs login tokens; generated + persisted to `.env` on first run if unset |
| `JWT_EXPIRES_HOURS` | `168` (7 days) | How long a login session lasts before re-login is required |
| `ADMIN_PHONE` / `ADMIN_PASSWORD` | *(random if unset)* | Only used to bootstrap the very first admin account |
| `LINKEDIN_DEBUG_CAPTURE` | *(off)* | `1` saves LinkedIn search-page screenshots/HTML to `logs/linkedin_debug/` for selector debugging |

Applier safety rails (not configurable via `.env` — hardcoded on purpose):
minimum 2 minutes between applications, exactly one browser session at a
time. The daily limit above **is** configurable per profile.

Per-profile settings (search keyword cap, target categories on/off, target
locations, match threshold, scrape schedule, daily apply limit, auto-submit
flag) live in each profile's `settings` JSON and are editable per profile —
see `backend/app/schemas.py::ProfileSettings`.

## Project layout

```
backend/
  app/
    main.py            FastAPI app, CORS, startup/shutdown, global error handler
    config.py           paths, env vars, defaults, JWT secret persistence
    auth.py              password hashing, JWT issue/verify, admin bootstrap
    database.py / models.py / schemas.py
    scheduler.py         multi-user daily auto-scrape (per-profile schedules)
    ai/                  client.py (Anthropic→Ollama fallback), prompts.py
    services/
      resume_parser.py   PDF/DOCX text extraction + AI profile analysis
      scraper.py         JobSpy-backed scraping, per-category site selection, dedupe
      matcher.py         AI job scoring, visa auto-reject, shortlisting
      generator.py       cover letter + application answers (AI + deterministic)
      applier.py         Playwright semi-auto applier: field matching, safety rails
      exporter.py         Excel workbook export (openpyxl)
      gig_scraper.py     Quick Gigs: generic remote small tasks, onsite/senior filtering
      linkedin_scraper.py LinkedIn feed-post leads via a logged-in browser session
      email_drafter.py   AI outreach email for a lead + .eml packaging
      github_enricher.py public GitHub repos as matching/cover-letter context
      liveness.py        removes listings that are confirmed expired (public URLs only)
      profile_cleanup.py deletes a profile's rows and files (used by profile and user deletion)
    routes/              auth.py, admin.py, profiles.py, jobs.py, gigs.py, apply.py, linkedin.py
  config/profiles/{id}/  resume + profile.json + personal_info.json per profile (gitignored — contains PII)
  applications/           generated cover letters & answers per application (gitignored)
  data/jobs.db            SQLite database (gitignored)
  logs/app.log            rotating log file, also mirrored to the `logs` DB table (gitignored)
  browser_profile/        persistent Playwright/Chromium profile for the applier (gitignored — holds saved logins)
  browser_profile_linkedin/ separate profile for the LinkedIn feed scraper (gitignored — holds saved logins)
frontend/
  app/                    Next.js App Router pages (/, /login, /admin, /profiles, /jobs, /jobs/[id], /gigs, /linkedin, /applied, /settings)
  components/             AppShell, Sidebar, Card/Badge/Button/ChipEditor/Alert primitives
  lib/api.ts              typed fetch client (attaches auth token, redirects to /login on 401)
  lib/auth-context.tsx    current-user React context
```

`backend/config/profiles/`, `backend/data/`, `backend/logs/`,
`backend/applications/`, `backend/browser_profile/` and
`backend/browser_profile_linkedin/` are all gitignored
— they hold your actual resume, personal contact info, scraped job data, and
browser login sessions, none of which belong in version control even in a
private repo.

## API reference (current)

Full interactive docs always at `http://localhost:8000/docs`. Every endpoint
below except `/auth/login` and `/health` requires `Authorization: Bearer
<token>` and is scoped to the logged-in user's own data.

| Method & path | Purpose |
|---|---|
| `POST /auth/login` | Phone + password → JWT + user info |
| `GET /auth/me` | Current user info |
| `GET /admin/users` / `POST ...` | (admin) List / create users (create generates a password, shown once) |
| `POST /admin/users/{id}/reset-password` | (admin) Regenerate a user's password |
| `DELETE /admin/users/{id}` | (admin) Delete a user and all their data: profiles, jobs, generated applications and files |
| `GET /stats` | Dashboard numbers: scraped today, shortlisted, applied today/this week, by-category |
| `POST /profiles/upload` | Upload a resume, get back an AI-extracted draft profile |
| `GET /profiles` / `GET /profiles/active` / `GET /profiles/{id}` | List / get profiles |
| `PUT /profiles/{id}` | Save edited profile fields and/or settings (confirms the profile) |
| `POST /profiles/{id}/activate` | Make a profile the active one |
| `POST /profiles/{id}/reanalyze` | Re-run AI extraction on the stored resume text |
| `DELETE /profiles/{id}` | Delete a profile with its jobs, generated applications, LinkedIn leads and files |
| `POST /profiles/{id}/sync-github` | Fetch public GitHub repos from the profile's GitHub URL |
| `GET /profiles/{id}/personal-info` / `PUT ...` | Contact/salary/visa info used to fill forms |
| `POST /scrape` | Scrape jobs for the active profile, then auto-run matching and the expired-listing cleanup |
| `GET /jobs` | List jobs, excluding Quick Gigs unless `target_category=gigs` (filters: `status`, `target_category`, `search_location`, `min_score`, `source_site`, `is_small_task_or_freelance`, `search`; paginated via `limit`/`offset`; newest posting first) |
| `GET /jobs-count` | Count for the current filters (pagination) |
| `GET /jobs-locations` | Distinct searched cities/countries, for the location filter |
| `DELETE /jobs` | Delete the profile's jobs (not gigs); applied jobs kept unless `include_applied=true` |
| `POST /gigs/scrape` | Scrape Quick Gigs for the active profile |
| `GET /gigs` / `GET /gigs-count` / `GET /gigs-locations` | List / count / searched countries of Quick Gigs |
| `DELETE /gigs` | Delete the profile's gigs; applied ones kept unless `include_applied=true` |
| `GET /export/gigs.csv` | CSV export of Quick Gigs |
| `POST /linkedin/scrape` | Search LinkedIn posts in a logged-in browser and save hiring-post leads |
| `GET /linkedin/leads` / `GET /linkedin/leads-count` | List / count leads of the active profile |
| `POST /linkedin/leads/{id}/draft` | AI-draft an outreach email for a lead |
| `GET /linkedin/leads/{id}/email.eml` | Download the draft as a `.eml` with the resume attached (never sent) |
| `PATCH /linkedin/leads/{id}/status` | Mark a lead `sent` / `skipped` etc. |
| `PATCH /jobs/{id}/status` | Manually change a job's status (e.g. skip) |
| `POST /match` | Manually (re-)run the AI matcher over the active profile's backlog of "new" jobs |
| `POST /jobs/{id}/generate` | Generate cover letter + answers for a shortlisted job |
| `GET /jobs/{id}/application` / `PUT ...` | Fetch / edit the generated cover letter + answers |
| `GET /apply/{id}/preview` | Step 1: field-by-field pre-fill review, before any browser opens |
| `POST /apply/{id}/confirm` | Step 2: opens the real browser with the (possibly edited) fields, fills + highlights, never submits |
| `POST /jobs/{id}/mark-applied` | Step 3: you submitted manually — records `applied_at` + a full data snapshot |
| `GET /apply/status` | Browser-busy flag + today's application count vs. limit |
| `GET /export/jobs.xlsx` | Excel export: candidate info + every job's details/cover letter/answers (filters: `status`, `target_category`) |
| `GET /health` | Backend + AI provider status |

## Troubleshooting

- **"No AI provider available" warning on upload** — neither
  `ANTHROPIC_API_KEY` nor a running Ollama server was found; the app fell
  back to basic keyword extraction. Fix your `.env`/Ollama setup, then use
  the **Re-analyze** button on the Profiles page.
- **`ollama pull` fails partway through** — resume it by re-running the
  exact same `ollama pull <model>` command; Ollama resumes the download.
  On a slow/unstable connection this can take 2–3 attempts.
- **Glassdoor errors during scraping** — Glassdoor doesn't support every
  country (e.g. Pakistan, Saudi Arabia, UAE have no Glassdoor domain in
  JobSpy's country table); the scraper already excludes Glassdoor for
  categories where it's unsupported, so this shouldn't surface in normal
  use. If you see other single-site scrape errors in the `/scrape` response,
  that's expected occasionally (rate limits, transient site issues) — the
  scraper isolates per-site failures so one bad site never loses the other
  sites' results for that keyword.
- **A profile you deleted still shows old jobs** — shouldn't happen;
  deleting a profile cascades to delete its jobs and its generated
  applications. If you're on an older checkout, pull latest.
- **New columns after pulling an update** — the backend auto-migrates
  (`ensure_columns()` in `database.py`) by adding any missing columns to
  existing SQLite tables on startup, without touching your existing data.
  No manual migration step needed.
- **Blank "Salary" column** — normal; not every job posting reveals pay.
  A blank salary is not an error, just a listing that didn't disclose it.
- **Forgot the admin password** — it's only shown once, at first startup, in
  the console/log. If lost, stop the backend, delete **all** rows of the
  `users` table in `backend/data/jobs.db` (a new admin is only bootstrapped
  when no users exist), or just delete the whole DB file if you don't mind
  losing scraped data, and restart — a fresh admin account will be
  bootstrapped and its credentials logged again. Everyone has to log in
  again afterwards. Note: deleting only the `users` rows keeps every
  profile with its old owner id. The new admin gets id 1 and so sees the
  old id-1 account's data, and accounts you create afterwards get ids 2,
  3, … and see the data of the old accounts with those ids — recreate them
  in the same order, or delete the whole DB file instead.
- **Logged out unexpectedly** — login sessions last `JWT_EXPIRES_HOURS`
  (default 7 days); just log in again. If it happens immediately after every
  login, check that `JWT_SECRET_KEY` in `.env` isn't being wiped/regenerated
  somehow (e.g. `.env` not persisting between runs). Sessions from before
  the update that added the token issue time are rejected once; log in
  again.

## Build phases

- [x] **Phase 0** — resume upload → AI profile extraction → review/edit → multiple profiles → personal info
- [x] **Phase 1** — JobSpy scraper (8 sites, 4 target categories) + jobs DB + daily scheduler
- [x] **Phase 2** — AI job matcher (0–100 score, visa-sponsorship detection & auto-reject, freelance/small-task flag, auto-shortlist)
- [x] **Phase 3** — cover letter & application-answers generator
- [x] **Phase 4** — semi-auto applier (Playwright, review-first, never auto-submits) + Excel export
- [x] **Phase 5** — full dashboard (real stats, scheduler toggle, settings UI, applied history + snapshot viewer, visa badges/search on Jobs) + multi-user accounts (admin-created logins, per-user data isolation)
- [x] **Phase 6** — Quick Gigs, LinkedIn feed-post leads + email drafts, GitHub project enrichment, expired-listing cleanup, multi-city/country search, bulk delete

## Static demo (frontend only)

Building the frontend with `NEXT_PUBLIC_DEMO_MODE=true` produces a public,
backend-free demo: every API call is answered in the browser from synthetic
sample data (`frontend/lib/demo/`), sign-in is a one-click "Enter demo", and
scraping, AI generation, applying, saving and deleting show a "Disabled in the
demo" message. Quick Gigs CSV export runs client-side; the Excel export needs
the backend and is disabled. Without the variable the app behaves as before.

```bash
cd frontend
NEXT_PUBLIC_DEMO_MODE=true npm run build && npx next start
```

On Vercel: set the project's root directory to `frontend` and add the
environment variable `NEXT_PUBLIC_DEMO_MODE=true` (it is read at build time).

## Future: deploying beyond your own machine

This project is designed **local-first on purpose** — Phase 4's applier
drives a real, visible Chromium window on your machine so you can eyeball
every field before submitting, and it reuses your own logged-in browser
sessions. That design doesn't translate directly to a hosted/cloud
deployment. If you outgrow "runs on my laptop" later, here's what would
actually need to change — this is a roadmap, not something implemented today:

- **Split state out of SQLite** — fine for one local user; a shared/cloud
  deployment would want Postgres (RDS/Cloud SQL/Neon/Supabase) so multiple
  processes can hit the same DB safely.
- **Containerize the backend** — a `Dockerfile` for the FastAPI app (Python
  + Playwright's browser binaries are the main extra weight) and a separate
  one for the Next.js frontend (or deploy the frontend to Vercel and only
  containerize the backend).
- **Secrets management** — move `.env` contents (Anthropic key, etc.) into
  the hosting platform's secret store (AWS Secrets Manager, Fly.io secrets,
  Vercel/Render env vars) instead of a plain file.
- **Rethink Phase 4 for headless** — the whole point of the current design
  is a human watching a real browser before submitting. A cloud deployment
  either needs a different UX (e.g. a remote-desktop/VNC view into a headed
  container so you can still watch it, which products like
  Browserbase/Steel.dev exist for) or accepting headless automation with a
  stricter, more conservative review step *before* the browser ever runs
  (which the review screen already does) plus recorded video/screenshots of
  the session as an audit trail, since you can't watch a headless browser
  live the way you can a local headed one.
- **Persistent login sessions** — the local Playwright persistent profile
  (`backend/browser_profile/`) that keeps you logged into LinkedIn/Indeed
  doesn't cleanly follow you to a fresh cloud container; you'd need a
  strategy for persisting/mounting that profile directory (a volume) or
  re-authenticating per session.
- **Scheduler → real job queue** — APScheduler-in-process works fine for one
  instance; a multi-instance cloud deployment would want a real queue
  (Celery/RQ + Redis, or a managed cron like GitHub Actions/cloud scheduler
  hitting an endpoint) so scrape/match jobs don't double-run across
  replicas.
- **Auth is already in place, but tuned for local use** — multi-user
  accounts (admin-created, JWT bearer tokens, per-user data isolation)
  exist now, so the missing piece for a real hosted deployment isn't
  "add login" — it's hardening what's there: shorter token lifetimes with
  refresh, rate-limiting login attempts, HTTPS-only cookie storage instead
  of `localStorage` (to reduce XSS token-theft risk), and self-service
  password reset (currently only an admin can reset a password).

None of the above is required to use the tool today — it's here so that if
"deploy this to the cloud" becomes a real ask later, there's a concrete list
of what that entails instead of assuming it's a drop-in `docker push` away.
