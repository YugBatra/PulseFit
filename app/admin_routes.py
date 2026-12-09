# Admin pages: room booking, billing & payments

import random
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import text

from app import get_db
from app.checks import error_message, room_busy
from models import (PAYMENT_METHODS, SERVICE_TYPES, GroupClass, Invoice, InvoiceLineItem, Member,
                    Payment, PTSession, Room)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def login_check():
    if session.get("role") != "admin":
        flash("Please log in as an admin to view that page.", "error")
        return redirect(url_for("auth.login"))
    return None


# ---------------------------------------------------------------- room booking

@admin_bp.route("/")
@admin_bp.route("/rooms")
def rooms():
    r = login_check()
    if r:
        return r
    db = get_db()
    # upcoming bookings come from the room_schedule view
    upcoming = db.execute(text(
        "SELECT * FROM room_schedule WHERE start_time > :now ORDER BY start_time, title"),
        {"now": datetime.now()}).fetchall()
    all_rooms = db.query(Room).order_by(Room.name).all()
    return render_template("admin/rooms.html", upcoming=upcoming, all_rooms=all_rooms)


@admin_bp.route("/rooms/assign", methods=["POST"])
def assign_room():
    r = login_check()
    if r:
        return r
    db = get_db()
    back = request.referrer or url_for("admin.rooms")
    booking_type = request.form.get("booking_type")
    booking_id = request.form.get("booking_id", type=int)
    room_id = request.form.get("room_id", type=int)

    room = None
    if room_id:
        room = db.get(Room, room_id)
    if room is None:
        flash("Choose a room.", "error")
        return redirect(back)

    if booking_type == "pt_session":
        booking = db.get(PTSession, booking_id)
        if booking is None or booking.status != "scheduled":
            flash("Only scheduled PT sessions can be moved.", "error")
            return redirect(back)
        label = "PT session for " + booking.member.full_name
        clash = room_busy(db, room_id, booking.start_time, booking.end_time, skip_session=booking_id)
    elif booking_type == "group_class":
        booking = db.get(GroupClass, booking_id)
        if booking is None or booking.status != "scheduled":
            flash("Only scheduled classes can be moved.", "error")
            return redirect(back)
        if room.capacity < booking.capacity:
            flash(room.name + " holds " + str(room.capacity) + " people but " + booking.name + " allows "
                  + str(booking.capacity) + ". Lower the class capacity or choose a larger room.", "error")
            return redirect(back)
        label = booking.name
        clash = room_busy(db, room_id, booking.start_time, booking.end_time, skip_class=booking_id)
    else:
        flash("Unknown booking type.", "error")
        return redirect(back)

    if booking.start_time <= datetime.now():
        flash("Past bookings cannot be moved.", "error")
        return redirect(back)
    if booking.room_id == room_id:
        flash(label + " is already in " + room.name + ".", "error")
        return redirect(back)
    if clash:
        flash(room.name + " is double-booked at that time: " + clash + ".", "error")
        return redirect(back)

    booking.room_id = room_id
    db.commit()
    flash(label + " moved to " + room.name + ".", "success")
    return redirect(back)


# ---------------------------------------------------------------- billing

@admin_bp.route("/billing", methods=["GET", "POST"])
def billing():
    r = login_check()
    if r:
        return r
    db = get_db()

    if request.method == "POST":
        member_id = request.form.get("member_id", type=int)
        member = None
        if member_id:
            member = db.get(Member, member_id)
        if member is None:
            flash("Choose a member.", "error")
            return redirect(url_for("admin.billing"))
        try:
            due = datetime.strptime(request.form.get("due_date", ""), "%Y-%m-%d").date()
        except ValueError:
            flash("Please enter a valid due date.", "error")
            return redirect(url_for("admin.billing"))
        if due < date.today():
            flash("The due date cannot be in the past.", "error")
            return redirect(url_for("admin.billing"))
        inv = Invoice(member_id=member_id, created_by=session["user_id"], issued_on=date.today(),
                      due_date=due)
        db.add(inv)
        db.commit()
        flash("Invoice #" + str(inv.invoice_id) + " created. Add line items below.", "success")
        return redirect(url_for("admin.invoice", invoice_id=inv.invoice_id))

    status = request.args.get("status") or None
    q = db.query(Invoice)
    if status:
        q = q.filter(Invoice.status == status)
    invoices = q.order_by(Invoice.invoice_id.desc()).all()
    return render_template("admin/billing.html", invoices=invoices, status=status,
                           members=db.query(Member).order_by(Member.last_name).all(),
                           default_due=date.today() + timedelta(days=30))


@admin_bp.route("/billing/<int:invoice_id>")
def invoice(invoice_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        flash("Invoice not found.", "error")
        return redirect(url_for("admin.billing"))
    return render_template("admin/invoice.html", inv=inv, service_types=SERVICE_TYPES,
                           methods=PAYMENT_METHODS)


@admin_bp.route("/billing/<int:invoice_id>/items", methods=["POST"])
def add_item(invoice_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    back = url_for("admin.invoice", invoice_id=invoice_id)
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        flash("Invoice not found.", "error")
        return redirect(url_for("admin.billing"))
    if inv.status == "void":
        flash("You can't add charges to a void invoice.", "error")
        return redirect(back)

    service_type = request.form.get("service_type")
    description = request.form.get("description", "").strip()
    if service_type not in SERVICE_TYPES:
        flash("Choose a service type.", "error")
        return redirect(back)
    try:
        quantity = int(request.form.get("quantity", ""))
    except ValueError:
        flash("Quantity must be a whole number.", "error")
        return redirect(back)
    try:
        price = Decimal(request.form.get("unit_price", "").strip())
    except InvalidOperation:
        flash("Unit price must be a number.", "error")
        return redirect(back)

    if description == "":
        flash("Add a description for the line item.", "error")
        return redirect(back)

    # next line number for this invoice
    line_no = 1
    for item in inv.line_items:
        if item.line_no >= line_no:
            line_no = item.line_no + 1

    db.add(InvoiceLineItem(invoice_id=invoice_id, line_no=line_no, service_type=service_type,
                           description=description, quantity=quantity, unit_price=price))
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        flash(error_message(e), "error")
        return redirect(back)
    # the invoice status was updated by the trg_line_item_status trigger
    inv = db.get(Invoice, invoice_id)
    flash("Line item added. Invoice total is now " + "${:,.2f}".format(inv.total) + " ("
          + inv.status + ").", "success")
    return redirect(back)


@admin_bp.route("/billing/<int:invoice_id>/payments", methods=["POST"])
def pay(invoice_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    back = url_for("admin.invoice", invoice_id=invoice_id)
    method = request.form.get("method")
    if method not in PAYMENT_METHODS:
        flash("Choose a payment method.", "error")
        return redirect(back)
    try:
        amount = Decimal(request.form.get("amount", "").strip())
    except InvalidOperation:
        flash("Amount must be a number.", "error")
        return redirect(back)
    if amount <= 0:
        flash("Payment amount must be greater than zero.", "error")
        return redirect(back)

    # payments are fake so just make up a reference number
    reference = "SIM-" + str(random.randint(100000, 999999))
    payment = Payment(invoice_id=invoice_id, amount=amount, method=method, reference=reference)
    db.add(payment)
    try:
        # trg_payment_validate checks the balance, trg_payment_status updates the invoice
        db.commit()
    except Exception as e:
        db.rollback()
        flash(error_message(e), "error")
        return redirect(back)
    inv = db.get(Invoice, invoice_id)
    flash("Payment " + reference + " of " + "${:,.2f}".format(amount) + " recorded. Invoice is now "
          + inv.status.replace("_", " ") + ".", "success")
    return redirect(back)
