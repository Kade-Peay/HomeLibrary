"""Movies: the movie and watch_status tables, and loans that can be a book or a movie.

SQLite can't make loan.book_id optional in place, so the loan table is rebuilt (batch mode copies every row).

Revision ID: 0002_movies
Revises: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_movies"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "movie",
        sa.Column("tmdb_id", sa.Integer),
        sa.Column("upc", sa.String),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("year", sa.Integer),
        sa.Column("directors", sa.JSON, nullable=False),
        sa.Column("genres", sa.JSON, nullable=False),
        sa.Column("runtime_minutes", sa.Integer),
        sa.Column("format", sa.String(7), nullable=False),
        sa.Column("cover_url", sa.String),
        sa.Column("ownership", sa.String(8), nullable=False),
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("added_at", sa.DateTime, nullable=False),
        sa.Column("no_cover", sa.Boolean, nullable=False),
    )
    op.create_index("ix_movie_tmdb_id", "movie", ["tmdb_id"], unique=True)
    op.create_index("ix_movie_upc", "movie", ["upc"], unique=True)

    op.create_table(
        "watch_status",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id"), nullable=False),
        sa.Column("movie_id", sa.Integer, sa.ForeignKey("movie.id"), nullable=False),
        sa.Column("status", sa.String(7), nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("user_id", "movie_id"),
    )
    op.create_index("ix_watch_status_user_id", "watch_status", ["user_id"])
    op.create_index("ix_watch_status_movie_id", "watch_status", ["movie_id"])

    with op.batch_alter_table("loan", recreate="always") as batch:
        batch.alter_column("book_id", existing_type=sa.Integer, nullable=True)
        batch.add_column(sa.Column("movie_id", sa.Integer, sa.ForeignKey("movie.id", name="fk_loan_movie_id")))
        batch.create_index("ix_loan_movie_id", ["movie_id"])
        batch.create_check_constraint("loan_one_item", "(book_id IS NULL) != (movie_id IS NULL)")


def downgrade() -> None:
    op.execute("DELETE FROM loan WHERE movie_id IS NOT NULL")
    with op.batch_alter_table("loan", recreate="always") as batch:
        batch.drop_constraint("loan_one_item", type_="check")
        batch.drop_index("ix_loan_movie_id")
        batch.drop_column("movie_id")
        batch.alter_column("book_id", existing_type=sa.Integer, nullable=False)
    op.drop_table("watch_status")
    op.drop_table("movie")
