"""Member-owned health data: fitness goals and the (append-only) metric history."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

GOAL_TYPES = {
    "weight": "Target body weight (kg)",
    "body_fat": "Target body fat (%)",
    "resting_heart_rate": "Target resting heart rate (bpm)",
    "custom": "Custom goal",
}
GOAL_STATUSES = ("active", "achieved", "abandoned")


class FitnessGoal(Base):
    __tablename__ = "fitness_goal"

    goal_id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("member.member_id", ondelete="CASCADE"))
    goal_type: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(String(200))
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    start_date: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    target_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(15), server_default="active")

    __table_args__ = (
        CheckConstraint(
            "goal_type IN ('weight','body_fat','resting_heart_rate','custom')", name="goal_type"
        ),
        CheckConstraint("status IN ('active','achieved','abandoned')", name="status"),
        CheckConstraint("target_date IS NULL OR target_date >= start_date", name="dates"),
        CheckConstraint(
            "goal_type = 'custom' OR target_value IS NOT NULL", name="target_required"
        ),
    )

    member: Mapped["Member"] = relationship(back_populates="goals")


class HealthMetric(Base):
    """Weak entity: identified by its owner (member_id) + the time it was recorded.

    Rows are only ever INSERTed - a new reading never overwrites an older one,
    which is what lets the app show history and trends.
    """

    __tablename__ = "health_metric"

    member_id: Mapped[int] = mapped_column(
        ForeignKey("member.member_id", ondelete="CASCADE"), primary_key=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime, primary_key=True, server_default=func.localtimestamp()
    )
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    resting_heart_rate: Mapped[int | None] = mapped_column(SmallInteger)
    body_fat_pct: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "COALESCE(weight_kg, height_cm, resting_heart_rate, body_fat_pct) IS NOT NULL",
            name="at_least_one_value",
        ),
        CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 20 AND 400", name="weight"),
        CheckConstraint("height_cm IS NULL OR height_cm BETWEEN 50 AND 260", name="height"),
        CheckConstraint(
            "resting_heart_rate IS NULL OR resting_heart_rate BETWEEN 25 AND 250", name="hr"
        ),
        CheckConstraint("body_fat_pct IS NULL OR body_fat_pct BETWEEN 2 AND 75", name="bodyfat"),
    )

    member: Mapped["Member"] = relationship(back_populates="metrics")
