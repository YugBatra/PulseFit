"""Build docs/ERD.pdf (ER diagram + mapping + normalization + ORM notes).

    python docs/src/diagrams.py       # regenerate the diagrams first
    python docs/src/build_report.py   # needs: pip install playwright && playwright install chromium
"""
import html
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402

from models import Base  # noqa: E402

sys.path.insert(0, str(SRC))
from diagrams import ENTITIES, RELATIONSHIPS  # noqa: E402

# entity name -> its table, e.g. "PTSession" -> pt_session
TABLES = {m.class_.__name__: m.local_table for m in Base.registry.mappers}


def esc(s):
    return html.escape(s)


# ----------------------------------------------------------------- relational schemas
def schema_rows():
    rows = []
    for t in Base.metadata.sorted_tables:
        pk = [c.name for c in t.primary_key.columns]
        cols = []
        for c in t.columns:
            n = c.name
            if c.primary_key:
                n = f"<u>{n}</u>"
            if c.foreign_keys:
                n = f"<i>{n}</i>"
            cols.append(n)
        fks = [f"{fk.parent.name} → {fk.column.table.name}({fk.column.name})" for fk in t.foreign_keys]
        uniques = [", ".join(col.name for col in con.columns) for con in t.constraints
                   if con.__class__.__name__ == "UniqueConstraint"]
        uniques += [c.name for c in t.columns if c.unique]
        checks = [con.name.replace(f"ck_{t.name}_", "") for con in t.constraints
                  if con.__class__.__name__ == "CheckConstraint" and con.name]
        rows.append(
            f"<tr><td><b>{t.name}</b>({', '.join(cols)})</td>"
            f"<td>{', '.join(pk)}</td><td>{'<br>'.join(fks) or '–'}</td>"
            f"<td>{', '.join(sorted(set(uniques))) or '–'}</td><td>{', '.join(checks) or '–'}</td></tr>")
    return "\n".join(rows)


def entity_rows(weak):
    """Mapping steps 1 and 2: one row per regular (or weak) entity."""
    rows = []
    for name, (_attrs, is_weak) in ENTITIES.items():
        if is_weak == weak:
            t = TABLES[name]
            pk = ", ".join(c.name for c in t.primary_key.columns)
            rows.append(f"<tr><td>{name}</td><td><code>{t.name}</code></td><td>({pk})</td></tr>")
    return "\n".join(rows)


def fk_rows(ratio):
    """Mapping steps 3 and 4: the foreign key each relationship turned into."""
    rows = []
    for (rel, l, lc, _lt, r, rc, _rt, ident, _attrs) in RELATIONSHIPS:
        if (lc, rc) != ratio or ident:
            continue  # identifying relationships were mapped in step 2
        child, parent = TABLES[r], TABLES[l]
        for fk in child.foreign_keys:
            if fk.column.table is parent:
                col = fk.parent
                extra = " UNIQUE" if col.unique else ""
                rows.append(f"<tr><td><b>{rel}</b> ({l} – {r})</td>"
                            f"<td><code>{child.name}.{col.name}{extra}</code> → {parent.name}</td>"
                            f"<td>{'yes (partial)' if col.nullable else 'no (total)'}</td></tr>")
    return "\n".join(rows)


def ddl_excerpt(table_name):
    t = Base.metadata.tables[table_name]
    out = str(CreateTable(t).compile(dialect=postgresql.dialect())).strip()
    for ix in t.indexes:
        out += ";\n" + str(CreateIndex(ix).compile(dialect=postgresql.dialect())).strip()
    return out + ";"


def rel_rows():
    def part(total):
        return "total" if total else "partial"
    rows = []
    for (rel, l, lc, lt, r, rc, rt, ident, attrs) in RELATIONSHIPS:
        card = f"{lc}:{rc}"
        mapping = {
            ("M", "N"): "new table <code>class_registration</code> with PK (member_id, class_id)",
        }.get((lc, rc))
        if mapping is None:
            if ident:
                mapping = f"owner's PK copied into <code>{r}</code> as part of its PK (weak entity)"
            elif (lc, rc) == ("1", "1"):
                mapping = "nullable UNIQUE FK on the line-item side"
            else:
                mapping = f"FK on the N side ({r})"
        rows.append(f"<tr><td><b>{rel}</b>{' (identifying)' if ident else ''}</td>"
                    f"<td>{l} – {r}</td><td>{card}</td><td>{l}: {part(lt)}<br>{r}: {part(rt)}</td>"
                    f"<td>{mapping}{'; attribute ' + ', '.join(attrs) if attrs else ''}</td></tr>")
    return "\n".join(rows)


# ----------------------------------------------------------------- normalization proof
SINGLE_KEY = "Every key is a single attribute, so no attribute can depend on part of a key."
# (relation, candidate keys and FDs, 2NF argument, 3NF argument)
NORMALIZATION = [
    ("member",
     "Keys: member_id, email.<br>member_id → first_name, last_name, email, date_of_birth, gender, phone, joined_on; "
     "email → member_id",
     SINGLE_KEY,
     "The only determinants are member_id and email, both keys. Age is not stored (date_of_birth → age would be "
     "transitive)."),
    ("trainer",
     "Keys: trainer_id, email.<br>trainer_id → first_name, last_name, email, phone, specialization, certification, "
     "hired_on; email → trainer_id",
     SINGLE_KEY,
     "Only keys determine other attributes; specialization does not fix certification (each trainer has their own)."),
    ("admin_staff",
     "Keys: admin_id, email.<br>admin_id → first_name, last_name, email, position; email → admin_id",
     SINGLE_KEY,
     "Only keys determine other attributes."),
    ("fitness_goal",
     "Key: goal_id.<br>goal_id → member_id, goal_type, description, target_value, start_date, target_date, status",
     SINGLE_KEY,
     "The unit of a target follows from goal_type but is not stored, so there is no goal_type → unit dependency. "
     "Member details are reached through member_id, not copied."),
    ("health_metric",
     "Key: (member_id, recorded_at).<br>(member_id, recorded_at) → weight_kg, height_cm, resting_heart_rate, "
     "body_fat_pct, notes",
     "member_id alone does not determine a reading (a member has many) and recorded_at alone does not either "
     "(two members can record at the same moment). Every measurement needs the whole key.",
     "No measurement determines another. BMI is not stored, since it would depend on weight and height."),
    ("trainer_availability",
     "Key: availability_id.<br>availability_id → trainer_id, day_of_week, specific_date, start_time, end_time",
     SINGLE_KEY,
     "specific_date implies a weekday, but a row stores day_of_week only when specific_date is NULL (CHECK one_kind), "
     "so nothing is derived from a non-key attribute."),
    ("room",
     "Keys: room_id, name.<br>room_id → name, room_type, capacity; name → room_id",
     SINGLE_KEY,
     "room_type does not determine capacity (rooms of one type differ in size). Both determinants are keys."),
    ("pt_session",
     "Key: session_id.<br>session_id → member_id, trainer_id, room_id, start_time, end_time, status, notes, booked_at",
     SINGLE_KEY,
     "No trainer, room or member details are copied in, which avoids e.g. session_id → room_id → capacity."),
    ("group_class",
     "Key: class_id.<br>class_id → name, description, trainer_id, room_id, start_time, end_time, capacity, status",
     SINGLE_KEY,
     "capacity belongs to the class (it may be below the room's), so it does not depend on room_id. "
     "The registration count is computed, never stored."),
    ("class_registration",
     "Key: (member_id, class_id).<br>(member_id, class_id) → registered_at",
     "registered_at describes one member signing up for one class; neither member_id nor class_id alone "
     "determines it.",
     "Only one non-key attribute, so there is nothing for it to depend on transitively."),
    ("equipment",
     "Key: equipment_id.<br>equipment_id → name, equipment_type, room_id, status, purchased_on",
     SINGLE_KEY,
     "Room details are reached through room_id, not copied. name does not determine equipment_type."),
    ("maintenance_ticket",
     "Key: ticket_id.<br>ticket_id → equipment_id, reported_by, issue, priority, status, assigned_to, reported_at, "
     "resolved_at, resolution_notes",
     SINGLE_KEY,
     "The ticket's room is reached through equipment_id, not stored again. Reporter details stay in admin_staff."),
    ("invoice",
     "Key: invoice_id.<br>invoice_id → member_id, created_by, issued_on, due_date, status",
     SINGLE_KEY,
     "Total and balance are not stored. status is kept because 'void' cannot be derived; the other values are "
     "kept in sync by triggers (Section 5)."),
    ("invoice_line_item",
     "Keys: (invoice_id, line_no); pt_session_id when not NULL.<br>(invoice_id, line_no) → service_type, "
     "description, quantity, unit_price, pt_session_id, class_id; pt_session_id → (invoice_id, line_no)",
     "invoice_id alone does not determine a line's fields (an invoice has many lines), and line_no alone means "
     "nothing without its invoice. Every attribute needs the whole key.",
     "amount = quantity × unit_price is derived, not stored. unit_price is set per line, so service_type or "
     "class_id do not determine it. pt_session_id is itself a key."),
    ("payment",
     "Key: payment_id.<br>payment_id → invoice_id, amount, method, paid_at, reference",
     SINGLE_KEY,
     "Only payment_id determines other attributes; invoice details are reached through invoice_id."),
]


def normalization_rows():
    return "\n".join(f"<tr><td><b>{rel}</b></td><td>{fds}</td><td>{nf2}</td><td>{nf3}</td></tr>"
                     for rel, fds, nf2, nf3 in NORMALIZATION)


CSS = """
@page { size: Letter; margin: 0.7in 0.7in 0.75in; }
body { font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; font-size: 10.5pt; color: #1c2421; line-height: 1.42; }
h1 { font-size: 22pt; margin: 0 0 4pt; color: #0f6b4f; }
h2 { font-size: 14pt; color: #0f6b4f; border-bottom: 1.5px solid #0f6b4f; padding-bottom: 3pt; margin-top: 20pt; page-break-after: avoid; }
h3 { font-size: 11.5pt; margin: 14pt 0 4pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; font-size: 8.8pt; margin: 6pt 0 10pt; page-break-inside: auto; }
th, td { border: 1px solid #cdd4d0; padding: 3pt 5pt; vertical-align: top; text-align: left; }
th { background: #e3f1eb; }
tr { page-break-inside: avoid; }
code, pre { font-family: Menlo, Consolas, monospace; font-size: 8.3pt; }
pre { background: #f3f5f3; border: 1px solid #dde3df; padding: 7pt 9pt; white-space: pre-wrap; border-radius: 4px; page-break-inside: avoid; }
.cover { margin-bottom: 14pt; }
.meta { color: #5f6b66; }
.fig { text-align: center; margin: 8pt 0; page-break-inside: avoid; }
.fig img { max-width: 100%; }
.cap { font-size: 8.5pt; color: #5f6b66; }
.break { page-break-before: always; }
ul { margin: 4pt 0; padding-left: 16pt; } li { margin: 2pt 0; }
.legend td { font-size: 8.5pt; }
"""


def build_html():
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="cover">
<h1>VitalsDB — Health &amp; Fitness Club Management System</h1>
<div class="meta">COMP 3005 Final Project · Fall 2026 · Solo submission<br>
Yug Batra · Student #101318475 · Carleton University<br>
Stack: PostgreSQL 16 · Python 3 · SQLAlchemy 2 ORM · Flask web UI<br>
Demo video: <b>[add unlisted YouTube link here]</b></div>
</div>

<h2>1. Overview</h2>
<p>VitalsDB is a database-driven web application for a fitness club with three separated roles.
<b>Members</b> register, maintain their profile and goals, log time-stamped health metrics, see a dashboard,
book/reschedule/cancel personal-training (PT) sessions and register for group classes. <b>Trainers</b> declare
weekly or one-off availability, see their schedule and look up (read-only) the members they train.
<b>Administrative staff</b> assign rooms, run equipment maintenance, manage the class schedule and handle
billing with simulated payments. All 13 operations listed in the specification are implemented
(the solo minimum is 8). Every value shown by the application is read from or written to PostgreSQL through
the SQLAlchemy ORM; nothing is hard-coded.</p>

<table>
<tr><th>Requirement (solo)</th><th>Minimum</th><th>Delivered</th></tr>
<tr><td>Entities in ER model</td><td>6</td><td>14 (12 strong, 2 weak)</td></tr>
<tr><td>Relationships in ER model</td><td>5</td><td>18</td></tr>
<tr><td>Application operations</td><td>8</td><td>13 (Member 6, Trainer 3, Admin 4)</td></tr>
<tr><td>View / Trigger / Index</td><td>1 each</td><td>2 views · 5 triggers (3 trigger functions + helper) · 4 secondary indexes</td></tr>
<tr><td>ORM bonus</td><td>optional</td><td>SQLAlchemy 2.0 declarative models; schema, data and queries all through the ORM</td></tr>
</table>

<h3>Design assumptions</h3>
<ul>
<li>Authentication is out of scope: a user picks their account on the login page; the session then fixes their role and id, and every route checks the role.</li>
<li>A PT session involves exactly one member, one trainer and one room. When a member books, the system assigns a free room of type <i>training</i>; admins may later move it to any free room.</li>
<li>Trainer availability is either a <i>recurring weekly</i> window (day_of_week) or a <i>one-off</i> window (specific_date), never both. A booking must fit entirely inside one window, and windows of one trainer may not overlap (enforced by a trigger).</li>
<li>A group class has one trainer, one room and its own capacity, which may not exceed the room's capacity. Registration is open until the class starts.</li>
<li>No double-booking: a room, a trainer and a member can each be in only one active booking at a time. Active bookings are taken from the <code>room_schedule</code> view.</li>
<li>Cancelled sessions/classes are kept (status = cancelled) for history; health metrics are append-only.</li>
<li>Trainers may only see members who have a PT session with them or attend one of their classes, and can never edit member data.</li>
<li>Prices are entered by the admin per line item. Payments are simulated (random <code>SIM-</code> reference). A payment can never exceed the balance and a void invoice accepts no payments.</li>
<li>A PT session can be billed at most once (UNIQUE on <code>invoice_line_item.pt_session_id</code>).</li>
<li>Every person has exactly one email (used to identify them) and at most one phone number, so both are single-valued.</li>
<li>A person's name is a composite of first and last name, so members can be searched and sorted by either part.</li>
<li>Anything a member can have several of (goals, metric readings, bookings) has its own attributes and history, so it is
modelled as an entity, not as a multi-valued attribute.</li>
</ul>

<h2 class="break">2. Conceptual design — ER model</h2>
<div class="fig"><img src="er_diagram.svg"><div class="cap">Figure 1 — ER diagram (Chen-style relationships, attributes listed inside entities).</div></div>
<table class="legend"><tr>
<td><b>Notation.</b> Rectangle = entity, header orange + thick border = weak entity · diamond = relationship, double diamond = identifying relationship ·
<u><b>bold underline</b></u> = key, <u><i>italic underline</i></u> = partial key of a weak entity, <i>(derived)</i> = computed, not stored ·
<i>(composite)</i> with └ components = composite attribute · every other attribute is simple and single-valued ·
labels 1 / N / M = cardinality ratio · double line = total participation, single line = partial participation ·
foreign keys are deliberately <b>not</b> shown — they appear only after mapping (Section 3).</td></tr></table>

<h3>Attribute types</h3>
<table><tr><th>Type</th><th>Attributes</th><th>Reason</th></tr>
<tr><td>Key</td><td>member_id, trainer_id, admin_id, goal_id, availability_id, room_id, session_id, class_id,
equipment_id, ticket_id, invoice_id, payment_id</td><td>Surrogate keys; emails and room name are extra candidate keys (unique).</td></tr>
<tr><td>Partial key</td><td>HealthMetric.recorded_at, InvoiceLineItem.line_no</td><td>Unique only within their owner (Member, Invoice).</td></tr>
<tr><td>Composite</td><td>name (first_name, last_name) of Member, Trainer, AdminStaff</td><td>The parts are searched and sorted on their own.</td></tr>
<tr><td>Simple</td><td>all other attributes</td><td>Atomic values (dates, times, amounts, statuses, text).</td></tr>
<tr><td>Multi-valued</td><td>none</td><td>One email and one phone per person; repeating data (goals, readings, bookings) are entities.</td></tr>
<tr><td>Derived</td><td>Member.age, GroupClass.spots_taken, Invoice.total, Invoice.balance, InvoiceLineItem.amount</td>
<td>Computed from date_of_birth, registrations, line items and payments; never stored.</td></tr>
<tr><td>Relationship attribute</td><td>REGISTERS_FOR.registered_at</td><td>Describes a member–class pair, not either entity alone.</td></tr>
</table>

<h3 class="break">Relationships, cardinality and participation</h3>
<table><tr><th>Relationship</th><th>Entities</th><th>Ratio</th><th>Participation</th><th>Mapped as</th></tr>
{rel_rows()}
</table>
<p><b>Why these constraints.</b> Every goal, metric, session, class, availability window, piece of equipment,
ticket, invoice, line item and payment must belong to its owner (total participation, NOT NULL FK). Members,
trainers, rooms and admins can exist with nothing attached (partial). <code>ISSUES</code> is partial on both
sides because invoices may be system-generated (nullable <code>created_by</code>). <code>BILLS_SESSION</code> is
1:1 — a session is billed at most once and a line item refers to at most one session.
<b>HealthMetric</b> is weak: a reading has no identity without its member, and is identified by
(member, recorded_at). <b>InvoiceLineItem</b> is weak: line 3 only means something within its invoice.</p>

<h2 class="break">3. Mapping the ER model to relations</h2>
<p>The six steps of the standard mapping algorithm were applied in order.</p>

<h3>Step 1 — Regular entities</h3>
<p>Each regular entity becomes a relation with all its simple attributes; the key becomes the primary key
(<code>SERIAL</code>) and the other candidate keys (emails, room name) become UNIQUE. The composite attribute
<i>name</i> is stored as its components first_name and last_name. Derived attributes are not stored.</p>
<table><tr><th>Entity</th><th>Relation</th><th>Primary key</th></tr>
{entity_rows(weak=False)}
</table>

<h3>Step 2 — Weak entities</h3>
<p>Each weak entity becomes a relation whose primary key is the owner's key plus the partial key. The owner's key
is also a foreign key with <code>ON DELETE CASCADE</code>, so the weak rows disappear with their owner. This
also maps the identifying relationships RECORDS and CONTAINS.</p>
<table><tr><th>Entity</th><th>Relation</th><th>Primary key</th></tr>
{entity_rows(weak=True)}
</table>

<h3>Step 3 — 1:1 relationships</h3>
<p>The foreign key goes on the side with partial participation (a line item may bill no session), declared
<code>UNIQUE</code> so each session is billed at most once, and nullable.</p>
<table><tr><th>Relationship</th><th>Foreign key</th><th>NULL allowed?</th></tr>
{fk_rows(("1", "1"))}
</table>

<h3>Step 4 — 1:N relationships</h3>
<p>The key of the 1 side is added as a foreign key on the N side. Total participation on the N side makes it
<code>NOT NULL</code>.</p>
<table><tr><th>Relationship</th><th>Foreign key</th><th>NULL allowed?</th></tr>
{fk_rows(("1", "N"))}
</table>

<h3>Step 5 — M:N relationships</h3>
<p>REGISTERS_FOR becomes its own relation <code>class_registration(<u>member_id</u>, <u>class_id</u>,
registered_at)</code>. Its primary key is both foreign keys, and the relationship attribute registered_at becomes a
column.</p>

<h3>Step 6 — Multi-valued attributes</h3>
<p>The model has no multi-valued attributes (see the assumptions in Section 1 and the attribute types in
Section 2), so this step creates no relations.</p>

<h3>Constraints</h3>
<p>Domain rules become CHECK constraints: status enumerations, positive capacity, price and quantity, value
ranges for metrics, end &gt; start, and "exactly one of day_of_week / specific_date".</p>

<h3>Relational schema (PK underlined, FK italic)</h3>
<table><tr><th>Relation</th><th>Primary key</th><th>Foreign keys</th><th>Unique</th><th>CHECK constraints</th></tr>
{schema_rows()}
</table>
<div class="fig break"><img src="relational_schema.svg" style="max-height:9in"><div class="cap">Figure 2 — Relational schema generated from the ORM metadata (arrows: FK → referenced PK, "?" = nullable).</div></div>

<h3>Example of the generated DDL (pt_session)</h3>
<pre>{esc(ddl_excerpt("pt_session"))}</pre>

<h2 class="break">4. Normalization</h2>
<p><b>Method.</b> For each relation we list its candidate keys and non-trivial functional dependencies (FDs), then check:</p>
<ul>
<li><b>1NF</b> — every attribute is atomic (the composite name is stored as two columns and there are no multi-valued attributes) and every relation has a primary key.</li>
<li><b>2NF</b> — 1NF and no <i>partial dependency</i>: no non-key attribute depends on only part of a composite key. A relation whose keys are all single attributes cannot have one, so only health_metric, class_registration and invoice_line_item need a real argument.</li>
<li><b>3NF</b> — 2NF and no <i>transitive dependency</i>: no non-key attribute depends on another non-key attribute. We show that every FD's left side is a candidate key, which proves BCNF and therefore 3NF.</li>
</ul>
<table><tr><th>Relation</th><th>Candidate keys and FDs</th><th>2NF: no partial dependency</th><th>3NF: no transitive dependency</th></tr>
{normalization_rows()}
</table>
<p><b>Result.</b> Every relation is in 2NF and 3NF (in fact BCNF), so no decomposition was needed. Values that would
break 3NF if stored (age, spots taken, line amount, invoice total and balance) are derived instead (Section 2).</p>

<h2>5. View, triggers and indexes</h2>
<h3>Views</h3>
<ul>
<li><b>room_schedule</b> — a <code>UNION ALL</code> of active PT sessions and scheduled classes giving (booking_type, booking_id, room_id, trainer_id, member_id, title, start, end). It is used for every double-booking check (room and trainer) and for the admin room calendar.</li>
<li><b>member_dashboard</b> — one row per member: latest value of each metric (correlated subqueries), number of active goals, number of past classes, and upcoming classes and sessions. It powers the member dashboard.</li>
</ul>
<p>Both views are mapped to read-only ORM classes (<code>RoomSchedule</code>, <code>MemberDashboard</code>), so the application queries them like any entity: <code>db.get(MemberDashboard, member_id)</code>.</p>
<h3>Triggers</h3>
<table><tr><th>Trigger</th><th>Event</th><th>Purpose</th></tr>
<tr><td>trg_availability_no_overlap</td><td>BEFORE INSERT/UPDATE on trainer_availability</td><td>Rejects a window overlapping another of the same trainer (weekly vs weekly, one-off vs one-off, and one-off vs the weekly slot on that weekday).</td></tr>
<tr><td>trg_class_capacity</td><td>BEFORE INSERT on class_registration</td><td>Locks the class row (FOR UPDATE), then refuses the sign-up if the class is full or cancelled. Two members can't both take the last spot.</td></tr>
<tr><td>trg_payment_validate</td><td>BEFORE INSERT on payment</td><td>Rejects payments on void invoices and payments larger than the outstanding balance.</td></tr>
<tr><td>trg_payment_status, trg_line_item_status</td><td>AFTER INSERT/DELETE on payment; AFTER INSERT/UPDATE/DELETE on invoice_line_item</td><td>Call <code>refresh_invoice_status()</code> to set unpaid / partially_paid / paid.</td></tr>
</table>
<h3>Indexes</h3>
<p><code>ix_pt_session_trainer_start (trainer_id, start_time)</code>, <code>ix_pt_session_room_start (room_id, start_time)</code>,
<code>ix_group_class_trainer_start</code> and <code>ix_group_class_room_start</code> support the conflict-check
queries run on every booking: "bookings of trainer/room <i>X</i> overlapping a time range". UNIQUE indexes back
the email and room-name keys, and the composite primary keys index the weak entities by owner.</p>

<h2 class="break">6. ORM integration (SQLAlchemy 2.0)</h2>
<p>The whole data layer is written with SQLAlchemy's declarative mapping. Each table is a Python class in
<code>/models</code>. <code>Base.metadata.create_all()</code> builds the schema, and <code>init_db.py</code> loads
the sample data by creating objects and calling <code>session.add_all()</code>, so no DDL.sql or DML.sql is
needed. Relationships are declared with <code>relationship()</code> and <code>back_populates</code>:
one-to-many (Member → goals, metrics, sessions, invoices), many-to-many through the
<code>ClassRegistration</code> association class, and many-to-one (PTSession → trainer, room). Cascades
(<code>all, delete-orphan</code>) follow the weak-entity ownership. Loading strategies are chosen per use:
<code>lazy="selectin"</code> for small collections that are almost always shown (goals, class registrations,
invoice lines and payments), and <code>joinedload()</code> in queries that list sessions together with their
trainer and room, which avoids N+1 queries. Raw SQL is limited to the view, trigger and function definitions.
These have no ORM equivalent and are attached to the metadata as <code>DDL</code> events, so
<code>create_all()</code> still builds everything in one call. Every page has a panel showing the SQL that the
ORM generated, which the demo video uses.</p>
<p><b>Mapped entities:</b> Member, Trainer, AdminStaff, FitnessGoal, HealthMetric, TrainerAvailability, Room,
PTSession, GroupClass, ClassRegistration, Equipment, MaintenanceTicket, Invoice, InvoiceLineItem, Payment, plus the
read-only view mappings RoomSchedule and MemberDashboard.</p>
<pre>class PTSession(Base):
    __tablename__ = "pt_session"
    session_id: Mapped[int] = mapped_column(primary_key=True)
    member_id:  Mapped[int] = mapped_column(ForeignKey("member.member_id", ondelete="CASCADE"))
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainer.trainer_id"))
    room_id:    Mapped[int] = mapped_column(ForeignKey("room.room_id"))
    start_time: Mapped[datetime]
    end_time:   Mapped[datetime]
    status:     Mapped[str] = mapped_column(String(15), server_default="scheduled")
    __table_args__ = (CheckConstraint("end_time &gt; start_time", name="time_order"),
                      Index("ix_pt_session_trainer_start", "trainer_id", "start_time"))
    member:  Mapped["Member"]  = relationship(back_populates="pt_sessions")
    trainer: Mapped["Trainer"] = relationship(back_populates="pt_sessions")
    room:    Mapped["Room"]    = relationship(back_populates="pt_sessions")</pre>
<pre># Booking a session (app/services/member_service.py) - all ORM, no SQL strings
clash = db.scalars(select(RoomSchedule).where(
            RoomSchedule.trainer_id == trainer_id,
            RoomSchedule.start_time &lt; end, RoomSchedule.end_time &gt; start)).first()
if clash: raise BusinessRuleError(f"{{trainer.full_name}} is already booked then")
room = find_free_training_room(db, start, end)
db.add(PTSession(member_id=member_id, trainer_id=trainer_id, room_id=room.room_id,
                 start_time=start, end_time=end))
db.commit()</pre>

<h2 class="break">7. Operations implemented</h2>
<table><tr><th>#</th><th>Role</th><th>Operation</th><th>Key rules / edge cases</th></tr>
<tr><td>1</td><td>Member</td><td>User registration</td><td>Unique email (case-insensitive), birth date in the past, minimum age 14.</td></tr>
<tr><td>2</td><td>Member</td><td>Profile management + goals</td><td>Email stays unique; goals need a numeric target unless custom; achieve/drop a goal (owner only).</td></tr>
<tr><td>3</td><td>Member</td><td>Health history</td><td>Append-only, time-stamped rows; at least one value; CHECK ranges.</td></tr>
<tr><td>4</td><td>Member</td><td>Dashboard</td><td>member_dashboard view, goal progress, weight trend, upcoming bookings.</td></tr>
<tr><td>5</td><td>Member</td><td>PT session book / reschedule / cancel</td><td>Inside trainer availability; no trainer, member or room clash; free training room; future only; owner only.</td></tr>
<tr><td>6</td><td>Member</td><td>Group class registration / drop</td><td>Capacity (trigger), no clash with own bookings, no duplicates, closed after start.</td></tr>
<tr><td>7</td><td>Trainer</td><td>Set availability</td><td>Weekly or one-off; overlap rejected by trigger; end after start.</td></tr>
<tr><td>8</td><td>Trainer</td><td>Schedule view</td><td>Upcoming (or all) PT sessions and classes, grouped by day.</td></tr>
<tr><td>9</td><td>Trainer</td><td>Member lookup</td><td>Case-insensitive name search (ILIKE), only assigned members, read-only, 403 otherwise.</td></tr>
<tr><td>10</td><td>Admin</td><td>Room booking</td><td>Move any session/class to a room; no double-booking; class capacity ≤ room capacity.</td></tr>
<tr><td>11</td><td>Admin</td><td>Equipment maintenance</td><td>Open → assign → resolve tickets; equipment status follows open tickets.</td></tr>
<tr><td>12</td><td>Admin</td><td>Class management</td><td>Create/edit/cancel; trainer availability, trainer and room conflicts; capacity ≥ registrations.</td></tr>
<tr><td>13</td><td>Admin</td><td>Billing &amp; payment</td><td>Invoices, line items (link unbilled sessions), simulated payments; overpayment/void blocked; status by trigger.</td></tr>
</table>
<p>An automated test suite (<code>tests/test_operations.py</code>, 16 tests) runs a success case and the failure cases for every operation against PostgreSQL.</p>
</body></html>"""


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    html_path = SRC / "report.html"
    html_path.write_text(build_html(), encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(html_path.as_uri())
        page.wait_for_timeout(500)
        page.pdf(path=str(ROOT / "docs" / "ERD.pdf"), format="Letter", print_background=True,
                 display_header_footer=True, header_template="<span></span>",
                 footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#888">'
                                 'VitalsDB · COMP 3005 · page <span class="pageNumber"></span> of '
                                 '<span class="totalPages"></span></div>',
                 margin={"top": "0.6in", "bottom": "0.7in", "left": "0.6in", "right": "0.6in"})
        browser.close()
    print("wrote", ROOT / "docs" / "ERD.pdf")
