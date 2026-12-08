"""Database objects that live beside the tables: 2 views, 4 triggers, plus indexes.

Views and triggers have no first-class ORM equivalent, so this is the one
place raw SQL is used. It is attached to the ORM metadata through
SQLAlchemy DDL events, which means Base.metadata.create_all() builds
tables, indexes, views and triggers in one call, and drop_all() removes them.

The views are then mapped to read-only ORM classes (RoomSchedule,
MemberDashboard) so the application still queries them through the ORM.

Note: in DDL() strings a literal percent sign must be written as %% .
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DDL, Column, DateTime, Integer, Numeric, String, Table, event
from sqlalchemy.orm import Mapped

from .base import Base, view_metadata

# ---------------------------------------------------------------------------
# VIEW 1: room_schedule - every active booking of a room (PT sessions + classes)
#   Used for room double-booking checks and trainer conflict checks.
# ---------------------------------------------------------------------------
ROOM_SCHEDULE_VIEW = """
CREATE VIEW room_schedule AS
SELECT 'pt_session'::varchar(20)       AS booking_type,
       s.session_id                    AS booking_id,
       s.room_id, s.trainer_id, s.member_id,
       ('PT: ' || m.first_name || ' ' || m.last_name)::varchar(120) AS title,
       s.start_time, s.end_time
FROM pt_session s
JOIN member m ON m.member_id = s.member_id
WHERE s.status = 'scheduled'
UNION ALL
SELECT 'group_class', c.class_id, c.room_id, c.trainer_id, NULL,
       ('Class: ' || c.name)::varchar(120), c.start_time, c.end_time
FROM group_class c
WHERE c.status = 'scheduled'
"""

# ---------------------------------------------------------------------------
# VIEW 2: member_dashboard - one row per member summarising their dashboard
#   (latest value of each metric, active goals, past classes, upcoming bookings)
# ---------------------------------------------------------------------------
MEMBER_DASHBOARD_VIEW = """
CREATE VIEW member_dashboard AS
SELECT m.member_id,
       (SELECT max(h.recorded_at) FROM health_metric h
         WHERE h.member_id = m.member_id)                                   AS last_metric_at,
       (SELECT h.weight_kg FROM health_metric h WHERE h.member_id = m.member_id
         AND h.weight_kg IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1)   AS latest_weight_kg,
       (SELECT h.height_cm FROM health_metric h WHERE h.member_id = m.member_id
         AND h.height_cm IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1)   AS latest_height_cm,
       (SELECT h.resting_heart_rate FROM health_metric h WHERE h.member_id = m.member_id
         AND h.resting_heart_rate IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1)
                                                                            AS latest_heart_rate,
       (SELECT h.body_fat_pct FROM health_metric h WHERE h.member_id = m.member_id
         AND h.body_fat_pct IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1) AS latest_body_fat_pct,
       (SELECT count(*) FROM fitness_goal g
         WHERE g.member_id = m.member_id AND g.status = 'active')           AS active_goals,
       (SELECT count(*) FROM class_registration r
          JOIN group_class c ON c.class_id = r.class_id
         WHERE r.member_id = m.member_id AND c.status <> 'cancelled'
           AND c.end_time < LOCALTIMESTAMP)                                 AS past_classes,
       (SELECT count(*) FROM class_registration r
          JOIN group_class c ON c.class_id = r.class_id
         WHERE r.member_id = m.member_id AND c.status = 'scheduled'
           AND c.start_time > LOCALTIMESTAMP)                               AS upcoming_classes,
       (SELECT count(*) FROM pt_session s
         WHERE s.member_id = m.member_id AND s.status = 'scheduled'
           AND s.start_time > LOCALTIMESTAMP)                               AS upcoming_sessions
FROM member m
"""

# ---------------------------------------------------------------------------
# TRIGGER 1: a trainer's availability slots may not overlap.
#   Recurring slots clash with recurring slots on the same weekday, one-off
#   slots clash with one-off slots on the same date, and a one-off slot clashes
#   with a recurring slot on the weekday that date falls on.
# ---------------------------------------------------------------------------
AVAILABILITY_FN = """
CREATE OR REPLACE FUNCTION fn_availability_no_overlap() RETURNS trigger AS $$
DECLARE
    clash trainer_availability%%ROWTYPE;
BEGIN
    SELECT * INTO clash
    FROM trainer_availability a
    WHERE a.trainer_id = NEW.trainer_id
      AND a.availability_id <> NEW.availability_id
      AND NEW.start_time < a.end_time
      AND NEW.end_time   > a.start_time
      AND (   (NEW.day_of_week   IS NOT NULL AND a.day_of_week = NEW.day_of_week)
           OR (NEW.specific_date IS NOT NULL AND a.specific_date = NEW.specific_date)
           OR (NEW.day_of_week   IS NOT NULL AND a.specific_date IS NOT NULL
               AND EXTRACT(ISODOW FROM a.specific_date) = NEW.day_of_week)
           OR (NEW.specific_date IS NOT NULL AND a.day_of_week IS NOT NULL
               AND a.day_of_week = EXTRACT(ISODOW FROM NEW.specific_date)))
    LIMIT 1;

    IF FOUND THEN
        RAISE EXCEPTION 'This slot overlaps an existing availability window (%% to %%)',
            to_char(clash.start_time, 'HH24:MI'), to_char(clash.end_time, 'HH24:MI');
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
AVAILABILITY_TRG = """
CREATE TRIGGER trg_availability_no_overlap
BEFORE INSERT OR UPDATE ON trainer_availability
FOR EACH ROW EXECUTE FUNCTION fn_availability_no_overlap()
"""

# ---------------------------------------------------------------------------
# TRIGGER 2: a class registration is refused once the class is full or cancelled.
#   The class row is locked (FOR UPDATE) so two simultaneous sign-ups cannot
#   both take the last spot.
# ---------------------------------------------------------------------------
CAPACITY_FN = """
CREATE OR REPLACE FUNCTION fn_class_capacity() RETURNS trigger AS $$
DECLARE
    cls   group_class%%ROWTYPE;
    taken INT;
BEGIN
    SELECT * INTO cls FROM group_class WHERE class_id = NEW.class_id FOR UPDATE;
    IF cls.status = 'cancelled' THEN
        RAISE EXCEPTION 'Class "%%" has been cancelled', cls.name;
    END IF;
    SELECT count(*) INTO taken FROM class_registration WHERE class_id = NEW.class_id;
    IF taken >= cls.capacity THEN
        RAISE EXCEPTION 'Class "%%" is full (%% of %% spots taken)', cls.name, taken, cls.capacity;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
CAPACITY_TRG = """
CREATE TRIGGER trg_class_capacity
BEFORE INSERT ON class_registration
FOR EACH ROW EXECUTE FUNCTION fn_class_capacity()
"""

# ---------------------------------------------------------------------------
# TRIGGERS 3 + 4: billing integrity.
#   * trg_payment_validate rejects payments on void invoices and overpayments.
#   * trg_payment_status / trg_line_item_status keep invoice.status in sync
#     (unpaid -> partially_paid -> paid) whenever money or line items change.
# ---------------------------------------------------------------------------
REFRESH_STATUS_FN = """
CREATE OR REPLACE FUNCTION refresh_invoice_status(p_invoice INT) RETURNS void AS $$
DECLARE
    cur   VARCHAR;
    total NUMERIC;
    paid  NUMERIC;
BEGIN
    SELECT status INTO cur FROM invoice WHERE invoice_id = p_invoice;
    IF cur IS NULL OR cur = 'void' THEN
        RETURN;
    END IF;
    SELECT COALESCE(SUM(quantity * unit_price), 0) INTO total
      FROM invoice_line_item WHERE invoice_id = p_invoice;
    SELECT COALESCE(SUM(amount), 0) INTO paid
      FROM payment WHERE invoice_id = p_invoice;
    UPDATE invoice
       SET status = CASE WHEN total > 0 AND paid >= total THEN 'paid'
                         WHEN paid > 0                    THEN 'partially_paid'
                         ELSE 'unpaid' END
     WHERE invoice_id = p_invoice;
END;
$$ LANGUAGE plpgsql
"""
STATUS_TRIGGER_FN = """
CREATE OR REPLACE FUNCTION fn_refresh_invoice_status() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM refresh_invoice_status(OLD.invoice_id);
    ELSE
        PERFORM refresh_invoice_status(NEW.invoice_id);
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql
"""
PAYMENT_VALIDATE_FN = """
CREATE OR REPLACE FUNCTION fn_payment_validate() RETURNS trigger AS $$
DECLARE
    inv_status VARCHAR;
    total      NUMERIC;
    paid       NUMERIC;
BEGIN
    SELECT status INTO inv_status FROM invoice WHERE invoice_id = NEW.invoice_id FOR UPDATE;
    IF inv_status = 'void' THEN
        RAISE EXCEPTION 'Invoice #%% is void and cannot accept payments', NEW.invoice_id;
    END IF;
    SELECT COALESCE(SUM(quantity * unit_price), 0) INTO total
      FROM invoice_line_item WHERE invoice_id = NEW.invoice_id;
    SELECT COALESCE(SUM(amount), 0) INTO paid
      FROM payment WHERE invoice_id = NEW.invoice_id;
    IF paid + NEW.amount > total THEN
        RAISE EXCEPTION 'Payment of $%% exceeds the outstanding balance of $%%',
            NEW.amount, total - paid;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
PAYMENT_VALIDATE_TRG = """
CREATE TRIGGER trg_payment_validate
BEFORE INSERT ON payment
FOR EACH ROW EXECUTE FUNCTION fn_payment_validate()
"""
PAYMENT_STATUS_TRG = """
CREATE TRIGGER trg_payment_status
AFTER INSERT OR DELETE ON payment
FOR EACH ROW EXECUTE FUNCTION fn_refresh_invoice_status()
"""
LINE_ITEM_STATUS_TRG = """
CREATE TRIGGER trg_line_item_status
AFTER INSERT OR UPDATE OR DELETE ON invoice_line_item
FOR EACH ROW EXECUTE FUNCTION fn_refresh_invoice_status()
"""

CREATE_STATEMENTS = [
    ROOM_SCHEDULE_VIEW, MEMBER_DASHBOARD_VIEW,
    AVAILABILITY_FN, AVAILABILITY_TRG,
    CAPACITY_FN, CAPACITY_TRG,
    REFRESH_STATUS_FN, STATUS_TRIGGER_FN, PAYMENT_VALIDATE_FN,
    PAYMENT_VALIDATE_TRG, PAYMENT_STATUS_TRG, LINE_ITEM_STATUS_TRG,
]
DROP_STATEMENTS = [
    "DROP VIEW IF EXISTS member_dashboard CASCADE",
    "DROP VIEW IF EXISTS room_schedule CASCADE",
]

for stmt in CREATE_STATEMENTS:
    event.listen(Base.metadata, "after_create", DDL(stmt))
for stmt in DROP_STATEMENTS:
    event.listen(Base.metadata, "before_drop", DDL(stmt))


# ---------------------------------------------------------------------------
# Read-only ORM mappings of the two views
# ---------------------------------------------------------------------------
class RoomSchedule(Base):
    __table__ = Table(
        "room_schedule", view_metadata,
        Column("booking_type", String(20), primary_key=True),
        Column("booking_id", Integer, primary_key=True),
        Column("room_id", Integer),
        Column("trainer_id", Integer),
        Column("member_id", Integer),
        Column("title", String(120)),
        Column("start_time", DateTime),
        Column("end_time", DateTime),
    )

    booking_type: Mapped[str]
    booking_id: Mapped[int]
    room_id: Mapped[int]
    trainer_id: Mapped[int]
    member_id: Mapped[int | None]
    title: Mapped[str]
    start_time: Mapped[datetime]
    end_time: Mapped[datetime]


class MemberDashboard(Base):
    __table__ = Table(
        "member_dashboard", view_metadata,
        Column("member_id", Integer, primary_key=True),
        Column("last_metric_at", DateTime),
        Column("latest_weight_kg", Numeric(5, 1)),
        Column("latest_height_cm", Numeric(5, 1)),
        Column("latest_heart_rate", Integer),
        Column("latest_body_fat_pct", Numeric(4, 1)),
        Column("active_goals", Integer),
        Column("past_classes", Integer),
        Column("upcoming_classes", Integer),
        Column("upcoming_sessions", Integer),
    )

    member_id: Mapped[int]
    last_metric_at: Mapped[datetime | None]
    latest_weight_kg: Mapped[Decimal | None]
    latest_height_cm: Mapped[Decimal | None]
    latest_heart_rate: Mapped[int | None]
    latest_body_fat_pct: Mapped[Decimal | None]
    active_goals: Mapped[int]
    past_classes: Mapped[int]
    upcoming_classes: Mapped[int]
    upcoming_sessions: Mapped[int]
