"""Baseline: the tables as they were before migrations (books, users, read status, kiosks, loans).

Databases made before migrations existed are stamped with this revision instead of running it (see db.py).

Revision ID: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "book",
        sa.Column("isbn", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("authors", sa.JSON, nullable=False),
        sa.Column("genres", sa.JSON, nullable=False),
        sa.Column("pages", sa.Integer),
        sa.Column("cover_url", sa.String),
        sa.Column("ownership", sa.String(8), nullable=False),
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("added_at", sa.DateTime, nullable=False),
        sa.Column("no_cover", sa.Boolean, nullable=False),
    )
    op.create_index("ix_book_isbn", "book", ["isbn"], unique=True)

    op.create_table(
        "user",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("email", sa.String, nullable=False),
        sa.Column("password_hash", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_user_email", "user", ["email"], unique=True)

    op.create_table(
        "kiosk_device",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("token_hash", sa.String, nullable=False),
        sa.Column("created_by", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("last_used_at", sa.DateTime),
    )
    op.create_index("ix_kiosk_device_token_hash", "kiosk_device", ["token_hash"], unique=True)

    op.create_table(
        "auth_session",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id"), nullable=False),
        sa.Column("token_hash", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_auth_session_user_id", "auth_session", ["user_id"])
    op.create_index("ix_auth_session_token_hash", "auth_session", ["token_hash"], unique=True)

    op.create_table(
        "read_status",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id"), nullable=False),
        sa.Column("book_id", sa.Integer, sa.ForeignKey("book.id"), nullable=False),
        sa.Column("status", sa.String(7), nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("user_id", "book_id"),
    )
    op.create_index("ix_read_status_user_id", "read_status", ["user_id"])
    op.create_index("ix_read_status_book_id", "read_status", ["book_id"])

    op.create_table(
        "loan",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("book_id", sa.Integer, sa.ForeignKey("book.id"), nullable=False),
        sa.Column("borrower_name", sa.String, nullable=False),
        sa.Column("borrower_email", sa.String, nullable=False),
        sa.Column("borrowed_at", sa.DateTime, nullable=False),
        sa.Column("due_at", sa.DateTime, nullable=False),
        sa.Column("extensions_used", sa.Integer, nullable=False),
        sa.Column("returned_at", sa.DateTime),
        sa.Column("extend_token_hash", sa.String, nullable=False),
        sa.Column("reminder_sent_at", sa.DateTime),
        sa.Column("alert_sent_at", sa.DateTime),
        sa.Column("checked_out_by", sa.String, nullable=False),
    )
    op.create_index("ix_loan_extend_token_hash", "loan", ["extend_token_hash"], unique=True)
    op.create_index("ix_loan_borrower_email", "loan", ["borrower_email"])
    op.create_index("ix_loan_book_id", "loan", ["book_id"])


def downgrade() -> None:
    for table in ("loan", "read_status", "auth_session", "kiosk_device", "user", "book"):
        op.drop_table(table)
