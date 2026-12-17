"""Excel export (Phase 4+): hand a client everything needed to go apply
themselves — job details, generated cover letters/answers, and their own
contact info for reference — without needing access to the dashboard.
"""
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from ..models import Application, Job, Profile

JOB_COLUMNS = [
    ("Title", 30),
    ("Company", 22),
    ("Location", 20),
    ("Category", 14),
    ("Source", 12),
    ("Status", 14),
    ("Match Score", 10),
    ("Salary (scraped)", 16),
    ("Job URL", 40),
    ("Date Posted", 14),
    ("Cover Letter", 60),
    ("Why This Role", 40),
    ("Why This Company", 40),
    ("Salary Expectation", 30),
    ("Notice Period", 30),
    ("Visa Sponsorship", 40),
    ("Relocation", 40),
]

CATEGORY_LABEL = {
    "remote_intl": "Remote (Intl)",
    "karachi": "Karachi",
    "saudi": "Saudi Arabia",
    "other_intl": "Other Intl",
}


def _header_row(ws: Worksheet, columns: list[tuple[str, int]]) -> None:
    for col_idx, (label, width) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=label)
        cell.font = Font(bold=True)
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A2"


def build_workbook(profile: Profile, jobs: list[Job], applications_by_job_id: dict[int, Application]) -> bytes:
    wb = Workbook()

    # --- Sheet 1: candidate reference info -----------------------------------
    info_ws = wb.active
    info_ws.title = "Candidate Info"
    info = profile.personal_info
    rows = [
        ("Name", info.get("name", "")),
        ("Email", info.get("email", "")),
        ("Phone", info.get("phone", "")),
        ("City", info.get("city", "")),
        ("LinkedIn", info.get("linkedin_url", "")),
        ("GitHub", info.get("github_url", "")),
        ("Portfolio", info.get("portfolio_url", "")),
        ("Notice Period", info.get("notice_period", "")),
        ("Expected Salary (PKR, Karachi jobs)", info.get("expected_salary_pkr", "")),
        ("Expected Salary (USD, remote/intl/Saudi jobs)", info.get("expected_salary_usd", "")),
        ("Needs Visa Sponsorship", "Yes" if info.get("needs_visa_sponsorship") else "No"),
        ("Willing to Relocate", "Yes" if info.get("willing_to_relocate") else "No"),
        ("Resume File", profile.resume_filename),
    ]
    info_ws.cell(row=1, column=1, value="Field").font = Font(bold=True)
    info_ws.cell(row=1, column=2, value="Value").font = Font(bold=True)
    for i, (label, value) in enumerate(rows, start=2):
        info_ws.cell(row=i, column=1, value=label)
        info_ws.cell(row=i, column=2, value=value)
    info_ws.column_dimensions["A"].width = 36
    info_ws.column_dimensions["B"].width = 50

    # --- Sheet 2: jobs + generated application content -----------------------
    jobs_ws = wb.create_sheet("Jobs")
    _header_row(jobs_ws, JOB_COLUMNS)

    for row_idx, job in enumerate(jobs, start=2):
        app = applications_by_job_id.get(job.id)
        answers = app.answers if app else {}
        values = [
            job.title,
            job.company,
            job.location,
            CATEGORY_LABEL.get(job.target_category, job.target_category),
            job.source_site,
            job.status,
            job.match_score,
            job.salary_text,
            job.job_url,
            job.date_posted.isoformat() if job.date_posted else "",
            app.cover_letter if app else "",
            answers.get("why_this_role", ""),
            answers.get("why_this_company", ""),
            answers.get("salary_expectation", ""),
            answers.get("notice_period", ""),
            answers.get("visa_sponsorship", ""),
            answers.get("relocation", ""),
        ]
        for col_idx, value in enumerate(values, start=1):
            cell = jobs_ws.cell(row=row_idx, column=col_idx, value=value)
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
