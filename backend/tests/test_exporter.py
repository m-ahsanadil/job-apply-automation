"""Excel export: a valid workbook, containing only the current user's data."""
import io

import pytest
from openpyxl import load_workbook

from app.services import exporter
from conftest import auth_headers

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def two_users(make_user, make_profile, make_job, make_application):
    a = make_user("fake-export-a")
    b = make_user("fake-export-b")
    a_profile = make_profile(
        a,
        "Fake Export A",
        personal_info={"name": "Fake Person A", "email": "a@example.invalid", "expected_salary_usd": "3,000 (fake)"},
    )
    b_profile = make_profile(b, "Fake Export B", personal_info={"name": "Fake Person B"})
    a_high = make_job(a_profile, "Fake A High", company="Fake A Corp", match_score=90, category="saudi")
    make_job(a_profile, "Fake A Low", company="Fake A Corp", match_score=40, status="rejected")
    make_application(
        a_high,
        cover_letter="Fake A cover letter",
        answers={"salary_expectation": "My expected salary is 3,000 (fake) USD.", "why_this_role": "Fake A why"},
    )
    make_job(b_profile, "Fake B Secret Job", company="Fake B Corp")
    return a, b


def _workbook(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == XLSX_MIME
    return load_workbook(io.BytesIO(response.content))


def _jobs_rows(wb):
    ws = wb["Jobs"]
    header = [c.value for c in ws[1]]
    return header, [dict(zip(header, (c.value for c in row))) for row in ws.iter_rows(min_row=2)]


def test_export_returns_valid_workbook_for_current_user(client, two_users):
    a, _b = two_users
    response = client.get("/export/jobs.xlsx", headers=auth_headers(a))
    wb = _workbook(response)

    assert wb.sheetnames == ["Candidate Info", "Jobs"]
    assert 'filename="fake_export_a_jobs.xlsx"' in response.headers["content-disposition"]

    info = {row[0].value: row[1].value for row in wb["Candidate Info"].iter_rows(min_row=2)}
    assert info["Name"] == "Fake Person A"
    assert info["Expected Salary (USD, remote/intl/Saudi jobs)"] == "3,000 (fake)"

    header, rows = _jobs_rows(wb)
    assert header == [label for label, _width in exporter.JOB_COLUMNS]
    assert [r["Title"] for r in rows] == ["Fake A High", "Fake A Low"]  # ordered by match score
    assert rows[0]["Category"] == "Saudi Arabia"
    assert rows[0]["Cover Letter"] == "Fake A cover letter"
    assert rows[0]["Salary Expectation"] == "My expected salary is 3,000 (fake) USD."
    assert rows[1]["Cover Letter"] in (None, "")


def test_export_never_contains_another_users_data(client, two_users):
    _a, b = two_users
    wb = _workbook(client.get("/export/jobs.xlsx", headers=auth_headers(b)))

    _header, rows = _jobs_rows(wb)
    assert [r["Title"] for r in rows] == ["Fake B Secret Job"]
    all_text = " ".join(
        str(cell.value) for ws in wb.worksheets for row in ws.iter_rows() for cell in row if cell.value is not None
    )
    assert "Fake A" not in all_text
    assert "Fake Person A" not in all_text


def test_export_status_filter(client, two_users):
    a, _b = two_users
    wb = _workbook(client.get("/export/jobs.xlsx?status=rejected", headers=auth_headers(a)))
    _header, rows = _jobs_rows(wb)
    assert [r["Title"] for r in rows] == ["Fake A Low"]


def test_export_with_no_jobs_is_still_a_valid_workbook(client, make_user, make_profile):
    user = make_user("fake-empty-export")
    make_profile(user, "Fake Empty")
    wb = _workbook(client.get("/export/jobs.xlsx", headers=auth_headers(user)))
    _header, rows = _jobs_rows(wb)
    assert rows == []


def test_export_without_active_profile_is_404(client, make_user):
    user = make_user("fake-no-profile")
    assert client.get("/export/jobs.xlsx", headers=auth_headers(user)).status_code == 404
