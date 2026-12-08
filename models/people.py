"""The three user roles: Member, Trainer, AdminStaff."""
from __future__ import annotations

from datetime import date

from sqlalchemy import CheckConstraint, Date, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

GENDERS = ("Male", "Female", "Non-binary", "Prefer not to say")


class Member(Base):
    __tablename__ = "member"

    member_id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(120), unique=True)
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(20))
    joined_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())

    __table_args__ = (
        CheckConstraint("email LIKE '%_@_%._%'", name="email_format"),
        CheckConstraint(
            "gender IN ('Male','Female','Non-binary','Prefer not to say')", name="gender"
        ),
        CheckConstraint("date_of_birth < CURRENT_DATE", name="dob_past"),
    )

    # one-to-many relationships (a member owns its goals and metric history)
    goals: Mapped[list["FitnessGoal"]] = relationship(
        back_populates="member", cascade="all, delete-orphan", lazy="selectin",
        order_by="FitnessGoal.start_date.desc()",
    )
    metrics: Mapped[list["HealthMetric"]] = relationship(
        back_populates="member", cascade="all, delete-orphan",
        order_by="HealthMetric.recorded_at.desc()",
    )
    pt_sessions: Mapped[list["PTSession"]] = relationship(back_populates="member")
    registrations: Mapped[list["ClassRegistration"]] = relationship(
        back_populates="member", cascade="all, delete-orphan"
    )
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="member")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def age(self) -> int:
        t = date.today()
        dob = self.date_of_birth
        return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


class Trainer(Base):
    __tablename__ = "trainer"

    trainer_id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(120), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    specialization: Mapped[str] = mapped_column(String(80))
    certification: Mapped[str] = mapped_column(String(80))
    hired_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())

    availability: Mapped[list["TrainerAvailability"]] = relationship(
        back_populates="trainer", cascade="all, delete-orphan",
        order_by="TrainerAvailability.start_time",
    )
    pt_sessions: Mapped[list["PTSession"]] = relationship(back_populates="trainer")
    classes: Mapped[list["GroupClass"]] = relationship(back_populates="trainer")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class AdminStaff(Base):
    __tablename__ = "admin_staff"

    admin_id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(120), unique=True)
    position: Mapped[str] = mapped_column(String(60))

    tickets_reported: Mapped[list["MaintenanceTicket"]] = relationship(
        back_populates="reporter"
    )
    invoices_created: Mapped[list["Invoice"]] = relationship(back_populates="creator")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"
