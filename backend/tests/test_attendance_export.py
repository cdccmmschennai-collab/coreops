"""GET /attendance/export.xlsx - the caller's own month, one row per date.

The first test reproduces the company's sample workbook (November 2026) row for
row; the rest cover the cases the sample does not show.
"""
from datetime import date, datetime, time, timedelta, timezone
from io import BytesIO

import openpyxl
import pytest

from app.modules.attendance import export
from app.modules.attendance.models import AttendanceStatus
from app.modules.biometric.models import BiometricEmployeeMapping, BiometricPunch
from app.modules.calendar.models import CalendarEvent, CalendarEventType
from app.modules.employees.models import Employee
from app.modules.permissions.models import PermissionStatus
from app.modules.users.models import UserRole

URL = "/api/v1/attendance/export.xlsx"
IST = timezone(timedelta(hours=5, minutes=30))
HEADERS = [
    "EMPLOYEE ID & NAME", "DATE", "DAY", "FIRST IN", "LAST OUT",
    "WORKED", "SCHEDULED", "REMARKS",
]


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(export, "_business_today", lambda: date(2026, 12, 15))


@pytest.fixture()
def me(db, make_user, make_employee, make_office, login):
    user = make_user("arthi@x.com")
    emp = make_employee(
        employee_code="CDC019", first_name="Arthi", last_name="S", user_id=user.id
    )
    emp.office_id = make_office().id  # 09:00 - 17:30
    db.add(
        BiometricEmployeeMapping(
            provider="easytime", external_employee_code="CDC019",
            employee_id=emp.id, is_active=True,
        )
    )
    db.commit()
    return emp, login("arthi@x.com")


def _punch(db, day: date, *times: tuple[int, int], code: str = "CDC019"):
    for hour, minute in times:
        db.add(
            BiometricPunch(
                provider="easytime",
                external_transaction_id=f"{code}-{day}-{hour}-{minute}",
                external_employee_code=code,
                punch_time=datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST),
                received_at=datetime.now(timezone.utc),
                raw_punch_state="0",
            )
        )
    db.commit()


def _event(db, day: date, event_type: CalendarEventType):
    db.add(CalendarEvent(event_date=day, title="Event", event_type=event_type))
    db.commit()


def _sheet(client, headers, month="2026-11-01"):
    res = client.get(URL, params={"month": month}, headers=headers)
    assert res.status_code == 200, res.text
    return res, openpyxl.load_workbook(BytesIO(res.content)).active


def _days(ws) -> dict[int, tuple]:
    """day of month -> (first in, last out, worked, scheduled, remarks)"""
    return {
        row[1].day: tuple(row[3:])
        for row in ws.iter_rows(min_row=2, values_only=True)
    }


def test_matches_the_company_sample(
    client, db, me, make_attendance, make_permission_request
):
    emp, headers = me
    _punch(db, date(2026, 11, 2), (9, 0), (17, 57))
    _event(db, date(2026, 11, 3), CalendarEventType.cdc_holiday)
    _punch(db, date(2026, 11, 4), (9, 4), (10, 57))
    _punch(db, date(2026, 11, 5), (10, 4), (17, 57))
    make_permission_request(
        employee_id=emp.id, permission_date=date(2026, 11, 5),
        duration_hours=1, status=PermissionStatus.approved,
    )
    make_attendance(
        employee_id=emp.id, attendance_date=date(2026, 11, 6),
        status=AttendanceStatus.leave,
    )
    make_attendance(
        employee_id=emp.id, attendance_date=date(2026, 11, 7),
        status=AttendanceStatus.comp_off,
    )

    res, ws = _sheet(client, headers)
    rows = list(ws.iter_rows(values_only=True))
    who = "CDC019 - ARTHI S"
    assert list(rows[0]) == HEADERS
    assert [(r[0], r[1].date(), *r[2:]) for r in rows[1:8]] == [
        (who, date(2026, 11, 1), "SUNDAY", None, None, None, None, "WEEK OFF"),
        (who, date(2026, 11, 2), "MONDAY", time(9, 0), time(17, 57), "8h 57m", "8h 30m", None),
        (who, date(2026, 11, 3), "TUESDAY", None, None, None, None, "COMPANY HOLIDAY"),
        (who, date(2026, 11, 4), "WEDNESDAY", time(9, 4), time(10, 57), "1h 53m", "8h 30m", None),
        (who, date(2026, 11, 5), "THURSDAY", time(10, 4), time(17, 57), "7h 53m", "8h 30m",
         "1 HOUR PERMISSION"),
        (who, date(2026, 11, 6), "FRIDAY", None, None, None, None, "LEAVE"),
        (who, date(2026, 11, 7), "SATURDAY", None, None, None, None, "COMP OFF"),
    ]
    assert len(rows) == 31  # header + every day of November
    assert ws["B2"].number_format == "yyyy-mm-dd"
    assert ws["D3"].number_format == "h:mm AM/PM"
    assert 'filename="ATTENDANCE-ARTHI_S_NOVEMBER.xlsx"' in res.headers["content-disposition"]


def test_cases_the_sample_does_not_show(
    client, db, me, make_attendance, make_permission_request
):
    emp, headers = me
    _punch(db, date(2026, 11, 9), (9, 15))  # one punch only
    make_attendance(
        employee_id=emp.id, attendance_date=date(2026, 11, 11),
        status=AttendanceStatus.absent,
    )
    make_attendance(
        employee_id=emp.id, attendance_date=date(2026, 11, 12),
        status=AttendanceStatus.half_day,
    )
    make_attendance(
        employee_id=emp.id, attendance_date=date(2026, 11, 13),
        status=AttendanceStatus.half_day, leave_day_fraction=0.5,
    )
    make_permission_request(
        employee_id=emp.id, permission_date=date(2026, 11, 13),
        duration_hours=2, status=PermissionStatus.approved,
    )
    make_permission_request(  # pending: must not appear
        employee_id=emp.id, permission_date=date(2026, 11, 10), duration_hours=1,
    )
    _punch(db, date(2026, 11, 15), (9, 0), (17, 30))  # worked a Sunday
    _punch(db, date(2026, 11, 22), (9, 0))  # one punch on a Sunday
    _event(db, date(2026, 11, 28), CalendarEventType.working_day)  # 4th Saturday

    days = _days(_sheet(client, headers)[1])
    assert days[9] == (time(9, 15), None, "PUNCH MISSING", "8h 30m", None)
    assert days[10][-1] == "NO BIOMETRIC RECORD"
    assert days[11][-1] == "ABSENT"
    assert days[12][-1] == "HALF DAY"
    assert days[13][-1] == "HALF DAY LEAVE, 2 HOURS PERMISSION"
    assert days[14][-1] == "WEEK OFF"  # 2nd Saturday
    assert days[15] == (time(9, 0), time(17, 30), "8h 30m", "8h 30m", None)
    assert days[22] == (time(9, 0), None, "PUNCH MISSING", "8h 30m", "WEEK OFF")
    assert days[21][-1] == "NO BIOMETRIC RECORD"  # 3rd Saturday is a working day
    assert days[28][-1] == "NO BIOMETRIC RECORD"  # declared working


def test_red_text_only_on_worked_below_8h_30m(client, db, me):
    _emp, headers = me
    _punch(db, date(2026, 11, 2), (9, 0), (17, 29))  # 8h 29m
    _punch(db, date(2026, 11, 3), (9, 0), (17, 30))  # exactly 8h 30m
    _punch(db, date(2026, 11, 4), (9, 0))  # punch missing

    _res, ws = _sheet(client, headers)
    cells = [c for row in ws.iter_rows(min_row=2) for c in row]
    red = [c.coordinate for c in cells if c.font.color and c.font.color.rgb == "FFFF0000"]
    assert red == ["F3"]
    assert not any(c.fill.fill_type for c in cells)
    assert ws["F3"].value == "8h 29m"


def test_stops_at_today_and_a_future_month_is_empty(client, db, me):
    _emp, headers = me
    _punch(db, date(2026, 12, 15), (9, 0))
    days = _days(_sheet(client, headers, "2026-12-01")[1])
    assert max(days) == 15
    assert days[15][2] is None and days[15][-1] is None  # the day is not over, so no verdict on it
    assert _days(_sheet(client, headers, "2027-01-01")[1]) == {}


@pytest.mark.parametrize("role", [UserRole.employee, UserRole.project_manager])
def test_only_ever_exports_the_caller(
    client, db, me, make_user, make_employee, login, role
):
    """Another person's id in the query changes nothing, whatever the role."""
    other, _headers = me
    _punch(db, date(2026, 11, 2), (9, 0), (17, 57))
    user = make_user("caller@x.com", role=role)
    make_employee(employee_code="CDC020", first_name="Own", last_name="Data", user_id=user.id)

    res = client.get(
        URL,
        params={"month": "2026-11-01", "employee_id": str(other.id)},
        headers=login("caller@x.com"),
    )
    ws = openpyxl.load_workbook(BytesIO(res.content)).active
    assert {r[0] for r in ws.iter_rows(min_row=2, values_only=True)} == {"CDC020 - OWN DATA"}
    assert _days(ws)[2][0] is None


def test_needs_a_login_and_an_employee_profile(client, auth_header):
    assert client.get(URL, params={"month": "2026-11-01"}).status_code == 401
    headers = auth_header("noprofile@x.com", role=UserRole.project_manager)
    assert client.get(URL, params={"month": "2026-11-01"}, headers=headers).status_code == 403


@pytest.mark.parametrize(
    "first, last, expected",
    [
        ("Santhosh Kumar", "K", "ATTENDANCE-SANTHOSH KUMAR_K_NOVEMBER.xlsx"),
        ("Priya", " ", "ATTENDANCE-PRIYA_NOVEMBER.xlsx"),  # no last name on file
        ('A"na\r\n', "D/Souza", "ATTENDANCE-ANA_DSOUZA_NOVEMBER.xlsx"),
    ],
)
def test_filename(first, last, expected):
    employee = Employee(first_name=first, last_name=last)
    assert export._filename(employee, date(2026, 11, 1)) == expected
