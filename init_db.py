"""Create the schema and load sample data - entirely through the ORM.

    python init_db.py            # drop everything, recreate, seed
    python init_db.py --no-seed  # recreate an empty schema only

Dates are generated relative to *today* so that "upcoming" sessions and
classes are always in the future whenever the demo is run.
"""
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from models import (AdminStaff, Base, ClassRegistration, Equipment, FitnessGoal, GroupClass,
                    HealthMetric, Invoice, InvoiceLineItem, MaintenanceTicket, Member, Payment,
                    PTSession, Room, SessionLocal, Trainer, TrainerAvailability, engine)

TODAY = date.today()


def next_weekday(iso_dow: int, weeks_ahead: int = 0) -> date:
    """The next date (strictly after today) falling on iso_dow (1=Mon..7=Sun)."""
    delta = (iso_dow - TODAY.isoweekday()) % 7 or 7
    return TODAY + timedelta(days=delta + 7 * weeks_ahead)


def last_weekday(iso_dow: int, weeks_back: int = 0) -> date:
    """The most recent date (strictly before today) falling on iso_dow."""
    delta = (TODAY.isoweekday() - iso_dow) % 7 or 7
    return TODAY - timedelta(days=delta + 7 * weeks_back)


def at(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm))


def seed(db):
    # ---------------- people ----------------
    admins = [
        AdminStaff(first_name="Priya", last_name="Shah", email="priya.shah@vitalsdb.ca",
                   position="Operations Manager"),
        AdminStaff(first_name="Marcus", last_name="Lee", email="marcus.lee@vitalsdb.ca",
                   position="Front Desk Supervisor"),
        AdminStaff(first_name="Hannah", last_name="Gagnon", email="hannah.gagnon@vitalsdb.ca",
                   position="Billing Coordinator"),
    ]
    trainers = {
        "alex": Trainer(first_name="Alex", last_name="Chen", email="alex.chen@vitalsdb.ca",
                        phone="613-555-0101", specialization="Strength & Conditioning",
                        certification="NSCA-CSCS", hired_on=date(2021, 3, 1)),
        "jordan": Trainer(first_name="Jordan", last_name="Rivera",
                          email="jordan.rivera@vitalsdb.ca", phone="613-555-0102",
                          specialization="Yoga & Mobility", certification="RYT-500",
                          hired_on=date(2022, 6, 15)),
        "sam": Trainer(first_name="Sam", last_name="Okafor", email="sam.okafor@vitalsdb.ca",
                       phone="613-555-0103", specialization="HIIT & Cardio",
                       certification="ACE-CPT", hired_on=date(2023, 1, 9)),
        "maya": Trainer(first_name="Maya", last_name="Thompson",
                        email="maya.thompson@vitalsdb.ca", phone="613-555-0104",
                        specialization="Pilates & Rehab", certification="CSEP-CPT",
                        hired_on=date(2020, 9, 1)),
    }
    members = {
        "emma": Member(first_name="Emma", last_name="Wilson", email="emma.wilson@gmail.com",
                       date_of_birth=date(1996, 4, 12), gender="Female", phone="613-555-0201",
                       joined_on=TODAY - timedelta(days=120)),
        "liam": Member(first_name="Liam", last_name="Patel", email="liam.patel@outlook.com",
                       date_of_birth=date(2001, 11, 3), gender="Male", phone="613-555-0202",
                       joined_on=TODAY - timedelta(days=90)),
        "olivia": Member(first_name="Olivia", last_name="Nguyen", email="olivia.nguyen@gmail.com",
                         date_of_birth=date(1989, 7, 22), gender="Female",
                         phone="613-555-0203", joined_on=TODAY - timedelta(days=200)),
        "noah": Member(first_name="Noah", last_name="Brown", email="noah.brown@yahoo.ca",
                       date_of_birth=date(1993, 1, 30), gender="Male", phone="613-555-0204",
                       joined_on=TODAY - timedelta(days=45)),
        "ava": Member(first_name="Ava", last_name="Martin", email="ava.martin@gmail.com",
                      date_of_birth=date(1999, 9, 9), gender="Female", phone="613-555-0205",
                      joined_on=TODAY - timedelta(days=300)),
        "ethan": Member(first_name="Ethan", last_name="Clarke", email="ethan.clarke@gmail.com",
                        date_of_birth=date(2003, 2, 17), gender="Male", phone="613-555-0206",
                        joined_on=TODAY - timedelta(days=5)),
        "sophia": Member(first_name="Sophia", last_name="Rossi", email="sophia.rossi@gmail.com",
                         date_of_birth=date(1985, 12, 1), gender="Female",
                         phone="613-555-0207", joined_on=TODAY - timedelta(days=60)),
        "lucas": Member(first_name="Lucas", last_name="Tremblay",
                        email="lucas.tremblay@videotron.ca", date_of_birth=date(1998, 5, 25),
                        gender="Non-binary", phone="613-555-0208",
                        joined_on=TODAY - timedelta(days=30)),
    }
    db.add_all(admins + list(trainers.values()) + list(members.values()))

    # ---------------- rooms + equipment ----------------
    rooms = {
        "studio_a": Room(name="Studio A", room_type="studio", capacity=25),
        "studio_b": Room(name="Studio B", room_type="studio", capacity=15),
        "pt1": Room(name="PT Room 1", room_type="training", capacity=3),
        "pt2": Room(name="PT Room 2", room_type="training", capacity=3),
        "weights": Room(name="Weights Floor", room_type="weights", capacity=30),
        "cardio": Room(name="Cardio Zone", room_type="cardio", capacity=20),
    }
    db.add_all(rooms.values())

    equip = {
        "tread1": Equipment(name="Treadmill #1", equipment_type="Treadmill", room=rooms["cardio"],
                            purchased_on=date(2022, 1, 10)),
        "tread2": Equipment(name="Treadmill #2", equipment_type="Treadmill", room=rooms["cardio"],
                            purchased_on=date(2022, 1, 10), status="out_of_service"),
        "rower": Equipment(name="Concept2 Rower", equipment_type="Rowing machine",
                           room=rooms["cardio"], purchased_on=date(2023, 4, 2)),
        "rack": Equipment(name="Squat Rack A", equipment_type="Power rack",
                          room=rooms["weights"], purchased_on=date(2021, 8, 20)),
        "cable": Equipment(name="Dual Cable Machine", equipment_type="Cable machine",
                           room=rooms["weights"], purchased_on=date(2021, 8, 20),
                           status="needs_repair"),
        "bikes": Equipment(name="Spin Bike Set (20)", equipment_type="Spin bikes",
                           room=rooms["studio_a"], purchased_on=date(2023, 11, 5)),
        "reformer": Equipment(name="Pilates Reformer", equipment_type="Reformer",
                              room=rooms["studio_b"], purchased_on=date(2024, 2, 14)),
        "bench": Equipment(name="Adjustable Bench", equipment_type="Bench",
                           room=rooms["pt1"], purchased_on=date(2024, 5, 30)),
    }
    db.add_all(equip.values())
    db.flush()

    db.add_all([
        MaintenanceTicket(equipment=equip["tread2"], reporter=admins[0],
                          issue="Belt slipping at speeds above 10 km/h; unsafe to use.",
                          priority="high", status="open",
                          reported_at=at(TODAY - timedelta(days=2), 9, 15)),
        MaintenanceTicket(equipment=equip["cable"], reporter=admins[1],
                          issue="Left cable frayed near the pulley.", priority="medium",
                          status="in_progress", assigned_to="FitTech Repairs Ottawa",
                          reported_at=at(TODAY - timedelta(days=6), 17, 40)),
        MaintenanceTicket(equipment=equip["rower"], reporter=admins[1],
                          issue="Performance monitor not turning on.", priority="low",
                          status="resolved", assigned_to="In-house (Marcus)",
                          reported_at=at(TODAY - timedelta(days=20), 11, 0),
                          resolved_at=at(TODAY - timedelta(days=18), 14, 30),
                          resolution_notes="Replaced the monitor batteries; tested OK."),
    ])

    # ---------------- trainer availability ----------------
    t = trainers
    slots = []
    for dow in (1, 3, 5):                                   # Alex: Mon/Wed/Fri 08-16
        slots.append(TrainerAvailability(trainer=t["alex"], day_of_week=dow,
                                         start_time=time(8), end_time=time(16)))
    slots.append(TrainerAvailability(trainer=t["alex"], specific_date=next_weekday(6),
                                     start_time=time(10), end_time=time(14)))  # one-off Sat
    for dow in (2, 4):                                      # Jordan: Tue/Thu 07-15, Sat 09-13
        slots.append(TrainerAvailability(trainer=t["jordan"], day_of_week=dow,
                                         start_time=time(7), end_time=time(15)))
    slots.append(TrainerAvailability(trainer=t["jordan"], day_of_week=6,
                                     start_time=time(9), end_time=time(13)))
    for dow in range(1, 6):                                 # Sam: Mon-Fri 16-21
        slots.append(TrainerAvailability(trainer=t["sam"], day_of_week=dow,
                                         start_time=time(16), end_time=time(21)))
    for dow in (1, 2, 3):                                   # Maya: Mon-Wed 10-18
        slots.append(TrainerAvailability(trainer=t["maya"], day_of_week=dow,
                                         start_time=time(10), end_time=time(18)))
    db.add_all(slots)

    # ---------------- goals + metric history ----------------
    m = members
    db.add_all([
        FitnessGoal(member=m["emma"], goal_type="weight", description="Reach 65 kg",
                    target_value=Decimal("65"), start_date=TODAY - timedelta(days=56),
                    target_date=TODAY + timedelta(days=60)),
        FitnessGoal(member=m["emma"], goal_type="body_fat", description="Get to 23% body fat",
                    target_value=Decimal("23"), start_date=TODAY - timedelta(days=56)),
        FitnessGoal(member=m["liam"], goal_type="weight", description="Lean bulk to 76 kg",
                    target_value=Decimal("76"), start_date=TODAY - timedelta(days=42),
                    target_date=TODAY + timedelta(days=90)),
        FitnessGoal(member=m["olivia"], goal_type="resting_heart_rate",
                    description="Resting heart rate of 60 bpm", target_value=Decimal("60"),
                    start_date=TODAY - timedelta(days=30)),
        FitnessGoal(member=m["noah"], goal_type="custom",
                    description="Run a 10K in under 55 minutes",
                    start_date=TODAY - timedelta(days=20), target_date=TODAY + timedelta(days=75)),
        FitnessGoal(member=m["ava"], goal_type="body_fat", description="Get under 22% body fat",
                    target_value=Decimal("22"), start_date=TODAY - timedelta(days=200),
                    target_date=TODAY - timedelta(days=60), status="achieved"),
        FitnessGoal(member=m["sophia"], goal_type="weight", description="Reach 62 kg",
                    target_value=Decimal("62"), start_date=TODAY - timedelta(days=40)),
    ])

    def hist(member, rows):
        for days_ago, w, h, hr, bf in rows:
            db.add(HealthMetric(member=member, recorded_at=at(TODAY - timedelta(days=days_ago), 7, 30),
                                weight_kg=w, height_cm=h, resting_heart_rate=hr, body_fat_pct=bf))

    hist(m["emma"], [(56, 72.0, 168, 74, 28.0), (42, 71.1, None, 72, 27.4),
                     (28, 70.2, None, 70, 26.8), (14, 69.3, None, 69, 26.1),
                     (3, 68.4, None, 67, 25.5)])
    hist(m["liam"], [(42, 70.0, 180, 64, 15.0), (28, 71.2, None, 63, None),
                     (14, 72.1, None, 63, 15.4), (2, 73.0, None, 62, None)])
    hist(m["olivia"], [(30, 61.5, 162, 71, None), (10, 61.2, None, 67, None)])
    hist(m["noah"], [(20, 84.0, 183, 66, 21.0)])
    hist(m["ava"], [(200, 64.0, 170, 70, 25.0), (60, 61.0, None, 64, 21.5)])
    hist(m["sophia"], [(40, 67.0, 165, 76, 30.0), (5, 65.6, None, 73, 29.0)])
    hist(m["lucas"], [(25, 77.0, 175, 70, None)])

    # ---------------- PT sessions ----------------
    r = rooms
    sessions = {
        "emma_next": PTSession(member=m["emma"], trainer=t["alex"], room=r["pt1"],
                               start_time=at(next_weekday(1), 9), end_time=at(next_weekday(1), 10),
                               notes="Lower-body strength focus"),
        "liam_next": PTSession(member=m["liam"], trainer=t["alex"], room=r["pt1"],
                               start_time=at(next_weekday(5), 11),
                               end_time=at(next_weekday(5), 12)),
        "olivia_next": PTSession(member=m["olivia"], trainer=t["maya"], room=r["pt2"],
                                 start_time=at(next_weekday(2), 14),
                                 end_time=at(next_weekday(2), 15)),
        "noah_next": PTSession(member=m["noah"], trainer=t["sam"], room=r["pt2"],
                               start_time=at(next_weekday(4), 16),
                               end_time=at(next_weekday(4), 17)),
        "emma_past": PTSession(member=m["emma"], trainer=t["alex"], room=r["pt1"],
                               start_time=at(last_weekday(1), 9), end_time=at(last_weekday(1), 10),
                               status="completed"),
        "liam_past": PTSession(member=m["liam"], trainer=t["alex"], room=r["pt1"],
                               start_time=at(last_weekday(5, 1), 11),
                               end_time=at(last_weekday(5, 1), 12), status="completed"),
        "liam_past2": PTSession(member=m["liam"], trainer=t["alex"], room=r["pt1"],
                                start_time=at(last_weekday(5), 11),
                                end_time=at(last_weekday(5), 12), status="completed"),
        "olivia_past": PTSession(member=m["olivia"], trainer=t["maya"], room=r["pt2"],
                                 start_time=at(last_weekday(2), 14),
                                 end_time=at(last_weekday(2), 15), status="completed"),
    }
    db.add_all(sessions.values())

    # ---------------- group classes ----------------
    def cls(name, desc, trainer, room, d, hh, mm, minutes, cap):
        start = at(d, hh, mm)
        return GroupClass(name=name, description=desc, trainer=trainer, room=room,
                          start_time=start, end_time=start + timedelta(minutes=minutes),
                          capacity=cap)

    classes = {
        "yoga": cls("Morning Power Yoga", "Strong vinyasa flow to start the day.", t["jordan"],
                    r["studio_b"], next_weekday(2), 8, 0, 60, 15),
        "hiit": cls("HIIT Blast", "45 minutes of intervals - bring water.", t["sam"],
                    r["studio_a"], next_weekday(1), 18, 0, 45, 20),
        "strength": cls("Strength Fundamentals", "Barbell technique for beginners.", t["alex"],
                        r["weights"], next_weekday(3), 10, 0, 60, 12),
        "pilates": cls("Pilates Core", "Small-group reformer class.", t["maya"], r["studio_b"],
                       next_weekday(3), 12, 0, 60, 3),
        "core": cls("Core Express", "30-minute abs and core finisher.", t["alex"], r["studio_a"],
                    next_weekday(3), 12, 0, 30, 20),
        "spin": cls("Spin & Sweat", "High-energy indoor cycling.", t["sam"], r["studio_a"],
                    next_weekday(4), 17, 30, 60, 20),
        "weekend": cls("Weekend Flow", "Gentle yoga for all levels.", t["jordan"], r["studio_b"],
                       next_weekday(6), 10, 0, 60, 15),
        # past classes (attendance history)
        "hiit_past": cls("HIIT Blast", "45 minutes of intervals - bring water.", t["sam"],
                         r["studio_a"], last_weekday(1), 18, 0, 45, 20),
        "yoga_past": cls("Morning Power Yoga", "Strong vinyasa flow to start the day.",
                         t["jordan"], r["studio_b"], last_weekday(2), 8, 0, 60, 15),
        "strength_past": cls("Strength Fundamentals", "Barbell technique for beginners.",
                             t["alex"], r["weights"], last_weekday(3, 1), 10, 0, 60, 12),
    }
    db.add_all(classes.values())
    db.flush()

    regs = {
        "yoga": ["emma", "olivia", "sophia", "ava"],
        "hiit": ["liam", "noah", "lucas"],
        "strength": ["liam", "emma"],
        "pilates": ["olivia", "ava", "sophia"],   # capacity 3 -> full (demo edge case)
        "spin": ["noah", "lucas"],
        "core": ["liam"],
        "weekend": ["sophia"],
        "hiit_past": ["liam", "noah", "emma"],
        "yoga_past": ["emma", "olivia", "sophia"],
        "strength_past": ["liam", "emma", "lucas"],
    }
    for key, names in regs.items():
        for n in names:
            db.add(ClassRegistration(member=m[n], group_class=classes[key],
                                     registered_at=classes[key].start_time - timedelta(days=3)))
    db.flush()
    for key in ("hiit_past", "yoga_past", "strength_past"):
        classes[key].status = "completed"

    # ---------------- billing ----------------
    month = TODAY.strftime("%B %Y")
    inv_emma = Invoice(member=m["emma"], creator=admins[0], issued_on=TODAY - timedelta(days=6),
                       due_date=TODAY + timedelta(days=24))
    inv_liam = Invoice(member=m["liam"], creator=admins[0], issued_on=TODAY - timedelta(days=6),
                       due_date=TODAY + timedelta(days=24))
    inv_olivia = Invoice(member=m["olivia"], creator=admins[1],
                         issued_on=TODAY - timedelta(days=2), due_date=TODAY + timedelta(days=28))
    inv_ava = Invoice(member=m["ava"], creator=admins[2], issued_on=TODAY - timedelta(days=35),
                      due_date=TODAY - timedelta(days=5))
    db.add_all([inv_emma, inv_liam, inv_olivia, inv_ava])
    db.flush()

    def line(inv, no, stype, desc, price, qty=1, session=None):
        db.add(InvoiceLineItem(invoice=inv, line_no=no, service_type=stype, description=desc,
                               unit_price=Decimal(price), quantity=qty, pt_session=session))

    line(inv_emma, 1, "membership", f"Monthly membership - {month}", "59.99")
    line(inv_emma, 2, "pt_session", "PT session with Alex Chen", "75.00",
         session=sessions["emma_past"])
    line(inv_liam, 1, "membership", f"Monthly membership - {month}", "59.99")
    line(inv_liam, 2, "pt_session", "PT session with Alex Chen", "75.00",
         session=sessions["liam_past"])
    line(inv_liam, 3, "pt_session", "PT session with Alex Chen", "75.00",
         session=sessions["liam_past2"])
    line(inv_olivia, 1, "membership", f"Monthly membership - {month}", "59.99")
    line(inv_olivia, 2, "pt_session", "PT session with Maya Thompson", "75.00",
         session=sessions["olivia_past"])
    line(inv_ava, 1, "membership", "Monthly membership - previous month", "59.99")
    line(inv_ava, 2, "group_class", "Drop-in class pass (5 classes)", "12.00", qty=5)
    db.flush()  # line items must exist before payments (the payment trigger checks the total)

    db.add_all([
        Payment(invoice=inv_emma, amount=Decimal("134.99"), method="credit_card",
                reference="SIM-7F3A21", paid_at=at(TODAY - timedelta(days=4), 12, 5)),
        Payment(invoice=inv_liam, amount=Decimal("100.00"), method="debit",
                reference="SIM-91B0C4", paid_at=at(TODAY - timedelta(days=3), 18, 20)),
        Payment(invoice=inv_liam, amount=Decimal("50.00"), method="cash",
                reference="SIM-0D44E8", paid_at=at(TODAY - timedelta(days=1), 9, 45)),
        Payment(invoice=inv_ava, amount=Decimal("119.99"), method="e_transfer",
                reference="SIM-5C2290", paid_at=at(TODAY - timedelta(days=20), 15, 0)),
    ])
    db.flush()


def main():
    print("Dropping and recreating schema (tables, views, triggers, indexes)...")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    if "--no-seed" not in sys.argv:
        with SessionLocal.begin() as db:
            seed(db)
        print("Sample data loaded.")
    print("Done.")


if __name__ == "__main__":
    main()
