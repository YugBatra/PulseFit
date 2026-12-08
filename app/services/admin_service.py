"""Admin operations: room booking, equipment maintenance, class management, billing."""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from models import (PAYMENT_METHODS, PRIORITIES, SERVICE_TYPES, Equipment, GroupClass,
                    Invoice, InvoiceLineItem, MaintenanceTicket, Member, Payment, PTSession,
                    Room, RoomSchedule, Trainer)

from .common import (BusinessRuleError, describe, parse_date, room_conflict, save,
                     trainer_conflict, trainer_is_available)


def _money(value, label="Amount") -> Decimal:
    try:
        amount = Decimal(str(value).strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, AttributeError):
        raise BusinessRuleError(f"{label} must be a number.")
    return amount


# ---------------------------------------------------------------- 10. room booking
def room_day_view(db: Session, day: date) -> dict:
    start = datetime.combine(day, datetime.min.time())
    bookings = db.scalars(
        select(RoomSchedule)                                   # mapped VIEW room_schedule
        .where(RoomSchedule.start_time >= start,
               RoomSchedule.start_time < start + timedelta(days=1))
        .order_by(RoomSchedule.start_time)
    ).all()
    rooms = db.scalars(select(Room).order_by(Room.room_id)).all()
    by_room = {r.room_id: [b for b in bookings if b.room_id == r.room_id] for r in rooms}
    return {"rooms": rooms, "by_room": by_room}


def upcoming_bookings(db: Session) -> list[RoomSchedule]:
    return list(db.scalars(select(RoomSchedule)
                           .where(RoomSchedule.start_time > datetime.now())
                           .order_by(RoomSchedule.start_time)))


def assign_room(db: Session, booking_type: str, booking_id: int, room_id: int) -> str:
    room = db.get(Room, room_id) if room_id else None
    if room is None:
        raise BusinessRuleError("Choose a room.")
    if booking_type == "pt_session":
        booking = db.get(PTSession, booking_id)
        if booking is None or booking.status != "scheduled":
            raise BusinessRuleError("Only scheduled PT sessions can be moved.")
        label = f"PT session for {booking.member.full_name}"
    elif booking_type == "group_class":
        booking = db.get(GroupClass, booking_id)
        if booking is None or booking.status != "scheduled":
            raise BusinessRuleError("Only scheduled classes can be moved.")
        if room.capacity < booking.capacity:
            raise BusinessRuleError(
                f"{room.name} holds {room.capacity} people but {booking.name} allows "
                f"{booking.capacity}. Lower the class capacity or choose a larger room.")
        label = booking.name
    else:
        raise BusinessRuleError("Unknown booking type.")
    if booking.start_time <= datetime.now():
        raise BusinessRuleError("Past bookings cannot be moved.")
    if booking.room_id == room_id:
        raise BusinessRuleError(f"{label} is already in {room.name}.")

    clash = room_conflict(db, room_id, booking.start_time, booking.end_time,
                          exclude=(booking_type, booking_id))
    if clash:
        raise BusinessRuleError(f"{room.name} is double-booked at that time: {describe(clash)}.")
    booking.room_id = room_id
    save(db)
    return f"{label} moved to {room.name}."


# ---------------------------------------------------------------- 11. equipment maintenance
def equipment_overview(db: Session) -> dict:
    equipment = db.scalars(select(Equipment).options(joinedload(Equipment.room))
                           .order_by(Equipment.room_id, Equipment.name)).all()
    tickets = db.scalars(
        select(MaintenanceTicket)
        .options(joinedload(MaintenanceTicket.equipment).joinedload(Equipment.room),
                 joinedload(MaintenanceTicket.reporter))
        .order_by(MaintenanceTicket.status != "open", MaintenanceTicket.status == "resolved",
                  MaintenanceTicket.reported_at.desc())
    ).all()
    return {"equipment": equipment, "tickets": tickets}


def report_issue(db: Session, admin_id: int, equipment_id: int, issue: str,
                 priority: str) -> MaintenanceTicket:
    equipment = db.get(Equipment, equipment_id) if equipment_id else None
    if equipment is None:
        raise BusinessRuleError("Choose a piece of equipment.")
    if not (issue or "").strip():
        raise BusinessRuleError("Describe the issue.")
    if priority not in PRIORITIES:
        raise BusinessRuleError("Choose a priority.")
    ticket = MaintenanceTicket(equipment_id=equipment_id, reported_by=admin_id,
                               issue=issue.strip(), priority=priority)
    db.add(ticket)
    if priority == "high":
        equipment.status = "out_of_service"
    elif equipment.status == "operational":
        equipment.status = "needs_repair"
    save(db)
    return ticket


def assign_ticket(db: Session, ticket_id: int, technician: str) -> MaintenanceTicket:
    ticket = db.get(MaintenanceTicket, ticket_id)
    if ticket is None:
        raise BusinessRuleError("Ticket not found.")
    if ticket.status == "resolved":
        raise BusinessRuleError("That ticket is already resolved.")
    if not (technician or "").strip():
        raise BusinessRuleError("Enter who the repair is assigned to.")
    ticket.assigned_to, ticket.status = technician.strip(), "in_progress"
    save(db)
    return ticket


def resolve_ticket(db: Session, ticket_id: int, notes: str) -> MaintenanceTicket:
    ticket = db.get(MaintenanceTicket, ticket_id)
    if ticket is None:
        raise BusinessRuleError("Ticket not found.")
    if ticket.status == "resolved":
        raise BusinessRuleError("That ticket is already resolved.")
    if not (notes or "").strip():
        raise BusinessRuleError("Add resolution notes describing the repair.")
    ticket.status, ticket.resolved_at = "resolved", datetime.now()
    ticket.resolution_notes = notes.strip()
    db.flush()
    still_open = db.scalar(select(func.count()).select_from(MaintenanceTicket).where(
        MaintenanceTicket.equipment_id == ticket.equipment_id,
        MaintenanceTicket.status != "resolved"))
    if not still_open:
        ticket.equipment.status = "operational"
    save(db)
    return ticket


# ---------------------------------------------------------------- 12. class management
def all_classes(db: Session, include_past: bool = False) -> list[GroupClass]:
    stmt = (select(GroupClass).options(joinedload(GroupClass.trainer), joinedload(GroupClass.room))
            .order_by(GroupClass.start_time))
    if not include_past:
        stmt = stmt.where(GroupClass.end_time > datetime.now())
    return list(db.scalars(stmt))


def _validate_class(db, *, class_id, name, trainer_id, room_id, start, duration, capacity):
    if not (name or "").strip():
        raise BusinessRuleError("Give the class a name.")
    try:
        duration, capacity = int(duration), int(capacity)
    except (TypeError, ValueError):
        raise BusinessRuleError("Duration and capacity must be whole numbers.")
    if not 15 <= duration <= 180:
        raise BusinessRuleError("Classes run between 15 and 180 minutes.")
    if capacity < 1:
        raise BusinessRuleError("Capacity must be at least 1.")
    if start <= datetime.now():
        raise BusinessRuleError("Classes must be scheduled in the future.")
    if not trainer_id or not room_id:
        raise BusinessRuleError("Choose a trainer and a room.")
    trainer, room = db.get(Trainer, trainer_id), db.get(Room, room_id)
    if trainer is None or room is None:
        raise BusinessRuleError("Choose a trainer and a room.")
    end = start + timedelta(minutes=duration)
    if capacity > room.capacity:
        raise BusinessRuleError(f"{room.name} only fits {room.capacity} people.")
    if not trainer_is_available(db, trainer.trainer_id, start, end):
        raise BusinessRuleError(f"{trainer.full_name} is not available "
                                f"{start:%a %b %d %H:%M}-{end:%H:%M}.")
    exclude = ("group_class", class_id) if class_id else None
    clash = trainer_conflict(db, trainer.trainer_id, start, end, exclude)
    if clash:
        raise BusinessRuleError(f"{trainer.full_name} is already teaching: {describe(clash)}.")
    clash = room_conflict(db, room.room_id, start, end, exclude)
    if clash:
        raise BusinessRuleError(f"{room.name} is already booked: {describe(clash)}.")
    return end, capacity


def create_class(db: Session, *, name, description, trainer_id, room_id, start: datetime,
                 duration, capacity) -> GroupClass:
    end, capacity = _validate_class(db, class_id=None, name=name, trainer_id=trainer_id,
                                    room_id=room_id, start=start, duration=duration,
                                    capacity=capacity)
    cls = GroupClass(name=name.strip(), description=(description or "").strip() or None,
                     trainer_id=trainer_id, room_id=room_id, start_time=start, end_time=end,
                     capacity=capacity)
    db.add(cls)
    save(db)
    return cls


def update_class(db: Session, class_id: int, *, name, description, trainer_id, room_id,
                 start: datetime, duration, capacity) -> GroupClass:
    cls = db.get(GroupClass, class_id)
    if cls is None or cls.status != "scheduled":
        raise BusinessRuleError("Only scheduled classes can be edited.")
    end, capacity = _validate_class(db, class_id=class_id, name=name, trainer_id=trainer_id,
                                    room_id=room_id, start=start, duration=duration,
                                    capacity=capacity)
    if capacity < cls.spots_taken:
        raise BusinessRuleError(f"{cls.spots_taken} members are already registered; "
                                f"capacity can't go below that.")
    cls.name, cls.description = name.strip(), (description or "").strip() or None
    cls.trainer_id, cls.room_id = trainer_id, room_id
    cls.start_time, cls.end_time, cls.capacity = start, end, capacity
    save(db)
    return cls


def cancel_class(db: Session, class_id: int) -> GroupClass:
    cls = db.get(GroupClass, class_id)
    if cls is None or cls.status != "scheduled":
        raise BusinessRuleError("Only scheduled classes can be cancelled.")
    cls.status = "cancelled"
    save(db)
    return cls


# ---------------------------------------------------------------- 13. billing & payments
def list_invoices(db: Session, status: str | None = None) -> list[Invoice]:
    stmt = select(Invoice).options(joinedload(Invoice.member)).order_by(Invoice.invoice_id.desc())
    if status:
        stmt = stmt.where(Invoice.status == status)
    return list(db.scalars(stmt))


def get_invoice(db: Session, invoice_id: int) -> Invoice:
    invoice = db.scalars(
        select(Invoice).options(joinedload(Invoice.member), joinedload(Invoice.creator),
                                selectinload(Invoice.line_items), selectinload(Invoice.payments))
        .where(Invoice.invoice_id == invoice_id)
    ).first()
    if invoice is None:
        raise BusinessRuleError("Invoice not found.")
    return invoice


def create_invoice(db: Session, admin_id: int, member_id: int, due_date: str) -> Invoice:
    if not member_id or db.get(Member, member_id) is None:
        raise BusinessRuleError("Choose a member.")
    due = parse_date(due_date, "due date")
    if due < date.today():
        raise BusinessRuleError("The due date cannot be in the past.")
    invoice = Invoice(member_id=member_id, created_by=admin_id, issued_on=date.today(),
                      due_date=due)
    db.add(invoice)
    save(db)
    return invoice


def unbilled_sessions(db: Session, member_id: int) -> list[PTSession]:
    billed = select(InvoiceLineItem.pt_session_id).where(InvoiceLineItem.pt_session_id.isnot(None))
    return list(db.scalars(
        select(PTSession).options(joinedload(PTSession.trainer))
        .where(PTSession.member_id == member_id, PTSession.status != "cancelled",
               PTSession.session_id.not_in(billed))
        .order_by(PTSession.start_time)
    ))


def add_line_item(db: Session, invoice_id: int, *, service_type, description, quantity,
                  unit_price, pt_session_id=None) -> Invoice:
    invoice = get_invoice(db, invoice_id)
    if invoice.status == "void":
        raise BusinessRuleError("You can't add charges to a void invoice.")
    if service_type not in SERVICE_TYPES:
        raise BusinessRuleError("Choose a service type.")
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        raise BusinessRuleError("Quantity must be a whole number.")
    price = _money(unit_price, "Unit price")
    session_id = int(pt_session_id) if pt_session_id else None
    if session_id:
        if service_type != "pt_session":
            raise BusinessRuleError("Only PT-session lines can be linked to a session.")
        if session_id not in {s.session_id for s in unbilled_sessions(db, invoice.member_id)}:
            raise BusinessRuleError("That session isn't this member's, or it's already billed.")
        session = db.get(PTSession, session_id)
        description = description or (f"PT session with {session.trainer.full_name} "
                                       f"on {session.start_time:%b %d}")
    if not (description or "").strip():
        raise BusinessRuleError("Add a description for the line item.")
    next_no = (db.scalar(select(func.max(InvoiceLineItem.line_no))
                         .where(InvoiceLineItem.invoice_id == invoice_id)) or 0) + 1
    db.add(InvoiceLineItem(invoice_id=invoice_id, line_no=next_no, service_type=service_type,
                           description=description.strip(), quantity=quantity,
                           unit_price=price, pt_session_id=session_id))
    save(db)
    db.refresh(invoice)          # status was recalculated by trg_line_item_status
    return invoice


def record_payment(db: Session, invoice_id: int, amount, method: str) -> Payment:
    invoice = get_invoice(db, invoice_id)
    if method not in PAYMENT_METHODS:
        raise BusinessRuleError("Choose a payment method.")
    payment = Payment(invoice_id=invoice_id, amount=_money(amount), method=method,
                      reference=f"SIM-{secrets.token_hex(3).upper()}")
    db.add(payment)
    # trg_payment_validate rejects overpayments / void invoices,
    # trg_payment_status then moves the invoice to partially_paid or paid.
    save(db)
    db.refresh(invoice)
    return payment


def void_invoice(db: Session, invoice_id: int) -> Invoice:
    invoice = get_invoice(db, invoice_id)
    if invoice.payments:
        raise BusinessRuleError("This invoice has payments recorded, so it can't be voided.")
    if invoice.status == "void":
        raise BusinessRuleError("This invoice is already void.")
    invoice.status = "void"
    save(db)
    return invoice
