"""Invoices, their line items, and (simulated) payments."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric,
                        String, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

SERVICE_TYPES = ("membership", "pt_session", "group_class", "other")
PAYMENT_METHODS = ("credit_card", "debit", "cash", "e_transfer")


class Invoice(Base):
    __tablename__ = "invoice"

    invoice_id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("member.member_id"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("admin_staff.admin_id"))
    issued_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    due_date: Mapped[date] = mapped_column(Date)
    # maintained by the refresh_invoice_status() trigger function
    status: Mapped[str] = mapped_column(String(20), server_default="unpaid")

    __table_args__ = (
        CheckConstraint(
            "status IN ('unpaid','partially_paid','paid','void')", name="status"
        ),
        CheckConstraint("due_date >= issued_on", name="due_after_issue"),
    )

    member: Mapped["Member"] = relationship(back_populates="invoices")
    creator: Mapped["AdminStaff"] = relationship(back_populates="invoices_created")
    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", lazy="selectin",
        order_by="InvoiceLineItem.line_no",
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="invoice", lazy="selectin", order_by="Payment.paid_at"
    )

    # totals are derived, never stored (keeps the schema in 3NF)
    @property
    def total(self) -> Decimal:
        return sum((li.amount for li in self.line_items), Decimal("0.00"))

    @property
    def amount_paid(self) -> Decimal:
        return sum((p.amount for p in self.payments), Decimal("0.00"))

    @property
    def balance(self) -> Decimal:
        return self.total - self.amount_paid


class InvoiceLineItem(Base):
    """Weak entity: identified by its invoice + a line number within it."""

    __tablename__ = "invoice_line_item"

    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoice.invoice_id", ondelete="CASCADE"), primary_key=True
    )
    line_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_type: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer, server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # UNIQUE: a PT session can be billed at most once (NULLs are allowed many times)
    pt_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("pt_session.session_id", ondelete="SET NULL"), unique=True
    )
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("group_class.class_id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(
            "service_type IN ('membership','pt_session','group_class','other')",
            name="service_type",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="price_nonnegative"),
        CheckConstraint(
            "pt_session_id IS NULL OR service_type = 'pt_session'", name="session_link"
        ),
        CheckConstraint("class_id IS NULL OR service_type = 'group_class'", name="class_link"),
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="line_items")
    pt_session: Mapped["PTSession | None"] = relationship()
    group_class: Mapped["GroupClass | None"] = relationship()

    @property
    def amount(self) -> Decimal:
        return self.unit_price * self.quantity


class Payment(Base):
    __tablename__ = "payment"

    payment_id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoice.invoice_id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    method: Mapped[str] = mapped_column(String(20))
    paid_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.localtimestamp())
    reference: Mapped[str | None] = mapped_column(String(40))  # simulated transaction id

    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "method IN ('credit_card','debit','cash','e_transfer')", name="method"
        ),
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="payments")
