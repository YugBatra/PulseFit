# Views and triggers can't be made with the ORM classes, so they are created here
# with plain SQL after Base.metadata.create_all() makes the tables.

from sqlalchemy import text

# VIEW 1: every active booking of a room (PT sessions and classes together)
ROOM_SCHEDULE_VIEW = """
CREATE VIEW room_schedule AS
SELECT 'pt_session' AS booking_type, s.session_id AS booking_id, s.room_id, s.trainer_id,
       s.member_id, 'PT: ' || m.first_name || ' ' || m.last_name AS title,
       s.start_time, s.end_time
FROM pt_session s JOIN member m ON m.member_id = s.member_id
WHERE s.status = 'scheduled'
UNION ALL
SELECT 'group_class', c.class_id, c.room_id, c.trainer_id, NULL,
       'Class: ' || c.name, c.start_time, c.end_time
FROM group_class c
WHERE c.status = 'scheduled'
"""

# VIEW 2: one row per member with the numbers shown on the member dashboard
MEMBER_DASHBOARD_VIEW = """
CREATE VIEW member_dashboard AS
SELECT m.member_id,
    (SELECT max(h.recorded_at) FROM health_metric h WHERE h.member_id = m.member_id) AS last_metric_at,
    (SELECT h.weight_kg FROM health_metric h WHERE h.member_id = m.member_id
        AND h.weight_kg IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1) AS latest_weight_kg,
    (SELECT h.resting_heart_rate FROM health_metric h WHERE h.member_id = m.member_id
        AND h.resting_heart_rate IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1) AS latest_heart_rate,
    (SELECT h.body_fat_pct FROM health_metric h WHERE h.member_id = m.member_id
        AND h.body_fat_pct IS NOT NULL ORDER BY h.recorded_at DESC LIMIT 1) AS latest_body_fat_pct,
    (SELECT count(*) FROM fitness_goal g WHERE g.member_id = m.member_id
        AND g.status = 'active') AS active_goals,
    (SELECT count(*) FROM class_registration r JOIN group_class c ON c.class_id = r.class_id
        WHERE r.member_id = m.member_id AND c.status <> 'cancelled'
        AND c.end_time < LOCALTIMESTAMP) AS past_classes,
    (SELECT count(*) FROM class_registration r JOIN group_class c ON c.class_id = r.class_id
        WHERE r.member_id = m.member_id AND c.status = 'scheduled'
        AND c.start_time > LOCALTIMESTAMP) AS upcoming_classes,
    (SELECT count(*) FROM pt_session s WHERE s.member_id = m.member_id
        AND s.status = 'scheduled' AND s.start_time > LOCALTIMESTAMP) AS upcoming_sessions
FROM member m
"""

# TRIGGER 1: a trainer can't have two availability slots that overlap
# (weekly vs weekly on the same day, one-off vs one-off on the same date,
#  and a one-off date vs the weekly slot for that weekday)
AVAILABILITY_TRIGGER_FUNCTION = """
CREATE OR REPLACE FUNCTION check_availability_overlap() RETURNS trigger AS $$
DECLARE
    clash trainer_availability%ROWTYPE;
BEGIN
    SELECT * INTO clash FROM trainer_availability a
    WHERE a.trainer_id = NEW.trainer_id
      AND a.availability_id <> NEW.availability_id
      AND NEW.start_time < a.end_time
      AND NEW.end_time > a.start_time
      AND ((NEW.day_of_week IS NOT NULL AND a.day_of_week = NEW.day_of_week)
        OR (NEW.specific_date IS NOT NULL AND a.specific_date = NEW.specific_date)
        OR (NEW.day_of_week IS NOT NULL AND a.specific_date IS NOT NULL
            AND EXTRACT(ISODOW FROM a.specific_date) = NEW.day_of_week)
        OR (NEW.specific_date IS NOT NULL AND a.day_of_week IS NOT NULL
            AND a.day_of_week = EXTRACT(ISODOW FROM NEW.specific_date)))
    LIMIT 1;

    IF FOUND THEN
        RAISE EXCEPTION 'This slot overlaps an existing availability window (% to %)',
            to_char(clash.start_time, 'HH24:MI'), to_char(clash.end_time, 'HH24:MI');
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
AVAILABILITY_TRIGGER = """
CREATE TRIGGER trg_availability_no_overlap
BEFORE INSERT OR UPDATE ON trainer_availability
FOR EACH ROW EXECUTE FUNCTION check_availability_overlap()
"""

# TRIGGER 2: stop registrations when a class is full or cancelled
CAPACITY_TRIGGER_FUNCTION = """
CREATE OR REPLACE FUNCTION check_class_capacity() RETURNS trigger AS $$
DECLARE
    cls group_class%ROWTYPE;
    taken INT;
BEGIN
    -- lock the class row so two people can't take the last spot at the same time
    SELECT * INTO cls FROM group_class WHERE class_id = NEW.class_id FOR UPDATE;
    IF cls.status = 'cancelled' THEN
        RAISE EXCEPTION 'Class "%" has been cancelled', cls.name;
    END IF;
    SELECT count(*) INTO taken FROM class_registration WHERE class_id = NEW.class_id;
    IF taken >= cls.capacity THEN
        RAISE EXCEPTION 'Class "%" is full (% of % spots taken)', cls.name, taken, cls.capacity;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
CAPACITY_TRIGGER = """
CREATE TRIGGER trg_class_capacity
BEFORE INSERT ON class_registration
FOR EACH ROW EXECUTE FUNCTION check_class_capacity()
"""

# TRIGGER 3: payments can't go over the balance or go on a void invoice
PAYMENT_CHECK_FUNCTION = """
CREATE OR REPLACE FUNCTION check_payment() RETURNS trigger AS $$
DECLARE
    inv_status VARCHAR;
    total NUMERIC;
    paid NUMERIC;
BEGIN
    SELECT status INTO inv_status FROM invoice WHERE invoice_id = NEW.invoice_id FOR UPDATE;
    IF inv_status = 'void' THEN
        RAISE EXCEPTION 'Invoice #% is void and cannot accept payments', NEW.invoice_id;
    END IF;
    SELECT COALESCE(SUM(quantity * unit_price), 0) INTO total
        FROM invoice_line_item WHERE invoice_id = NEW.invoice_id;
    SELECT COALESCE(SUM(amount), 0) INTO paid FROM payment WHERE invoice_id = NEW.invoice_id;
    IF paid + NEW.amount > total THEN
        RAISE EXCEPTION 'Payment of $% exceeds the outstanding balance of $%', NEW.amount, total - paid;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""
PAYMENT_CHECK_TRIGGER = """
CREATE TRIGGER trg_payment_validate
BEFORE INSERT ON payment
FOR EACH ROW EXECUTE FUNCTION check_payment()
"""

# TRIGGER 4: keep invoice.status up to date when payments or line items change
INVOICE_STATUS_FUNCTION = """
CREATE OR REPLACE FUNCTION update_invoice_status() RETURNS trigger AS $$
DECLARE
    inv_id INT;
    cur_status VARCHAR;
    total NUMERIC;
    paid NUMERIC;
BEGIN
    IF TG_OP = 'DELETE' THEN
        inv_id := OLD.invoice_id;
    ELSE
        inv_id := NEW.invoice_id;
    END IF;

    SELECT status INTO cur_status FROM invoice WHERE invoice_id = inv_id;
    IF cur_status IS NULL OR cur_status = 'void' THEN
        RETURN NULL;
    END IF;

    SELECT COALESCE(SUM(quantity * unit_price), 0) INTO total
        FROM invoice_line_item WHERE invoice_id = inv_id;
    SELECT COALESCE(SUM(amount), 0) INTO paid FROM payment WHERE invoice_id = inv_id;

    IF total > 0 AND paid >= total THEN
        UPDATE invoice SET status = 'paid' WHERE invoice_id = inv_id;
    ELSIF paid > 0 THEN
        UPDATE invoice SET status = 'partially_paid' WHERE invoice_id = inv_id;
    ELSE
        UPDATE invoice SET status = 'unpaid' WHERE invoice_id = inv_id;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql
"""
PAYMENT_STATUS_TRIGGER = """
CREATE TRIGGER trg_payment_status
AFTER INSERT OR DELETE ON payment
FOR EACH ROW EXECUTE FUNCTION update_invoice_status()
"""
LINE_ITEM_STATUS_TRIGGER = """
CREATE TRIGGER trg_line_item_status
AFTER INSERT OR UPDATE OR DELETE ON invoice_line_item
FOR EACH ROW EXECUTE FUNCTION update_invoice_status()
"""


def drop_views(engine):
    # views have to be dropped before the tables they use
    with engine.begin() as conn:
        conn.execute(text("DROP VIEW IF EXISTS member_dashboard CASCADE"))
        conn.execute(text("DROP VIEW IF EXISTS room_schedule CASCADE"))


def create_views_and_triggers(engine):
    with engine.begin() as conn:
        conn.execute(text(ROOM_SCHEDULE_VIEW))
        conn.execute(text(MEMBER_DASHBOARD_VIEW))
        conn.execute(text(AVAILABILITY_TRIGGER_FUNCTION))
        conn.execute(text(AVAILABILITY_TRIGGER))
        conn.execute(text(CAPACITY_TRIGGER_FUNCTION))
        conn.execute(text(CAPACITY_TRIGGER))
        conn.execute(text(PAYMENT_CHECK_FUNCTION))
        conn.execute(text(PAYMENT_CHECK_TRIGGER))
        conn.execute(text(INVOICE_STATUS_FUNCTION))
        conn.execute(text(PAYMENT_STATUS_TRIGGER))
        conn.execute(text(LINE_ITEM_STATUS_TRIGGER))
