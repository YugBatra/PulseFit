"""Trainer operations: availability, schedule view, and read-only member lookup."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, or_, select, union
from sqlalchemy.orm import Session, joinedload

from models import (DAY_NAMES, ClassRegistration, FitnessGoal, GroupClass, HealthMetric,
                    Member, PTSession, TrainerAvailability)

from .common import AccessDenied, BusinessRuleError, parse_date, parse_time, save


# ---------------------------------------------------------------- 7. availability
def list_availability(db: Session, trainer_id: int) -> dict:
    slots = db.scalars(select(TrainerAvailability)
                       .where(TrainerAvailability.trainer_id == trainer_id)).all()
    recurring = sorted((s for s in slots if s.is_recurring),
                       key=lambda s: (s.day_of_week, s.start_time))
    one_off = sorted((s for s in slots if not s.is_recurring),
                     key=lambda s: (s.specific_date, s.start_time))
    return {"recurring": recurring, "one_off": one_off}


def add_availability(db: Session, trainer_id: int, *, kind: str, day_of_week=None,
                     specific_date=None, start_time=None, end_time=None) -> TrainerAvailability:
    start, end = parse_time(start_time, "start time"), parse_time(end_time, "end time")
    if start >= end:
        raise BusinessRuleError("The end time must be after the start time.")
    slot = TrainerAvailability(trainer_id=trainer_id, start_time=start, end_time=end)
    if kind == "recurring":
        try:
            dow = int(day_of_week)
        except (TypeError, ValueError):
            dow = 0
        if dow not in DAY_NAMES:
            raise BusinessRuleError("Choose a day of the week.")
        slot.day_of_week = dow
    else:
        day = parse_date(specific_date)
        if day < date.today():
            raise BusinessRuleError("One-off availability must be today or later.")
        slot.specific_date = day
    db.add(slot)
    # Overlaps are rejected by the trg_availability_no_overlap trigger.
    save(db)
    return slot


def remove_availability(db: Session, trainer_id: int, availability_id: int) -> None:
    slot = db.get(TrainerAvailability, availability_id)
    if slot is None or slot.trainer_id != trainer_id:
        raise AccessDenied("That availability slot is not yours.")
    db.delete(slot)
    save(db)


# ---------------------------------------------------------------- 8. schedule view
def schedule(db: Session, trainer_id: int, include_past: bool = False) -> list[dict]:
    now = datetime.now()
    pt_q = (select(PTSession).options(joinedload(PTSession.member), joinedload(PTSession.room))
            .where(PTSession.trainer_id == trainer_id, PTSession.status != "cancelled"))
    cls_q = (select(GroupClass).options(joinedload(GroupClass.room))
             .where(GroupClass.trainer_id == trainer_id, GroupClass.status != "cancelled"))
    if not include_past:
        pt_q = pt_q.where(PTSession.end_time > now)
        cls_q = cls_q.where(GroupClass.end_time > now)

    items = [{"kind": "PT session", "start": s.start_time, "end": s.end_time,
              "title": s.member.full_name, "room": s.room.name, "status": s.status,
              "detail": s.notes or "", "member_id": s.member_id}
             for s in db.scalars(pt_q)]
    items += [{"kind": "Group class", "start": c.start_time, "end": c.end_time,
               "title": c.name, "room": c.room.name, "status": c.status,
               "detail": f"{c.spots_taken}/{c.capacity} registered", "member_id": None}
              for c in db.scalars(cls_q)]
    return sorted(items, key=lambda i: i["start"])


# ---------------------------------------------------------------- 9. member lookup
def _assigned_member_ids(trainer_id: int):
    """Members who have a PT session with this trainer or attend one of their classes."""
    return union(
        select(PTSession.member_id).where(PTSession.trainer_id == trainer_id,
                                          PTSession.status != "cancelled"),
        select(ClassRegistration.member_id).join(GroupClass)
        .where(GroupClass.trainer_id == trainer_id, GroupClass.status != "cancelled"),
    ).subquery()


def search_members(db: Session, trainer_id: int, query: str = "") -> list[dict]:
    assigned = _assigned_member_ids(trainer_id)
    stmt = select(Member).where(Member.member_id.in_(select(assigned.c.member_id)))
    query = (query or "").strip()
    if query:
        like = f"%{query}%"
        stmt = stmt.where(or_(Member.first_name.ilike(like), Member.last_name.ilike(like),
                              (Member.first_name + " " + Member.last_name).ilike(like)))
    members = db.scalars(stmt.order_by(Member.last_name, Member.first_name)).all()

    results = []
    for m in members:
        goal = db.scalars(select(FitnessGoal).where(FitnessGoal.member_id == m.member_id,
                                                    FitnessGoal.status == "active")
                          .order_by(FitnessGoal.start_date.desc()).limit(1)).first()
        metric = db.scalars(select(HealthMetric).where(HealthMetric.member_id == m.member_id)
                            .order_by(HealthMetric.recorded_at.desc()).limit(1)).first()
        results.append({"member": m, "goal": goal, "metric": metric})
    return results


def member_detail(db: Session, trainer_id: int, member_id: int) -> dict:
    assigned = _assigned_member_ids(trainer_id)
    allowed = db.scalar(select(func.count()).select_from(assigned)
                        .where(assigned.c.member_id == member_id))
    if not allowed:
        raise AccessDenied("You can only view members who train with you or attend your classes.")
    member = db.get(Member, member_id)
    now = datetime.now()
    return {
        "member": member,
        "goals": member.goals,
        "metrics": db.scalars(select(HealthMetric).where(HealthMetric.member_id == member_id)
                              .order_by(HealthMetric.recorded_at.desc()).limit(10)).all(),
        "recent_classes": db.scalars(
            select(GroupClass).join(ClassRegistration)
            .options(joinedload(GroupClass.trainer))
            .where(ClassRegistration.member_id == member_id, GroupClass.end_time < now,
                   GroupClass.status != "cancelled")
            .order_by(GroupClass.start_time.desc()).limit(5)).all(),
        "sessions_with_me": db.scalars(
            select(PTSession).where(PTSession.member_id == member_id,
                                    PTSession.trainer_id == trainer_id)
            .order_by(PTSession.start_time.desc()).limit(8)).all(),
    }
