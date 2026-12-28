from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app import mailer
from app.db import engine
from app.models import Loan, utcnow
from app.reminders import process_loans

from .conftest import PASSWORD, make_user

DUNE = {"isbn": "9780441172719", "title": "Dune", "authors": ["Frank Herbert"]}
ALEX = {"book_id": 1, "borrower_name": "Alex", "borrower_email": "Alex@Example.com"}


@pytest.fixture(autouse=True)
def empty_outbox():
    mailer.OUTBOX.clear()


@pytest.fixture
def library(admin):
    """Kade logged in, Dune on the shelf."""
    admin.post("/api/books", json=DUNE)
    return admin


def loan_row() -> Loan:
    with Session(engine) as s:
        return s.exec(select(Loan)).one()


def set_due_in(days: float, **fields) -> None:
    """Time travel: move the open loan's due date to `days` from now."""
    with Session(engine) as s:
        loan = s.exec(select(Loan)).one()
        loan.due_at = utcnow() + timedelta(days=days)
        for k, v in fields.items():
            setattr(loan, k, v)
        s.add(loan)
        s.commit()


def run_job() -> dict:
    with Session(engine) as s:
        return process_loans(s)


def token_from_last_email() -> str:
    body = mailer.OUTBOX[-1].get_content()
    return body.split("extend.html?token=")[1].split()[0]


# ---------- Who can check out ----------

def test_visitors_cannot_check_out(client):
    r = client.post("/api/loans", json=ALEX)
    assert r.status_code == 401
    assert "kiosk" in r.json()["detail"]


def test_admin_checks_out_and_borrower_gets_confirmation(library):
    r = library.post("/api/loans", json=ALEX)
    assert r.status_code == 201
    receipt = r.json()
    assert receipt["item_title"] == "Dune" and receipt["item_kind"] == "book" and receipt["borrower_name"] == "Alex"
    assert receipt["status"] == "green" and receipt["extensions_left"] == 3
    assert "borrower_email" not in receipt  # the receipt never echoes contact details

    loan = loan_row()
    assert loan.borrower_email == "alex@example.com"
    assert loan.checked_out_by == "Kade"
    assert timedelta(days=27.9) < loan.due_at - loan.borrowed_at < timedelta(days=28.1)

    assert len(mailer.OUTBOX) == 1
    assert mailer.OUTBOX[0]["To"] == "alex@example.com"
    assert "Dune" in mailer.OUTBOX[0]["Subject"]


def test_kiosk_can_check_out_but_nothing_else(library):
    r = library.post("/api/kiosk", json={"name": "Living room"})
    assert r.status_code == 201
    assert library.get("/api/kiosk").json() == {"kiosk": "Living room"}

    library.post("/api/auth/logout")  # the admin walks away; the device stays a kiosk
    assert library.post("/api/loans", json=ALEX).status_code == 201
    assert loan_row().checked_out_by == "Kiosk: Living room"

    # A kiosk is not an admin.
    assert library.post("/api/books", json={**DUNE, "isbn": "9780000000002"}).status_code == 401
    assert library.get("/api/loans").status_code == 401
    assert library.delete("/api/kiosk").status_code == 401


def test_revoked_kiosk_cannot_check_out(library):
    kiosk_id = library.post("/api/kiosk", json={"name": "Living room"}).json()["id"]
    assert [k["name"] for k in library.get("/api/kiosks").json()] == ["Living room"]
    assert library.delete(f"/api/kiosks/{kiosk_id}").status_code == 204
    library.post("/api/auth/logout")
    assert library.get("/api/kiosk").json() == {"kiosk": None}
    assert library.post("/api/loans", json=ALEX).status_code == 401


def test_turning_off_kiosk_mode(library):
    library.post("/api/kiosk", json={"name": "Living room"})
    assert library.delete("/api/kiosk").status_code == 204
    assert library.get("/api/kiosk").json() == {"kiosk": None}
    assert library.get("/api/kiosks").json() == []


# ---------- Checkout rules ----------

def test_checkout_problems(library):
    assert library.post("/api/loans", json={**ALEX, "book_id": 99}).status_code == 404
    assert library.post("/api/loans", json={**ALEX, "book_id": None}).status_code == 422  # nothing chosen
    assert library.post("/api/loans", json={**ALEX, "movie_id": 1}).status_code == 422   # a book and a movie
    assert library.post("/api/loans", json={**ALEX, "borrower_email": "not-an-email"}).status_code == 422
    assert library.post("/api/loans", json={**ALEX, "borrower_name": "  "}).status_code == 422

    library.post("/api/books", json={"isbn": "9780000000002", "title": "Wanted", "ownership": "wishlist"})
    r = library.post("/api/loans", json={**ALEX, "book_id": 2})
    assert r.status_code == 400 and "wishlist" in r.json()["detail"]

    assert library.post("/api/loans", json=ALEX).status_code == 201
    r = library.post("/api/loans", json={**ALEX, "borrower_name": "Jo"})
    assert r.status_code == 409 and "already checked out" in r.json()["detail"]


def test_on_loan_is_public_without_borrower_details(library):
    library.post("/api/loans", json=ALEX)
    library.post("/api/auth/logout")
    on_loan = library.get("/api/on-loan").json()
    assert len(on_loan) == 1 and on_loan[0] == {"book_id": 1, "movie_id": None, "due_at": on_loan[0]["due_at"]}


def test_return_frees_the_book_and_keeps_history(library):
    library.post("/api/loans", json=ALEX)
    loan_id = library.get("/api/loans").json()[0]["id"]
    r = library.post(f"/api/loans/{loan_id}/return")
    assert r.status_code == 200 and r.json()["status"] == "returned"
    assert library.post(f"/api/loans/{loan_id}/return").status_code == 409
    assert library.get("/api/on-loan").json() == []

    assert library.post("/api/loans", json={**ALEX, "borrower_name": "Jo"}).status_code == 201
    loans = library.get("/api/loans").json()
    assert [(l["borrower_name"], l["status"]) for l in loans] == [("Jo", "green"), ("Alex", "returned")]


def test_book_on_loan_cannot_be_deleted(library):
    library.post("/api/loans", json=ALEX)
    book_id = library.get("/api/books").json()[0]["id"]
    assert library.delete(f"/api/books/{book_id}").status_code == 409
    library.post(f"/api/loans/{library.get('/api/loans').json()[0]['id']}/return")
    assert library.delete(f"/api/books/{book_id}").status_code == 204
    assert library.get("/api/loans").json() == []


# ---------- Statuses, reminders, extensions, alerts ----------

def test_status_colors(library):
    library.post("/api/loans", json=ALEX)
    status = lambda: library.get("/api/loans").json()[0]["status"]  # noqa: E731
    assert status() == "green"
    set_due_in(6.9);  assert status() == "yellow"
    set_due_in(-3);   assert status() == "yellow"  # overdue, but extensions left: not red
    set_due_in(1, extensions_used=3);   assert status() == "yellow"
    set_due_in(-0.1, extensions_used=3); assert status() == "red"


def test_reminder_sent_once_with_extend_link(library):
    library.post("/api/loans", json=ALEX)
    mailer.OUTBOX.clear()
    assert run_job() == {"reminders": 0, "final_notices": 0, "alerts": 0}  # still green

    set_due_in(6)
    assert run_job() == {"reminders": 1, "final_notices": 0, "alerts": 0}
    email = mailer.OUTBOX[-1]
    assert email["To"] == "alex@example.com" and "due soon" in email["Subject"]
    assert "3 extensions left" in email.get_content()
    assert run_job() == {"reminders": 0, "final_notices": 0, "alerts": 0}  # not twice


def test_extend_flow(library):
    library.post("/api/loans", json=ALEX)
    set_due_in(6)
    run_job()
    token = token_from_last_email()

    # Opening the link only shows the loan; it doesn't extend (email scanners open links).
    info = library.get("/api/loans/extend", params={"token": token}).json()
    assert info["can_extend"] and info["extensions_left"] == 3
    assert loan_row().extensions_used == 0

    before = loan_row().due_at
    r = library.post("/api/loans/extend", json={"token": token})
    assert r.status_code == 200 and r.json()["extensions_left"] == 2
    loan = loan_row()
    assert loan.due_at - before == timedelta(weeks=1)
    assert loan.reminder_sent_at is None  # reminded again before the new due date

    # Now 13 days out: green, so no more extending until the next reminder week.
    r = library.post("/api/loans/extend", json={"token": token})
    assert r.status_code == 400 and "within a week" in r.json()["detail"]


def test_new_reminder_replaces_old_link(library):
    library.post("/api/loans", json=ALEX)
    set_due_in(6); run_job(); old = token_from_last_email()
    library.post("/api/loans/extend", json={"token": old})
    set_due_in(5); run_job(); new = token_from_last_email()
    assert new != old
    assert library.get("/api/loans/extend", params={"token": old}).status_code == 404
    assert library.get("/api/loans/extend", params={"token": new}).json()["extensions_left"] == 2


def test_out_of_extensions_turns_red_and_alerts_admins_once(library):
    make_user("Sam", "sam@example.com")
    library.post("/api/loans", json=ALEX)

    # Last reminder week with no extensions left: reminder says return it, no link.
    set_due_in(5, extensions_used=3)
    assert run_job() == {"reminders": 1, "final_notices": 0, "alerts": 0}
    assert "used all your extensions" in mailer.OUTBOX[-1].get_content()
    assert "token=" not in mailer.OUTBOX[-1].get_content()

    # Overdue with no extensions left: one final notice to the borrower, one alert to the admins.
    set_due_in(-1, extensions_used=3, reminder_sent_at=utcnow())
    assert run_job() == {"reminders": 0, "final_notices": 1, "alerts": 1}
    notice, alert = mailer.OUTBOX[-2:]
    assert notice["To"] == "alex@example.com" and "Final reminder" in notice["Subject"]
    assert "last email" in notice.get_content() and "token=" not in notice.get_content()
    assert set(alert["To"].split(", ")) == {"kade@example.com", "sam@example.com"}
    assert "Alex" in alert["Subject"] and "alex@example.com" in alert.get_content()

    # Then silence, for everyone, however long it stays out.
    set_due_in(-30, extensions_used=3)
    assert run_job() == {"reminders": 0, "final_notices": 0, "alerts": 0}


def test_red_without_earlier_reminder_sends_only_final_notice(library):
    # e.g. the server was off during the reminder week: don't send a "due soon" email on top.
    library.post("/api/loans", json=ALEX)
    mailer.OUTBOX.clear()
    set_due_in(-2, extensions_used=3)
    assert run_job() == {"reminders": 0, "final_notices": 1, "alerts": 1}
    assert len(mailer.OUTBOX) == 2


def test_overdue_with_extensions_left_does_not_alert_admins(library):
    library.post("/api/loans", json=ALEX)
    set_due_in(-10)
    assert run_job() == {"reminders": 1, "final_notices": 0, "alerts": 0}
    assert "overdue" in mailer.OUTBOX[-1]["Subject"]
    set_due_in(-20)
    assert run_job() == {"reminders": 0, "final_notices": 0, "alerts": 0}  # no repeat nudges
    # They can still extend from an overdue reminder.
    assert library.post("/api/loans/extend", json={"token": token_from_last_email()}).status_code == 200


def test_cannot_extend_returned_or_with_bad_token(library):
    library.post("/api/loans", json=ALEX)
    set_due_in(6); run_job(); token = token_from_last_email()
    library.post(f"/api/loans/{library.get('/api/loans').json()[0]['id']}/return")
    r = library.post("/api/loans/extend", json={"token": token})
    assert r.status_code == 400 and "already been returned" in r.json()["detail"]
    assert library.post("/api/loans/extend", json={"token": "nope"}).status_code == 404


def test_loans_list_is_admin_only(client):
    assert client.get("/api/loans").status_code == 401
    assert client.get("/api/kiosks").status_code == 401
    assert client.post("/api/kiosk", json={"name": "x"}).status_code == 401
