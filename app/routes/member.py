"""Member pages: register, dashboard, profile & goals, health history, PT sessions, classes."""
from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import select

from models import GENDERS, GOAL_TYPES, ClassRegistration, Trainer

from .. import current_user_id, get_db, role_required
from ..services import member_service as svc
from ..services.common import BusinessRuleError, combine, parse_date

bp = Blueprint("member", __name__, url_prefix="/member")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        try:
            member = svc.register_member(
                get_db(), first_name=f.get("first_name"), last_name=f.get("last_name"),
                email=f.get("email"), date_of_birth=f.get("date_of_birth"),
                gender=f.get("gender"), phone=f.get("phone"))
        except BusinessRuleError as err:
            flash(str(err), "error")
            return render_template("member/register.html", genders=GENDERS, form=f)
        session.update(role="member", user_id=member.member_id, name=member.full_name)
        flash(f"Welcome to PulseFit, {member.first_name}! Your membership #{member.member_id} "
              "is active.", "success")
        return redirect(url_for("member.dashboard"))
    return render_template("member/register.html", genders=GENDERS, form={})


@bp.route("/")
@role_required("member")
def dashboard():
    data = svc.dashboard(get_db(), current_user_id())
    return render_template("member/dashboard.html", **data, goal_types=GOAL_TYPES)


@bp.route("/profile", methods=["GET", "POST"])
@role_required("member")
def profile():
    db = get_db()
    if request.method == "POST":
        f = request.form
        member = svc.update_profile(db, current_user_id(), first_name=f.get("first_name"),
                                    last_name=f.get("last_name"), email=f.get("email"),
                                    gender=f.get("gender"), phone=f.get("phone"))
        session["name"] = member.full_name
        flash("Profile updated.", "success")
        return redirect(url_for("member.profile"))
    member = svc.get_member(db, current_user_id())
    return render_template("member/profile.html", member=member, genders=GENDERS,
                           goal_types=GOAL_TYPES, today=date.today())


@bp.post("/goals")
@role_required("member")
def add_goal():
    f = request.form
    svc.add_goal(get_db(), current_user_id(), goal_type=f.get("goal_type"),
                 description=f.get("description"), target_value=f.get("target_value"),
                 target_date=f.get("target_date"))
    flash("Goal added.", "success")
    return redirect(url_for("member.profile"))


@bp.post("/goals/<int:goal_id>/status")
@role_required("member")
def goal_status(goal_id):
    goal = svc.set_goal_status(get_db(), current_user_id(), goal_id, request.form.get("status"))
    flash(f'Goal "{goal.description}" marked {goal.status}.', "success")
    return redirect(url_for("member.profile"))


@bp.route("/health", methods=["GET", "POST"])
@role_required("member")
def health():
    db = get_db()
    if request.method == "POST":
        f = request.form
        svc.log_metric(db, current_user_id(), weight_kg=f.get("weight_kg"),
                       height_cm=f.get("height_cm"),
                       resting_heart_rate=f.get("resting_heart_rate"),
                       body_fat_pct=f.get("body_fat_pct"), notes=f.get("notes"))
        flash("New measurement recorded. Earlier entries are kept in your history.", "success")
        return redirect(url_for("member.health"))
    return render_template("member/health.html", history=svc.metric_history(db, current_user_id()))


@bp.route("/sessions")
@role_required("member")
def sessions():
    db = get_db()
    trainers = db.scalars(select(Trainer).order_by(Trainer.last_name)).all()
    trainer_id = request.args.get("trainer_id", type=int)
    duration = request.args.get("duration", 60, type=int)
    day = request.args.get("date") or (date.today() + timedelta(days=1)).isoformat()
    selected = db.get(Trainer, trainer_id) if trainer_id else None
    open_times = []
    if selected and duration in svc.PT_DURATIONS:
        try:
            open_times = svc.open_start_times(db, trainer_id, parse_date(day), duration)
        except BusinessRuleError:
            open_times = []
    return render_template("member/sessions.html", trainers=trainers, selected=selected,
                           day=day, duration=duration, durations=svc.PT_DURATIONS,
                           open_times=open_times,
                           sessions=svc.my_sessions(db, current_user_id()))


@bp.post("/sessions/book")
@role_required("member")
def book_session():
    f = request.form
    start = combine(f.get("date"), f.get("start_time"))
    s = svc.book_pt_session(get_db(), current_user_id(), f.get("trainer_id", type=int), start,
                            f.get("duration", type=int), f.get("notes"))
    flash(f"Booked with {s.trainer.full_name} on {s.start_time:%a %b %d at %H:%M} "
          f"in {s.room.name}.", "success")
    return redirect(url_for("member.sessions"))


@bp.route("/sessions/<int:session_id>/reschedule", methods=["GET", "POST"])
@role_required("member")
def reschedule(session_id):
    db = get_db()
    if request.method == "POST":
        f = request.form
        s = svc.reschedule_pt_session(db, current_user_id(), session_id,
                                      combine(f.get("date"), f.get("start_time")),
                                      f.get("duration", type=int))
        flash(f"Session moved to {s.start_time:%a %b %d at %H:%M} ({s.room.name}).", "success")
        return redirect(url_for("member.sessions"))
    session_obj = svc._own_upcoming_session(db, current_user_id(), session_id)
    day = request.args.get("date") or session_obj.start_time.date().isoformat()
    duration = int((session_obj.end_time - session_obj.start_time).total_seconds() // 60)
    open_times = svc.open_start_times(db, session_obj.trainer_id, parse_date(day), duration)
    return render_template("member/reschedule.html", s=session_obj, day=day,
                           duration=duration, durations=svc.PT_DURATIONS,
                           open_times=open_times)


@bp.post("/sessions/<int:session_id>/cancel")
@role_required("member")
def cancel_session(session_id):
    svc.cancel_pt_session(get_db(), current_user_id(), session_id)
    flash("Session cancelled.", "success")
    return redirect(url_for("member.sessions"))


@bp.route("/classes")
@role_required("member")
def classes():
    db = get_db()
    mine = set(db.scalars(select(ClassRegistration.class_id)
                          .where(ClassRegistration.member_id == current_user_id())))
    return render_template("member/classes.html", classes=svc.upcoming_classes(db), mine=mine)


@bp.post("/classes/<int:class_id>/register")
@role_required("member")
def register_class(class_id):
    reg = svc.register_for_class(get_db(), current_user_id(), class_id)
    flash(f'You are registered for "{reg.group_class.name}".', "success")
    return redirect(url_for("member.classes"))


@bp.post("/classes/<int:class_id>/drop")
@role_required("member")
def drop_class(class_id):
    svc.cancel_registration(get_db(), current_user_id(), class_id)
    flash("Registration cancelled.", "success")
    return redirect(url_for("member.classes"))
