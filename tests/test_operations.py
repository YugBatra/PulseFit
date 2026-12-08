"""Success + failure cases for all 13 operations, run against PostgreSQL.

    python -m pytest tests -v

WARNING: this rebuilds the database configured by DATABASE_URL (drop + seed).
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

import init_db
from app.services import admin_service, member_service, trainer_service
from app.services.common import AccessDenied, BusinessRuleError
from models import (Base, ClassRegistration, Equipment, GroupClass, HealthMetric, Invoice,
                    Member, PTSession, SessionLocal, Trainer, engine)

ALEX, MAYA, SAM = 1, 4, 3          # trainer ids from the seed data
EMMA, LIAM, ETHAN = 1, 2, 6        # member ids
ADMIN = 1


@pytest.fixture()
def db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as s:
        init_db.seed(s)
    session = SessionLocal()
    yield session
    session.close()


def next_dow(iso_dow, weeks=1):
    return init_db.next_weekday(iso_dow, weeks)


def at(d, hh, mm=0):
    return datetime.combine(d, time(hh, mm))


# ------------------------------------------------------------ 1 registration
def test_register_member_success_and_duplicate_email(db):
    m = member_service.register_member(db, first_name="Yug", last_name="Test",
                                       email="New.Person@Example.com", date_of_birth="2000-01-01",
                                       gender="Male", phone="613-555-9999")
    assert m.member_id and m.email == "new.person@example.com"
    with pytest.raises(BusinessRuleError, match="already registered"):
        member_service.register_member(db, first_name="A", last_name="B",
                                       email="NEW.PERSON@example.com", date_of_birth="1990-01-01",
                                       gender="Female")


def test_register_rejects_future_birthdate(db):
    with pytest.raises(BusinessRuleError, match="past"):
        member_service.register_member(db, first_name="A", last_name="B", email="a@b.ca",
                                       date_of_birth=(date.today() + timedelta(days=1)).isoformat(),
                                       gender="Female")


# ------------------------------------------------------------ 2 profile + goals
def test_update_profile_and_goal(db):
    member_service.update_profile(db, EMMA, first_name="Emma", last_name="Wilson-Smith",
                                  email="emma.wilson@gmail.com", gender="Female", phone="1")
    assert db.get(Member, EMMA).last_name == "Wilson-Smith"
    with pytest.raises(BusinessRuleError, match="another member"):
        member_service.update_profile(db, EMMA, first_name="Emma", last_name="W",
                                      email="liam.patel@outlook.com", gender="Female")
    g = member_service.add_goal(db, EMMA, goal_type="weight", description="",
                                target_value="63.5", target_date="")
    assert g.goal_id
    with pytest.raises(BusinessRuleError, match="numeric target"):
        member_service.add_goal(db, EMMA, goal_type="weight", description="x")
    with pytest.raises(AccessDenied):
        member_service.set_goal_status(db, LIAM, g.goal_id, "achieved")   # not Liam's goal


# ------------------------------------------------------------ 3 health history
def test_metrics_are_appended_not_overwritten(db):
    before = db.scalar(select(func.count()).select_from(HealthMetric)
                       .where(HealthMetric.member_id == EMMA))
    member_service.log_metric(db, EMMA, weight_kg="68.0")
    member_service.log_metric(db, EMMA, resting_heart_rate="66")
    after = db.scalar(select(func.count()).select_from(HealthMetric)
                      .where(HealthMetric.member_id == EMMA))
    assert after == before + 2
    with pytest.raises(BusinessRuleError, match="at least one"):
        member_service.log_metric(db, EMMA)
    with pytest.raises(BusinessRuleError, match="between 20 and 400"):   # CHECK constraint
        member_service.log_metric(db, EMMA, weight_kg="5")


# ------------------------------------------------------------ 4 dashboard
def test_dashboard_uses_view(db):
    d = member_service.dashboard(db, EMMA)
    assert d["summary"].latest_weight_kg == Decimal("68.4")
    assert d["summary"].past_classes == 3
    assert d["summary"].upcoming_sessions == 1
    assert len(d["goals"]) == 2 and d["goals"][0][1]["pct"] > 0


# ------------------------------------------------------------ 5 PT sessions
def test_book_reschedule_cancel_pt_session(db):
    wed = next_dow(3)
    s = member_service.book_pt_session(db, ETHAN, ALEX, at(wed, 13), 60)
    assert s.room.room_type == "training"
    s = member_service.reschedule_pt_session(db, ETHAN, s.session_id, at(wed, 14), 45)
    assert s.start_time.hour == 14 and s.end_time.minute == 45
    member_service.cancel_pt_session(db, ETHAN, s.session_id)
    assert db.get(PTSession, s.session_id).status == "cancelled"


def test_pt_booking_failures(db):
    wed = next_dow(3)
    with pytest.raises(BusinessRuleError, match="not available"):         # Alex off on Tuesday
        member_service.book_pt_session(db, ETHAN, ALEX, at(next_dow(2), 10), 60)
    member_service.book_pt_session(db, ETHAN, ALEX, at(wed, 13), 60)
    with pytest.raises(BusinessRuleError, match="already booked"):         # trainer double-booked
        member_service.book_pt_session(db, LIAM, ALEX, at(wed, 13, 30), 60)
    with pytest.raises(BusinessRuleError, match="overlaps"):               # member double-booked
        member_service.book_pt_session(db, ETHAN, MAYA, at(wed, 13, 30), 30)
    with pytest.raises(BusinessRuleError, match="future"):
        member_service.book_pt_session(db, ETHAN, ALEX, datetime.now() - timedelta(hours=1), 60)
    with pytest.raises(AccessDenied):                                       # someone else's session
        member_service.cancel_pt_session(db, LIAM, 1)


def test_no_free_training_room(db):
    wed = next_dow(3)
    # PT Room 2 is occupied by an existing session with another trainer...
    db.add(PTSession(member_id=5, trainer_id=2, room_id=4, start_time=at(wed, 15),
                     end_time=at(wed, 16)))
    db.commit()
    # ...Alex takes the last training room (PT Room 1)...
    member_service.book_pt_session(db, ETHAN, ALEX, at(wed, 15), 60)
    # ...so Maya is free, but no training room is.
    with pytest.raises(BusinessRuleError, match="training room"):
        member_service.book_pt_session(db, LIAM, MAYA, at(wed, 15), 60)


# ------------------------------------------------------------ 6 class registration
def test_class_registration_and_capacity_trigger(db):
    pilates = db.scalar(select(GroupClass).where(GroupClass.name == "Pilates Core",
                                                 GroupClass.status == "scheduled"))
    with pytest.raises(BusinessRuleError, match="is full"):              # trg_class_capacity
        member_service.register_for_class(db, ETHAN, pilates.class_id)
    hiit = db.scalar(select(GroupClass).where(GroupClass.name == "HIIT Blast",
                                              GroupClass.status == "scheduled"))
    member_service.register_for_class(db, ETHAN, hiit.class_id)
    with pytest.raises(BusinessRuleError, match="already registered"):
        member_service.register_for_class(db, ETHAN, hiit.class_id)
    member_service.cancel_registration(db, ETHAN, hiit.class_id)
    assert db.get(ClassRegistration, (ETHAN, hiit.class_id)) is None


# ------------------------------------------------------------ 7 availability
def test_availability_overlap_trigger(db):
    slot = trainer_service.add_availability(db, ALEX, kind="recurring", day_of_week="2",
                                            start_time="09:00", end_time="12:00")
    assert slot.availability_id
    with pytest.raises(BusinessRuleError, match="overlaps"):              # same weekday clash
        trainer_service.add_availability(db, ALEX, kind="recurring", day_of_week="2",
                                         start_time="11:00", end_time="13:00")
    with pytest.raises(BusinessRuleError, match="overlaps"):              # one-off on a Monday
        trainer_service.add_availability(db, ALEX, kind="one_off",
                                         specific_date=next_dow(1).isoformat(),
                                         start_time="15:00", end_time="17:00")
    with pytest.raises(BusinessRuleError, match="after the start"):
        trainer_service.add_availability(db, ALEX, kind="recurring", day_of_week="7",
                                         start_time="12:00", end_time="10:00")


# ------------------------------------------------------------ 8 schedule
def test_trainer_schedule(db):
    items = trainer_service.schedule(db, ALEX)
    kinds = {i["kind"] for i in items}
    assert kinds == {"PT session", "Group class"}
    assert all(i["end"] > datetime.now() for i in items)


# ------------------------------------------------------------ 9 member lookup
def test_member_lookup_case_insensitive_and_scoped(db):
    results = trainer_service.search_members(db, ALEX, "eMmA")
    assert [r["member"].first_name for r in results] == ["Emma"]
    assert results[0]["goal"] is not None and results[0]["metric"] is not None
    # Olivia never trains with Alex -> invisible to him
    assert trainer_service.search_members(db, ALEX, "olivia") == []
    with pytest.raises(AccessDenied):
        trainer_service.member_detail(db, ALEX, 3)


# ------------------------------------------------------------ 10 room booking
def test_room_assignment(db):
    yoga = db.scalar(select(GroupClass).where(GroupClass.name == "Morning Power Yoga",
                                              GroupClass.status == "scheduled"))
    msg = admin_service.assign_room(db, "group_class", yoga.class_id, 1)   # Studio A (25)
    assert "Studio A" in msg
    with pytest.raises(BusinessRuleError, match="holds 3"):                # PT Room too small
        admin_service.assign_room(db, "group_class", yoga.class_id, 3)
    # Emma's next PT session is Mon 09:00 in PT Room 1; Noah's is Thu 16:00 in PT Room 2.
    # Put a class in PT Room 2 on Monday 09:00 and try to move Emma there -> double-booking.
    mon = init_db.next_weekday(1)
    admin_service.create_class(db, name="Tiny Stretch", description="", trainer_id=MAYA,
                               room_id=4, start=at(mon, 10), duration=60, capacity=2)
    emma_session = db.scalar(select(PTSession).where(PTSession.member_id == EMMA,
                                                     PTSession.status == "scheduled"))
    emma_session.start_time, emma_session.end_time = at(mon, 10, 30), at(mon, 11, 30)
    db.commit()
    with pytest.raises(BusinessRuleError, match="double-booked"):
        admin_service.assign_room(db, "pt_session", emma_session.session_id, 4)


# ------------------------------------------------------------ 11 equipment
def test_maintenance_lifecycle(db):
    t = admin_service.report_issue(db, ADMIN, 4, "Safety pin bent", "medium")
    assert db.get(Equipment, 4).status == "needs_repair"
    admin_service.assign_ticket(db, t.ticket_id, "FitTech")
    with pytest.raises(BusinessRuleError, match="resolution notes"):
        admin_service.resolve_ticket(db, t.ticket_id, "")
    admin_service.resolve_ticket(db, t.ticket_id, "Replaced pin")
    assert db.get(Equipment, 4).status == "operational"
    with pytest.raises(BusinessRuleError, match="already resolved"):
        admin_service.resolve_ticket(db, t.ticket_id, "again")


# ------------------------------------------------------------ 12 class management
def test_class_management(db):
    fri = next_dow(5)
    c = admin_service.create_class(db, name="Lunch Lift", description="", trainer_id=ALEX,
                                   room_id=5, start=at(fri, 13), duration=45, capacity=10)
    with pytest.raises(BusinessRuleError, match="already teaching"):       # trainer clash
        admin_service.create_class(db, name="Clash", description="", trainer_id=ALEX,
                                   room_id=1, start=at(fri, 13, 15), duration=30, capacity=5)
    mon = next_dow(1)
    admin_service.create_class(db, name="Mon Lift", description="", trainer_id=ALEX,
                               room_id=5, start=at(mon, 11), duration=60, capacity=10)
    with pytest.raises(BusinessRuleError, match="already booked"):         # room clash
        admin_service.create_class(db, name="Clash", description="", trainer_id=MAYA,
                                   room_id=5, start=at(mon, 11, 30), duration=30, capacity=5)
    with pytest.raises(BusinessRuleError, match="not available"):          # Alex off Thursday
        admin_service.create_class(db, name="X", description="", trainer_id=ALEX, room_id=1,
                                   start=at(next_dow(4), 9), duration=60, capacity=5)
    with pytest.raises(BusinessRuleError, match="only fits"):
        admin_service.create_class(db, name="X", description="", trainer_id=ALEX, room_id=3,
                                   start=at(fri, 9), duration=60, capacity=10)
    admin_service.update_class(db, c.class_id, name="Lunch Lift", description="new",
                               trainer_id=ALEX, room_id=5, start=at(fri, 14), duration=60,
                               capacity=8)
    pilates = db.scalar(select(GroupClass).where(GroupClass.name == "Pilates Core",
                                                 GroupClass.status == "scheduled"))
    with pytest.raises(BusinessRuleError, match="already registered"):
        admin_service.update_class(db, pilates.class_id, name=pilates.name, description="",
                                   trainer_id=MAYA, room_id=pilates.room_id,
                                   start=pilates.start_time, duration=60, capacity=2)
    admin_service.cancel_class(db, c.class_id)
    assert db.get(GroupClass, c.class_id).status == "cancelled"


# ------------------------------------------------------------ 13 billing
def test_billing_triggers(db):
    inv = admin_service.create_invoice(db, ADMIN, ETHAN, (date.today() + timedelta(days=30)).isoformat())
    assert inv.status == "unpaid"
    inv = admin_service.add_line_item(db, inv.invoice_id, service_type="membership",
                                      description="Monthly membership", quantity=1,
                                      unit_price="59.99")
    admin_service.record_payment(db, inv.invoice_id, "20", "cash")
    db.expire_all()
    assert db.get(Invoice, inv.invoice_id).status == "partially_paid"     # trg_payment_status
    with pytest.raises(BusinessRuleError, match="exceeds the outstanding balance"):
        admin_service.record_payment(db, inv.invoice_id, "100", "cash")    # trg_payment_validate
    admin_service.record_payment(db, inv.invoice_id, "39.99", "debit")
    db.expire_all()
    assert db.get(Invoice, inv.invoice_id).status == "paid"
    admin_service.add_line_item(db, inv.invoice_id, service_type="other", description="Towel",
                                quantity=2, unit_price="3")
    db.expire_all()
    assert db.get(Invoice, inv.invoice_id).status == "partially_paid"     # trg_line_item_status

    empty = admin_service.create_invoice(db, ADMIN, ETHAN, date.today().isoformat())
    admin_service.void_invoice(db, empty.invoice_id)
    with pytest.raises(BusinessRuleError, match="void"):
        admin_service.add_line_item(db, empty.invoice_id, service_type="other",
                                    description="x", quantity=1, unit_price="1")
