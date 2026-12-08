"""Trainer pages: schedule, availability, and read-only member lookup."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from models import DAY_NAMES

from .. import current_user_id, get_db, role_required
from ..services import trainer_service as svc

bp = Blueprint("trainer", __name__, url_prefix="/trainer")


@bp.route("/")
@role_required("trainer")
def schedule():
    show_past = request.args.get("past") == "1"
    items = svc.schedule(get_db(), current_user_id(), include_past=show_past)
    return render_template("trainer/schedule.html", items=items, show_past=show_past)


@bp.route("/availability", methods=["GET", "POST"])
@role_required("trainer")
def availability():
    db = get_db()
    if request.method == "POST":
        f = request.form
        slot = svc.add_availability(db, current_user_id(), kind=f.get("kind"),
                                    day_of_week=f.get("day_of_week"),
                                    specific_date=f.get("specific_date"),
                                    start_time=f.get("start_time"), end_time=f.get("end_time"))
        flash(f"Availability added: {slot.label}.", "success")
        return redirect(url_for("trainer.availability"))
    return render_template("trainer/availability.html", days=DAY_NAMES,
                           **svc.list_availability(db, current_user_id()))


@bp.post("/availability/<int:availability_id>/delete")
@role_required("trainer")
def delete_availability(availability_id):
    svc.remove_availability(get_db(), current_user_id(), availability_id)
    flash("Availability slot removed.", "success")
    return redirect(url_for("trainer.availability"))


@bp.route("/members")
@role_required("trainer")
def members():
    q = request.args.get("q", "")
    return render_template("trainer/members.html", q=q,
                           results=svc.search_members(get_db(), current_user_id(), q))


@bp.route("/members/<int:member_id>")
@role_required("trainer")
def member_detail(member_id):
    return render_template("trainer/member_detail.html",
                           **svc.member_detail(get_db(), current_user_id(), member_id))
