from datetime import date

from sqlalchemy import (CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer,
                        Numeric, SmallInteger, String, Text, Time, func)
from sqlalchemy.orm import relationship

from models.database import Base

# lists of allowed values (also used by the forms)
GENDERS = ["Male", "Female", "Non-binary", "Prefer not to say"]
GOAL_TYPES = {
    "weight": "Target body weight (kg)",
    "body_fat": "Target body fat (%)",
    "resting_heart_rate": "Target resting heart rate (bpm)",
    "custom": "Custom goal",
}
DAY_NAMES = {1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday", 5: "Friday",
             6: "Saturday", 7: "Sunday"}
PRIORITIES = ["low", "medium", "high"]
SERVICE_TYPES = ["membership", "pt_session", "group_class", "other"]
PAYMENT_METHODS = ["credit_card", "debit", "cash", "e_transfer"]


# ---------------- people ----------------

class Member(Base):
    __tablename__ = "member"

    member_id = Column(Integer, primary_key=True)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    email = Column(String(120), nullable=False, unique=True)
    date_of_birth = Column(Date, nullable=False)
    gender = Column(String(20), nullable=False)
    phone = Column(String(20))
    joined_on = Column(Date, nullable=False, server_default=func.current_date())

    __table_args__ = (
        CheckConstraint("email LIKE '%_@_%._%'", name="member_email_check"),
        CheckConstraint("gender IN ('Male','Female','Non-binary','Prefer not to say')",
                        name="member_gender_check"),
        CheckConstraint("date_of_birth < CURRENT_DATE", name="member_dob_check"),
    )

    goals = relationship("FitnessGoal", back_populates="member", cascade="all, delete-orphan",
                         order_by="FitnessGoal.start_date.desc()")
    metrics = relationship("HealthMetric", back_populates="member", cascade="all, delete-orphan",
                           order_by="HealthMetric.recorded_at.desc()")
    pt_sessions = relationship("PTSession", back_populates="member")
    registrations = relationship("ClassRegistration", back_populates="member",
                                 cascade="all, delete-orphan")
    invoices = relationship("Invoice", back_populates="member")

    @property
    def full_name(self):
        return self.first_name + " " + self.last_name

    @property
    def age(self):
        today = date.today()
        age = today.year - self.date_of_birth.year
        if (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day):
            age = age - 1
        return age


class Trainer(Base):
    __tablename__ = "trainer"

    trainer_id = Column(Integer, primary_key=True)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    email = Column(String(120), nullable=False, unique=True)
    phone = Column(String(20))
    specialization = Column(String(80), nullable=False)
    hired_on = Column(Date, nullable=False, server_default=func.current_date())

    availability = relationship("TrainerAvailability", back_populates="trainer",
                                cascade="all, delete-orphan",
                                order_by="TrainerAvailability.start_time")
    # certifications is a multi-valued attribute so it gets its own table
    certifications = relationship("TrainerCertification", back_populates="trainer",
                                  cascade="all, delete-orphan")
    pt_sessions = relationship("PTSession", back_populates="trainer")
    classes = relationship("GroupClass", back_populates="trainer")

    @property
    def full_name(self):
        return self.first_name + " " + self.last_name

    @property
    def certification_list(self):
        names = []
        for c in self.certifications:
            names.append(c.certification)
        return ", ".join(names)


class TrainerCertification(Base):
    __tablename__ = "trainer_certification"

    trainer_id = Column(Integer, ForeignKey("trainer.trainer_id", ondelete="CASCADE"),
                        primary_key=True)
    certification = Column(String(60), primary_key=True)

    trainer = relationship("Trainer", back_populates="certifications")


class AdminStaff(Base):
    __tablename__ = "admin_staff"

    admin_id = Column(Integer, primary_key=True)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    email = Column(String(120), nullable=False, unique=True)
    position = Column(String(60), nullable=False)

    @property
    def full_name(self):
        return self.first_name + " " + self.last_name


# ---------------- health ----------------

class FitnessGoal(Base):
    __tablename__ = "fitness_goal"

    goal_id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("member.member_id", ondelete="CASCADE"),
                       nullable=False)
    goal_type = Column(String(30), nullable=False)
    description = Column(String(200), nullable=False)
    target_value = Column(Numeric(6, 2))
    start_date = Column(Date, nullable=False, server_default=func.current_date())
    target_date = Column(Date)
    status = Column(String(15), nullable=False, server_default="active")

    __table_args__ = (
        CheckConstraint("goal_type IN ('weight','body_fat','resting_heart_rate','custom')",
                        name="goal_type_check"),
        CheckConstraint("status IN ('active','achieved','abandoned')", name="goal_status_check"),
        CheckConstraint("target_date IS NULL OR target_date >= start_date", name="goal_dates_check"),
        CheckConstraint("goal_type = 'custom' OR target_value IS NOT NULL",
                        name="goal_target_check"),
    )

    member = relationship("Member", back_populates="goals")


class HealthMetric(Base):
    # weak entity: identified by the member + the time the reading was taken
    __tablename__ = "health_metric"

    member_id = Column(Integer, ForeignKey("member.member_id", ondelete="CASCADE"),
                       primary_key=True)
    recorded_at = Column(DateTime, primary_key=True, server_default=func.localtimestamp())
    weight_kg = Column(Numeric(5, 1))
    height_cm = Column(Numeric(5, 1))
    resting_heart_rate = Column(SmallInteger)
    body_fat_pct = Column(Numeric(4, 1))
    notes = Column(Text)

    __table_args__ = (
        CheckConstraint("COALESCE(weight_kg, height_cm, resting_heart_rate, body_fat_pct) IS NOT NULL",
                        name="metric_not_empty_check"),
        CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 20 AND 400", name="metric_weight_check"),
        CheckConstraint("height_cm IS NULL OR height_cm BETWEEN 50 AND 260", name="metric_height_check"),
        CheckConstraint("resting_heart_rate IS NULL OR resting_heart_rate BETWEEN 25 AND 250",
                        name="metric_hr_check"),
        CheckConstraint("body_fat_pct IS NULL OR body_fat_pct BETWEEN 2 AND 75",
                        name="metric_bodyfat_check"),
    )

    member = relationship("Member", back_populates="metrics")


# ---------------- scheduling ----------------

class Room(Base):
    __tablename__ = "room"

    room_id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False, unique=True)
    room_type = Column(String(20), nullable=False)
    capacity = Column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint("capacity > 0", name="room_capacity_check"),
        CheckConstraint("room_type IN ('studio','training','weights','cardio')",
                        name="room_type_check"),
    )

    equipment = relationship("Equipment", back_populates="room")


class TrainerAvailability(Base):
    # either a weekly slot (day_of_week) or a one-off slot (specific_date), not both
    __tablename__ = "trainer_availability"

    availability_id = Column(Integer, primary_key=True)
    trainer_id = Column(Integer, ForeignKey("trainer.trainer_id", ondelete="CASCADE"),
                        nullable=False)
    day_of_week = Column(SmallInteger)  # 1 = Monday ... 7 = Sunday
    specific_date = Column(Date)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)

    __table_args__ = (
        CheckConstraint("(day_of_week IS NULL) <> (specific_date IS NULL)",
                        name="availability_kind_check"),
        CheckConstraint("day_of_week IS NULL OR day_of_week BETWEEN 1 AND 7",
                        name="availability_dow_check"),
        CheckConstraint("start_time < end_time", name="availability_time_check"),
    )

    trainer = relationship("Trainer", back_populates="availability")

    @property
    def label(self):
        if self.day_of_week is not None:
            when = "Every " + DAY_NAMES[self.day_of_week]
        else:
            when = self.specific_date.strftime("%a %b %d, %Y")
        return when + ", " + self.start_time.strftime("%H:%M") + "-" + self.end_time.strftime("%H:%M")


class PTSession(Base):
    __tablename__ = "pt_session"

    session_id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("member.member_id", ondelete="CASCADE"), nullable=False)
    trainer_id = Column(Integer, ForeignKey("trainer.trainer_id"), nullable=False)
    room_id = Column(Integer, ForeignKey("room.room_id"), nullable=False)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)
    status = Column(String(15), nullable=False, server_default="scheduled")
    notes = Column(Text)
    booked_at = Column(DateTime, nullable=False, server_default=func.localtimestamp())

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="session_time_check"),
        CheckConstraint("status IN ('scheduled','completed','cancelled')",
                        name="session_status_check"),
        # indexes to make the double-booking checks faster
        Index("idx_pt_session_trainer_time", "trainer_id", "start_time"),
        Index("idx_pt_session_room_time", "room_id", "start_time"),
    )

    member = relationship("Member", back_populates="pt_sessions")
    trainer = relationship("Trainer", back_populates="pt_sessions")
    room = relationship("Room")


class GroupClass(Base):
    __tablename__ = "group_class"

    class_id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    description = Column(Text)
    trainer_id = Column(Integer, ForeignKey("trainer.trainer_id"), nullable=False)
    room_id = Column(Integer, ForeignKey("room.room_id"), nullable=False)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)
    capacity = Column(Integer, nullable=False)
    status = Column(String(15), nullable=False, server_default="scheduled")

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="class_time_check"),
        CheckConstraint("capacity > 0", name="class_capacity_check"),
        CheckConstraint("status IN ('scheduled','completed','cancelled')", name="class_status_check"),
        Index("idx_group_class_room_time", "room_id", "start_time"),
        Index("idx_group_class_trainer_time", "trainer_id", "start_time"),
    )

    trainer = relationship("Trainer", back_populates="classes")
    room = relationship("Room")
    registrations = relationship("ClassRegistration", back_populates="group_class",
                                 cascade="all, delete-orphan")

    @property
    def spots_taken(self):
        return len(self.registrations)

    @property
    def spots_left(self):
        return self.capacity - len(self.registrations)


class ClassRegistration(Base):
    # the M:N relationship between Member and GroupClass
    __tablename__ = "class_registration"

    member_id = Column(Integer, ForeignKey("member.member_id", ondelete="CASCADE"), primary_key=True)
    class_id = Column(Integer, ForeignKey("group_class.class_id", ondelete="CASCADE"),
                      primary_key=True)
    registered_at = Column(DateTime, nullable=False, server_default=func.localtimestamp())

    member = relationship("Member", back_populates="registrations")
    group_class = relationship("GroupClass", back_populates="registrations")


# ---------------- equipment ----------------

class Equipment(Base):
    __tablename__ = "equipment"

    equipment_id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    equipment_type = Column(String(40), nullable=False)
    room_id = Column(Integer, ForeignKey("room.room_id"), nullable=False)
    status = Column(String(20), nullable=False, server_default="operational")
    purchased_on = Column(Date)

    __table_args__ = (
        CheckConstraint("status IN ('operational','needs_repair','out_of_service')",
                        name="equipment_status_check"),
    )

    room = relationship("Room", back_populates="equipment")
    tickets = relationship("MaintenanceTicket", back_populates="equipment")


class MaintenanceTicket(Base):
    __tablename__ = "maintenance_ticket"

    ticket_id = Column(Integer, primary_key=True)
    equipment_id = Column(Integer, ForeignKey("equipment.equipment_id"), nullable=False)
    reported_by = Column(Integer, ForeignKey("admin_staff.admin_id"), nullable=False)
    issue = Column(Text, nullable=False)
    priority = Column(String(10), nullable=False, server_default="medium")
    status = Column(String(15), nullable=False, server_default="open")
    assigned_to = Column(String(80))
    reported_at = Column(DateTime, nullable=False, server_default=func.localtimestamp())
    resolved_at = Column(DateTime)
    resolution_notes = Column(Text)

    __table_args__ = (
        CheckConstraint("priority IN ('low','medium','high')", name="ticket_priority_check"),
        CheckConstraint("status IN ('open','in_progress','resolved')", name="ticket_status_check"),
        CheckConstraint("(status = 'resolved') = (resolved_at IS NOT NULL)",
                        name="ticket_resolved_check"),
    )

    equipment = relationship("Equipment", back_populates="tickets")
    reporter = relationship("AdminStaff")


# ---------------- billing ----------------

class Invoice(Base):
    __tablename__ = "invoice"

    invoice_id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("member.member_id"), nullable=False)
    created_by = Column(Integer, ForeignKey("admin_staff.admin_id"))
    issued_on = Column(Date, nullable=False, server_default=func.current_date())
    due_date = Column(Date, nullable=False)
    # status is updated by the payment / line item triggers
    status = Column(String(20), nullable=False, server_default="unpaid")

    __table_args__ = (
        CheckConstraint("status IN ('unpaid','partially_paid','paid','void')",
                        name="invoice_status_check"),
        CheckConstraint("due_date >= issued_on", name="invoice_due_check"),
    )

    member = relationship("Member", back_populates="invoices")
    creator = relationship("AdminStaff")
    line_items = relationship("InvoiceLineItem", back_populates="invoice",
                              cascade="all, delete-orphan", order_by="InvoiceLineItem.line_no")
    payments = relationship("Payment", back_populates="invoice", order_by="Payment.paid_at")

    # total / paid / balance are calculated, not stored
    @property
    def total(self):
        total = 0
        for item in self.line_items:
            total = total + item.unit_price * item.quantity
        return total

    @property
    def amount_paid(self):
        paid = 0
        for p in self.payments:
            paid = paid + p.amount
        return paid

    @property
    def balance(self):
        return self.total - self.amount_paid


class InvoiceLineItem(Base):
    # weak entity: identified by the invoice + line number
    __tablename__ = "invoice_line_item"

    invoice_id = Column(Integer, ForeignKey("invoice.invoice_id", ondelete="CASCADE"),
                        primary_key=True)
    line_no = Column(Integer, primary_key=True)
    service_type = Column(String(20), nullable=False)
    description = Column(String(200), nullable=False)
    quantity = Column(Integer, nullable=False, server_default="1")
    unit_price = Column(Numeric(10, 2), nullable=False)
    # unique so the same PT session can't be billed twice
    pt_session_id = Column(Integer, ForeignKey("pt_session.session_id", ondelete="SET NULL"),
                           unique=True)
    class_id = Column(Integer, ForeignKey("group_class.class_id", ondelete="SET NULL"))

    __table_args__ = (
        CheckConstraint("service_type IN ('membership','pt_session','group_class','other')",
                        name="line_service_type_check"),
        CheckConstraint("quantity > 0", name="line_quantity_check"),
        CheckConstraint("unit_price >= 0", name="line_price_check"),
        CheckConstraint("pt_session_id IS NULL OR service_type = 'pt_session'",
                        name="line_session_check"),
        CheckConstraint("class_id IS NULL OR service_type = 'group_class'", name="line_class_check"),
    )

    invoice = relationship("Invoice", back_populates="line_items")
    pt_session = relationship("PTSession")

    @property
    def amount(self):
        return self.unit_price * self.quantity


class Payment(Base):
    __tablename__ = "payment"

    payment_id = Column(Integer, primary_key=True)
    invoice_id = Column(Integer, ForeignKey("invoice.invoice_id"), nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    method = Column(String(20), nullable=False)
    paid_at = Column(DateTime, nullable=False, server_default=func.localtimestamp())
    reference = Column(String(40))  # fake transaction number since payments are simulated

    __table_args__ = (
        CheckConstraint("amount > 0", name="payment_amount_check"),
        CheckConstraint("method IN ('credit_card','debit','cash','e_transfer')",
                        name="payment_method_check"),
    )

    invoice = relationship("Invoice", back_populates="payments")
