# Trainer pages: schedule, availability, member lookup (read only)

from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from app import get_db
from app.checks import error_message
from models import (DAY_NAMES, ClassRegistration, FitnessGoal, GroupClass, HealthMetric, Member,
                    PTSession, TrainerAvailability)

trainer_bp = Blueprint("trainer", __name__, url_prefix="/trainer")


def login_check():
    if session.get("role") != "trainer":
        flash("Please log in as a trainer to view that page.", "error")
        return redirect(url_for("auth.login"))
    return None


def get_my_member_ids(db, trainer_id):
    # a trainer can only see members who have a PT session with them
    # or who are in one of their classes
    ids = []
    for s in db.query(PTSession).filter(PTSession.trainer_id == trainer_id,
                                        PTSession.status != "cancelled").all():
        if s.member_id not in ids:
            ids.append(s.member_id)
    for c in db.query(GroupClass).filter(GroupClass.trainer_id == trainer_id,
                                         GroupClass.status != "cancelled").all():
        for reg in c.registrations:
            if reg.member_id not in ids:
                ids.append(reg.member_id)
    return ids


# ---------------------------------------------------------------- schedule

@trainer_bp.route("/")
def schedule():
    r = login_check()
    if r:
        return r
    db = get_db()
    trainer_id = session["user_id"]
    show_past = request.args.get("past") == "1"
    now = datetime.now()

    sessions_q = db.query(PTSession).filter(PTSession.trainer_id == trainer_id,
                                            PTSession.status != "cancelled")
    classes_q = db.query(GroupClass).filter(GroupClass.trainer_id == trainer_id,
                                            GroupClass.status != "cancelled")
    if not show_past:
        sessions_q = sessions_q.filter(PTSession.end_time > now)
        classes_q = classes_q.filter(GroupClass.end_time > now)

    items = []
    for s in sessions_q.all():
        items.append({"kind": "PT session", "start": s.start_time, "end": s.end_time,
                      "title": s.member.full_name, "room": s.room.name, "status": s.status,
                      "detail": s.notes or "", "member_id": s.member_id})
    for c in classes_q.all():
        items.append({"kind": "Group class", "start": c.start_time, "end": c.end_time,
                      "title": c.name, "room": c.room.name, "status": c.status,
                      "detail": str(c.spots_taken) + "/" + str(c.capacity) + " registered",
                      "member_id": None})
    # sort everything by start time
    items.sort(key=lambda item: item["start"])

    return render_template("trainer/schedule.html", items=items, show_past=show_past)


# ---------------------------------------------------------------- availability

@trainer_bp.route("/availability", methods=["GET", "POST"])
def availability():
    r = login_check()
    if r:
        return r
    db = get_db()
    trainer_id = session["user_id"]

    if request.method == "POST":
        kind = request.form.get("kind")
        try:
            start = datetime.strptime(request.form.get("start_time", ""), "%H:%M").time()
            end = datetime.strptime(request.form.get("end_time", ""), "%H:%M").time()
        except ValueError:
            flash("Please enter a valid start and end time.", "error")
            return redirect(url_for("trainer.availability"))
        if start >= end:
            flash("The end time must be after the start time.", "error")
            return redirect(url_for("trainer.availability"))

        slot = TrainerAvailability(trainer_id=trainer_id, start_time=start, end_time=end)
        if kind == "recurring":
            day_of_week = request.form.get("day_of_week", type=int)
            if day_of_week not in DAY_NAMES:
                flash("Choose a day of the week.", "error")
                return redirect(url_for("trainer.availability"))
            slot.day_of_week = day_of_week
        else:
            try:
                day = datetime.strptime(request.form.get("specific_date", ""), "%Y-%m-%d").date()
            except ValueError:
                flash("Please enter a valid date.", "error")
                return redirect(url_for("trainer.availability"))
            if day < date.today():
                flash("One-off availability must be today or later.", "error")
                return redirect(url_for("trainer.availability"))
            slot.specific_date = day

        # overlapping slots are rejected by the trg_availability_no_overlap trigger
        db.add(slot)
        try:
            db.commit()
            flash("Availability added: " + slot.label + ".", "success")
        except Exception as e:
            db.rollback()
            flash(error_message(e), "error")
        return redirect(url_for("trainer.availability"))

    slots = db.query(TrainerAvailability).filter(TrainerAvailability.trainer_id == trainer_id).all()
    recurring = []
    one_off = []
    for s in slots:
        if s.day_of_week is not None:
            recurring.append(s)
        else:
            one_off.append(s)
    recurring.sort(key=lambda s: (s.day_of_week, s.start_time))
    one_off.sort(key=lambda s: (s.specific_date, s.start_time))
    return render_template("trainer/availability.html", days=DAY_NAMES, recurring=recurring,
                           one_off=one_off)


@trainer_bp.route("/availability/<int:availability_id>/delete", methods=["POST"])
def delete_availability(availability_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    slot = db.get(TrainerAvailability, availability_id)
    if slot is None or slot.trainer_id != session["user_id"]:
        return render_template("error.html", title="Access denied",
                               message="That availability slot is not yours."), 403
    db.delete(slot)
    db.commit()
    flash("Availability slot removed.", "success")
    return redirect(url_for("trainer.availability"))


# ---------------------------------------------------------------- member lookup

@trainer_bp.route("/members")
def members():
    r = login_check()
    if r:
        return r
    db = get_db()
    q = request.args.get("q", "").strip()
    my_ids = get_my_member_ids(db, session["user_id"])

    query = db.query(Member).filter(Member.member_id.in_(my_ids))
    if q != "":
        # ilike = case-insensitive search
        search = "%" + q + "%"
        query = query.filter((Member.first_name.ilike(search)) | (Member.last_name.ilike(search))
                             | ((Member.first_name + " " + Member.last_name).ilike(search)))
    found = query.order_by(Member.last_name, Member.first_name).all()

    results = []
    for m in found:
        goal = db.query(FitnessGoal).filter(FitnessGoal.member_id == m.member_id,
                                            FitnessGoal.status == "active").order_by(
            FitnessGoal.start_date.desc()).first()
        metric = db.query(HealthMetric).filter(HealthMetric.member_id == m.member_id).order_by(
            HealthMetric.recorded_at.desc()).first()
        results.append({"member": m, "goal": goal, "metric": metric})

    return render_template("trainer/members.html", q=q, results=results)


@trainer_bp.route("/members/<int:member_id>")
def member_detail(member_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    trainer_id = session["user_id"]
    if member_id not in get_my_member_ids(db, trainer_id):
        return render_template("error.html", title="Access denied",
                               message="You can only view members who train with you or attend your classes."), 403

    member = db.get(Member, member_id)
    metrics = db.query(HealthMetric).filter(HealthMetric.member_id == member_id).order_by(
        HealthMetric.recorded_at.desc()).limit(10).all()
    recent_classes = db.query(GroupClass).join(ClassRegistration).filter(
        ClassRegistration.member_id == member_id,
        GroupClass.end_time < datetime.now(),
        GroupClass.status != "cancelled").order_by(GroupClass.start_time.desc()).limit(5).all()
    sessions_with_me = db.query(PTSession).filter(PTSession.member_id == member_id,
                                                  PTSession.trainer_id == trainer_id).order_by(
        PTSession.start_time.desc()).limit(8).all()

    return render_template("trainer/member_detail.html", member=member, goals=member.goals,
                           metrics=metrics, recent_classes=recent_classes,
                           sessions_with_me=sessions_with_me)
