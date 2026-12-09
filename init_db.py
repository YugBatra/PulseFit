# Creates all the tables + views + triggers and fills them with sample data.
# Run:  python init_db.py
# WARNING: this deletes everything in the database first.
#
# Dates are made relative to today so the "upcoming" sessions and classes
# are always in the future when the demo is run.

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from models import *
from models.db_setup import create_views_and_triggers, drop_views

today = date.today()


def next_day(weekday, weeks_ahead=0):
    # next date after today that falls on weekday (1 = Monday ... 7 = Sunday)
    d = today + timedelta(days=1)
    while d.isoweekday() != weekday:
        d = d + timedelta(days=1)
    return d + timedelta(weeks=weeks_ahead)


def last_day(weekday, weeks_back=0):
    # most recent date before today that falls on weekday
    d = today - timedelta(days=1)
    while d.isoweekday() != weekday:
        d = d - timedelta(days=1)
    return d - timedelta(weeks=weeks_back)


def at(d, hour, minute=0):
    return datetime.combine(d, time(hour, minute))


def seed(db):
    # ---------- admins ----------
    priya = AdminStaff(first_name="Miranda", last_name="Priestly", email="miranda.priestly@vitalsdb.ca",
                       position="Operations Manager")
    marcus = AdminStaff(first_name="Alfred", last_name="Pennyworth", email="alfred.pennyworth@vitalsdb.ca",
                        position="Front Desk Supervisor")
    hannah = AdminStaff(first_name="Rohan", last_name="Desai", email="rohan.desai@vitalsdb.ca",
                        position="Billing Coordinator")
    db.add_all([priya, marcus, hannah])

    # ---------- trainers ----------
    alex = Trainer(first_name="Rocky", last_name="Balboa", email="rocky.balboa@vitalsdb.ca",
                   phone="613-555-0101", specialization="Strength & Conditioning",
                   hired_on=date(2021, 3, 1))
    jordan = Trainer(first_name="Kesuke", last_name="Miyagi", email="kesuke.miyagi@vitalsdb.ca",
                     phone="613-555-0102", specialization="Yoga & Mobility", hired_on=date(2022, 6, 15))
    sam = Trainer(first_name="Apollo", last_name="Creed", email="apollo.creed@vitalsdb.ca",
                  phone="613-555-0103", specialization="HIIT & Cardio", hired_on=date(2023, 1, 9))
    maya = Trainer(first_name="Priya", last_name="Sharma", email="priya.sharma@vitalsdb.ca",
                   phone="613-555-0104", specialization="Pilates & Rehab", hired_on=date(2020, 9, 1))
    db.add_all([alex, jordan, sam, maya])

    alex.certifications.append(TrainerCertification(certification="NSCA-CSCS"))
    alex.certifications.append(TrainerCertification(certification="First Aid & CPR"))
    jordan.certifications.append(TrainerCertification(certification="RYT-500"))
    jordan.certifications.append(TrainerCertification(certification="First Aid & CPR"))
    sam.certifications.append(TrainerCertification(certification="ACE-CPT"))
    maya.certifications.append(TrainerCertification(certification="CSEP-CPT"))
    maya.certifications.append(TrainerCertification(certification="Pilates Mat Certified"))
    maya.certifications.append(TrainerCertification(certification="First Aid & CPR"))

    # ---------- members ----------
    emma = Member(first_name="Yug", last_name="Batra", email="yug.batra@gmail.com",
                  date_of_birth=date(2005, 10, 8), gender="Male", phone="613-555-0201",
                  joined_on=today - timedelta(days=120))
    liam = Member(first_name="Tony", last_name="Stark", email="tony.stark@starkindustries.com",
                  date_of_birth=date(2001, 11, 3), gender="Male", phone="613-555-0202",
                  joined_on=today - timedelta(days=90))
    olivia = Member(first_name="Hermione", last_name="Granger", email="hermione.granger@hogwarts.edu",
                    date_of_birth=date(1989, 7, 22), gender="Female", phone="613-555-0203",
                    joined_on=today - timedelta(days=200))
    noah = Member(first_name="Forrest", last_name="Gump", email="forrest.gump@bubbagump.com",
                  date_of_birth=date(1993, 1, 30), gender="Male", phone="613-555-0204",
                  joined_on=today - timedelta(days=45))
    ava = Member(first_name="Ellen", last_name="Ripley", email="ellen.ripley@weyland.com",
                 date_of_birth=date(1999, 9, 9), gender="Female", phone="613-555-0205",
                 joined_on=today - timedelta(days=300))
    ethan = Member(first_name="Arjun", last_name="Mehta", email="arjun.mehta@gmail.com",
                   date_of_birth=date(2003, 2, 17), gender="Male", phone="613-555-0206",
                   joined_on=today - timedelta(days=5))
    sophia = Member(first_name="Ananya", last_name="Iyer", email="ananya.iyer@gmail.com",
                    date_of_birth=date(1985, 12, 1), gender="Female", phone="613-555-0207",
                    joined_on=today - timedelta(days=60))
    lucas = Member(first_name="Bruce", last_name="Wayne", email="bruce.wayne@wayneenterprises.com",
                   date_of_birth=date(1998, 5, 25), gender="Male", phone="613-555-0208",
                   joined_on=today - timedelta(days=30))
    db.add_all([emma, liam, olivia, noah, ava, ethan, sophia, lucas])

    # ---------- rooms ----------
    studio_a = Room(name="Studio A", room_type="studio", capacity=25)
    studio_b = Room(name="Studio B", room_type="studio", capacity=15)
    pt1 = Room(name="PT Room 1", room_type="training", capacity=3)
    pt2 = Room(name="PT Room 2", room_type="training", capacity=3)
    weights = Room(name="Weights Floor", room_type="weights", capacity=30)
    cardio = Room(name="Cardio Zone", room_type="cardio", capacity=20)
    db.add_all([studio_a, studio_b, pt1, pt2, weights, cardio])

    # ---------- equipment + maintenance tickets ----------
    tread1 = Equipment(name="Treadmill #1", equipment_type="Treadmill", room=cardio,
                       purchased_on=date(2022, 1, 10))
    tread2 = Equipment(name="Treadmill #2", equipment_type="Treadmill", room=cardio,
                       purchased_on=date(2022, 1, 10), status="out_of_service")
    rower = Equipment(name="Concept2 Rower", equipment_type="Rowing machine", room=cardio,
                      purchased_on=date(2023, 4, 2))
    rack = Equipment(name="Squat Rack A", equipment_type="Power rack", room=weights,
                     purchased_on=date(2021, 8, 20))
    cable = Equipment(name="Dual Cable Machine", equipment_type="Cable machine", room=weights,
                      purchased_on=date(2021, 8, 20), status="needs_repair")
    bikes = Equipment(name="Spin Bike Set (20)", equipment_type="Spin bikes", room=studio_a,
                      purchased_on=date(2023, 11, 5))
    reformer = Equipment(name="Pilates Reformer", equipment_type="Reformer", room=studio_b,
                         purchased_on=date(2024, 2, 14))
    bench = Equipment(name="Adjustable Bench", equipment_type="Bench", room=pt1,
                      purchased_on=date(2024, 5, 30))
    db.add_all([tread1, tread2, rower, rack, cable, bikes, reformer, bench])
    db.flush()

    db.add(MaintenanceTicket(equipment=tread2, reporter=priya, priority="high", status="open",
                             issue="Belt slipping at speeds above 10 km/h; unsafe to use.",
                             reported_at=at(today - timedelta(days=2), 9, 15)))
    db.add(MaintenanceTicket(equipment=cable, reporter=marcus, priority="medium",
                             status="in_progress", issue="Left cable frayed near the pulley.",
                             assigned_to="FitTech Repairs Ottawa",
                             reported_at=at(today - timedelta(days=6), 17, 40)))
    db.add(MaintenanceTicket(equipment=rower, reporter=marcus, priority="low", status="resolved",
                             issue="Performance monitor not turning on.",
                             assigned_to="In-house (Alfred)",
                             reported_at=at(today - timedelta(days=20), 11, 0),
                             resolved_at=at(today - timedelta(days=18), 14, 30),
                             resolution_notes="Replaced the monitor batteries; tested OK."))

    # ---------- trainer availability ----------
    # Rocky: Mon/Wed/Fri 8-16 + one extra Saturday
    for d in [1, 3, 5]:
        db.add(TrainerAvailability(trainer=alex, day_of_week=d, start_time=time(8), end_time=time(16)))
    db.add(TrainerAvailability(trainer=alex, specific_date=next_day(6), start_time=time(10),
                               end_time=time(14)))
    # Miyagi: Tue/Thu 7-15 and Sat 9-13
    for d in [2, 4]:
        db.add(TrainerAvailability(trainer=jordan, day_of_week=d, start_time=time(7), end_time=time(15)))
    db.add(TrainerAvailability(trainer=jordan, day_of_week=6, start_time=time(9), end_time=time(13)))
    # Apollo: Mon-Fri 16-21
    for d in [1, 2, 3, 4, 5]:
        db.add(TrainerAvailability(trainer=sam, day_of_week=d, start_time=time(16), end_time=time(21)))
    # Priya: Mon-Wed 10-18
    for d in [1, 2, 3]:
        db.add(TrainerAvailability(trainer=maya, day_of_week=d, start_time=time(10), end_time=time(18)))

    # ---------- fitness goals ----------
    db.add(FitnessGoal(member=emma, goal_type="weight", description="Reach 65 kg",
                       target_value=Decimal("65"), start_date=today - timedelta(days=56),
                       target_date=today + timedelta(days=60)))
    db.add(FitnessGoal(member=emma, goal_type="body_fat", description="Get to 23% body fat",
                       target_value=Decimal("23"), start_date=today - timedelta(days=56)))
    db.add(FitnessGoal(member=liam, goal_type="weight", description="Lean bulk to 76 kg",
                       target_value=Decimal("76"), start_date=today - timedelta(days=42),
                       target_date=today + timedelta(days=90)))
    db.add(FitnessGoal(member=olivia, goal_type="resting_heart_rate",
                       description="Resting heart rate of 60 bpm", target_value=Decimal("60"),
                       start_date=today - timedelta(days=30)))
    db.add(FitnessGoal(member=noah, goal_type="custom", description="Run a 10K in under 55 minutes",
                       start_date=today - timedelta(days=20), target_date=today + timedelta(days=75)))
    db.add(FitnessGoal(member=ava, goal_type="body_fat", description="Get under 22% body fat",
                       target_value=Decimal("22"), start_date=today - timedelta(days=200),
                       target_date=today - timedelta(days=60), status="achieved"))
    db.add(FitnessGoal(member=sophia, goal_type="weight", description="Reach 62 kg",
                       target_value=Decimal("62"), start_date=today - timedelta(days=40)))

    # ---------- health metric history ----------
    # each row: (member, days ago, weight, height, resting hr, body fat)
    metric_rows = [
        (emma, 56, 72.0, 168, 74, 28.0), (emma, 42, 71.1, None, 72, 27.4),
        (emma, 28, 70.2, None, 70, 26.8), (emma, 14, 69.3, None, 69, 26.1),
        (emma, 3, 68.4, None, 67, 25.5),
        (liam, 42, 70.0, 180, 64, 15.0), (liam, 28, 71.2, None, 63, None),
        (liam, 14, 72.1, None, 63, 15.4), (liam, 2, 73.0, None, 62, None),
        (olivia, 30, 61.5, 162, 71, None), (olivia, 10, 61.2, None, 67, None),
        (noah, 20, 84.0, 183, 66, 21.0),
        (ava, 200, 64.0, 170, 70, 25.0), (ava, 60, 61.0, None, 64, 21.5),
        (sophia, 40, 67.0, 165, 76, 30.0), (sophia, 5, 65.6, None, 73, 29.0),
        (lucas, 25, 77.0, 175, 70, None),
    ]
    for row in metric_rows:
        db.add(HealthMetric(member=row[0], recorded_at=at(today - timedelta(days=row[1]), 7, 30),
                            weight_kg=row[2], height_cm=row[3], resting_heart_rate=row[4],
                            body_fat_pct=row[5]))

    # ---------- PT sessions ----------
    emma_next = PTSession(member=emma, trainer=alex, room=pt1, start_time=at(next_day(1), 9),
                          end_time=at(next_day(1), 10), notes="Lower-body strength focus")
    liam_next = PTSession(member=liam, trainer=alex, room=pt1, start_time=at(next_day(5), 11),
                          end_time=at(next_day(5), 12))
    olivia_next = PTSession(member=olivia, trainer=maya, room=pt2, start_time=at(next_day(2), 14),
                            end_time=at(next_day(2), 15))
    noah_next = PTSession(member=noah, trainer=sam, room=pt2, start_time=at(next_day(4), 16),
                          end_time=at(next_day(4), 17))
    emma_past = PTSession(member=emma, trainer=alex, room=pt1, start_time=at(last_day(1), 9),
                          end_time=at(last_day(1), 10), status="completed")
    liam_past = PTSession(member=liam, trainer=alex, room=pt1, start_time=at(last_day(5, 1), 11),
                          end_time=at(last_day(5, 1), 12), status="completed")
    liam_past2 = PTSession(member=liam, trainer=alex, room=pt1, start_time=at(last_day(5), 11),
                           end_time=at(last_day(5), 12), status="completed")
    olivia_past = PTSession(member=olivia, trainer=maya, room=pt2, start_time=at(last_day(2), 14),
                            end_time=at(last_day(2), 15), status="completed")
    db.add_all([emma_next, liam_next, olivia_next, noah_next,
                emma_past, liam_past, liam_past2, olivia_past])

    # ---------- group classes ----------
    yoga = GroupClass(name="Morning Power Yoga", description="Strong vinyasa flow to start the day.",
                      trainer=jordan, room=studio_b, start_time=at(next_day(2), 8),
                      end_time=at(next_day(2), 9), capacity=15)
    hiit = GroupClass(name="HIIT Blast", description="45 minutes of intervals - bring water.",
                      trainer=sam, room=studio_a, start_time=at(next_day(1), 18),
                      end_time=at(next_day(1), 18, 45), capacity=20)
    strength = GroupClass(name="Strength Fundamentals", description="Barbell technique for beginners.",
                          trainer=alex, room=weights, start_time=at(next_day(3), 10),
                          end_time=at(next_day(3), 11), capacity=12)
    # capacity 3 and 3 people registered -> full (good for showing the trigger)
    pilates = GroupClass(name="Pilates Core", description="Small-group reformer class.",
                         trainer=maya, room=studio_b, start_time=at(next_day(3), 12),
                         end_time=at(next_day(3), 13), capacity=3)
    core = GroupClass(name="Core Express", description="30-minute abs and core finisher.",
                      trainer=alex, room=studio_a, start_time=at(next_day(3), 12),
                      end_time=at(next_day(3), 12, 30), capacity=20)
    spin = GroupClass(name="Spin & Sweat", description="High-energy indoor cycling.",
                      trainer=sam, room=studio_a, start_time=at(next_day(4), 17, 30),
                      end_time=at(next_day(4), 18, 30), capacity=20)
    weekend = GroupClass(name="Weekend Flow", description="Gentle yoga for all levels.",
                         trainer=jordan, room=studio_b, start_time=at(next_day(6), 10),
                         end_time=at(next_day(6), 11), capacity=15)
    # past classes (for attendance history)
    hiit_past = GroupClass(name="HIIT Blast", description="45 minutes of intervals - bring water.",
                           trainer=sam, room=studio_a, start_time=at(last_day(1), 18),
                           end_time=at(last_day(1), 18, 45), capacity=20)
    yoga_past = GroupClass(name="Morning Power Yoga", description="Strong vinyasa flow to start the day.",
                           trainer=jordan, room=studio_b, start_time=at(last_day(2), 8),
                           end_time=at(last_day(2), 9), capacity=15)
    strength_past = GroupClass(name="Strength Fundamentals",
                               description="Barbell technique for beginners.", trainer=alex,
                               room=weights, start_time=at(last_day(3, 1), 10),
                               end_time=at(last_day(3, 1), 11), capacity=12)
    db.add_all([yoga, hiit, strength, pilates, core, spin, weekend,
                hiit_past, yoga_past, strength_past])
    db.flush()

    # ---------- class registrations ----------
    registrations = [
        (yoga, [emma, olivia, sophia, ava]),
        (hiit, [liam, noah, lucas]),
        (strength, [liam, emma]),
        (pilates, [olivia, ava, sophia]),
        (core, [liam]),
        (spin, [noah, lucas]),
        (weekend, [sophia]),
        (hiit_past, [liam, noah, emma]),
        (yoga_past, [emma, olivia, sophia]),
        (strength_past, [liam, emma, lucas]),
    ]
    for cls, people in registrations:
        for person in people:
            db.add(ClassRegistration(member=person, group_class=cls,
                                     registered_at=cls.start_time - timedelta(days=3)))
    db.flush()
    # mark the old classes as completed (after registering, because the trigger
    # only lets people join scheduled classes)
    hiit_past.status = "completed"
    yoga_past.status = "completed"
    strength_past.status = "completed"

    # ---------- invoices ----------
    month = today.strftime("%B %Y")
    inv1 = Invoice(member=emma, creator=priya, issued_on=today - timedelta(days=6),
                   due_date=today + timedelta(days=24))
    inv2 = Invoice(member=liam, creator=priya, issued_on=today - timedelta(days=6),
                   due_date=today + timedelta(days=24))
    inv3 = Invoice(member=olivia, creator=marcus, issued_on=today - timedelta(days=2),
                   due_date=today + timedelta(days=28))
    inv4 = Invoice(member=ava, creator=hannah, issued_on=today - timedelta(days=35),
                   due_date=today - timedelta(days=5))
    db.add_all([inv1, inv2, inv3, inv4])
    db.flush()

    db.add(InvoiceLineItem(invoice=inv1, line_no=1, service_type="membership",
                           description="Monthly membership - " + month, unit_price=Decimal("59.99")))
    db.add(InvoiceLineItem(invoice=inv1, line_no=2, service_type="pt_session",
                           description="PT session with Rocky Balboa", unit_price=Decimal("75.00"),
                           pt_session=emma_past))
    db.add(InvoiceLineItem(invoice=inv2, line_no=1, service_type="membership",
                           description="Monthly membership - " + month, unit_price=Decimal("59.99")))
    db.add(InvoiceLineItem(invoice=inv2, line_no=2, service_type="pt_session",
                           description="PT session with Rocky Balboa", unit_price=Decimal("75.00"),
                           pt_session=liam_past))
    db.add(InvoiceLineItem(invoice=inv2, line_no=3, service_type="pt_session",
                           description="PT session with Rocky Balboa", unit_price=Decimal("75.00"),
                           pt_session=liam_past2))
    db.add(InvoiceLineItem(invoice=inv3, line_no=1, service_type="membership",
                           description="Monthly membership - " + month, unit_price=Decimal("59.99")))
    db.add(InvoiceLineItem(invoice=inv3, line_no=2, service_type="pt_session",
                           description="PT session with Priya Sharma", unit_price=Decimal("75.00"),
                           pt_session=olivia_past))
    db.add(InvoiceLineItem(invoice=inv4, line_no=1, service_type="membership",
                           description="Monthly membership - previous month",
                           unit_price=Decimal("59.99")))
    db.add(InvoiceLineItem(invoice=inv4, line_no=2, service_type="group_class",
                           description="Drop-in class pass (5 classes)", unit_price=Decimal("12.00"),
                           quantity=5))
    # line items have to be saved before payments because the payment trigger checks the total
    db.flush()

    db.add(Payment(invoice=inv1, amount=Decimal("134.99"), method="credit_card", reference="SIM-7F3A21",
                   paid_at=at(today - timedelta(days=4), 12, 5)))
    db.add(Payment(invoice=inv2, amount=Decimal("100.00"), method="debit", reference="SIM-91B0C4",
                   paid_at=at(today - timedelta(days=3), 18, 20)))
    db.add(Payment(invoice=inv2, amount=Decimal("50.00"), method="cash", reference="SIM-0D44E8",
                   paid_at=at(today - timedelta(days=1), 9, 45)))
    db.add(Payment(invoice=inv4, amount=Decimal("119.99"), method="e_transfer", reference="SIM-5C2290",
                   paid_at=at(today - timedelta(days=20), 15, 0)))


if __name__ == "__main__":
    print("Dropping old tables...")
    drop_views(engine)
    Base.metadata.drop_all(engine)

    print("Creating tables...")
    Base.metadata.create_all(engine)
    print("Creating views and triggers...")
    create_views_and_triggers(engine)

    print("Adding sample data...")
    db = SessionLocal()
    seed(db)
    db.commit()
    db.close()
    print("Done.")
