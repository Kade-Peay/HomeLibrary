from sqlmodel import Session

from app import covers
from app.db import engine
from app.models import Book

from .conftest import PASSWORD  # noqa: F401  (keeps the import style of the other tests)

DUNE = {"isbn": "9780441172719", "title": "Dune", "authors": ["Frank Herbert"]}
JPEG = b"\xff\xd8\xff fake jpeg"

def fake_open_library(monkeypatch, missing=(), calls=None):
    """Pretend to be Open Library: returns an image whose bytes name the URL, or 404s for ISBNs in `missing`."""
    def download(url):
        if calls is not None:
            calls.append(url)
        if any(isbn in url for isbn in missing):
            raise covers.CoverMissing(url)
        return JPEG + url.encode()
    monkeypatch.setattr(covers, "_download", download)

def book_row(book_id) -> Book:
    with Session(engine) as session:
        return session.get(Book, book_id)

def test_adding_a_book_saves_its_cover(admin, monkeypatch):
    fake_open_library(monkeypatch)
    book = admin.post("/api/books", json=DUNE).json()
    saved = book_row(book["id"])
    assert saved.cover_url.startswith(f"/api/covers/{book['id']}-M.jpg?v=")
    assert not saved.no_cover

    r = admin.get(f"/api/covers/{book['id']}-L.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert b"9780441172719-L.jpg" in r.content
    small = admin.get(f"/api/covers/{book['id']}-S.jpg")
    assert b"-M.jpg" in small.content  # small is served from the medium file

def test_open_library_cover_link_is_used_per_size(admin, monkeypatch):
    calls = []
    fake_open_library(monkeypatch, calls=calls)
    admin.post("/api/books", json=DUNE | {"cover_url": "https://covers.openlibrary.org/b/id/123-M.jpg"})
    assert calls == ["https://covers.openlibrary.org/b/id/123-M.jpg?default=false",
                     "https://covers.openlibrary.org/b/id/123-L.jpg?default=false"]

def test_book_without_a_cover_is_remembered(admin, monkeypatch):
    calls = []
    fake_open_library(monkeypatch, missing=["9780441172719"], calls=calls)
    book = admin.post("/api/books", json=DUNE).json()
    assert book_row(book["id"]).no_cover and book_row(book["id"]).cover_url is None
    assert admin.get("/api/books").json()[0]["no_cover"] is True

    calls.clear()
    with Session(engine) as session:
        assert covers.process_covers(session, pause=0) == {"saved": 0, "missing": 0, "failed": 0}
    assert calls == []  # never asks again

def test_network_trouble_is_retried_later(admin, monkeypatch):
    book = admin.post("/api/books", json=DUNE).json()  # the default test stub: network down
    assert book_row(book["id"]).cover_url is None and not book_row(book["id"]).no_cover
    assert admin.get(f"/api/covers/{book['id']}-M.jpg").status_code == 404

    fake_open_library(monkeypatch)
    with Session(engine) as session:
        assert covers.process_covers(session, pause=0) == {"saved": 1, "missing": 0, "failed": 0}
    assert covers.is_local(book_row(book["id"]).cover_url)

def test_bad_cover_names_are_rejected(client):
    for name in ["..%2F..%2Fapp%2Fmain.py", "1-Q.jpg", "abc-M.jpg", "1-M.png", "999-M.jpg"]:
        assert client.get(f"/api/covers/{name}").status_code == 404, name

def test_changing_the_isbn_fetches_a_new_cover(admin, monkeypatch):
    fake_open_library(monkeypatch)
    book = admin.post("/api/books", json=DUNE).json()
    first = book_row(book["id"]).cover_url

    # Editing other fields (sending the saved cover link back, as the edit form does) keeps the cover.
    admin.patch(f"/api/books/{book['id']}", json={"title": "Dune (40th)", "cover_url": first})
    assert book_row(book["id"]).cover_url == first

    admin.patch(f"/api/books/{book['id']}", json={"isbn": "9780593099322", "cover_url": first})
    assert book_row(book["id"]).cover_url != first
    assert b"9780593099322" in admin.get(f"/api/covers/{book['id']}-M.jpg").content

def test_new_cover_link_replaces_the_saved_cover(admin, monkeypatch):
    fake_open_library(monkeypatch)
    book = admin.post("/api/books", json=DUNE).json()
    admin.patch(f"/api/books/{book['id']}", json={"cover_url": "https://example.com/my-photo.jpg"})
    assert b"my-photo" in admin.get(f"/api/covers/{book['id']}-L.jpg").content

def test_deleting_a_book_removes_its_cover(admin, monkeypatch):
    fake_open_library(monkeypatch)
    book = admin.post("/api/books", json=DUNE).json()
    assert admin.get(f"/api/covers/{book['id']}-M.jpg").status_code == 200
    admin.delete(f"/api/books/{book['id']}")
    assert admin.get(f"/api/covers/{book['id']}-M.jpg").status_code == 404
    assert not list(covers.COVERS_DIR.glob(f"{book['id']}-*"))
