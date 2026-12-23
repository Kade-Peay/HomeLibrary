"""Loan emails and the job that sends reminders and alerts.

Run once by hand (e.g. to test):   python -m app.reminders
The server also runs it every REMINDER_CHECK_MINUTES (see main.py).
Safe to run as often as you like: each loan gets each email at most once per due date.
"""
import secrets

from sqlmodel import Session, select

from . import config, mailer
from .loan_rules import extensions_left, format_date, loan_status
from .models import Book, Loan, LoanState, User, utcnow
from .security import hash_token


def new_extend_token(loan: Loan) -> str:
    """Make a fresh extend link secret for this loan (older links stop working). Returns the raw token."""
    token = secrets.token_urlsafe(24)
    loan.extend_token_hash = hash_token(token)
    return token


def extend_link(token: str) -> str:
    return f"{config.SITE_URL}/extend.html?token={token}"


def send_checkout_confirmation(loan: Loan, book: Book) -> bool:
    return mailer.send_email(
        loan.borrower_email,
        f"You borrowed {book.title}",
        f"""Hi {loan.borrower_name},

Enjoy "{book.title}"! It's due back on {format_date(loan.due_at)}.

We'll email you a week before it's due, with a link to extend it by a week if you need more time
(up to {config.MAX_EXTENSIONS} times).

Happy reading,
Sam & Kade
""",
    )


def send_reminder(loan: Loan, book: Book, token: str, now=None) -> bool:
    left = extensions_left(loan)
    overdue = loan.due_at <= (now or utcnow())
    when = f"was due on {format_date(loan.due_at)}" if overdue else f"is due back on {format_date(loan.due_at)}"
    if left:
        extend = (f"Need more time? Extend it by a week ({left} extension{'s' if left != 1 else ''} left):\n"
                  f"{extend_link(token)}")
    else:
        extend = "You've used all your extensions, so please bring it back by then."
    return mailer.send_email(
        loan.borrower_email,
        f"Reminder: {book.title} {'is overdue' if overdue else 'is due soon'}",
        f"""Hi {loan.borrower_name},

Just a reminder that "{book.title}" {when}.

{extend}

Thanks,
Sam & Kade
""",
    )


def send_final_notice(loan: Loan, book: Book) -> bool:
    return mailer.send_email(
        loan.borrower_email,
        f"Final reminder: please return {book.title}",
        f"""Hi {loan.borrower_name},

"{book.title}" was due back on {format_date(loan.due_at)}, and all {config.MAX_EXTENSIONS} extensions have been used.
This is the last email we'll send about it. Please bring it back when you can.

Thanks,
Sam & Kade
""",
    )


def send_admin_alert(loan: Loan, book: Book, admin_emails: list[str]) -> bool:
    return mailer.send_email(
        admin_emails,
        f"Overdue: {loan.borrower_name} still has {book.title}",
        f"""{loan.borrower_name} ({loan.borrower_email}) has "{book.title}".

It was due on {format_date(loan.due_at)} and all {config.MAX_EXTENSIONS} extensions have been used.
Borrowed on {format_date(loan.borrowed_at)}.

You may want to reach out to them. Mark it returned on the Loans page once it's back:
{config.SITE_URL}/loans.html
""",
    )


def process_loans(session: Session, now=None) -> dict:
    """Send any emails that are due. Returns counts, for logging and tests.

    Yellow: one reminder to the borrower per due date. Admins are never emailed.
    Red: one final notice to the borrower and one alert to the admins, then nothing more.
    """
    now = now or utcnow()
    counts = {"reminders": 0, "final_notices": 0, "alerts": 0}
    admin_emails = [u.email for u in session.exec(select(User)).all()]

    open_loans = session.exec(select(Loan).where(Loan.returned_at == None)).all()  # noqa: E711
    for loan in open_loans:
        state = loan_status(loan, now)
        book = session.get(Book, loan.book_id)

        if state == LoanState.yellow and loan.reminder_sent_at is None:
            token = new_extend_token(loan)
            if send_reminder(loan, book, token, now):
                loan.reminder_sent_at = now
                counts["reminders"] += 1
            session.add(loan)
            session.commit()  # save the new token even if sending failed, so the next try uses it

        if state == LoanState.red and loan.alert_sent_at is None:
            if send_final_notice(loan, book):
                counts["final_notices"] += 1
            if send_admin_alert(loan, book, admin_emails):
                loan.alert_sent_at = now
                counts["alerts"] += 1
                session.add(loan)
                session.commit()
    return counts


if __name__ == "__main__":
    from .db import create_db, engine

    create_db()
    with Session(engine) as session:
        print(process_loans(session))
