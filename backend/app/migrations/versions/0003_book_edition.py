"""Books get an optional edition (e.g. "Folio Society, 2015"), to tell editions of the same book apart.

Revision ID: 0003_book_edition
Revises: 0002_movies
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_book_edition"
down_revision = "0002_movies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("book", sa.Column("edition", sa.String))  # nullable, so SQLite can add it in place


def downgrade() -> None:
    with op.batch_alter_table("book") as batch:
        batch.drop_column("edition")
