"""Login / logout. Users pick their account from the database (no passwords -
authentication is out of scope for this course project)."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import select

from models import AdminStaff, Member, Trainer

from .. import get_db

bp = Blueprint("auth", __name__)

ROLE_MODELS = {"member": Member, "trainer": Trainer, "admin": AdminStaff}
HOME = {"member": "member.dashboard", "trainer": "trainer.schedule", "admin": "admin.rooms"}


@bp.route("/", methods=["GET", "POST"])
def login():
    db = get_db()
    if request.method == "POST":
        role = request.form.get("role")
        model = ROLE_MODELS.get(role)
        user = db.get(model, int(request.form.get("user_id") or 0)) if model else None
        if user is None:
            flash("Choose an account to log in.", "error")
            return redirect(url_for("auth.login"))
        session.update(role=role, user_id=request.form.get("user_id", type=int),
                       name=user.full_name)
        flash(f"Logged in as {user.full_name} ({role}).", "success")
        return redirect(url_for(HOME[role]))

    if session.get("role") in HOME:
        return redirect(url_for(HOME[session["role"]]))
    accounts = {
        "member": db.scalars(select(Member).order_by(Member.last_name)).all(),
        "trainer": db.scalars(select(Trainer).order_by(Trainer.last_name)).all(),
        "admin": db.scalars(select(AdminStaff).order_by(AdminStaff.last_name)).all(),
    }
    return render_template("auth/login.html", accounts=accounts)


@bp.route("/logout")
def logout():
    for key in ("role", "user_id", "name"):
        session.pop(key, None)
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
