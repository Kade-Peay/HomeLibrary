import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlmodel import Session, create_engine

# In Docker this is /app/data/library.db (a mounted volume, so data survives rebuilds).
# Locally it defaults to backend/data/library.db.
DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "library.db"
DB_PATH = Path(os.environ.get("DATABASE_PATH", DEFAULT_DB_PATH))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
BASELINE = "0001_baseline"  # the schema from before migrations existed

# check_same_thread=False: FastAPI may use a session on a different thread than the one that opened it.
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


def create_db() -> None:
    """Create or update the database tables by running the migrations in app/migrations/versions/.

    Databases from before migrations existed have tables but no alembic_version. They're marked as being at the
    baseline first, then brought up to date like any other. Back up library.db before deploying a new migration.
    """
    from . import models  # noqa: F401  (the migration environment needs the tables registered)

    with engine.begin() as connection:
        config = Config()
        config.set_main_option("script_location", str(MIGRATIONS_DIR))
        config.attributes["connection"] = connection

        tables = set(inspect(connection).get_table_names())
        if "alembic_version" not in tables and "book" in tables:
            # "movie" only exists already if SQLModel's create_all made the tables from today's models (the tests).
            command.stamp(config, "head" if "movie" in tables else BASELINE)
        command.upgrade(config, "head")


def get_session():
    """FastAPI dependency: one database session per request."""
    with Session(engine) as session:
        yield session
