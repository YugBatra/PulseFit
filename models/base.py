"""Database connection + declarative base shared by every ORM entity.

The connection string can be overridden with the DATABASE_URL environment
variable, e.g.
    postgresql+psycopg://postgres:secret@localhost:5432/fitness_club
"""
import os

from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/fitness_club",
)

# Consistent constraint names make the generated schema readable.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Every table-backed entity inherits from this class."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Views live in their own MetaData so Base.metadata.create_all() never tries
# to CREATE TABLE them; they are created by DDL events in db_objects.py.
view_metadata = MetaData()

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
