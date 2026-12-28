"""Book covers and movie posters, saved on our own server.

Each cover is downloaded once (M and L sizes) into a covers/ folder next to the database, then served from
/api/covers/ with a long cache header, so browsers and Cloudflare keep it. Book covers come from Open Library
(this avoids its rate limit of about 100 ISBN cover requests per IP per 5 minutes, and its outages); movie posters
come from TMDB. Files are named 12-M.jpg for book 12 and movie-12-M.jpg for movie 12.

Run once by hand (e.g. to backfill covers):   python -m app.covers
The server also does this in its hourly background job (see main.py), which retries anything that failed.
Back up the covers/ folder along with the database.
"""
import logging
import re
import time
import urllib.error
import urllib.request

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from sqlmodel import Session, select

from .db import DB_PATH, engine
from .models import Book, Movie

log = logging.getLogger("homelibrary")

COVERS_DIR = DB_PATH.parent / "covers"
LOCAL_PREFIX = "/api/covers/"
SIZES = ("M", "L")
TMDB_SIZES = {"M": "w342", "L": "w780"}  # TMDB poster widths for our medium and large covers
PAUSE_SECONDS = 1.0  # between downloads in the background job
USER_AGENT = "HomeLibrary/1.0 (home library catalogue)"

router = APIRouter(tags=["covers"])


class CoverMissing(Exception):
    """There's no cover (or poster) to download for this book or movie."""


def is_local(cover_url: str | None) -> bool:
    return bool(cover_url) and cover_url.startswith(LOCAL_PREFIX)


def _prefix(model) -> str:
    return "movie-" if model is Movie else ""


def _path(item_id: int, size: str, model=Book):
    return COVERS_DIR / f"{_prefix(model)}{item_id}-{size}.jpg"


def _download(url: str) -> bytes:
    """Fetch an image. Raises CoverMissing for a 404, OSError for network trouble (try again later)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise CoverMissing(url) from error
        raise


def _source_urls(item: Book | Movie) -> dict[str, str]:
    if isinstance(item, Movie):
        return _movie_source_urls(item)
    return _book_source_urls(item)


def _movie_source_urls(movie: Movie) -> dict[str, str]:
    """The TMDB poster in each size, or the same image for both if it's some other link."""
    if not movie.cover_url or is_local(movie.cover_url):
        raise CoverMissing(movie.title)  # nothing to download: TMDB had no poster
    url = movie.cover_url
    if re.search(r"image\.tmdb\.org/t/p/[^/]+/", url):
        return {size: re.sub(r"/t/p/[^/]+/", f"/t/p/{width}/", url) for size, width in TMDB_SIZES.items()}
    return {size: url for size in SIZES}


def _book_source_urls(book: Book) -> dict[str, str]:
    """Where to download each size from: the Open Library cover link we saved, or the ISBN cover."""
    if book.cover_url and not is_local(book.cover_url):
        url = book.cover_url
        if re.search(r"-[SML]\.jpg$", url):  # Open Library style: ask for each size
            urls = {size: re.sub(r"-[SML]\.jpg$", f"-{size}.jpg", url) for size in SIZES}
            # default=false: a 404 instead of a blank 1x1 image when there's no cover.
            return {size: u + ("&" if "?" in u else "?") + "default=false" if "openlibrary.org" in u else u
                    for size, u in urls.items()}
        return {size: url for size in SIZES}  # some other image link: same picture for both sizes
    return {size: f"https://covers.openlibrary.org/b/isbn/{book.isbn}-{size}.jpg?default=false" for size in SIZES}


def delete_files(item_id: int, model=Book) -> None:
    for size in SIZES:
        _path(item_id, size, model).unlink(missing_ok=True)


def fetch_cover(session: Session, book: Book | Movie) -> str:
    """Download and save this book's cover (or movie's poster). Returns "saved", "missing" or "failed"
    (will be retried)."""
    model = type(book)
    try:
        urls = _source_urls(book)
        images = {"M": _download(urls["M"])}
        try:
            images["L"] = _download(urls["L"]) if urls["L"] != urls["M"] else images["M"]
        except CoverMissing:
            images["L"] = images["M"]
    except CoverMissing:
        book.no_cover = True
        session.add(book)
        session.commit()
        return "missing"
    except Exception as error:  # network trouble, Open Library or TMDB down: leave it for the next run
        log.warning("Couldn't fetch the cover for %s: %s", book.title, error)
        return "failed"

    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    for size, data in images.items():
        _path(book.id, size, model).write_bytes(data)
    # The ?v= makes the URL new whenever the cover changes, so old cached copies aren't reused.
    book.cover_url = f"{LOCAL_PREFIX}{_prefix(model)}{book.id}-M.jpg?v={time.time_ns()}"
    book.no_cover = False
    session.add(book)
    session.commit()
    return "saved"


def fetch_cover_by_id(item_id: int, model=Book) -> None:
    """For FastAPI background tasks, which run after the response (so they need their own session)."""
    with Session(engine) as session:
        item = session.get(model, item_id)
        if item and not is_local(item.cover_url) and not item.no_cover:
            fetch_cover(session, item)


def process_covers(session: Session, limit: int = 50, pause: float = PAUSE_SECONDS) -> dict:
    """Fetch covers for books and movies that don't have a saved one yet. Returns counts, for logging and tests."""
    counts = {"saved": 0, "missing": 0, "failed": 0}
    todo = []
    for model in (Book, Movie):
        items = session.exec(select(model).where(model.no_cover == False)).all()  # noqa: E712
        todo += [item for item in items if not is_local(item.cover_url)]
    for i, book in enumerate(todo[:limit]):
        if i and pause:
            time.sleep(pause)
        counts[fetch_cover(session, book)] += 1
    return counts


@router.get("/covers/{name}")
def get_cover(name: str):
    """A saved cover, e.g. /api/covers/12-M.jpg (book 12) or movie-12-M.jpg (movie 12).
    Small (S) is served from the medium file."""
    match = re.fullmatch(r"(movie-)?(\d+)-([SML])\.jpg", name)
    if not match:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cover not found")
    model, item_id, size = Movie if match[1] else Book, int(match[2]), match[3]
    path = _path(item_id, "M" if size == "S" else size, model)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cover not found")
    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


if __name__ == "__main__":
    from .db import create_db

    create_db()
    with Session(engine) as session:
        print(process_covers(session, limit=10_000))
