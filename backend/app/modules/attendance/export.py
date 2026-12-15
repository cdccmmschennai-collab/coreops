"""One employee's own month of attendance as .xlsx - the Calendar tab's Export.

One row per calendar date, laid out like the company's sample workbook:

    EMPLOYEE ID & NAME | DATE | DAY | FIRST IN | LAST OUT | WORKED | SCHEDULED | REMARKS

NOTHING IS CALCULATED A SECOND TIME. The times, the worked and scheduled
minutes, the classification and the permission hours all come from
`biometric.service.list_daily_summary`, the same call the calendar reads. The
day's status follows the calendar's precedence (`attendance/day-status.ts`):
official record, then a biometric `present`, then the company calendar, then the
office week.

Read-only, and it runs only when somebody clicks Export.
"""
import calendar
from datetime import date, datetime, time, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.attendance.models import AttendanceRecord, AttendanceStatus
from app.modules.attendance.service import _business_today
from app.modules.biometric.constants import (
    CLASSIFICATION_PRESENT,
    PROVIDER_EASYTIME,
)
from app.modules.biometric.service import list_daily_summary
from app.modules.calendar.working_days import is_working_day, load_calendar_overrides
from app.modules.employees.models import Employee
from app.modules.employees.service import _current_employee
from app.modules.users.models import User
from app.shared.errors import AppError

SHEET_NAME = "ATTENDANCE"

# (header, width, centered, number format)
_COLUMNS: list[tuple[str, float, bool, str]] = [
    ("EMPLOYEE ID & NAME", 30.0, False, "General"),
    ("DATE", 13.3, False, "yyyy-mm-dd"),
    ("DAY", 13.4, False, "General"),
    ("FIRST IN", 12.0, True, "h:mm AM/PM"),
    ("LAST OUT", 15.3, True, "h:mm AM/PM"),
    ("WORKED", 17.0, True, "General"),
    ("SCHEDULED", 15.3, True, "General"),
    ("REMARKS", 34.0, False, "General"),
]

_HEADER_FILL = PatternFill(fill_type="solid", fgColor="FFFFFF00")
_HEADER_FONT = Font(name="Calibri", size=12, bold=True)
_DATA_FONT = Font(name="Aptos Narrow", size=11)

# A WORKED value below this is written in red text.
FULL_DAY_MINUTES = 8 * 60 + 30
_WORKED_COLUMN = 6
_SHORT_FONT = Font(name="Aptos Narrow", size=11, color="FFFF0000")

# `present` is the ordinary day and, as in the sample, carries no remark.
_STATUS_REMARKS = {
    AttendanceStatus.absent: "ABSENT",
    AttendanceStatus.half_day: "HALF DAY",
    AttendanceStatus.leave: "LEAVE",
    AttendanceStatus.holiday: "COMPANY HOLIDAY",
    AttendanceStatus.weekend: "WEEK OFF",
    AttendanceStatus.comp_off: "COMP OFF",
}


def _duration(minutes: int | None) -> str | None:
    """`537` -> `"8h 57m"`, the calendar's own format. None stays empty."""
    if minutes is None:
        return None
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _local_time(value: datetime | None, tz: ZoneInfo) -> time | None:
    """The wall-clock time a person would name, as a real Excel time."""
    if value is None:
        return None
    local = value.astimezone(tz)
    return time(local.hour, local.minute)


def _day_remark(
    day: date,
    *,
    today: date,
    record: AttendanceRecord | None,
    summary: dict | None,
    non_working: set[date],
    working_overrides: set[date],
) -> str | None:
    """What the day was, in the sample's vocabulary. None is an ordinary day."""
    if record is not None:
        if record.status == AttendanceStatus.half_day and record.leave_day_fraction:
            return "HALF DAY LEAVE"
        return _STATUS_REMARKS.get(record.status)

    classification = summary["classification"] if summary else None
    if classification == CLASSIFICATION_PRESENT:
        return None
    if not is_working_day(
        day, non_working=non_working, working_overrides=working_overrides
    ):
        return _STATUS_REMARKS[
            AttendanceStatus.holiday if day in non_working else AttendanceStatus.weekend
        ]

    # A working day nothing has settled. Named, so a blank never has to be
    # guessed at. Today is simply not over yet.
    if day >= today:
        return None
    if summary is None or summary["first_in"] is None:
        return "NO BIOMETRIC RECORD"
    return None


def _permission_remark(hours: int | None) -> str | None:
    if not hours:
        return None
    return f"{hours} HOUR{'' if hours == 1 else 'S'} PERMISSION"


def month_rows(
    db: Session, actor: User, month: date
) -> tuple[Employee, list[list]]:
    """The caller's own rows for the month containing `month`.

    Always the caller: there is no employee parameter, so no role can use this
    to export somebody else. The current month stops at today and a future month
    has no rows, because this is a history.
    """
    employee = _current_employee(db, actor)
    if employee is None:
        raise AppError(
            "forbidden", "Your account isn't linked to an employee profile.", 403
        )

    today = _business_today()
    first = month.replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    last = min(last, today)
    if last < first:
        return employee, []

    items, _schedule = list_daily_summary(
        db,
        actor=actor,
        provider=PROVIDER_EASYTIME,
        employee_id=employee.id,
        date_from=first,
        date_to=last,
    )
    summaries = {item["summary_date"]: item for item in items}
    records = {
        r.attendance_date: r
        for r in db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.employee_id == employee.id,
                AttendanceRecord.attendance_date >= first,
                AttendanceRecord.attendance_date <= last,
            )
        ).scalars()
    }
    non_working, working_overrides = load_calendar_overrides(db, first, last)

    tz = ZoneInfo(settings.ATTENDANCE_TIMEZONE)
    name = f"{employee.first_name} {employee.last_name}".strip()
    label = f"{employee.employee_code} - {name}".upper()

    rows: list[list] = []
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        summary = summaries.get(day)
        first_in = summary["first_in"] if summary else None
        last_out = summary["last_out"] if summary else None
        attended = first_in is not None or last_out is not None
        # Minutes here; build_workbook formats them and flags a short day.
        worked = summary["worked_minutes"] if summary else None
        # One punch without the other: there is no duration to show, so WORKED
        # says why. Today is left blank, as the second punch may still come.
        if day < today and (first_in is None) != (last_out is None):
            worked = "PUNCH MISSING"
        remarks = [
            _day_remark(
                day,
                today=today,
                record=records.get(day),
                summary=summary,
                non_working=non_working,
                working_overrides=working_overrides,
            ),
            _permission_remark(summary["permission_hours"] if summary else None),
        ]
        rows.append(
            [
                label,
                day,
                calendar.day_name[day.weekday()].upper(),
                _local_time(first_in, tz),
                _local_time(last_out, tz),
                worked,
                # Only beside an actual attendance, as in the sample: a week off
                # or a leave day has no scheduled hours to compare with.
                _duration(summary["scheduled_minutes"]) if attended else None,
                ", ".join(r for r in remarks if r) or None,
            ]
        )
    return employee, rows


def build_workbook(rows: list[list]) -> BytesIO:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET_NAME

    for idx, (header, width, _centered, _format) in enumerate(_COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
        cell = ws.cell(row=1, column=idx, value=header)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_idx, row in enumerate(rows, start=2):
        for idx, ((_header, _width, centered, number_format), value) in enumerate(
            zip(_COLUMNS, row), start=1
        ):
            short = False
            if idx == _WORKED_COLUMN and isinstance(value, int):
                short = value < FULL_DAY_MINUTES
                value = _duration(value)
            cell = ws.cell(row=row_idx, column=idx, value=value)
            cell.font = _SHORT_FONT if short else _DATA_FONT
            cell.number_format = number_format
            cell.alignment = Alignment(horizontal="center" if centered else "left")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(_COLUMNS))}{len(rows) + 1}"

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _filename(employee: Employee, month: date) -> str:
    """`ATTENDANCE-SANTHOSH KUMAR_K_NOVEMBER.xlsx` - the company's own format."""
    parts = [employee.first_name, employee.last_name, calendar.month_name[month.month]]
    # Names go into a response header and onto a disk, so keep only characters
    # that are safe in both.
    cleaned = [
        "".join(c for c in p or "" if c.isascii() and (c.isalnum() or c in " .-")).strip()
        for p in parts
    ]
    return f"ATTENDANCE-{'_'.join(p for p in cleaned if p).upper()}.xlsx"


def export_month(db: Session, actor: User, month: date) -> tuple[BytesIO, str]:
    """`(workbook, filename)` for the caller's month."""
    employee, rows = month_rows(db, actor, month)
    return build_workbook(rows), _filename(employee, month)
