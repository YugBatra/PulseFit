# VitalsDB: Health & Fitness Club Management System

COMP 3005 Final Project (Fall 2026), solo submission by Yug Batra (101318475).

**Demo video:** _add your unlisted YouTube link here_

Built with PostgreSQL, Python, the SQLAlchemy ORM and a Flask web interface.
It has the 8 operations required for a solo project: 4 member, 2 trainer and 2 admin.

## Folders

```
project-root/
├── models/
│   ├── database.py      database connection (DATABASE_URL) + Base
│   ├── models.py        all the ORM classes (16 tables)
│   └── db_setup.py      SQL for the 2 views and the triggers
├── app/
│   ├── __init__.py      creates the Flask app
│   ├── auth_routes.py   login / logout
│   ├── member_routes.py
│   ├── trainer_routes.py
│   ├── admin_routes.py
│   ├── checks.py        error messages + double-booking checks
│   ├── templates/       HTML pages
│   └── static/          CSS
├── init_db.py           creates everything and adds the sample data
├── run.py               starts the website
└── docs/
    └── ERD.pdf          ER diagram, mapping to tables, normalization (4 pages)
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
   ```
4. Create the tables, views, triggers and sample data (this deletes old data):
   ```
   python init_db.py
   ```
5. Start the website and go to http://127.0.0.1:5000
   ```
   python run.py
   ```

To see the SQL that the ORM runs, set `SQL_ECHO=1` first (PowerShell: `$env:SQL_ECHO="1"`).
The SQL prints in the terminal.

## Logging in

There are no passwords. Pick a role and an account on the login page. Good accounts for testing:
member **Yug Batra** or **Arjun Mehta**, trainer **Rocky Balboa**, admin **Miranda Priestly**.

## Operations

| # | Role | Operation | Page |
|---|---|---|---|
| 1 | Member | User registration | Login → "Register as a member" |
| 2 | Member | Health history (new rows only, old ones kept) | Health history |
| 3 | Member | Dashboard (`member_dashboard` view) | Dashboard |
| 4 | Member | Group class registration (capacity trigger) | Group classes |
| 5 | Trainer | Set availability (overlap trigger) | Availability |
| 6 | Trainer | Member lookup (case-insensitive, read only, own clients only) | Member lookup |
| 7 | Admin | Room booking (`room_schedule` view, no double-booking) | Room booking |
| 8 | Admin | Billing and payments (payment + invoice status triggers) | Billing |

## ORM notes

- Every table is a class in `models/models.py`, with its keys, foreign keys, constraints, indexes
  and `relationship()`s. Relationships use SQLAlchemy's default lazy loading.
- `init_db.py` runs `Base.metadata.create_all()` to make the tables, then `db_setup.py` adds the views and
  triggers (the ORM can't make those). The sample data is added as objects with `db.add()`, so there is no
  DDL.sql or DML.sql file.
- The routes use `db.query()`, `db.get()`, `db.add()` and `db.commit()`. The only SQL strings in the app are
  the two short `SELECT`s that read the views.
