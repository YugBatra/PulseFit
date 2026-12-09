# Login / logout. There are no passwords - you just pick your account
# (authentication was out of scope for this project).

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from app import get_db
from models import AdminStaff, Member, Trainer

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/", methods=["GET", "POST"])
def login():
    db = get_db()

    if request.method == "POST":
        role = request.form.get("role")
        user_id = request.form.get("user_id", type=int)
        user = None
        if user_id:
            if role == "member":
                user = db.get(Member, user_id)
            elif role == "trainer":
                user = db.get(Trainer, user_id)
            elif role == "admin":
                user = db.get(AdminStaff, user_id)
        if user is None:
            flash("Choose an account to log in.", "error")
            return redirect(url_for("auth.login"))

        session["role"] = role
        session["user_id"] = user_id
        session["name"] = user.full_name
        flash("Logged in as " + user.full_name + " (" + role + ").", "success")
        if role == "member":
            return redirect(url_for("member.dashboard"))
        elif role == "trainer":
            return redirect(url_for("trainer.availability"))
        else:
            return redirect(url_for("admin.rooms"))

    # already logged in -> go to your home page
    if session.get("role") == "member":
        return redirect(url_for("member.dashboard"))
    if session.get("role") == "trainer":
        return redirect(url_for("trainer.availability"))
    if session.get("role") == "admin":
        return redirect(url_for("admin.rooms"))

    accounts = {
        "member": db.query(Member).order_by(Member.last_name).all(),
        "trainer": db.query(Trainer).order_by(Trainer.last_name).all(),
        "admin": db.query(AdminStaff).order_by(AdminStaff.last_name).all(),
    }
    return render_template("auth/login.html", accounts=accounts)


@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
