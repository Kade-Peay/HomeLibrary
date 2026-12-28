"""Alembic environment. The server runs migrations itself on startup (db.create_db), passing its connection in.

To write a new migration after changing models.py (from backend/):
    alembic revision --autogenerate -m "what changed"
then read the generated file in app/migrations/versions/ and fix it up before committing.
"""
from alembic import context
from sqlmodel import SQLModel

from app import models  # noqa: F401  (registers the tables on SQLModel.metadata, for --autogenerate)


def run(connection) -> None:
    # render_as_batch: SQLite can't ALTER most things, so autogenerate writes table rebuilds instead.
    context.configure(connection=connection, target_metadata=SQLModel.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:  # the alembic command line
    from app.db import engine

    with engine.begin() as conn:
        run(conn)
