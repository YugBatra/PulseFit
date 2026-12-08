"""Member operations: registration, profile, goals, health history, dashboard,
PT session booking, and group class registration."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from models import (GENDERS, GOAL_TYPES, ClassRegistration, FitnessGoal, GroupClass,
                    HealthMetric, Member, MemberDashboard, PTSession, RoomSchedule, Trainer,
                    TrainerAvailability)

from .common import (AccessDenied, BusinessRuleError, describe, find_free_training_room,
                     member_conflict, parse_date, room_conflict, save, trainer_conflict,
                     trainer_is_available)

PT_DURATIONS = (30, 45, 60, 90)
METRIC_FIELDS = {
    "weight": ("weight_kg", "Weight (kg)"),
    "body_fat": ("body_fat_pct", "Body fat (%)"),
    "resting_heart_rate": ("resting_heart_rate", "Resting HR (bpm)"),
}


# ---------------------------------------------------------------- helpers
def _clean(value: str | None) -> str:
    return (value or "").strip()


def _decimal(value: str | None, label: str) -> Decimal | None:
    value = _clean(value)
    if not value:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        raise BusinessRuleError(f"{label} must be a number.")


def get_member(db: Session, member_id: int) -> Member:
    member = db.get(Member, member_id)
    if member is None:
        raise BusinessRuleError("Member not found.")
    return member


def _validate_profile(first_name, last_name, email, gender):
    if not first_name or not last_name:
        raise BusinessRuleError("First and last name are required.")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise BusinessRuleError("Please enter a valid email address.")
    if gender not in GENDERS:
        raise BusinessRuleError("Please choose a gender option.")


def _email_taken(db: Session, email: str, exclude_member: int | None = None) -> bool:
    stmt = select(Member.member_id).where(func.lower(Member.email) == email)
    if exclude_member:
        stmt = stmt.where(Member.member_id != exclude_member)
    return db.scalar(stmt) is not None


# ---------------------------------------------------------------- 1. registration
def register_member(db: Session, *, first_name, last_name, email, date_of_birth, gender,
                    phone=None) -> Member:
    first_name, last_name = _clean(first_name), _clean(last_name)
    email = _clean(email).lower()
    _validate_profile(first_name, last_name, email, gender)
    dob = parse_date(date_of_birth, "date of birth")
    if dob >= date.today():
        raise BusinessRuleError("Date of birth must be in the past.")
    if (date.today() - dob).days < 14 * 365:
        raise BusinessRuleError("Members must be at least 14 years old.")
    if _email_taken(db, email):
        raise BusinessRuleError(f"{email} is already registered. Try logging in instead.")

    member = Member(first_name=first_name, last_name=last_name, email=email,
                    date_of_birth=dob, gender=gender, phone=_clean(phone) or None)
    db.add(member)
    save(db)
    return member


# ---------------------------------------------------------------- 2. profile + goals
def update_profile(db: Session, member_id: int, *, first_name, last_name, email, gender,
                   phone=None) -> Member:
    member = get_member(db, member_id)
    first_name, last_name = _clean(first_name), _clean(last_name)
    email = _clean(email).lower()
    _validate_profile(first_name, last_name, email, gender)
    if _email_taken(db, email, exclude_member=member_id):
        raise BusinessRuleError(f"{email} belongs to another member.")
    member.first_name, member.last_name = first_name, last_name
    member.email, member.gender, member.phone = email, gender, _clean(phone) or None
    save(db)
    return member


def add_goal(db: Session, member_id: int, *, goal_type, description, target_value=None,
             target_date=None) -> FitnessGoal:
    if goal_type not in GOAL_TYPES:
        raise BusinessRuleError("Choose a goal type.")
    description = _clean(description) or GOAL_TYPES[goal_type]
    target = _decimal(target_value, "Target value")
    if goal_type != "custom" and target is None:
        raise BusinessRuleError("This goal type needs a numeric target.")
    tdate = parse_date(target_date, "target date") if _clean(target_date) else None
    if tdate and tdate < date.today():
        raise BusinessRuleError("The target date cannot be in the past.")
    goal = FitnessGoal(member_id=member_id, goal_type=goal_type, description=description,
                       target_value=target, target_date=tdate)
    db.add(goal)
    save(db)
    return goal


def set_goal_status(db: Session, member_id: int, goal_id: int, status: str) -> FitnessGoal:
    goal = db.get(FitnessGoal, goal_id)
    if goal is None or goal.member_id != member_id:
        raise AccessDenied("That goal does not belong to you.")
    if status not in ("active", "achieved", "abandoned"):
        raise BusinessRuleError("Unknown goal status.")
    goal.status = status
    save(db)
    return goal


# ---------------------------------------------------------------- 3. health history
def log_metric(db: Session, member_id: int, *, weight_kg=None, height_cm=None,
               resting_heart_rate=None, body_fat_pct=None, notes=None) -> HealthMetric:
    """Always INSERTs a new time-stamped row - history is never overwritten."""
    values = {
        "weight_kg": _decimal(weight_kg, "Weight"),
        "height_cm": _decimal(height_cm, "Height"),
        "resting_heart_rate": _decimal(resting_heart_rate, "Heart rate"),
        "body_fat_pct": _decimal(body_fat_pct, "Body fat"),
    }
    if all(v is None for v in values.values()):
        raise BusinessRuleError("Enter at least one measurement.")
    if values["resting_heart_rate"] is not None:
        values["resting_heart_rate"] = int(values["resting_heart_rate"])
    metric = HealthMetric(member_id=member_id, recorded_at=datetime.now(),
                          notes=_clean(notes) or None, **values)
    db.add(metric)
    save(db)
    return metric


def metric_history(db: Session, member_id: int) -> list[HealthMetric]:
    return list(db.scalars(
        select(HealthMetric).where(HealthMetric.member_id == member_id)
        .order_by(HealthMetric.recorded_at.desc())
    ))


# ---------------------------------------------------------------- 4. dashboard
def goal_progress(db: Session, goal: FitnessGoal) -> dict | None:
    """Percent of the way from the first reading after the goal started to the target."""
    if goal.goal_type not in METRIC_FIELDS or goal.target_value is None:
        return None
    attr, label = METRIC_FIELDS[goal.goal_type]
    col = getattr(HealthMetric, attr)
    base_q = select(col).where(HealthMetric.member_id == goal.member_id, col.isnot(None))
    since = datetime.combine(goal.start_date, datetime.min.time()) - timedelta(days=1)
    baseline = db.scalar(base_q.where(HealthMetric.recorded_at >= since)
                         .order_by(HealthMetric.recorded_at).limit(1))
    if baseline is None:
        baseline = db.scalar(base_q.order_by(HealthMetric.recorded_at.desc()).limit(1))
    current = db.scalar(base_q.order_by(HealthMetric.recorded_at.desc()).limit(1))
    if current is None:
        return {"label": label, "current": None, "pct": 0}
    target = Decimal(goal.target_value)
    span = Decimal(baseline) - target
    pct = 100 if span == 0 else float((Decimal(baseline) - Decimal(current)) / span * 100)
    return {"label": label, "baseline": baseline, "current": current,
            "pct": max(0, min(100, round(pct)))}


def dashboard(db: Session, member_id: int) -> dict:
    now = datetime.now()
    summary = db.get(MemberDashboard, member_id)          # mapped VIEW member_dashboard
    goals = db.scalars(select(FitnessGoal).where(FitnessGoal.member_id == member_id,
                                                 FitnessGoal.status == "active")
                       .order_by(FitnessGoal.start_date)).all()
    sessions = db.scalars(
        select(PTSession).options(joinedload(PTSession.trainer), joinedload(PTSession.room))
        .where(PTSession.member_id == member_id, PTSession.status == "scheduled",
               PTSession.start_time > now).order_by(PTSession.start_time)
    ).all()
    classes = db.scalars(
        select(GroupClass).join(ClassRegistration)
        .options(joinedload(GroupClass.trainer), joinedload(GroupClass.room))
        .where(ClassRegistration.member_id == member_id, GroupClass.status == "scheduled",
               GroupClass.start_time > now).order_by(GroupClass.start_time)
    ).all()
    weights = db.execute(
        select(HealthMetric.recorded_at, HealthMetric.weight_kg)
        .where(HealthMetric.member_id == member_id, HealthMetric.weight_kg.isnot(None))
        .order_by(HealthMetric.recorded_at.desc()).limit(10)
    ).all()[::-1]
    return {
        "summary": summary,
        "goals": [(g, goal_progress(db, g)) for g in goals],
        "sessions": sessions,
        "classes": classes,
        "weight_trend": weights,
    }


# ---------------------------------------------------------------- 5. PT sessions
def _slot(start: datetime, duration: int) -> tuple[datetime, datetime]:
    if duration not in PT_DURATIONS:
        raise BusinessRuleError("Sessions can be 30, 45, 60 or 90 minutes long.")
    if start <= datetime.now():
        raise BusinessRuleError("Pick a time in the future.")
    return start, start + timedelta(minutes=duration)


def _check_pt_slot(db, member_id, trainer: Trainer, start, end, exclude_session=None):
    if not trainer_is_available(db, trainer.trainer_id, start, end):
        raise BusinessRuleError(
            f"{trainer.full_name} is not available {start:%a %b %d} "
            f"{start:%H:%M}-{end:%H:%M}. Check their availability windows.")
    exclude = ("pt_session", exclude_session) if exclude_session else None
    clash = trainer_conflict(db, trainer.trainer_id, start, end, exclude)
    if clash:
        raise BusinessRuleError(f"{trainer.full_name} is already booked then: {describe(clash)}.")
    mine = member_conflict(db, member_id, start, end, exclude_session)
    if mine:
        raise BusinessRuleError(f"That overlaps {mine}.")


def open_start_times(db: Session, trainer_id: int, day: date, duration: int = 60) -> list[str]:
    """Start times (30-min steps) when the trainer is free on a given day - for the UI.

    Loads the day's availability windows and bookings in two queries, then
    checks each candidate slot in Python.
    """
    windows = db.execute(
        select(TrainerAvailability.start_time, TrainerAvailability.end_time).where(
            TrainerAvailability.trainer_id == trainer_id,
            or_(TrainerAvailability.specific_date == day,
                TrainerAvailability.day_of_week == day.isoweekday()))
    ).all()
    day_start = datetime.combine(day, datetime.min.time())
    busy = db.execute(
        select(RoomSchedule.start_time, RoomSchedule.end_time).where(
            RoomSchedule.trainer_id == trainer_id,
            RoomSchedule.start_time < day_start + timedelta(days=1),
            RoomSchedule.end_time > day_start)
    ).all()
    times, now = [], datetime.now()
    cursor, last = day_start.replace(hour=6), day_start.replace(hour=22)
    while cursor + timedelta(minutes=duration) <= last:
        end = cursor + timedelta(minutes=duration)
        inside = any(ws <= cursor.time() and end.time() <= we for ws, we in windows)
        clash = any(bs < end and be > cursor for bs, be in busy)
        if cursor > now and inside and not clash:
            times.append(cursor.strftime("%H:%M"))
        cursor += timedelta(minutes=30)
    return times


def book_pt_session(db: Session, member_id: int, trainer_id: int, start: datetime,
                    duration: int, notes: str | None = None) -> PTSession:
    trainer = db.get(Trainer, trainer_id) if trainer_id else None
    if trainer is None:
        raise BusinessRuleError("Choose a trainer.")
    start, end = _slot(start, duration)
    _check_pt_slot(db, member_id, trainer, start, end)
    room = find_free_training_room(db, start, end)
    if room is None:
        raise BusinessRuleError("Every training room is booked at that time. Try another slot.")
    session = PTSession(member_id=member_id, trainer_id=trainer_id, room_id=room.room_id,
                        start_time=start, end_time=end, notes=_clean(notes) or None)
    db.add(session)
    save(db)
    return session


def _own_upcoming_session(db, member_id, session_id) -> PTSession:
    session = db.get(PTSession, session_id)
    if session is None or session.member_id != member_id:
        raise AccessDenied("That session does not belong to you.")
    if session.status != "scheduled" or session.start_time <= datetime.now():
        raise BusinessRuleError("Only upcoming scheduled sessions can be changed.")
    return session


def reschedule_pt_session(db: Session, member_id: int, session_id: int, new_start: datetime,
                          duration: int) -> PTSession:
    session = _own_upcoming_session(db, member_id, session_id)
    start, end = _slot(new_start, duration)
    _check_pt_slot(db, member_id, session.trainer, start, end, exclude_session=session_id)
    exclude = ("pt_session", session_id)
    room = session.room
    if room_conflict(db, room.room_id, start, end, exclude):
        room = find_free_training_room(db, start, end, exclude)
        if room is None:
            raise BusinessRuleError("Every training room is booked at that time.")
    session.start_time, session.end_time, session.room_id = start, end, room.room_id
    save(db)
    return session


def cancel_pt_session(db: Session, member_id: int, session_id: int) -> PTSession:
    session = _own_upcoming_session(db, member_id, session_id)
    session.status = "cancelled"
    save(db)
    return session


def my_sessions(db: Session, member_id: int) -> list[PTSession]:
    return list(db.scalars(
        select(PTSession).options(joinedload(PTSession.trainer), joinedload(PTSession.room))
        .where(PTSession.member_id == member_id).order_by(PTSession.start_time.desc())
    ))


# ---------------------------------------------------------------- 6. group classes
def upcoming_classes(db: Session) -> list[GroupClass]:
    return list(db.scalars(
        select(GroupClass).options(joinedload(GroupClass.trainer), joinedload(GroupClass.room))
        .where(GroupClass.status == "scheduled", GroupClass.start_time > datetime.now())
        .order_by(GroupClass.start_time)
    ))


def register_for_class(db: Session, member_id: int, class_id: int) -> ClassRegistration:
    cls = db.get(GroupClass, class_id)
    if cls is None:
        raise BusinessRuleError("Class not found.")
    if cls.status != "scheduled" or cls.start_time <= datetime.now():
        raise BusinessRuleError(f'"{cls.name}" is no longer open for registration.')
    if db.get(ClassRegistration, (member_id, class_id)):
        raise BusinessRuleError(f'You are already registered for "{cls.name}".')
    clash = member_conflict(db, member_id, cls.start_time, cls.end_time)
    if clash:
        raise BusinessRuleError(f'"{cls.name}" overlaps {clash}.')
    # Capacity is enforced by the trg_class_capacity trigger in the database.
    reg = ClassRegistration(member_id=member_id, class_id=class_id)
    db.add(reg)
    save(db)
    return reg


def cancel_registration(db: Session, member_id: int, class_id: int) -> None:
    reg = db.get(ClassRegistration, (member_id, class_id))
    if reg is None:
        raise BusinessRuleError("You are not registered for that class.")
    if reg.group_class.start_time <= datetime.now():
        raise BusinessRuleError("You can't drop a class that has already started.")
    db.delete(reg)
    save(db)
