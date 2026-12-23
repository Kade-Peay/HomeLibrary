import os
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

# In Docker this is /app/data/library.db (a mounted volume, so data survives rebuilds).
# Locally it defaults to backend/data/library.db.
DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "library.db"
DB_PATH = Path(os.environ.get("DATABASE_PATH", DEFAULT_DB_PATH))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# check_same_thread=False: FastAPI may use a session on a different thread than the one that opened it.
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


def create_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_session():
    """FastAPI dependency: one database session per request."""
    with Session(engine) as session:
        yield session
