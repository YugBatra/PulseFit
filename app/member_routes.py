# Member pages: registration, dashboard, health history, group class registration

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import text

from app import get_db
from app.checks import error_message, member_busy
from models import (GENDERS, GOAL_TYPES, ClassRegistration, FitnessGoal, GroupClass, HealthMetric,
                    Member, PTSession)

member_bp = Blueprint("member", __name__, url_prefix="/member")


def login_check():
    if session.get("role") != "member":
        flash("Please log in as a member to view that page.", "error")
        return redirect(url_for("auth.login"))
    return None


# ---------------------------------------------------------------- registration

@member_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("member/register.html", genders=GENDERS, form={})

    db = get_db()
    first_name = request.form.get("first_name", "").strip()
    last_name = request.form.get("last_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    gender = request.form.get("gender", "")
    phone = request.form.get("phone", "").strip()

    error = None
    if first_name == "" or last_name == "":
        error = "First and last name are required."
    elif "@" not in email or "." not in email:
        error = "Please enter a valid email address."
    elif gender not in GENDERS:
        error = "Please choose a gender option."

    dob = None
    if error is None:
        try:
            dob = datetime.strptime(request.form.get("date_of_birth", ""), "%Y-%m-%d").date()
        except ValueError:
            error = "Please enter a valid date of birth."
    if error is None and dob >= date.today():
        error = "Date of birth must be in the past."
    if error is None and (date.today() - dob).days < 14 * 365:
        error = "Members must be at least 14 years old."
    if error is None:
        if db.query(Member).filter(Member.email == email).first() is not None:
            error = email + " is already registered. Try logging in instead."

    if error:
        flash(error, "error")
        return render_template("member/register.html", genders=GENDERS, form=request.form)

    member = Member(first_name=first_name, last_name=last_name, email=email, date_of_birth=dob,
                    gender=gender, phone=phone or None)
    db.add(member)
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        flash(error_message(e), "error")
        return render_template("member/register.html", genders=GENDERS, form=request.form)

    session["role"] = "member"
    session["user_id"] = member.member_id
    session["name"] = member.full_name
    flash("Welcome to VitalsDB, " + member.first_name + "! Your membership #"
          + str(member.member_id) + " is active.", "success")
    return redirect(url_for("member.dashboard"))


# ---------------------------------------------------------------- dashboard

@member_bp.route("/")
def dashboard():
    r = login_check()
    if r:
        return r
    db = get_db()
    member_id = session["user_id"]
    now = datetime.now()

    # summary numbers come from the member_dashboard view
    summary = db.execute(text("SELECT * FROM member_dashboard WHERE member_id = :id"),
                         {"id": member_id}).first()

    # active goals + how far along they are
    goals = db.query(FitnessGoal).filter(FitnessGoal.member_id == member_id,
                                         FitnessGoal.status == "active").order_by(FitnessGoal.start_date).all()
    goal_list = []
    for goal in goals:
        progress = None
        if goal.goal_type != "custom" and goal.target_value is not None:
            if goal.goal_type == "weight":
                column = HealthMetric.weight_kg
                label = "Weight (kg)"
            elif goal.goal_type == "body_fat":
                column = HealthMetric.body_fat_pct
                label = "Body fat (%)"
            else:
                column = HealthMetric.resting_heart_rate
                label = "Resting HR (bpm)"

            readings = db.query(HealthMetric.recorded_at, column).filter(
                HealthMetric.member_id == member_id, column != None).order_by(HealthMetric.recorded_at).all()

            if len(readings) == 0:
                progress = {"label": label, "current": None, "pct": 0}
            else:
                # starting value = first reading from when the goal started (or the latest before it)
                start_value = None
                goal_start = datetime.combine(goal.start_date, datetime.min.time()) - timedelta(days=1)
                for reading in readings:
                    if reading[0] >= goal_start:
                        start_value = reading[1]
                        break
                if start_value is None:
                    start_value = readings[-1][1]
                current = readings[-1][1]

                if start_value == goal.target_value:
                    pct = 100
                else:
                    pct = (Decimal(start_value) - Decimal(current)) / (Decimal(start_value) - goal.target_value) * 100
                    pct = round(pct)
                if pct < 0:
                    pct = 0
                if pct > 100:
                    pct = 100
                progress = {"label": label, "baseline": start_value, "current": current, "pct": pct}
        goal_list.append((goal, progress))

    sessions = db.query(PTSession).filter(PTSession.member_id == member_id,
                                          PTSession.status == "scheduled",
                                          PTSession.start_time > now).order_by(PTSession.start_time).all()
    classes = db.query(GroupClass).join(ClassRegistration).filter(
        ClassRegistration.member_id == member_id,
        GroupClass.status == "scheduled",
        GroupClass.start_time > now).order_by(GroupClass.start_time).all()
    recent_weights = db.query(HealthMetric).filter(HealthMetric.member_id == member_id,
                                                   HealthMetric.weight_kg != None).order_by(
        HealthMetric.recorded_at.desc()).limit(5).all()

    return render_template("member/dashboard.html", summary=summary, goals=goal_list,
                           sessions=sessions, classes=classes, recent_weights=recent_weights,
                           goal_types=GOAL_TYPES)


# ---------------------------------------------------------------- health history

@member_bp.route("/health", methods=["GET", "POST"])
def health():
    r = login_check()
    if r:
        return r
    db = get_db()
    member_id = session["user_id"]

    if request.method == "POST":
        values = {}
        names = {"weight_kg": "Weight", "height_cm": "Height",
                 "resting_heart_rate": "Heart rate", "body_fat_pct": "Body fat"}
        for field in names:
            raw = request.form.get(field, "").strip()
            if raw == "":
                values[field] = None
            else:
                try:
                    values[field] = Decimal(raw)
                except InvalidOperation:
                    flash(names[field] + " must be a number.", "error")
                    return redirect(url_for("member.health"))

        if (values["weight_kg"] is None and values["height_cm"] is None
                and values["resting_heart_rate"] is None and values["body_fat_pct"] is None):
            flash("Enter at least one measurement.", "error")
            return redirect(url_for("member.health"))
        if values["resting_heart_rate"] is not None:
            values["resting_heart_rate"] = int(values["resting_heart_rate"])

        # always a new row, old readings are never changed
        metric = HealthMetric(member_id=member_id, recorded_at=datetime.now(),
                              weight_kg=values["weight_kg"], height_cm=values["height_cm"],
                              resting_heart_rate=values["resting_heart_rate"],
                              body_fat_pct=values["body_fat_pct"],
                              notes=request.form.get("notes", "").strip() or None)
        db.add(metric)
        try:
            db.commit()
            flash("New measurement recorded. Earlier entries are kept in your history.", "success")
        except Exception as e:
            db.rollback()
            flash(error_message(e), "error")
        return redirect(url_for("member.health"))

    history = db.query(HealthMetric).filter(HealthMetric.member_id == member_id).order_by(
        HealthMetric.recorded_at.desc()).all()
    return render_template("member/health.html", history=history)


# ---------------------------------------------------------------- group classes

@member_bp.route("/classes")
def classes():
    r = login_check()
    if r:
        return r
    db = get_db()
    upcoming = db.query(GroupClass).filter(GroupClass.status == "scheduled",
                                           GroupClass.start_time > datetime.now()).order_by(
        GroupClass.start_time).all()
    # ids of the classes I'm registered for
    mine = []
    for reg in db.query(ClassRegistration).filter(ClassRegistration.member_id == session["user_id"]).all():
        mine.append(reg.class_id)
    return render_template("member/classes.html", classes=upcoming, mine=mine)


@member_bp.route("/classes/<int:class_id>/register", methods=["POST"])
def register_class(class_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    member_id = session["user_id"]
    cls = db.get(GroupClass, class_id)
    if cls is None:
        flash("Class not found.", "error")
        return redirect(url_for("member.classes"))
    if cls.status != "scheduled" or cls.start_time <= datetime.now():
        flash('"' + cls.name + '" is no longer open for registration.', "error")
        return redirect(url_for("member.classes"))
    if db.get(ClassRegistration, (member_id, class_id)) is not None:
        flash('You are already registered for "' + cls.name + '".', "error")
        return redirect(url_for("member.classes"))
    clash = member_busy(db, member_id, cls.start_time, cls.end_time)
    if clash:
        flash('"' + cls.name + '" overlaps ' + clash + ".", "error")
        return redirect(url_for("member.classes"))

    # if the class is full the trg_class_capacity trigger stops the insert
    db.add(ClassRegistration(member_id=member_id, class_id=class_id))
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        flash(error_message(e), "error")
        return redirect(url_for("member.classes"))
    flash('You are registered for "' + cls.name + '".', "success")
    return redirect(url_for("member.classes"))
