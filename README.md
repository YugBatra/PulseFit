# VitalsDB: Health & Fitness Club Management System

COMP 3005 Final Project (Fall 2026), solo submission by Yug Batra (101318475).

**Demo video:** _add your unlisted YouTube link here_

Built with PostgreSQL, Python, the SQLAlchemy ORM and a Flask web interface.
All 13 operations from the spec are done (solo minimum is 8).

## Folders

```
project-root/
├── models/
│   ├── database.py     database connection (DATABASE_URL) + Base
│   ├── models.py       all the ORM classes (16 tables)
│   └── db_setup.py     SQL for the 2 views and the triggers
├── app/
│   ├── __init__.py     creates the Flask app
│   ├── auth_routes.py  login / logout
│   ├── member_routes.py
│   ├── trainer_routes.py
│   ├── admin_routes.py
│   ├── checks.py       booking checks (trainer available? room free? etc.)
│   ├── templates/      HTML pages
│   └── static/         CSS
├── init_db.py          creates everything and adds the sample data
├── run.py              starts the website
└── docs/
    ├── ERD.pdf         ER diagram, mapping to tables, normalization
    └── demo_script.md  plan for the demo video
```

## How to run

1. Install PostgreSQL and make a database:
   ```sql
   CREATE DATABASE fitness_club;
   ```
2. Install the Python packages:
   ```
   pip install -r requirements.txt
   ```
3. If your postgres username/password isn't `postgres`/`postgres`, set DATABASE_URL:
   ```
   # Windows PowerShell
   $env:DATABASE_URL="postgresql+psycopg://postgres:YOURPASSWORD@localhost:5432/fitness_club"
   # Mac/Linux
   export DATABASE_URL="postgresql+psycopg://postgres:YOURPASSWORD@localhost:5432/fitness_club"
   ```
4. Create the tables, views, triggers and sample data (this deletes old data):
   ```
   python init_db.py
   ```
5. Start the website and go to http://127.0.0.1:5000
   ```
   python run.py
   ```

To see the SQL that the ORM runs, start it with `SQL_ECHO=1` set
(PowerShell: `$env:SQL_ECHO="1"`, Mac/Linux: `export SQL_ECHO=1`). The SQL prints in the terminal.

## Logging in

There are no passwords. Pick a role and an account on the login page. Good accounts for testing:

- Member: **Emma Wilson** (has metric history, goals, sessions and classes) or **Ethan Clarke** (new member)
- Trainer: **Alex Chen**
- Admin: **Priya Shah**

## Operations

| # | Role | Operation |
|---|---|---|
| 1 | Member | Registration |
| 2 | Member | Profile + fitness goals |
| 3 | Member | Health history (new rows only, old ones kept) |
| 4 | Member | Dashboard (uses the `member_dashboard` view) |
| 5 | Member | Book / reschedule / cancel PT sessions |
| 6 | Member | Register for / drop group classes (capacity trigger) |
| 7 | Trainer | Set availability (overlap trigger) |
| 8 | Trainer | Schedule view |
| 9 | Trainer | Member lookup (case-insensitive, read only, only their own clients) |
| 10 | Admin | Room booking (uses the `room_schedule` view) |
| 11 | Admin | Equipment maintenance tickets |
| 12 | Admin | Class management |
| 13 | Admin | Billing + fake payments (invoice status triggers) |

## ORM notes

- Every table is a class in `models/models.py`, with its keys, foreign keys, constraints, indexes
  and `relationship()`s.
- `init_db.py` runs `Base.metadata.create_all()` to make the tables, then `db_setup.py` adds the views and
  triggers (the ORM can't make those). The sample data is added as objects with `db.add()`, so there is no
  DDL.sql or DML.sql file.
- The routes use `db.query()`, `db.get()`, `db.add()`, `db.delete()` and `db.commit()`. The only SQL strings in
  the app are the two short `SELECT`s that read the views.
