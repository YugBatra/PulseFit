"""Rooms, trainer availability, personal-training sessions and group classes."""
from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (CheckConstraint, Date, DateTime, ForeignKey, Index, Integer,
                        SmallInteger, String, Text, Time, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

ROOM_TYPES = ("studio", "training", "weights", "cardio")
DAY_NAMES = {1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday",
             5: "Friday", 6: "Saturday", 7: "Sunday"}


class Room(Base):
    __tablename__ = "room"

    room_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    room_type: Mapped[str] = mapped_column(String(20))
    capacity: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("room_type IN ('studio','training','weights','cardio')", name="room_type"),
    )

    pt_sessions: Mapped[list["PTSession"]] = relationship(back_populates="room")
    classes: Mapped[list["GroupClass"]] = relationship(back_populates="room")
    equipment: Mapped[list["Equipment"]] = relationship(back_populates="room")


class TrainerAvailability(Base):
    """Either a recurring weekly slot (day_of_week set) or a one-off slot
    (specific_date set) - never both. Overlaps for the same trainer are
    rejected by the trg_availability_no_overlap trigger (see db_objects.py)."""

    __tablename__ = "trainer_availability"

    availability_id: Mapped[int] = mapped_column(primary_key=True)
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainer.trainer_id", ondelete="CASCADE"))
    day_of_week: Mapped[int | None] = mapped_column(SmallInteger)  # ISO: 1=Mon .. 7=Sun
    specific_date: Mapped[date | None] = mapped_column(Date)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)

    __table_args__ = (
        CheckConstraint("(day_of_week IS NULL) <> (specific_date IS NULL)", name="one_kind"),
        CheckConstraint("day_of_week IS NULL OR day_of_week BETWEEN 1 AND 7", name="dow"),
        CheckConstraint("start_time < end_time", name="time_order"),
    )

    trainer: Mapped["Trainer"] = relationship(back_populates="availability")

    @property
    def is_recurring(self) -> bool:
        return self.day_of_week is not None

    @property
    def label(self) -> str:
        when = (f"Every {DAY_NAMES[self.day_of_week]}" if self.is_recurring
                else self.specific_date.strftime("%a %b %d, %Y"))
        return f"{when}, {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class PTSession(Base):
    __tablename__ = "pt_session"

    session_id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("member.member_id", ondelete="CASCADE"))
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainer.trainer_id"))
    room_id: Mapped[int] = mapped_column(ForeignKey("room.room_id"))
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(15), server_default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text)
    booked_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.localtimestamp())

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="time_order"),
        CheckConstraint("status IN ('scheduled','completed','cancelled')", name="status"),
        # speeds up the trainer / room conflict checks done on every booking
        Index("ix_pt_session_trainer_start", "trainer_id", "start_time"),
        Index("ix_pt_session_room_start", "room_id", "start_time"),
    )

    member: Mapped["Member"] = relationship(back_populates="pt_sessions")
    trainer: Mapped["Trainer"] = relationship(back_populates="pt_sessions")
    room: Mapped["Room"] = relationship(back_populates="pt_sessions")


class GroupClass(Base):
    __tablename__ = "group_class"

    class_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainer.trainer_id"))
    room_id: Mapped[int] = mapped_column(ForeignKey("room.room_id"))
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(15), server_default="scheduled")

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="time_order"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("status IN ('scheduled','completed','cancelled')", name="status"),
        Index("ix_group_class_room_start", "room_id", "start_time"),
        Index("ix_group_class_trainer_start", "trainer_id", "start_time"),
    )

    trainer: Mapped["Trainer"] = relationship(back_populates="classes")
    room: Mapped["Room"] = relationship(back_populates="classes")
    # many-to-many with Member through the ClassRegistration association entity
    registrations: Mapped[list["ClassRegistration"]] = relationship(
        back_populates="group_class", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def spots_taken(self) -> int:
        return len(self.registrations)

    @property
    def spots_left(self) -> int:
        return self.capacity - len(self.registrations)


class ClassRegistration(Base):
    """Association entity for the Member <-> GroupClass many-to-many relationship."""

    __tablename__ = "class_registration"

    member_id: Mapped[int] = mapped_column(
        ForeignKey("member.member_id", ondelete="CASCADE"), primary_key=True
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("group_class.class_id", ondelete="CASCADE"), primary_key=True
    )
    registered_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.localtimestamp()
    )

    member: Mapped["Member"] = relationship(back_populates="registrations")
    group_class: Mapped["GroupClass"] = relationship(back_populates="registrations")
