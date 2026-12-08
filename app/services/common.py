"""Helpers shared by every service: error translation and time-overlap logic."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, exists, not_, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from models import (ClassRegistration, GroupClass, PTSession, Room, RoomSchedule,
                    TrainerAvailability)


class BusinessRuleError(Exception):
    """A request broke a rule of the club (shown to the user as a red banner)."""


class AccessDenied(Exception):
    """A user tried to reach data outside their role's boundary."""


# Friendlier wording for CHECK / UNIQUE constraint names raised by PostgreSQL.
CONSTRAINT_MESSAGES = {
    "uq_member_email": "That email address is already registered.",
    "ck_member_email_format": "Please enter a valid email address.",
    "ck_member_dob_past": "Date of birth must be in the past.",
    "ck_health_metric_at_least_one_value": "Enter at least one measurement.",
    "ck_health_metric_weight": "Weight must be between 20 and 400 kg.",
    "ck_health_metric_height": "Height must be between 50 and 260 cm.",
    "ck_health_metric_hr": "Heart rate must be between 25 and 250 bpm.",
    "ck_health_metric_bodyfat": "Body fat must be between 2% and 75%.",
    "ck_trainer_availability_time_order": "The end time must be after the start time.",
    "ck_group_class_capacity_positive": "Capacity must be at least 1.",
    "ck_invoice_line_item_quantity_positive": "Quantity must be at least 1.",
    "ck_invoice_line_item_price_nonnegative": "Price cannot be negative.",
    "ck_payment_amount_positive": "Payment amount must be greater than zero.",
    "uq_invoice_line_item_pt_session_id": "That PT session has already been billed.",
    "ck_invoice_due_after_issue": "The due date cannot be before the issue date.",
}


def friendly_db_error(err: DBAPIError) -> str:
    orig = getattr(err, "orig", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None)
    if constraint and constraint in CONSTRAINT_MESSAGES:
        return CONSTRAINT_MESSAGES[constraint]
    if getattr(diag, "sqlstate", None) == "P0001":      # RAISE EXCEPTION inside a trigger
        return diag.message_primary
    if isinstance(err, IntegrityError):
        return f"The database rejected this change ({constraint or 'integrity rule'})."
    return f"Database error: {getattr(diag, 'message_primary', str(orig))}"


def save(db: Session) -> None:
    """Flush + commit, converting database/trigger errors into BusinessRuleError."""
    try:
        db.flush()
        db.commit()
    except DBAPIError as err:
        db.rollback()
        raise BusinessRuleError(friendly_db_error(err)) from err


# --------------------------------------------------------------------------
# time helpers
# --------------------------------------------------------------------------
def parse_date(value: str, field: str = "date") -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BusinessRuleError(f"Please enter a valid {field}.")


def parse_time(value: str, field: str = "time") -> time:
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError):
        raise BusinessRuleError(f"Please enter a valid {field}.")


def combine(day: str, start: str) -> datetime:
    return datetime.combine(parse_date(day), parse_time(start, "start time"))


def overlaps(col_start, col_end, start: datetime, end: datetime):
    """SQL expression: [col_start, col_end) intersects [start, end)."""
    return and_(col_start < end, col_end > start)


# --------------------------------------------------------------------------
# conflict checks shared by members, trainers and admins
# --------------------------------------------------------------------------
def trainer_is_available(db: Session, trainer_id: int, start: datetime, end: datetime) -> bool:
    """True when one availability slot (weekly or one-off) covers the whole booking."""
    if start.date() != end.date():
        return False
    day = start.date()
    stmt = select(
        exists().where(
            TrainerAvailability.trainer_id == trainer_id,
            or_(TrainerAvailability.specific_date == day,
                TrainerAvailability.day_of_week == day.isoweekday()),
            TrainerAvailability.start_time <= start.time(),
            TrainerAvailability.end_time >= end.time(),
        )
    )
    return bool(db.scalar(stmt))


def _excluding(stmt, exclude):
    if exclude:
        kind, booking_id = exclude
        stmt = stmt.where(not_(and_(RoomSchedule.booking_type == kind,
                                    RoomSchedule.booking_id == booking_id)))
    return stmt


def trainer_conflict(db, trainer_id, start, end, exclude=None) -> RoomSchedule | None:
    """Another active PT session or class the trainer is already teaching then."""
    stmt = select(RoomSchedule).where(
        RoomSchedule.trainer_id == trainer_id,
        overlaps(RoomSchedule.start_time, RoomSchedule.end_time, start, end),
    )
    return db.scalars(_excluding(stmt, exclude)).first()


def room_conflict(db, room_id, start, end, exclude=None) -> RoomSchedule | None:
    """Another active booking of the same room (room_schedule view)."""
    stmt = select(RoomSchedule).where(
        RoomSchedule.room_id == room_id,
        overlaps(RoomSchedule.start_time, RoomSchedule.end_time, start, end),
    )
    return db.scalars(_excluding(stmt, exclude)).first()


def member_conflict(db, member_id, start, end, exclude_session=None) -> str | None:
    """Describe a PT session or registered class that clashes with [start, end)."""
    pt = select(PTSession).where(
        PTSession.member_id == member_id, PTSession.status == "scheduled",
        overlaps(PTSession.start_time, PTSession.end_time, start, end),
    )
    if exclude_session:
        pt = pt.where(PTSession.session_id != exclude_session)
    s = db.scalars(pt).first()
    if s:
        return f"your PT session at {s.start_time:%H:%M} on {s.start_time:%b %d}"
    cls = db.scalars(
        select(GroupClass).join(ClassRegistration).where(
            ClassRegistration.member_id == member_id, GroupClass.status == "scheduled",
            overlaps(GroupClass.start_time, GroupClass.end_time, start, end),
        )
    ).first()
    if cls:
        return f'the class "{cls.name}" at {cls.start_time:%H:%M} on {cls.start_time:%b %d}'
    return None


def find_free_training_room(db, start, end, exclude=None) -> Room | None:
    rooms = db.scalars(
        select(Room).where(Room.room_type == "training").order_by(Room.capacity, Room.name)
    ).all()
    for room in rooms:
        if not room_conflict(db, room.room_id, start, end, exclude):
            return room
    return None


def describe(booking: RoomSchedule) -> str:
    return f"{booking.title} ({booking.start_time:%H:%M}-{booking.end_time:%H:%M})"


def week_dates(start: date, days: int = 7) -> list[date]:
    return [start + timedelta(days=i) for i in range(days)]
