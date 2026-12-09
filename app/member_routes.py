# Member pages: register, dashboard, profile + goals, health history,
# personal training sessions, group classes

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import text

from app import get_db
from app.checks import (error_message, find_free_training_room, find_open_times, member_busy,
                        room_busy, trainer_busy, trainer_is_available)
from models import (GENDERS, GOAL_TYPES, ClassRegistration, FitnessGoal, GroupClass, HealthMetric,
                    Member, PTSession, Trainer)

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


# ---------------------------------------------------------------- profile + goals

@member_bp.route("/profile", methods=["GET", "POST"])
def profile():
    r = login_check()
    if r:
        return r
    db = get_db()
    member = db.get(Member, session["user_id"])

    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        gender = request.form.get("gender", "")
        phone = request.form.get("phone", "").strip()

        if first_name == "" or last_name == "":
            flash("First and last name are required.", "error")
            return redirect(url_for("member.profile"))
        if "@" not in email or "." not in email:
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("member.profile"))
        if gender not in GENDERS:
            flash("Please choose a gender option.", "error")
            return redirect(url_for("member.profile"))
        other = db.query(Member).filter(Member.email == email, Member.member_id != member.member_id).first()
        if other is not None:
            flash(email + " belongs to another member.", "error")
            return redirect(url_for("member.profile"))

        member.first_name = first_name
        member.last_name = last_name
        member.email = email
        member.gender = gender
        member.phone = phone or None
        try:
            db.commit()
        except Exception as e:
            db.rollback()
            flash(error_message(e), "error")
            return redirect(url_for("member.profile"))
        session["name"] = member.full_name
        flash("Profile updated.", "success")
        return redirect(url_for("member.profile"))

    return render_template("member/profile.html", member=member, genders=GENDERS,
                           goal_types=GOAL_TYPES, today=date.today())


@member_bp.route("/goals", methods=["POST"])
def add_goal():
    r = login_check()
    if r:
        return r
    db = get_db()
    goal_type = request.form.get("goal_type")
    description = request.form.get("description", "").strip()
    target = request.form.get("target_value", "").strip()
    target_date = request.form.get("target_date", "").strip()

    if goal_type not in GOAL_TYPES:
        flash("Choose a goal type.", "error")
        return redirect(url_for("member.profile"))
    if description == "":
        description = GOAL_TYPES[goal_type]

    target_value = None
    if target != "":
        try:
            target_value = Decimal(target)
        except InvalidOperation:
            flash("Target value must be a number.", "error")
            return redirect(url_for("member.profile"))
    if goal_type != "custom" and target_value is None:
        flash("This goal type needs a numeric target.", "error")
        return redirect(url_for("member.profile"))

    tdate = None
    if target_date != "":
        try:
            tdate = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError:
            flash("Please enter a valid target date.", "error")
            return redirect(url_for("member.profile"))
        if tdate < date.today():
            flash("The target date cannot be in the past.", "error")
            return redirect(url_for("member.profile"))

    db.add(FitnessGoal(member_id=session["user_id"], goal_type=goal_type, description=description,
                       target_value=target_value, target_date=tdate))
    try:
        db.commit()
        flash("Goal added.", "success")
    except Exception as e:
        db.rollback()
        flash(error_message(e), "error")
    return redirect(url_for("member.profile"))


@member_bp.route("/goals/<int:goal_id>/status", methods=["POST"])
def goal_status(goal_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    goal = db.get(FitnessGoal, goal_id)
    if goal is None or goal.member_id != session["user_id"]:
        return render_template("error.html", title="Access denied",
                               message="That goal does not belong to you."), 403
    status = request.form.get("status")
    if status not in ["active", "achieved", "abandoned"]:
        flash("Unknown goal status.", "error")
        return redirect(url_for("member.profile"))
    goal.status = status
    db.commit()
    flash('Goal "' + goal.description + '" marked ' + status + ".", "success")
    return redirect(url_for("member.profile"))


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


# ---------------------------------------------------------------- PT sessions

@member_bp.route("/sessions")
def sessions():
    r = login_check()
    if r:
        return r
    db = get_db()
    trainers = db.query(Trainer).order_by(Trainer.last_name).all()
    trainer_id = request.args.get("trainer_id", type=int)
    duration = request.args.get("duration", 60, type=int)
    day = request.args.get("date") or (date.today() + timedelta(days=1)).isoformat()

    selected = None
    open_times = []
    if trainer_id:
        selected = db.get(Trainer, trainer_id)
    if selected is not None and duration in [30, 45, 60, 90]:
        try:
            day_date = datetime.strptime(day, "%Y-%m-%d").date()
            open_times = find_open_times(db, trainer_id, day_date, duration)
        except ValueError:
            open_times = []

    my_sessions = db.query(PTSession).filter(PTSession.member_id == session["user_id"]).order_by(
        PTSession.start_time.desc()).all()
    return render_template("member/sessions.html", trainers=trainers, selected=selected, day=day,
                           duration=duration, durations=[30, 45, 60, 90], open_times=open_times,
                           sessions=my_sessions, now=datetime.now())


@member_bp.route("/sessions/book", methods=["POST"])
def book_session():
    r = login_check()
    if r:
        return r
    db = get_db()
    member_id = session["user_id"]
    trainer_id = request.form.get("trainer_id", type=int)
    duration = request.form.get("duration", type=int)
    day = request.form.get("date", "")
    back = url_for("member.sessions", trainer_id=trainer_id, date=day, duration=duration)

    trainer = None
    if trainer_id:
        trainer = db.get(Trainer, trainer_id)
    if trainer is None:
        flash("Choose a trainer.", "error")
        return redirect(back)
    try:
        start = datetime.strptime(day + " " + request.form.get("start_time", ""), "%Y-%m-%d %H:%M")
    except ValueError:
        flash("Please enter a valid date and time.", "error")
        return redirect(back)
    if duration not in [30, 45, 60, 90]:
        flash("Sessions can be 30, 45, 60 or 90 minutes long.", "error")
        return redirect(back)
    end = start + timedelta(minutes=duration)

    if start <= datetime.now():
        flash("Pick a time in the future.", "error")
        return redirect(back)
    if not trainer_is_available(db, trainer_id, start, end):
        flash(trainer.full_name + " is not available " + start.strftime("%a %b %d %H:%M") + "-"
              + end.strftime("%H:%M") + ". Check their availability windows.", "error")
        return redirect(back)
    busy = trainer_busy(db, trainer_id, start, end)
    if busy:
        flash(trainer.full_name + " is already booked then: " + busy + ".", "error")
        return redirect(back)
    clash = member_busy(db, member_id, start, end)
    if clash:
        flash("That overlaps " + clash + ".", "error")
        return redirect(back)
    room = find_free_training_room(db, start, end)
    if room is None:
        flash("Every training room is booked at that time. Try another slot.", "error")
        return redirect(back)

    new_session = PTSession(member_id=member_id, trainer_id=trainer_id, room_id=room.room_id,
                            start_time=start, end_time=end,
                            notes=request.form.get("notes", "").strip() or None)
    db.add(new_session)
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        flash(error_message(e), "error")
        return redirect(back)
    flash("Booked with " + trainer.full_name + " on " + start.strftime("%a %b %d at %H:%M")
          + " in " + room.name + ".", "success")
    return redirect(url_for("member.sessions"))


@member_bp.route("/sessions/<int:session_id>/reschedule", methods=["GET", "POST"])
def reschedule(session_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    member_id = session["user_id"]
    pt = db.get(PTSession, session_id)
    if pt is None or pt.member_id != member_id:
        return render_template("error.html", title="Access denied",
                               message="That session does not belong to you."), 403
    if pt.status != "scheduled" or pt.start_time <= datetime.now():
        flash("Only upcoming scheduled sessions can be changed.", "error")
        return redirect(url_for("member.sessions"))

    if request.method == "POST":
        duration = request.form.get("duration", type=int)
        back = url_for("member.reschedule", session_id=session_id)
        try:
            start = datetime.strptime(request.form.get("date", "") + " " + request.form.get("start_time", ""),
                                      "%Y-%m-%d %H:%M")
        except ValueError:
            flash("Please enter a valid date and time.", "error")
            return redirect(back)
        if duration not in [30, 45, 60, 90]:
            flash("Sessions can be 30, 45, 60 or 90 minutes long.", "error")
            return redirect(back)
        end = start + timedelta(minutes=duration)

        if start <= datetime.now():
            flash("Pick a time in the future.", "error")
            return redirect(back)
        if not trainer_is_available(db, pt.trainer_id, start, end):
            flash(pt.trainer.full_name + " is not available " + start.strftime("%a %b %d %H:%M") + "-"
                  + end.strftime("%H:%M") + ".", "error")
            return redirect(back)
        busy = trainer_busy(db, pt.trainer_id, start, end, skip_session=session_id)
        if busy:
            flash(pt.trainer.full_name + " is already booked then: " + busy + ".", "error")
            return redirect(back)
        clash = member_busy(db, member_id, start, end, skip_session=session_id)
        if clash:
            flash("That overlaps " + clash + ".", "error")
            return redirect(back)

        # keep the same room if it's still free, otherwise find another one
        room = pt.room
        if room_busy(db, room.room_id, start, end, skip_session=session_id):
            room = find_free_training_room(db, start, end, skip_session=session_id)
            if room is None:
                flash("Every training room is booked at that time.", "error")
                return redirect(back)

        pt.start_time = start
        pt.end_time = end
        pt.room_id = room.room_id
        db.commit()
        flash("Session moved to " + start.strftime("%a %b %d at %H:%M") + " (" + room.name + ").", "success")
        return redirect(url_for("member.sessions"))

    day = request.args.get("date") or pt.start_time.date().isoformat()
    duration = int((pt.end_time - pt.start_time).total_seconds() // 60)
    try:
        open_times = find_open_times(db, pt.trainer_id, datetime.strptime(day, "%Y-%m-%d").date(), duration)
    except ValueError:
        open_times = []
    return render_template("member/reschedule.html", s=pt, day=day, duration=duration,
                           durations=[30, 45, 60, 90], open_times=open_times)


@member_bp.route("/sessions/<int:session_id>/cancel", methods=["POST"])
def cancel_session(session_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    pt = db.get(PTSession, session_id)
    if pt is None or pt.member_id != session["user_id"]:
        return render_template("error.html", title="Access denied",
                               message="That session does not belong to you."), 403
    if pt.status != "scheduled" or pt.start_time <= datetime.now():
        flash("Only upcoming scheduled sessions can be cancelled.", "error")
        return redirect(url_for("member.sessions"))
    pt.status = "cancelled"
    db.commit()
    flash("Session cancelled.", "success")
    return redirect(url_for("member.sessions"))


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


@member_bp.route("/classes/<int:class_id>/drop", methods=["POST"])
def drop_class(class_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    reg = db.get(ClassRegistration, (session["user_id"], class_id))
    if reg is None:
        flash("You are not registered for that class.", "error")
        return redirect(url_for("member.classes"))
    if reg.group_class.start_time <= datetime.now():
        flash("You can't drop a class that has already started.", "error")
        return redirect(url_for("member.classes"))
    db.delete(reg)
    db.commit()
    flash("Registration cancelled.", "success")
    return redirect(url_for("member.classes"))
