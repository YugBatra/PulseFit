# Admin pages: room booking, equipment maintenance, class management, billing

import random
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from sqlalchemy import text

from app import get_db
from app.checks import error_message, room_busy, trainer_busy, trainer_is_available
from models import (PAYMENT_METHODS, PRIORITIES, SERVICE_TYPES, Equipment, GroupClass, Invoice,
                    InvoiceLineItem, MaintenanceTicket, Member, Payment, PTSession, Room, Trainer)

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
    try:
        day = datetime.strptime(request.args.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        day = date.today()
    day_start = datetime.combine(day, datetime.min.time())

    # bookings come from the room_schedule view
    bookings = db.execute(text(
        "SELECT * FROM room_schedule WHERE start_time >= :s AND start_time < :e ORDER BY start_time"),
        {"s": day_start, "e": day_start + timedelta(days=1)}).fetchall()
    upcoming = db.execute(text(
        "SELECT * FROM room_schedule WHERE start_time > :now ORDER BY start_time"),
        {"now": datetime.now()}).fetchall()

    all_rooms = db.query(Room).order_by(Room.room_id).all()
    by_room = {}
    for room in all_rooms:
        by_room[room.room_id] = []
    for b in bookings:
        by_room[b.room_id].append(b)

    rooms_by_name = db.query(Room).order_by(Room.name).all()
    return render_template("admin/rooms.html", day=day, prev_day=day - timedelta(days=1),
                           next_day=day + timedelta(days=1), rooms=all_rooms, by_room=by_room,
                           upcoming=upcoming, all_rooms=rooms_by_name)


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


# ---------------------------------------------------------------- equipment

@admin_bp.route("/equipment")
def equipment():
    r = login_check()
    if r:
        return r
    db = get_db()
    all_equipment = db.query(Equipment).order_by(Equipment.room_id, Equipment.name).all()
    # open tickets first, then in progress, then resolved
    tickets = []
    for status in ["open", "in_progress", "resolved"]:
        tickets = tickets + db.query(MaintenanceTicket).filter(MaintenanceTicket.status == status).order_by(
            MaintenanceTicket.reported_at.desc()).all()
    return render_template("admin/equipment.html", equipment=all_equipment, tickets=tickets,
                           priorities=PRIORITIES)


@admin_bp.route("/equipment/report", methods=["POST"])
def report_issue():
    r = login_check()
    if r:
        return r
    db = get_db()
    equipment_id = request.form.get("equipment_id", type=int)
    issue = request.form.get("issue", "").strip()
    priority = request.form.get("priority")

    item = None
    if equipment_id:
        item = db.get(Equipment, equipment_id)
    if item is None:
        flash("Choose a piece of equipment.", "error")
        return redirect(url_for("admin.equipment"))
    if issue == "":
        flash("Describe the issue.", "error")
        return redirect(url_for("admin.equipment"))
    if priority not in PRIORITIES:
        flash("Choose a priority.", "error")
        return redirect(url_for("admin.equipment"))

    ticket = MaintenanceTicket(equipment_id=equipment_id, reported_by=session["user_id"],
                               issue=issue, priority=priority)
    db.add(ticket)
    # high priority = can't be used anymore
    if priority == "high":
        item.status = "out_of_service"
    elif item.status == "operational":
        item.status = "needs_repair"
    db.commit()
    flash("Ticket #" + str(ticket.ticket_id) + " opened for " + item.name + " (now "
          + item.status.replace("_", " ") + ").", "success")
    return redirect(url_for("admin.equipment"))


@admin_bp.route("/equipment/tickets/<int:ticket_id>/assign", methods=["POST"])
def assign_ticket(ticket_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    ticket = db.get(MaintenanceTicket, ticket_id)
    technician = request.form.get("assigned_to", "").strip()
    if ticket is None:
        flash("Ticket not found.", "error")
    elif ticket.status == "resolved":
        flash("That ticket is already resolved.", "error")
    elif technician == "":
        flash("Enter who the repair is assigned to.", "error")
    else:
        ticket.assigned_to = technician
        ticket.status = "in_progress"
        db.commit()
        flash("Ticket #" + str(ticket_id) + " assigned to " + technician + ".", "success")
    return redirect(url_for("admin.equipment"))


@admin_bp.route("/equipment/tickets/<int:ticket_id>/resolve", methods=["POST"])
def resolve_ticket(ticket_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    ticket = db.get(MaintenanceTicket, ticket_id)
    notes = request.form.get("resolution_notes", "").strip()
    if ticket is None:
        flash("Ticket not found.", "error")
        return redirect(url_for("admin.equipment"))
    if ticket.status == "resolved":
        flash("That ticket is already resolved.", "error")
        return redirect(url_for("admin.equipment"))
    if notes == "":
        flash("Add resolution notes describing the repair.", "error")
        return redirect(url_for("admin.equipment"))

    ticket.status = "resolved"
    ticket.resolved_at = datetime.now()
    ticket.resolution_notes = notes
    db.flush()
    # if there are no other unresolved tickets the equipment works again
    others = db.query(MaintenanceTicket).filter(MaintenanceTicket.equipment_id == ticket.equipment_id,
                                                MaintenanceTicket.status != "resolved").count()
    if others == 0:
        ticket.equipment.status = "operational"
    db.commit()
    flash("Ticket #" + str(ticket_id) + " resolved. " + ticket.equipment.name + " is "
          + ticket.equipment.status.replace("_", " ") + ".", "success")
    return redirect(url_for("admin.equipment"))


# ---------------------------------------------------------------- class management

def check_class_form(db, form, class_id=None):
    # reads + validates the create/edit class form.
    # returns (error message, values). error is None if everything is ok
    name = form.get("name", "").strip()
    description = form.get("description", "").strip()
    trainer_id = form.get("trainer_id", type=int)
    room_id = form.get("room_id", type=int)
    if name == "":
        return "Give the class a name.", None
    try:
        start = datetime.strptime(form.get("date", "") + " " + form.get("start_time", ""), "%Y-%m-%d %H:%M")
    except ValueError:
        return "Please enter a valid date and start time.", None
    try:
        duration = int(form.get("duration", ""))
        capacity = int(form.get("capacity", ""))
    except ValueError:
        return "Duration and capacity must be whole numbers.", None
    if duration < 15 or duration > 180:
        return "Classes run between 15 and 180 minutes.", None
    if capacity < 1:
        return "Capacity must be at least 1.", None
    if start <= datetime.now():
        return "Classes must be scheduled in the future.", None

    trainer = None
    room = None
    if trainer_id:
        trainer = db.get(Trainer, trainer_id)
    if room_id:
        room = db.get(Room, room_id)
    if trainer is None or room is None:
        return "Choose a trainer and a room.", None

    end = start + timedelta(minutes=duration)
    if capacity > room.capacity:
        return room.name + " only fits " + str(room.capacity) + " people.", None
    if not trainer_is_available(db, trainer_id, start, end):
        return trainer.full_name + " is not available " + start.strftime("%a %b %d %H:%M") + "-" + end.strftime("%H:%M") + ".", None
    busy = trainer_busy(db, trainer_id, start, end, skip_class=class_id)
    if busy:
        return trainer.full_name + " is already teaching: " + busy + ".", None
    busy = room_busy(db, room_id, start, end, skip_class=class_id)
    if busy:
        return room.name + " is already booked: " + busy + ".", None

    values = {"name": name, "description": description or None, "trainer_id": trainer_id,
              "room_id": room_id, "start": start, "end": end, "capacity": capacity, "room": room}
    return None, values


@admin_bp.route("/classes", methods=["GET", "POST"])
def classes():
    r = login_check()
    if r:
        return r
    db = get_db()

    if request.method == "POST":
        error, v = check_class_form(db, request.form)
        if error:
            flash(error, "error")
            return redirect(url_for("admin.classes"))
        new_class = GroupClass(name=v["name"], description=v["description"], trainer_id=v["trainer_id"],
                               room_id=v["room_id"], start_time=v["start"], end_time=v["end"],
                               capacity=v["capacity"])
        db.add(new_class)
        db.commit()
        flash('"' + new_class.name + '" scheduled for ' + v["start"].strftime("%a %b %d at %H:%M")
              + " in " + v["room"].name + ".", "success")
        return redirect(url_for("admin.classes"))

    show_past = request.args.get("past") == "1"
    q = db.query(GroupClass)
    if not show_past:
        q = q.filter(GroupClass.end_time > datetime.now())
    class_list = q.order_by(GroupClass.start_time).all()
    return render_template("admin/classes.html", classes=class_list,
                           rooms=db.query(Room).order_by(Room.name).all(),
                           trainers=db.query(Trainer).order_by(Trainer.last_name).all(),
                           show_past=show_past, tomorrow=date.today() + timedelta(days=1),
                           now=datetime.now())


@admin_bp.route("/classes/<int:class_id>/edit", methods=["GET", "POST"])
def edit_class(class_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    c = db.get(GroupClass, class_id)
    if c is None:
        return redirect(url_for("admin.classes"))

    if request.method == "POST":
        if c.status != "scheduled":
            flash("Only scheduled classes can be edited.", "error")
            return redirect(url_for("admin.classes"))
        error, v = check_class_form(db, request.form, class_id=class_id)
        if error is None and v["capacity"] < c.spots_taken:
            error = (str(c.spots_taken) + " members are already registered; capacity can't go below that.")
        if error:
            flash(error, "error")
            return redirect(url_for("admin.edit_class", class_id=class_id))
        c.name = v["name"]
        c.description = v["description"]
        c.trainer_id = v["trainer_id"]
        c.room_id = v["room_id"]
        c.start_time = v["start"]
        c.end_time = v["end"]
        c.capacity = v["capacity"]
        db.commit()
        flash('"' + c.name + '" updated.', "success")
        return redirect(url_for("admin.classes"))

    duration = int((c.end_time - c.start_time).total_seconds() // 60)
    return render_template("admin/class_edit.html", c=c, duration=duration,
                           rooms=db.query(Room).order_by(Room.name).all(),
                           trainers=db.query(Trainer).order_by(Trainer.last_name).all())


@admin_bp.route("/classes/<int:class_id>/cancel", methods=["POST"])
def cancel_class(class_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    c = db.get(GroupClass, class_id)
    if c is None or c.status != "scheduled":
        flash("Only scheduled classes can be cancelled.", "error")
        return redirect(url_for("admin.classes"))
    c.status = "cancelled"
    db.commit()
    flash('"' + c.name + '" on ' + c.start_time.strftime("%b %d") + " was cancelled.", "success")
    return redirect(url_for("admin.classes"))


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


def get_unbilled_sessions(db, member_id):
    # PT sessions of this member that aren't on any invoice yet
    billed = []
    for item in db.query(InvoiceLineItem).filter(InvoiceLineItem.pt_session_id != None).all():
        billed.append(item.pt_session_id)
    return db.query(PTSession).filter(PTSession.member_id == member_id,
                                      PTSession.status != "cancelled",
                                      PTSession.session_id.not_in(billed)).order_by(PTSession.start_time).all()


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
                           methods=PAYMENT_METHODS, sessions=get_unbilled_sessions(db, inv.member_id))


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
    session_id = request.form.get("pt_session_id", type=int)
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

    if session_id:
        if service_type != "pt_session":
            flash("Only PT-session lines can be linked to a session.", "error")
            return redirect(back)
        ok = False
        for s in get_unbilled_sessions(db, inv.member_id):
            if s.session_id == session_id:
                ok = True
                if description == "":
                    description = "PT session with " + s.trainer.full_name + " on " + s.start_time.strftime("%b %d")
        if not ok:
            flash("That session isn't this member's, or it's already billed.", "error")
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
                           description=description, quantity=quantity, unit_price=price,
                           pt_session_id=session_id))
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


@admin_bp.route("/billing/<int:invoice_id>/void", methods=["POST"])
def void(invoice_id):
    r = login_check()
    if r:
        return r
    db = get_db()
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        flash("Invoice not found.", "error")
        return redirect(url_for("admin.billing"))
    if len(inv.payments) > 0:
        flash("This invoice has payments recorded, so it can't be voided.", "error")
    elif inv.status == "void":
        flash("This invoice is already void.", "error")
    else:
        inv.status = "void"
        db.commit()
        flash("Invoice #" + str(invoice_id) + " voided.", "success")
    return redirect(url_for("admin.invoice", invoice_id=invoice_id))
