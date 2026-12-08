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
from diagrams import RELATIONSHIPS  # noqa: E402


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
<h1>PulseFit — Health &amp; Fitness Club Management System</h1>
<div class="meta">COMP 3005 Final Project · Fall 2026 · Solo submission<br>
Yug Batra · Student #101318475 · Carleton University<br>
Stack: PostgreSQL 16 · Python 3 · SQLAlchemy 2 ORM · Flask web UI<br>
Demo video: <b>[add unlisted YouTube link here]</b></div>
</div>

<h2>1. Overview</h2>
<p>PulseFit is a database-driven web application for a fitness club with three separated roles.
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
</ul>

<h2 class="break">2. Conceptual design — ER model</h2>
<div class="fig"><img src="er_diagram.svg"><div class="cap">Figure 1 — ER diagram (Chen-style relationships, attributes listed inside entities).</div></div>
<table class="legend"><tr>
<td><b>Notation.</b> Rectangle = entity, header orange + thick border = weak entity · diamond = relationship, double diamond = identifying relationship ·
<u><b>bold underline</b></u> = key, <u><i>italic underline</i></u> = partial key of a weak entity, <i>(derived)</i> = computed, not stored ·
labels 1 / N / M = cardinality ratio · double line = total participation, single line = partial participation ·
foreign keys are deliberately <b>not</b> shown — they appear only after mapping (Section 3).</td></tr></table>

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
<p>The standard mapping algorithm was applied:</p>
<ul>
<li><b>Strong entities</b> → one relation each, with a surrogate <code>SERIAL</code> primary key; natural keys (emails, room name) become UNIQUE constraints.</li>
<li><b>Weak entities</b> → relation whose PK = owner's PK + partial key: <code>health_metric(<u>member_id</u>, <u>recorded_at</u>, …)</code>, <code>invoice_line_item(<u>invoice_id</u>, <u>line_no</u>, …)</code>, with <code>ON DELETE CASCADE</code> to the owner.</li>
<li><b>1:N relationships</b> → FK on the N side; total participation on the N side → FK is <code>NOT NULL</code>.</li>
<li><b>1:1 relationship</b> (BILLS_SESSION) → FK on the side with partial participation, declared <code>UNIQUE</code> and nullable.</li>
<li><b>M:N relationship</b> REGISTERS_FOR → its own relation <code>class_registration(<u>member_id</u>, <u>class_id</u>, registered_at)</code>, PK = both FKs, the relationship attribute becomes a column.</li>
<li><b>Derived attributes</b> (age, spots_taken, invoice total/balance, line amount) are not stored; they are computed in queries or as Python properties on the ORM classes.</li>
<li><b>Domain constraints</b> → CHECK constraints (status enumerations, positive capacity/price/quantity, value ranges for metrics, end &gt; start, "exactly one of day_of_week / specific_date").</li>
</ul>

<h3>Relational schema (PK underlined, FK italic)</h3>
<table><tr><th>Relation</th><th>Primary key</th><th>Foreign keys</th><th>Unique</th><th>CHECK constraints</th></tr>
{schema_rows()}
</table>
<div class="fig break"><img src="relational_schema.svg" style="max-height:9in"><div class="cap">Figure 2 — Relational schema generated from the ORM metadata (arrows: FK → referenced PK, "?" = nullable).</div></div>

<h3>Example of the generated DDL (pt_session)</h3>
<pre>{esc(ddl_excerpt("pt_session"))}</pre>

<h2 class="break">4. Normalization</h2>
<p>For each relation the non-trivial functional dependencies are listed below. In every case the left-hand
side is a (candidate) key, so every relation is in <b>BCNF</b>, and therefore also in 3NF.</p>
<table><tr><th>Relation</th><th>Functional dependencies</th><th>Notes</th></tr>
<tr><td>member</td><td>member_id → all attributes; email → member_id</td><td>email is a second candidate key (UNIQUE). Age is derived from date_of_birth, not stored.</td></tr>
<tr><td>trainer / admin_staff</td><td>trainer_id → all; email → trainer_id (same for admin)</td><td>Two candidate keys, both superkeys.</td></tr>
<tr><td>fitness_goal</td><td>goal_id → member_id, goal_type, description, target_value, start_date, target_date, status</td><td>The unit of a target is implied by goal_type and is not stored, so there is no goal_type → unit dependency.</td></tr>
<tr><td>health_metric</td><td>(member_id, recorded_at) → weight_kg, height_cm, resting_heart_rate, body_fat_pct, notes</td><td>BMI etc. are not stored (they would depend on two non-key attributes).</td></tr>
<tr><td>trainer_availability</td><td>availability_id → trainer_id, day_of_week, specific_date, start_time, end_time</td><td></td></tr>
<tr><td>room</td><td>room_id → name, room_type, capacity; name → room_id</td><td></td></tr>
<tr><td>pt_session</td><td>session_id → member_id, trainer_id, room_id, start_time, end_time, status, notes, booked_at</td><td>Trainer or room details are not copied in, which avoids transitive dependencies such as session_id → room_id → capacity.</td></tr>
<tr><td>group_class</td><td>class_id → name, description, trainer_id, room_id, start_time, end_time, capacity, status</td><td>The number of registrations is counted, never stored.</td></tr>
<tr><td>class_registration</td><td>(member_id, class_id) → registered_at</td><td></td></tr>
<tr><td>equipment / maintenance_ticket</td><td>equipment_id → …; ticket_id → …</td><td>The room of a ticket is reached through equipment, not stored twice.</td></tr>
<tr><td>invoice</td><td>invoice_id → member_id, created_by, issued_on, due_date, status</td><td>The total and balance are not stored. <i>status</i> is kept because "void" can't be derived; the other values are kept in sync by triggers (Section 5).</td></tr>
<tr><td>invoice_line_item</td><td>(invoice_id, line_no) → service_type, description, quantity, unit_price, pt_session_id, class_id; pt_session_id → (invoice_id, line_no) when not null</td><td>amount = quantity × unit_price is derived.</td></tr>
<tr><td>payment</td><td>payment_id → invoice_id, amount, method, paid_at, reference</td><td></td></tr>
</table>
<p>No relation has repeating groups (1NF), partial dependencies on part of a composite key (2NF —
health_metric, class_registration and invoice_line_item each have attributes depending on the whole key) or
transitive dependencies through a non-key attribute (3NF/BCNF).</p>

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
    html_path.write_text(build_html())
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(html_path.as_uri())
        page.wait_for_timeout(500)
        page.pdf(path=str(ROOT / "docs" / "ERD.pdf"), format="Letter", print_background=True,
                 display_header_footer=True, header_template="<span></span>",
                 footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#888">'
                                 'PulseFit · COMP 3005 · page <span class="pageNumber"></span> of '
                                 '<span class="totalPages"></span></div>',
                 margin={"top": "0.6in", "bottom": "0.7in", "left": "0.6in", "right": "0.6in"})
        browser.close()
    print("wrote", ROOT / "docs" / "ERD.pdf")
