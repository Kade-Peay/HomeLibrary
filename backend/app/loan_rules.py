"""The loan status rules, in one place so the API, the reminder job and the tests all agree."""
from datetime import datetime

from . import config
from .models import ItemKind, Loan, LoanState


def loan_status(loan: Loan, now: datetime) -> LoanState:
    if loan.returned_at is not None:
        return LoanState.returned
    out_of_extensions = loan.extensions_used >= config.MAX_EXTENSIONS
    if out_of_extensions and now >= loan.due_at:
        return LoanState.red
    if loan.due_at - now <= config.REMINDER_BEFORE_DUE:
        return LoanState.yellow  # due soon, or overdue but they can still extend
    return LoanState.green


def extensions_left(loan: Loan) -> int:
    return max(0, config.MAX_EXTENSIONS - loan.extensions_used)


def format_date(dt: datetime) -> str:
    """E.g. "Monday, January 19", in the library's timezone."""
    local = dt.astimezone(config.TIMEZONE)
    return f"{local:%A, %B} {local.day}"


def loan_item(session, loan: Loan):
    """The Book or Movie this loan is for."""
    from .models import Book, Movie

    return session.get(Book, loan.book_id) if loan.book_id is not None else session.get(Movie, loan.movie_id)


def item_kind(item) -> ItemKind:
    from .models import Movie

    return ItemKind.movie if isinstance(item, Movie) else ItemKind.book
