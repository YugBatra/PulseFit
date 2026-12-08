"""ORM entity classes for the Health & Fitness Club Management System.

Importing this package registers every table, view, trigger and index with
Base.metadata, so `Base.metadata.create_all(engine)` builds the full schema.
"""
from .base import Base, SessionLocal, engine, view_metadata
from .people import GENDERS, AdminStaff, Member, Trainer
from .health import GOAL_STATUSES, GOAL_TYPES, FitnessGoal, HealthMetric
from .scheduling import (DAY_NAMES, ROOM_TYPES, ClassRegistration, GroupClass, PTSession,
                         Room, TrainerAvailability)
from .facility import EQUIPMENT_STATUSES, PRIORITIES, Equipment, MaintenanceTicket
from .billing import PAYMENT_METHODS, SERVICE_TYPES, Invoice, InvoiceLineItem, Payment
from .db_objects import MemberDashboard, RoomSchedule

__all__ = [
    "Base", "SessionLocal", "engine", "view_metadata",
    "Member", "Trainer", "AdminStaff",
    "FitnessGoal", "HealthMetric",
    "Room", "TrainerAvailability", "PTSession", "GroupClass", "ClassRegistration",
    "Equipment", "MaintenanceTicket",
    "Invoice", "InvoiceLineItem", "Payment",
    "RoomSchedule", "MemberDashboard",
    "GENDERS", "GOAL_TYPES", "GOAL_STATUSES", "DAY_NAMES", "ROOM_TYPES",
    "EQUIPMENT_STATUSES", "PRIORITIES", "SERVICE_TYPES", "PAYMENT_METHODS",
]
