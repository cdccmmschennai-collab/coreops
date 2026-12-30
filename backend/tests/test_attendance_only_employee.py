"""Attendance-only employees (`employees.submits_reports` false, migration 0093).

They use attendance and requests but never owe or file a daily work report.

    docker exec wms-backend-1 pytest tests/test_attendance_only_employee.py
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.modules.attendance.models import AttendanceRecord, AttendanceStatus
from app.modules.biometric.models import BiometricEmployeeMapping, BiometricPunch
from app.modules.comp_off import service as comp_off_service
from app.modules.report_compliance.service import employee_compliance
from app.modules.users.models import UserRole
from app.modules.work_reports.auto_reports import report_submitters
from app.modules.work_reports.models import DailyWorkReport, WorkReportStatus
from app.reminders.daily_report.service import DailyReportReminderService

REPORTS = "/api/v1/work-reports"
IST = timezone(timedelta(hours=5, minutes=30))

_WED = date(2026, 8, 12)
_THU = date(2026, 8, 13)


@pytest.fixture()
def team(db, make_user, make_employee):
    pm = make_user("pm@x.com", role=UserRole.project_manager)
    only_user = make_user("only@x.com")
    only = make_employee(employee_code="ONLY", user_id=only_user.id, reporting_pm_id=pm.id)
    only.submits_reports = False
    normal_user = make_user("normal@x.com")
    normal = make_employee(
        employee_code="NORMAL", user_id=normal_user.id, reporting_pm_id=pm.id
    )
    db.commit()
    return {"pm": pm, "only": only, "only_user": only_user,
            "normal": normal, "normal_user": normal_user}


def _punch(db, employee, day: date, *times: tuple[int, int]) -> None:
    db.add(BiometricEmployeeMapping(
        provider="easytime", external_employee_code="9100",
        employee_id=employee.id, is_active=True,
    ))
    for hh, mm in times:
        db.add(BiometricPunch(
            provider="easytime", external_transaction_id=f"t-{day}-{hh}{mm}",
            external_employee_code="9100", employee_id=None,
            punch_time=datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST),
            received_at=datetime.now(timezone.utc), raw_punch_state="0",
        ))
    db.commit()


# -- who owes a report --------------------------------------------------------

def test_the_missing_report_email_neither_lists_nor_counts_them(db, team):
    [reminder] = DailyReportReminderService().collect(db, today=_THU)
    assert [e.code for e in reminder.employees] == ["NORMAL"]
    assert reminder.employees_checked == 1


def test_a_pm_with_only_attendance_only_staff_gets_no_email(db, team):
    team["normal"].submits_reports = False
    db.commit()
    assert DailyReportReminderService().collect(db, today=_THU) == []


def test_no_automatic_report_is_generated_for_them(db, team):
    assert [e.employee_code for e in report_submitters(db, _WED)] == ["NORMAL"]


def test_nothing_prompts_them_for_a_report(db, team):
    today = date.today()
    for emp in (team["only"], team["normal"]):
        for day in (today, today - timedelta(days=1)):
            db.add(AttendanceRecord(
                employee_id=emp.id, attendance_date=day,
                status=AttendanceStatus.present, total_minutes=0, overtime_minutes=0,
            ))
    db.commit()
    snapshot = employee_compliance(db, team["only_user"])
    assert snapshot["has_attendance_today"] is False
    assert snapshot["pending_count"] == 0
    assert employee_compliance(db, team["normal_user"])["pending_count"] == 1


# -- the setting --------------------------------------------------------------

def test_new_employees_submit_reports_unless_told_otherwise(client, login, team):
    headers = login("pm@x.com")
    body = {"employee_code": "N1", "first_name": "A", "last_name": "B"}
    res = client.post("/api/v1/employees", headers=headers, json=body)
    assert res.status_code == 201, res.text
    assert res.json()["submits_reports"] is True


def test_a_pm_switches_it_and_the_employee_sees_it(client, login, team):
    url = f"/api/v1/employees/{team['normal'].id}"
    headers = login("pm@x.com")
    res = client.patch(url, headers=headers, json={"submits_reports": False})
    assert res.status_code == 200 and res.json()["submits_reports"] is False
    # An unrelated edit must not switch it back on.
    res = client.patch(url, headers=headers, json={"phone": "123"})
    assert res.json()["submits_reports"] is False
    assert client.patch(url, headers=headers, json={"submits_reports": None}).status_code == 422
    me = client.get("/api/v1/auth/me", headers=login("normal@x.com")).json()
    assert me["employee"]["submits_reports"] is False


def test_an_employee_cannot_switch_it_themselves(client, login, team):
    res = client.patch(f"/api/v1/employees/{team['normal'].id}",
                       headers=login("normal@x.com"), json={"submits_reports": False})
    assert res.status_code == 403


# -- filing is blocked --------------------------------------------------------

def test_they_cannot_create_a_report(client, login, team):
    body = {"report_date": date.today().isoformat(), "day_status": "week_off", "tasks": []}
    res = client.post(REPORTS, headers=login("only@x.com"), json=body)
    assert res.status_code == 403 and "attendance only" in res.json()["error"]["message"]
    assert client.post(REPORTS, headers=login("normal@x.com"), json=body).status_code == 201


def test_an_old_report_is_readable_but_frozen(client, login, db, team):
    draft = DailyWorkReport(employee_id=team["only"].id, report_date=_WED,
                            status=WorkReportStatus.draft)
    filed = DailyWorkReport(employee_id=team["only"].id, report_date=_THU,
                            status=WorkReportStatus.submitted)
    db.add_all([draft, filed])
    db.commit()
    headers = login("only@x.com")
    assert client.get(f"{REPORTS}/{filed.id}", headers=headers).status_code == 200
    for res in (
        client.patch(f"{REPORTS}/{draft.id}", headers=headers, json={"remarks": "x"}),
        client.post(f"{REPORTS}/{draft.id}/submit", headers=headers),
        client.post(f"{REPORTS}/{filed.id}/request-edit", headers=headers,
                    json={"note": "please"}),
    ):
        assert res.status_code == 403 and "attendance only" in res.text


# -- comp off without a report ------------------------------------------------

SUN = date(2027, 3, 7)


def _comp_off(client, login, monkeypatch, who):
    monkeypatch.setattr(comp_off_service, "_today", lambda: date(2027, 3, 10))
    return client.post("/api/v1/comp-off-requests", headers=login(who), json={
        "worked_date": SUN.isoformat(), "off_date": "2027-03-15", "reason": "Shutdown",
    })


def test_a_full_biometric_day_earns_a_comp_off_and_can_be_approved(
    client, login, db, team, monkeypatch
):
    _punch(db, team["only"], SUN, (9, 0), (18, 0))
    res = _comp_off(client, login, monkeypatch, "only@x.com")
    assert res.status_code == 201, res.text
    # Approval re-checks the evidence, so it must accept punches as well.
    res = client.post(f"/api/v1/comp-off-requests/{res.json()['id']}/approve",
                      headers=login("pm@x.com"), json={})
    assert res.status_code == 200, res.text


@pytest.mark.parametrize("times", [[], [(9, 0)]])
def test_no_full_day_of_punches_is_no_evidence(client, login, db, team, monkeypatch, times):
    _punch(db, team["only"], SUN, *times)
    res = _comp_off(client, login, monkeypatch, "only@x.com")
    assert res.status_code == 422
    assert "biometric" in res.json()["error"]["message"]


def test_a_reporting_employee_still_needs_the_work_report(
    client, login, db, team, monkeypatch
):
    _punch(db, team["normal"], SUN, (9, 0), (18, 0))
    res = _comp_off(client, login, monkeypatch, "normal@x.com")
    assert res.status_code == 422
    assert "No submitted work report" in res.json()["error"]["message"]
