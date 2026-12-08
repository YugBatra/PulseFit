"""Admin pages: room booking, equipment maintenance, class management, billing."""
from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import select

from models import PAYMENT_METHODS, PRIORITIES, SERVICE_TYPES, GroupClass, Member, Room, Trainer

from .. import current_user_id, get_db, role_required
from ..services import admin_service as svc
from ..services.common import BusinessRuleError, combine, parse_date

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _rooms_and_trainers(db):
    return (db.scalars(select(Room).order_by(Room.name)).all(),
            db.scalars(select(Trainer).order_by(Trainer.last_name)).all())


# ---------------------------------------------------------------- rooms
@bp.route("/")
@bp.route("/rooms")
@role_required("admin")
def rooms():
    db = get_db()
    try:
        day = parse_date(request.args.get("date") or date.today().isoformat())
    except BusinessRuleError:
        day = date.today()
    return render_template("admin/rooms.html", day=day, prev_day=day - timedelta(days=1),
                           next_day=day + timedelta(days=1), **svc.room_day_view(db, day),
                           upcoming=svc.upcoming_bookings(db),
                           all_rooms=db.scalars(select(Room).order_by(Room.name)).all())


@bp.post("/rooms/assign")
@role_required("admin")
def assign_room():
    f = request.form
    message = svc.assign_room(get_db(), f.get("booking_type"), f.get("booking_id", type=int),
                              f.get("room_id", type=int))
    flash(message, "success")
    return redirect(request.referrer or url_for("admin.rooms"))


# ---------------------------------------------------------------- equipment
@bp.route("/equipment")
@role_required("admin")
def equipment():
    return render_template("admin/equipment.html", priorities=PRIORITIES,
                           **svc.equipment_overview(get_db()))


@bp.post("/equipment/report")
@role_required("admin")
def report_issue():
    f = request.form
    t = svc.report_issue(get_db(), current_user_id(), f.get("equipment_id", type=int),
                         f.get("issue"), f.get("priority"))
    flash(f"Ticket #{t.ticket_id} opened for {t.equipment.name} "
          f"(now {t.equipment.status.replace('_', ' ')}).", "success")
    return redirect(url_for("admin.equipment"))


@bp.post("/equipment/tickets/<int:ticket_id>/assign")
@role_required("admin")
def assign_ticket(ticket_id):
    t = svc.assign_ticket(get_db(), ticket_id, request.form.get("assigned_to"))
    flash(f"Ticket #{t.ticket_id} assigned to {t.assigned_to}.", "success")
    return redirect(url_for("admin.equipment"))


@bp.post("/equipment/tickets/<int:ticket_id>/resolve")
@role_required("admin")
def resolve_ticket(ticket_id):
    t = svc.resolve_ticket(get_db(), ticket_id, request.form.get("resolution_notes"))
    flash(f"Ticket #{t.ticket_id} resolved. {t.equipment.name} is "
          f"{t.equipment.status.replace('_', ' ')}.", "success")
    return redirect(url_for("admin.equipment"))


# ---------------------------------------------------------------- classes
@bp.route("/classes", methods=["GET", "POST"])
@role_required("admin")
def classes():
    db = get_db()
    if request.method == "POST":
        f = request.form
        c = svc.create_class(db, name=f.get("name"), description=f.get("description"),
                             trainer_id=f.get("trainer_id", type=int),
                             room_id=f.get("room_id", type=int),
                             start=combine(f.get("date"), f.get("start_time")),
                             duration=f.get("duration"), capacity=f.get("capacity"))
        flash(f'"{c.name}" scheduled for {c.start_time:%a %b %d at %H:%M} in {c.room.name}.',
              "success")
        return redirect(url_for("admin.classes"))
    show_past = request.args.get("past") == "1"
    rooms, trainers = _rooms_and_trainers(db)
    return render_template("admin/classes.html", classes=svc.all_classes(db, show_past),
                           rooms=rooms, trainers=trainers, show_past=show_past,
                           tomorrow=date.today() + timedelta(days=1))


@bp.route("/classes/<int:class_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_class(class_id):
    db = get_db()
    if request.method == "POST":
        f = request.form
        c = svc.update_class(db, class_id, name=f.get("name"), description=f.get("description"),
                             trainer_id=f.get("trainer_id", type=int),
                             room_id=f.get("room_id", type=int),
                             start=combine(f.get("date"), f.get("start_time")),
                             duration=f.get("duration"), capacity=f.get("capacity"))
        flash(f'"{c.name}" updated.', "success")
        return redirect(url_for("admin.classes"))
    c = db.get(GroupClass, class_id)
    if c is None:
        return redirect(url_for("admin.classes"))
    rooms, trainers = _rooms_and_trainers(db)
    return render_template("admin/class_edit.html", c=c, rooms=rooms, trainers=trainers,
                           duration=int((c.end_time - c.start_time).total_seconds() // 60))


@bp.post("/classes/<int:class_id>/cancel")
@role_required("admin")
def cancel_class(class_id):
    c = svc.cancel_class(get_db(), class_id)
    flash(f'"{c.name}" on {c.start_time:%b %d} was cancelled.', "success")
    return redirect(url_for("admin.classes"))


# ---------------------------------------------------------------- billing
@bp.route("/billing", methods=["GET", "POST"])
@role_required("admin")
def billing():
    db = get_db()
    if request.method == "POST":
        inv = svc.create_invoice(db, current_user_id(), request.form.get("member_id", type=int),
                                 request.form.get("due_date"))
        flash(f"Invoice #{inv.invoice_id} created. Add line items below.", "success")
        return redirect(url_for("admin.invoice", invoice_id=inv.invoice_id))
    status = request.args.get("status") or None
    return render_template("admin/billing.html", invoices=svc.list_invoices(db, status),
                           status=status,
                           members=db.scalars(select(Member).order_by(Member.last_name)).all(),
                           default_due=date.today() + timedelta(days=30))


@bp.route("/billing/<int:invoice_id>")
@role_required("admin")
def invoice(invoice_id):
    db = get_db()
    inv = svc.get_invoice(db, invoice_id)
    return render_template("admin/invoice.html", inv=inv, service_types=SERVICE_TYPES,
                           methods=PAYMENT_METHODS,
                           sessions=svc.unbilled_sessions(db, inv.member_id))


@bp.post("/billing/<int:invoice_id>/items")
@role_required("admin")
def add_item(invoice_id):
    f = request.form
    inv = svc.add_line_item(get_db(), invoice_id, service_type=f.get("service_type"),
                            description=f.get("description"), quantity=f.get("quantity"),
                            unit_price=f.get("unit_price"), pt_session_id=f.get("pt_session_id"))
    flash(f"Line item added. Invoice total is now ${inv.total:,.2f} ({inv.status}).", "success")
    return redirect(url_for("admin.invoice", invoice_id=invoice_id))


@bp.post("/billing/<int:invoice_id>/payments")
@role_required("admin")
def pay(invoice_id):
    f = request.form
    p = svc.record_payment(get_db(), invoice_id, f.get("amount"), f.get("method"))
    flash(f"Payment {p.reference} of ${p.amount:,.2f} recorded. "
          f"Invoice is now {p.invoice.status.replace('_', ' ')}.", "success")
    return redirect(url_for("admin.invoice", invoice_id=invoice_id))


@bp.post("/billing/<int:invoice_id>/void")
@role_required("admin")
def void(invoice_id):
    svc.void_invoice(get_db(), invoice_id)
    flash(f"Invoice #{invoice_id} voided.", "success")
    return redirect(url_for("admin.invoice", invoice_id=invoice_id))
