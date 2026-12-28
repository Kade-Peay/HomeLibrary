"""Movies can have several formats (e.g. a 4K + Blu-ray + digital combo pack): movie.format becomes movie.formats.

Each movie's old single format becomes a one-item list, so nothing already catalogued loses its format.

Revision ID: 0004_movie_formats
Revises: 0003_book_edition
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_movie_formats"
down_revision = "0003_book_edition"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("movie", sa.Column("formats", sa.JSON, nullable=False, server_default="[]"))
    op.execute("UPDATE movie SET formats = json_array(format) WHERE format IS NOT NULL")
    with op.batch_alter_table("movie", recreate="always") as batch:
        batch.drop_column("format")


def downgrade() -> None:
    op.add_column("movie", sa.Column("format", sa.String(7), nullable=False, server_default="dvd"))
    # Keep the first disc format (or digital, if that's all there is).
    op.execute("""
        UPDATE movie SET format = COALESCE(
            (SELECT value FROM json_each(movie.formats) WHERE value != 'digital' LIMIT 1),
            (SELECT value FROM json_each(movie.formats) LIMIT 1),
            'dvd')
    """)
    with op.batch_alter_table("movie", recreate="always") as batch:
        batch.drop_column("formats")
