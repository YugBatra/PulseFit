# Functions for checking bookings (used by members and admins)

from datetime import datetime, timedelta

from models import ClassRegistration, GroupClass, PTSession, Room, TrainerAvailability


def error_message(e):
    # get a readable message out of a database error.
    # for errors raised by our triggers the message is the first line
    if hasattr(e, "orig") and e.orig is not None:
        msg = str(e.orig).split("\n")[0]
    else:
        msg = str(e)
    # nicer messages for some check constraints
    if "metric_weight_check" in msg:
        return "Weight must be between 20 and 400 kg."
    if "metric_height_check" in msg:
        return "Height must be between 50 and 260 cm."
    if "metric_hr_check" in msg:
        return "Heart rate must be between 25 and 250 bpm."
    if "metric_bodyfat_check" in msg:
        return "Body fat must be between 2% and 75%."
    if "member_email_key" in msg:
        return "That email address is already registered."
    if "pt_session_id_key" in msg:
        return "That PT session has already been billed."
    return msg


def trainer_is_available(db, trainer_id, start, end):
    # the whole booking has to fit inside one of the trainer's availability slots
    if start.date() != end.date():
        return False
    slots = db.query(TrainerAvailability).filter(TrainerAvailability.trainer_id == trainer_id).all()
    for slot in slots:
        same_day = False
        if slot.day_of_week == start.isoweekday():
            same_day = True
        if slot.specific_date == start.date():
            same_day = True
        if same_day and slot.start_time <= start.time() and slot.end_time >= end.time():
            return True
    return False


def trainer_busy(db, trainer_id, start, end, skip_session=None, skip_class=None):
    # returns a description of what the trainer is already doing, or None if free
    q = db.query(PTSession).filter(PTSession.trainer_id == trainer_id,
                                   PTSession.status == "scheduled",
                                   PTSession.start_time < end,
                                   PTSession.end_time > start)
    if skip_session:
        q = q.filter(PTSession.session_id != skip_session)
    s = q.first()
    if s:
        return "PT: " + s.member.full_name + " (" + s.start_time.strftime("%H:%M") + "-" + s.end_time.strftime("%H:%M") + ")"

    q = db.query(GroupClass).filter(GroupClass.trainer_id == trainer_id,
                                    GroupClass.status == "scheduled",
                                    GroupClass.start_time < end,
                                    GroupClass.end_time > start)
    if skip_class:
        q = q.filter(GroupClass.class_id != skip_class)
    c = q.first()
    if c:
        return "Class: " + c.name + " (" + c.start_time.strftime("%H:%M") + "-" + c.end_time.strftime("%H:%M") + ")"
    return None


def room_busy(db, room_id, start, end, skip_session=None, skip_class=None):
    # same idea as trainer_busy but for a room
    q = db.query(PTSession).filter(PTSession.room_id == room_id,
                                   PTSession.status == "scheduled",
                                   PTSession.start_time < end,
                                   PTSession.end_time > start)
    if skip_session:
        q = q.filter(PTSession.session_id != skip_session)
    s = q.first()
    if s:
        return "PT: " + s.member.full_name + " (" + s.start_time.strftime("%H:%M") + "-" + s.end_time.strftime("%H:%M") + ")"

    q = db.query(GroupClass).filter(GroupClass.room_id == room_id,
                                    GroupClass.status == "scheduled",
                                    GroupClass.start_time < end,
                                    GroupClass.end_time > start)
    if skip_class:
        q = q.filter(GroupClass.class_id != skip_class)
    c = q.first()
    if c:
        return "Class: " + c.name + " (" + c.start_time.strftime("%H:%M") + "-" + c.end_time.strftime("%H:%M") + ")"
    return None


def member_busy(db, member_id, start, end, skip_session=None):
    # checks the member's own PT sessions and the classes they signed up for
    q = db.query(PTSession).filter(PTSession.member_id == member_id,
                                   PTSession.status == "scheduled",
                                   PTSession.start_time < end,
                                   PTSession.end_time > start)
    if skip_session:
        q = q.filter(PTSession.session_id != skip_session)
    s = q.first()
    if s:
        return "your PT session at " + s.start_time.strftime("%H:%M") + " on " + s.start_time.strftime("%b %d")

    c = db.query(GroupClass).join(ClassRegistration).filter(
        ClassRegistration.member_id == member_id,
        GroupClass.status == "scheduled",
        GroupClass.start_time < end,
        GroupClass.end_time > start).first()
    if c:
        return 'the class "' + c.name + '" at ' + c.start_time.strftime("%H:%M") + " on " + c.start_time.strftime("%b %d")
    return None


def find_free_training_room(db, start, end, skip_session=None):
    rooms = db.query(Room).filter(Room.room_type == "training").order_by(Room.capacity, Room.name).all()
    for room in rooms:
        if room_busy(db, room.room_id, start, end, skip_session=skip_session) is None:
            return room
    return None


def find_open_times(db, trainer_id, day, duration):
    # every 30 minutes from 6:00 to 22:00, check if the trainer could take a session
    times = []
    now = datetime.now()
    t = datetime(day.year, day.month, day.day, 6, 0)
    last = datetime(day.year, day.month, day.day, 22, 0)
    while t + timedelta(minutes=duration) <= last:
        end = t + timedelta(minutes=duration)
        if t > now and trainer_is_available(db, trainer_id, t, end):
            if trainer_busy(db, trainer_id, t, end) is None:
                times.append(t.strftime("%H:%M"))
        t = t + timedelta(minutes=30)
    return times
