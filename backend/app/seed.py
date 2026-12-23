"""Load the placeholder books from seed/books.json, for local testing only.

    python -m app.seed

Only runs on an empty catalog, so it can never mix test books into real data.
"""
import json
import sys
from pathlib import Path

from sqlmodel import Session, select

from .db import create_db, engine
from .models import Book

SEED_FILE = Path(__file__).resolve().parents[1] / "seed" / "books.json"


def _as_list(value) -> list[str]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def seed_if_empty(session: Session) -> int:
    """Returns how many books were added (0 if the catalog already had books)."""
    if session.exec(select(Book)).first() is not None:
        return 0

    records = json.loads(SEED_FILE.read_text())
    for record in records:
        session.add(Book(
            isbn=record["isbn"],
            title=record["title"],
            # The seed file uses the old single "author"/"genre" keys.
            authors=_as_list(record.get("authors", record.get("author"))),
            genres=_as_list(record.get("genres", record.get("genre"))),
            pages=record.get("pages"),
        ))
    session.commit()
    return len(records)


if __name__ == "__main__":
    create_db()
    with Session(engine) as session:
        added = seed_if_empty(session)
    if added:
        print(f"Added {added} placeholder books.")
    else:
        print("The catalog already has books; nothing added.")
        sys.exit(1)
