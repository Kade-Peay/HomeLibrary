from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app import covers, mailer
from app.db import engine
from app.models import Loan, Movie, utcnow
from app.reminders import process_loans

from .conftest import make_user

POSTER = "https://image.tmdb.org/t/p/w342/matrix.jpg"
MATRIX = {"tmdb_id": 603, "upc": "085391163627", "title": "The Matrix", "year": 1999,
          "directors": ["Lana Wachowski", "Lilly Wachowski"], "genres": ["Action", "Science Fiction"],
          "runtime_minutes": 136, "formats": ["bluray"], "cover_url": POSTER}
JPEG = b"\xff\xd8\xff fake jpeg"


@pytest.fixture(autouse=True)
def empty_outbox():
    mailer.OUTBOX.clear()


def fake_tmdb_images(monkeypatch, calls=None):
    def download(url):
        if calls is not None:
            calls.append(url)
        return JPEG + url.encode()
    monkeypatch.setattr(covers, "_download", download)


def movie_row(movie_id) -> Movie:
    with Session(engine) as session:
        return session.get(Movie, movie_id)


# ---------- Catalogue ----------

def test_visitors_can_list_but_not_change_movies(admin):
    movie = admin.post("/api/movies", json=MATRIX).json()
    admin.post("/api/auth/logout")
    assert [m["title"] for m in admin.get("/api/movies").json()] == ["The Matrix"]
    assert admin.get(f"/api/movies/{movie['id']}").json()["directors"] == MATRIX["directors"]
    assert admin.post("/api/movies", json=MATRIX | {"tmdb_id": 1, "upc": None}).status_code == 401
    assert admin.patch(f"/api/movies/{movie['id']}", json={"title": "x"}).status_code == 401
    assert admin.delete(f"/api/movies/{movie['id']}").status_code == 401


def test_add_edit_delete_movie(admin):
    r = admin.post("/api/movies", json=MATRIX | {"upc": "0853-9116-3627", "genres": [" Action ", ""]})
    assert r.status_code == 201
    movie = r.json()
    assert movie["upc"] == "085391163627" and movie["genres"] == ["Action"] and movie["ownership"] == "owned"

    # Several formats at once, kept in a fixed order with no repeats.
    r = admin.patch(f"/api/movies/{movie['id']}", json={"formats": ["digital", "uhd4k", "bluray", "uhd4k"], "upc": None})
    assert r.json()["formats"] == ["bluray", "uhd4k", "digital"] and r.json()["upc"] is None
    r = admin.patch(f"/api/movies/{movie['id']}", json={"formats": []})
    assert r.json()["formats"] == []

    assert admin.delete(f"/api/movies/{movie['id']}").status_code == 204
    assert admin.get("/api/movies").json() == []


def test_one_entry_per_movie_and_barcode(admin):
    assert admin.post("/api/movies", json=MATRIX).status_code == 201
    r = admin.post("/api/movies", json=MATRIX | {"upc": None, "formats": ["dvd"]})  # same TMDB movie, other format
    assert r.status_code == 409 and "already in the library" in r.json()["detail"]
    r = admin.post("/api/movies", json=MATRIX | {"tmdb_id": 604, "title": "Reloaded"})  # same barcode
    assert r.status_code == 409


def test_movie_validation(admin):
    assert admin.post("/api/movies", json=MATRIX | {"title": "  "}).status_code == 422
    assert admin.post("/api/movies", json=MATRIX | {"upc": "123"}).status_code == 422
    assert admin.post("/api/movies", json=MATRIX | {"formats": ["vhs"]}).status_code == 422
    # Movies TMDB doesn't know can be added by hand: no TMDB id, no barcode, no poster.
    r = admin.post("/api/movies", json={"title": "Home video", "upc": ""})
    assert r.status_code == 201 and r.json()["tmdb_id"] is None and r.json()["upc"] is None
    assert r.json()["no_cover"] is True  # nothing to fetch: shown as a spine
    assert admin.post("/api/movies", json={"title": "Another home video"}).status_code == 201


def test_watch_status(admin):
    make_user("Sam", "sam@example.com")
    sam_id = admin.get("/api/users").json()[1]["id"]
    movie = admin.post("/api/movies", json=MATRIX).json()
    url = f"/api/movies/{movie['id']}/watch-status/{sam_id}"

    assert admin.put(url, json={"status": "watched"}).status_code == 204
    assert admin.put(url, json={"status": "want"}).status_code == 204
    assert admin.get("/api/watch-statuses").json() == [
        {"movie_id": movie["id"], "user_id": sam_id, "user_name": "Sam", "status": "want"}]
    assert admin.put(url, json={"status": "reading"}).status_code == 422  # that's for books
    assert admin.put(url, json={"status": None}).status_code == 204
    assert admin.get("/api/watch-statuses").json() == []
    assert admin.put(f"/api/movies/999/watch-status/{sam_id}", json={"status": "want"}).status_code == 404

    admin.put(url, json={"status": "watched"})
    admin.delete(f"/api/movies/{movie['id']}")
    assert admin.get("/api/watch-statuses").json() == []


# ---------- Posters ----------

def test_adding_a_movie_saves_its_poster(admin, monkeypatch):
    calls = []
    fake_tmdb_images(monkeypatch, calls)
    movie = admin.post("/api/movies", json=MATRIX).json()
    assert calls == ["https://image.tmdb.org/t/p/w342/matrix.jpg", "https://image.tmdb.org/t/p/w780/matrix.jpg"]
    saved = movie_row(movie["id"])
    assert saved.cover_url.startswith(f"/api/covers/movie-{movie['id']}-M.jpg?v=")

    r = admin.get(f"/api/covers/movie-{movie['id']}-L.jpg")
    assert r.status_code == 200 and b"w780" in r.content
    assert admin.get(f"/api/covers/{movie['id']}-L.jpg").status_code == 404  # book covers are separate

    admin.delete(f"/api/movies/{movie['id']}")
    assert not list(covers.COVERS_DIR.glob(f"movie-{movie['id']}-*"))


def test_poster_retried_by_background_job(admin, monkeypatch):
    movie = admin.post("/api/movies", json=MATRIX).json()  # network is down in tests
    assert not covers.is_local(movie_row(movie["id"]).cover_url)
    fake_tmdb_images(monkeypatch)
    with Session(engine) as session:
        assert covers.process_covers(session, pause=0) == {"saved": 1, "missing": 0, "failed": 0}
    assert covers.is_local(movie_row(movie["id"]).cover_url)


def test_new_poster_link_replaces_the_saved_one(admin, monkeypatch):
    fake_tmdb_images(monkeypatch)
    movie = admin.post("/api/movies", json=MATRIX).json()
    admin.patch(f"/api/movies/{movie['id']}", json={"cover_url": "https://image.tmdb.org/t/p/w500/other.jpg"})
    assert b"other.jpg" in admin.get(f"/api/covers/movie-{movie['id']}-M.jpg").content


# ---------- Lending ----------

@pytest.fixture
def shelf(admin):
    """Kade logged in, The Matrix (id 1) on the shelf."""
    admin.post("/api/movies", json=MATRIX)
    return admin


ALEX = {"movie_id": 1, "borrower_name": "Alex", "borrower_email": "alex@example.com"}


def test_movie_checkout_and_return(shelf):
    r = shelf.post("/api/loans", json=ALEX)
    assert r.status_code == 201
    assert r.json()["item_title"] == "The Matrix" and r.json()["item_kind"] == "movie"
    assert "Happy watching" in mailer.OUTBOX[-1].get_content()

    assert shelf.get("/api/on-loan").json()[0]["movie_id"] == 1
    loan = shelf.get("/api/loans").json()[0]
    assert loan["item_kind"] == "movie" and loan["item_code"] == "085391163627"

    r = shelf.post("/api/loans", json=ALEX | {"borrower_name": "Jo"})
    assert r.status_code == 409 and "already checked out" in r.json()["detail"]
    assert shelf.delete("/api/movies/1").status_code == 409

    shelf.post(f"/api/loans/{loan['id']}/return")
    assert shelf.post("/api/loans", json=ALEX).status_code == 201


def test_movie_checkout_problems(shelf):
    assert shelf.post("/api/loans", json=ALEX | {"movie_id": 99}).status_code == 404
    shelf.post("/api/movies", json={"title": "Wanted", "ownership": "wishlist"})
    r = shelf.post("/api/loans", json=ALEX | {"movie_id": 2})
    assert r.status_code == 400 and "wishlist" in r.json()["detail"]
    shelf.post("/api/movies", json={"title": "Streaming only", "formats": ["digital"]})
    r = shelf.post("/api/loans", json=ALEX | {"movie_id": 3})
    assert r.status_code == 400 and "digital" in r.json()["detail"]
    # A combo pack with a digital code is still a disc we can lend; so is a movie with no formats recorded.
    shelf.post("/api/movies", json={"title": "Combo", "formats": ["bluray", "digital"]})
    assert shelf.post("/api/loans", json=ALEX | {"movie_id": 4}).status_code == 201
    shelf.post("/api/movies", json={"title": "Unknown format"})
    assert shelf.post("/api/loans", json=ALEX | {"movie_id": 5}).status_code == 201


def test_books_and_movies_on_loan_together(shelf):
    shelf.post("/api/books", json={"isbn": "9780441172719", "title": "Dune"})  # book 1, same id as the movie
    shelf.post("/api/loans", json=ALEX)
    shelf.post("/api/loans", json={**ALEX, "movie_id": None, "book_id": 1})
    titles = {(loan["item_kind"], loan["item_title"]) for loan in shelf.get("/api/loans").json()}
    assert titles == {("movie", "The Matrix"), ("book", "Dune")}


def test_movie_reminder_and_extend(shelf):
    shelf.post("/api/loans", json=ALEX)
    with Session(engine) as s:
        loan = s.exec(select(Loan)).one()
        loan.due_at = utcnow() + timedelta(days=6)
        s.add(loan)
        s.commit()
        assert process_loans(s)["reminders"] == 1
    email = mailer.OUTBOX[-1]
    assert "The Matrix" in email["Subject"]
    token = email.get_content().split("extend.html?token=")[1].split()[0]
    r = shelf.post("/api/loans/extend", json={"token": token})
    assert r.status_code == 200 and r.json()["item_title"] == "The Matrix"
