from .conftest import PASSWORD, make_user

DUNE = {"isbn": "978-0-441-17271-9", "title": "Dune", "authors": ["Frank Herbert"], "genres": ["Science Fiction"]}


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_catalog_starts_empty(client):
    # The placeholder books are no longer loaded automatically.
    assert client.get("/api/books").json() == []


def test_public_cannot_change_anything(client):
    assert client.post("/api/books", json=DUNE).status_code == 401
    assert client.patch("/api/books/1", json={"title": "x"}).status_code == 401
    assert client.delete("/api/books/1").status_code == 401
    assert client.put("/api/books/1/read-status/1", json={"status": "read"}).status_code == 401
    assert client.get("/api/users").status_code == 401


def test_create_list_update_delete(admin):
    r = admin.post("/api/books", json={**DUNE, "authors": [" Frank Herbert ", ""], "pages": 412})
    assert r.status_code == 201
    book = r.json()
    assert book["isbn"] == "9780441172719"  # hyphens stripped
    assert book["authors"] == ["Frank Herbert"]  # trimmed, blanks dropped
    assert book["ownership"] == "owned"

    # Visible to the public.
    admin.cookies.clear()
    assert [b["title"] for b in admin.get("/api/books").json()] == ["Dune"]
    admin.post("/api/auth/login", json={"email": "kade@example.com", "password": PASSWORD})

    r = admin.patch(f"/api/books/{book['id']}", json={"ownership": "wishlist", "pages": 500})
    assert r.json()["ownership"] == "wishlist"
    assert r.json()["pages"] == 500
    assert r.json()["title"] == "Dune"  # untouched fields stay

    assert admin.delete(f"/api/books/{book['id']}").status_code == 204
    assert admin.get(f"/api/books/{book['id']}").status_code == 404


def test_duplicate_isbn_is_rejected(admin):
    assert admin.post("/api/books", json=DUNE).status_code == 201
    r = admin.post("/api/books", json={**DUNE, "isbn": "9780441172719"})
    assert r.status_code == 409


def test_invalid_input(admin):
    assert admin.post("/api/books", json={**DUNE, "isbn": "123"}).status_code == 422
    assert admin.post("/api/books", json={**DUNE, "title": "   "}).status_code == 422
    assert admin.post("/api/books", json={**DUNE, "ownership": "borrowed"}).status_code == 422


def test_read_status_is_per_person(admin):
    book_id = admin.post("/api/books", json=DUNE).json()["id"]
    make_user("Sam", "sam@example.com")
    users = {u["name"]: u["id"] for u in admin.get("/api/users").json()}
    assert list(users) == ["Kade", "Sam"]
    assert "email" not in admin.get("/api/users").text

    assert admin.put(f"/api/books/{book_id}/read-status/{users['Kade']}", json={"status": "read"}).status_code == 204
    assert admin.put(f"/api/books/{book_id}/read-status/{users['Sam']}", json={"status": "want"}).status_code == 204

    statuses = {s["user_name"]: s["status"] for s in admin.get("/api/read-statuses").json()}
    assert statuses == {"Kade": "read", "Sam": "want"}

    # Changing and clearing only affects that person's row.
    admin.put(f"/api/books/{book_id}/read-status/{users['Sam']}", json={"status": "reading"})
    admin.put(f"/api/books/{book_id}/read-status/{users['Kade']}", json={"status": None})
    statuses = {s["user_name"]: s["status"] for s in admin.get("/api/read-statuses").json()}
    assert statuses == {"Sam": "reading"}


def test_either_admin_can_set_the_others_status(admin):
    # Logged in as Kade, set Sam's status: no need to switch logins while cataloguing together.
    book_id = admin.post("/api/books", json=DUNE).json()["id"]
    make_user("Sam", "sam@example.com")
    sam_id = next(u["id"] for u in admin.get("/api/users").json() if u["name"] == "Sam")
    assert admin.put(f"/api/books/{book_id}/read-status/{sam_id}", json={"status": "read"}).status_code == 204
    assert admin.get("/api/read-statuses").json()[0]["user_name"] == "Sam"


def test_read_status_for_unknown_user_or_book(admin):
    book_id = admin.post("/api/books", json=DUNE).json()["id"]
    assert admin.put(f"/api/books/{book_id}/read-status/999", json={"status": "read"}).status_code == 404
    assert admin.put("/api/books/999/read-status/1", json={"status": "read"}).status_code == 404


def test_deleting_a_book_removes_its_read_statuses(admin):
    book_id = admin.post("/api/books", json=DUNE).json()["id"]
    admin.put(f"/api/books/{book_id}/read-status/1", json={"status": "read"})
    admin.delete(f"/api/books/{book_id}")
    assert admin.get("/api/read-statuses").json() == []


def test_read_statuses_are_public_but_only_editable_when_logged_in(admin):
    book_id = admin.post("/api/books", json=DUNE).json()["id"]
    admin.put(f"/api/books/{book_id}/read-status/1", json={"status": "reading"})

    admin.post("/api/auth/logout")
    statuses = admin.get("/api/read-statuses").json()
    assert statuses == [{"book_id": book_id, "user_id": 1, "user_name": "Kade", "status": "reading"}]
    assert "email" not in str(statuses)  # visitors see names, never emails
    assert admin.put(f"/api/books/{book_id}/read-status/1", json={"status": "read"}).status_code == 401


def test_books_are_listed_newest_first(admin):
    for i, title in enumerate(["First", "Second", "Third"]):
        admin.post("/api/books", json={"isbn": f"000000000{i}", "title": title})
    assert [b["title"] for b in admin.get("/api/books").json()] == ["Third", "Second", "First"]


def test_editions_are_separate_books(admin):
    """Different editions have different ISBNs; the edition note tells them apart."""
    first = admin.post("/api/books", json={"isbn": "9780441172719", "title": "Dune", "edition": " Ace, 1990 "})
    folio = admin.post("/api/books", json={"isbn": "9780000000002", "title": "Dune", "edition": "Folio Society, 2015"})
    assert first.status_code == folio.status_code == 201
    assert first.json()["edition"] == "Ace, 1990"
    assert sorted(b["edition"] for b in admin.get("/api/books").json()) == ["Ace, 1990", "Folio Society, 2015"]

    r = admin.patch(f"/api/books/{first.json()['id']}", json={"edition": "  "})
    assert r.json()["edition"] is None  # blank clears it
    assert admin.post("/api/books", json={"isbn": "9780000000003", "title": "No note"}).json()["edition"] is None
