"""Equipment and its maintenance tickets."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

EQUIPMENT_STATUSES = ("operational", "needs_repair", "out_of_service")
PRIORITIES = ("low", "medium", "high")


class Equipment(Base):
    __tablename__ = "equipment"

    equipment_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    equipment_type: Mapped[str] = mapped_column(String(40))
    room_id: Mapped[int] = mapped_column(ForeignKey("room.room_id"))
    status: Mapped[str] = mapped_column(String(20), server_default="operational")
    purchased_on: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint(
            "status IN ('operational','needs_repair','out_of_service')", name="status"
        ),
    )

    room: Mapped["Room"] = relationship(back_populates="equipment")
    tickets: Mapped[list["MaintenanceTicket"]] = relationship(
        back_populates="equipment", order_by="MaintenanceTicket.reported_at.desc()"
    )


class MaintenanceTicket(Base):
    __tablename__ = "maintenance_ticket"

    ticket_id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.equipment_id"))
    reported_by: Mapped[int] = mapped_column(ForeignKey("admin_staff.admin_id"))
    issue: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10), server_default="medium")
    status: Mapped[str] = mapped_column(String(15), server_default="open")
    assigned_to: Mapped[str | None] = mapped_column(String(80))  # technician / contractor
    reported_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.localtimestamp())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolution_notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("priority IN ('low','medium','high')", name="priority"),
        CheckConstraint("status IN ('open','in_progress','resolved')", name="status"),
        CheckConstraint(
            "(status = 'resolved') = (resolved_at IS NOT NULL)", name="resolved_consistency"
        ),
    )

    equipment: Mapped["Equipment"] = relationship(back_populates="tickets")
    reporter: Mapped["AdminStaff"] = relationship(back_populates="tickets_reported")
