"""The server migrates databases from before movies existed, keeping every loan."""
import sqlite3

from sqlalchemy import create_engine, inspect

from app import db

# The tables as they were before migrations (from a real library.db, which had no_cover added by hand).
OLD_SCHEMA = """
CREATE TABLE book (id INTEGER NOT NULL, isbn VARCHAR NOT NULL, title VARCHAR NOT NULL, authors JSON, genres JSON,
    pages INTEGER, cover_url VARCHAR, ownership VARCHAR(8) NOT NULL, added_at DATETIME NOT NULL,
    no_cover BOOLEAN NOT NULL DEFAULT 0, PRIMARY KEY (id));
CREATE UNIQUE INDEX ix_book_isbn ON book (isbn);
CREATE TABLE user (id INTEGER NOT NULL, name VARCHAR NOT NULL, email VARCHAR NOT NULL,
    password_hash VARCHAR NOT NULL, created_at DATETIME NOT NULL, PRIMARY KEY (id));
CREATE TABLE loan (id INTEGER NOT NULL, book_id INTEGER NOT NULL, borrower_name VARCHAR NOT NULL,
    borrower_email VARCHAR NOT NULL, borrowed_at DATETIME NOT NULL, due_at DATETIME NOT NULL,
    extensions_used INTEGER NOT NULL, returned_at DATETIME, extend_token_hash VARCHAR NOT NULL,
    reminder_sent_at DATETIME, alert_sent_at DATETIME, checked_out_by VARCHAR NOT NULL, PRIMARY KEY (id),
    FOREIGN KEY(book_id) REFERENCES book (id));
CREATE UNIQUE INDEX ix_loan_extend_token_hash ON loan (extend_token_hash);
CREATE INDEX ix_loan_book_id ON loan (book_id);
INSERT INTO book VALUES (7, '9780441172719', 'Dune', '[]', '[]', NULL, NULL, 'owned', '2025-01-01', 0);
INSERT INTO loan VALUES (1, 7, 'Alex', 'alex@example.com', '2025-02-01', '2025-03-01', 1, NULL, 'hash',
    NULL, NULL, 'Kade');
"""


def migrate(path, monkeypatch):
    monkeypatch.setattr(db, "engine", create_engine(f"sqlite:///{path}"))
    db.create_db()
    return db.engine


def test_old_database_is_migrated_and_keeps_its_loans(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(OLD_SCHEMA)

    engine = migrate(path, monkeypatch)
    migrate(path, monkeypatch)  # running again is harmless

    tables = inspect(engine)
    assert {"movie", "watch_status", "alembic_version"} <= set(tables.get_table_names())
    assert "edition" in {c["name"] for c in tables.get_columns("book")}
    columns = {c["name"]: c for c in tables.get_columns("loan")}
    assert columns["book_id"]["nullable"] and "movie_id" in columns
    assert {i["name"] for i in tables.get_indexes("loan")} >= {"ix_loan_book_id", "ix_loan_movie_id",
                                                                 "ix_loan_extend_token_hash"}

    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchall() == [("0004_movie_formats",)]
        assert conn.execute("SELECT id, book_id, movie_id, borrower_name, extensions_used FROM loan").fetchall() == [
            (1, 7, None, "Alex", 1)]
        # A loan must be for exactly one book or one movie.
        for book_id, movie_id in ((None, None), (7, 1)):
            try:
                conn.execute("INSERT INTO loan (book_id, movie_id, borrower_name, borrower_email, borrowed_at, due_at,"
                             " extensions_used, extend_token_hash, checked_out_by)"
                             " VALUES (?, ?, 'x', 'x', '2025-01-01', '2025-01-01', 0, ?, 'x')",
                             (book_id, movie_id, f"h{book_id}{movie_id}"))
                raise AssertionError("expected the check constraint to refuse this loan")
            except sqlite3.IntegrityError:
                pass


def test_new_database_matches_the_models(tmp_path, monkeypatch):
    engine = migrate(tmp_path / "new.db", monkeypatch)
    from sqlmodel import SQLModel

    tables = inspect(engine)
    for table in SQLModel.metadata.sorted_tables:
        migrated = {c["name"] for c in tables.get_columns(table.name)}
        assert migrated == {c.name for c in table.columns}, table.name


def test_single_format_becomes_a_list(tmp_path, monkeypatch):
    """Movies added before 0004 keep their format, now as a one-item list."""
    from alembic import command
    from alembic.config import Config

    path = tmp_path / "movies.db"
    engine = create_engine(f"sqlite:///{path}")
    config = Config()
    config.set_main_option("script_location", str(db.MIGRATIONS_DIR))
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "0003_book_edition")
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO movie (title, directors, genres, format, ownership, added_at, no_cover)"
                     " VALUES ('The Matrix', '[]', '[]', 'bluray', 'owned', '2026-12-28', 0)")

    migrate(path, monkeypatch)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT title, formats FROM movie").fetchall() == [("The Matrix", '["bluray"]')]
        assert "format" not in [row[1] for row in conn.execute("PRAGMA table_info(movie)")]
