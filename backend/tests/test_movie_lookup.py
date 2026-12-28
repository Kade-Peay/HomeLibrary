import pytest

from app import config, movie_lookup
from app.movie_lookup import LookupFailed, clean_product_title, guess_formats

SEARCH = {"results": [{"id": 603, "title": "The Matrix", "release_date": "1999-03-30", "poster_path": "/m.jpg"},
                      {"id": 9999, "title": "The Matrix Revisited", "release_date": "", "poster_path": None}]}
DETAILS = {"id": 603, "title": "The Matrix", "release_date": "1999-03-30", "runtime": 136, "poster_path": "/m.jpg",
           "genres": [{"name": "Action"}, {"name": "Science Fiction"}],
           "credits": {"crew": [{"job": "Director", "name": "Lana Wachowski"}, {"job": "Producer", "name": "Joel Silver"},
                                {"job": "Director", "name": "Lilly Wachowski"}]}}


@pytest.fixture
def services(monkeypatch):
    """Fake TMDB and UPCitemdb. Set services["upc"] to a product title, None (unknown), or an exception."""
    state = {"upc": "The Matrix (Blu-ray, 1999) [Widescreen]", "urls": []}

    def get_json(url, headers=None):
        state["urls"].append((url, headers or {}))
        if "upcitemdb" in url:
            if isinstance(state["upc"], Exception):
                raise state["upc"]
            return {"items": [{"title": state["upc"]}] if state["upc"] else []}
        if "/search/movie" in url:
            return SEARCH if "Matrix" in url else {"results": []}
        if "/movie/603" in url:
            return DETAILS
        raise LookupFailed("unexpected url " + url)

    monkeypatch.setattr(movie_lookup, "_get_json", get_json)
    monkeypatch.setattr(config, "TMDB_API_KEY", "abc123")
    return state


@pytest.mark.parametrize("product, title, formats", [
    ("The Matrix (Blu-ray, 1999) [Widescreen]", "The Matrix", ["bluray"]),
    ("Pride and Prejudice DVD", "Pride and Prejudice", ["dvd"]),
    ("Dune: Part Two 4K Ultra HD + Blu-ray + Digital", "Dune: Part Two", ["bluray", "uhd4k", "digital"]),
    ("Inception - Blu-ray with Digital Copy", "Inception", ["bluray", "digital"]),
    ("Toy Story 3 (Two-Disc Blu-ray/DVD Combo)", "Toy Story 3", ["dvd", "bluray"]),
    ("Up 2-Disc Special Edition", "Up", []),
])
def test_product_titles_are_cleaned(product, title, formats):
    assert clean_product_title(product) == title
    assert guess_formats(product) == formats


def test_lookups_are_admin_only(client):
    assert client.get("/api/lookup/movies/search", params={"q": "Matrix"}).status_code == 401
    assert client.get("/api/lookup/movies/upc/085391163627").status_code == 401


def test_search(admin, services):
    r = admin.get("/api/lookup/movies/search", params={"q": "The Matrix"})
    assert r.json() == [
        {"tmdb_id": 603, "title": "The Matrix", "year": 1999, "poster_thumb": "https://image.tmdb.org/t/p/w92/m.jpg"},
        {"tmdb_id": 9999, "title": "The Matrix Revisited", "year": None, "poster_thumb": None},
    ]
    url, headers = services["urls"][-1]
    assert "api_key=abc123" in url and "Authorization" not in headers


def test_read_access_token_goes_in_a_header(admin, services, monkeypatch):
    monkeypatch.setattr(config, "TMDB_API_KEY", "eyJhbGciOi.token")
    admin.get("/api/lookup/movies/search", params={"q": "Matrix"})
    url, headers = services["urls"][-1]
    assert headers["Authorization"] == "Bearer eyJhbGciOi.token" and "api_key" not in url


def test_barcode_finds_candidates(admin, services):
    r = admin.get("/api/lookup/movies/upc/0853-9116-3627").json()
    assert r["upc"] == "085391163627" and r["search_title"] == "The Matrix" and r["guessed_formats"] == ["bluray"]
    assert r["candidates"][0]["tmdb_id"] == 603 and r["message"] is None


@pytest.mark.parametrize("upc_answer, says", [
    (None, "couldn't find that barcode"),
    (LookupFailed("HTTP Error 429: Too Many Requests"), "isn't available right now"),
    ("Some Obscure Thing DVD", "TMDB has no match"),
])
def test_barcode_misses_fall_back_to_title_search(admin, services, upc_answer, says):
    services["upc"] = upc_answer
    r = admin.get("/api/lookup/movies/upc/085391163627")
    assert r.status_code == 200
    assert r.json()["candidates"] == [] and says in r.json()["message"]


def test_details_fill_the_form(admin, services):
    r = admin.get("/api/lookup/movies/603").json()
    assert r["tmdb_id"] == 603 and r["title"] == "The Matrix" and r["year"] == 1999 and r["runtime_minutes"] == 136
    assert r["directors"] == ["Lana Wachowski", "Lilly Wachowski"]
    assert r["genres"] == ["Action", "Science Fiction"]
    assert r["cover_url"] == "https://image.tmdb.org/t/p/w342/m.jpg"


def test_missing_key_or_tmdb_down(admin, services, monkeypatch):
    assert admin.get("/api/lookup/movies/404404").status_code == 502  # TMDB error
    monkeypatch.setattr(config, "TMDB_API_KEY", "")
    r = admin.get("/api/lookup/movies/search", params={"q": "Matrix"})
    assert r.status_code == 503 and "TMDB_API_KEY" in r.json()["detail"]
