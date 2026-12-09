import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# change this if your postgres user/password is different
# (or set the DATABASE_URL environment variable)
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/fitness_club"
)

# set SQL_ECHO=1 to print every SQL statement the ORM runs (useful for the demo)
show_sql = os.environ.get("SQL_ECHO") == "1"

engine = create_engine(DATABASE_URL, echo=show_sql)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()
