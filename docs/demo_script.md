# Demo video script (about 14 minutes, max 15)

**Setup before recording**
1. `python init_db.py` (fresh data, dates around today)
2. Start the app with SQL printing on:
   - PowerShell: `$env:SQL_ECHO="1"; python run.py`
   - Mac/Linux: `SQL_ECHO=1 python run.py`
3. Have open: ERD.pdf, VS Code (zoomed to about 140%), the browser at http://127.0.0.1:5000, and the
   terminal where the app is running (so the SQL is visible).
4. Dates below say "next Monday", "next Wednesday" and so on. These are the next ones after the day you record.

---

## Part 1 · Intro (0:00 – 0:30) · ERD.pdf page 1
**Show:** page 1.
**Say:** "This is VitalsDB, a health and fitness club management system. It's a solo project using PostgreSQL,
the SQLAlchemy ORM and a Flask web interface. There are three roles: member, trainer and admin. I implemented
all 13 operations; the minimum for one person is 8."
Point at the requirements table, then read 3 assumptions: no passwords; a PT session gets a room
automatically; availability is weekly or one-off.

## Part 2 · ER diagram (0:30 – 2:30) · pages 2–4
**Page 2 (Figure 1). Say:**
- "There are 14 entities and 18 relationships."
- "HealthMetric and InvoiceLineItem are weak entities (double rectangles). They depend on Member and Invoice
  through the identifying relationships RECORDS and CONTAINS (double diamonds)."
- "REGISTERS_FOR is many-to-many between Member and GroupClass, and it has the attribute registered_at."
- "BILLS_SESSION is one-to-one: a PT session can be billed at most once."
- "A double line is total participation. For example, every PT session must have a member, a trainer and a
  room. A single line is partial: a member doesn't have to book anything."

**Pages 3–4 (Figures 2a–2c). Say:**
- "Here are the attributes in Chen notation. Keys are underlined, like member_id."
- "recorded_at and line_no have a dashed underline: they're the partial keys of the weak entities."
- "name is composite (first and last name)."
- "certifications is multi-valued (double oval): a trainer can have several."
- "age, spots_taken, total and balance are derived (dashed ovals), so they aren't stored."

## Part 3 · Mapping + normalization (2:30 – 4:00) · pages 5–8
**Pages 5–6. Say one line per step:**
1. "Regular entities become tables. Name is split into first and last name, and derived attributes are dropped."
2. "Weak entities: the key is the owner's key plus the partial key, for example member_id + recorded_at."
3. "One-to-one: pt_session_id goes in invoice_line_item as a nullable UNIQUE foreign key."
4. "One-to-many: the foreign key goes on the N side, and it's NOT NULL when participation is total."
5. "Many-to-many: class_registration, with both keys as the primary key."
6. "Multi-valued: trainer_certification."

**Page 7.** "This gives 16 tables. The arrows are foreign keys."

**Page 8. Say:** "2NF means no column depends on only part of the key. Most tables have a single-column key, so
that can't happen. For the composite keys, like health_metric, a reading needs both the member and the time.
3NF means no column depends on another non-key column. I don't store derived values like age or invoice
totals, and I don't copy columns from other tables. So every table is in 3NF, actually BCNF."

## Part 4 · Database creation with the ORM (4:00 – 5:00)
**Show in VS Code:**
- `models/models.py`: scroll to `PTSession`. "Each table is a class with columns, foreign keys, check
  constraints, indexes and relationships."
- `HealthMetric`: "two primary-key columns, because it's a weak entity."
- `models/db_setup.py`: "the views and triggers are SQL, because the ORM can't create them." Point at
  `check_class_capacity`.
- `init_db.py`: "create_all() makes the tables, then the views and triggers, then the sample data is added as
  objects with db.add()."

**Terminal:** run `python init_db.py`. Then in psql (`psql -U postgres -d fitness_club`):
```
\dt
\dv
SELECT tgname FROM pg_trigger WHERE NOT tgisinternal;
```
**Say:** "16 tables, 2 views and 5 triggers."

## Part 5 · Member operations (5:00 – 8:30)
For each one: do the action, glance at the SQL in the terminal, and flash the route in `app/member_routes.py`.

1. **Registration.** Log in page → "Register as a member" → Test / User / `emma.wilson@gmail.com` → **error:
   already registered**. Change the email to `test.user@cmail.ca` → **success**.
2. **Profile & goals.** Change the phone → **success**. Change the email to `liam.patel@outlook.com` → **error:
   belongs to another member**. Add a weight goal with no target → **error**. Add it with target 75 → **success**.
3. **Health history.** Weight 80 → **success**, a new row appears and the old rows stay. Weight 5 → **error**
   (database CHECK constraint). Empty form → **error**.
4. **Dashboard.** Log out, log in as **Emma Wilson** → "these numbers come from the member_dashboard view."
5. **PT sessions** (as Emma). Trainer Alex Chen, next Wednesday, 60 min → Show open times (10:00 is missing
   because he teaches then) → book **13:00 → success**, room assigned automatically.
   - Alex on next **Tuesday** 10:00 → **error: not available**.
   - Maya Thompson, next Wednesday **10:00** → **error: overlaps your class Strength Fundamentals**.
   - Reschedule the new session to 14:00 → **success**. Cancel it → **success**.
6. **Group classes.** Register for **Spin & Sweat → success**. Register for **Pilates Core → error: class is
   full**. "This error comes from the trg_class_capacity trigger." Show it in `db_setup.py`.

## Part 6 · Trainer operations (8:30 – 10:00) · log in as Alex Chen
7. **Availability.** Sunday 10:00–12:00 → **success**. Monday 15:00–17:00 → **error: overlaps 08:00 to 16:00**.
   "This comes from the trg_availability_no_overlap trigger."
8. **Schedule.** Show the list of PT sessions and classes. Click "Include past".
9. **Member lookup.** Search `EMMA` → found (case-insensitive), shows her goal and last metric. Search `olivia`
   → nothing, because she isn't Alex's client. Type `/trainer/members/3` in the address bar → **Access denied**.
   "Trainers can only view, not edit."

## Part 7 · Admin operations (10:00 – 13:00) · log in as Priya Shah
10. **Room booking.** Move Morning Power Yoga → Studio A → **success**. Move it → PT Room 1 → **error: room
    holds 3**. Move Pilates Core → Studio A → **error: double-booked with Core Express**.
11. **Equipment.** Report "Squat Rack A", "safety pin bent", medium → status becomes **needs repair**. Assign
    to "FitTech" → in progress. Resolve with empty notes → **error**. Resolve with "replaced pin" → the rack is
    **operational** again.
12. **Class management.**
    - Create "Evening Mobility": Maya, Studio B, next Monday 16:30, 60 min, capacity 10 → **success**.
    - Alex, next Thursday 9:00 → **error: not available**.
    - Alex, Weights Floor, next Wednesday 10:30 → **error: already teaching Strength Fundamentals**.
    - Edit Pilates Core capacity to 2 → **error: 3 already registered**.
13. **Billing.** Open invoice #2 → pay $500 → **error: exceeds balance** (trg_payment_validate). Pay $59.99 →
    status becomes **paid** (trg_payment_status). New invoice for Ethan Clarke → add membership $59.99 → pay
    $20 → **partially paid**.

## Part 8 · Code structure + roles (13:00 – 14:00)
- Show the folders: `models/` (database + ORM classes), `app/` (one routes file per role + `checks.py`),
  `init_db.py`, `run.py`.
- While logged in as a member, type `/admin/billing` → redirected with "Please log in as an admin".
  "Every route checks the role first."

## Wrap-up (14:00 – 14:20)
"That's VitalsDB: 13 operations over three roles, built on the SQLAlchemy ORM, with 2 views, 5 triggers and
4 indexes protecting the data. Thanks for watching."
