"""Looking movies up, for the Add a movie page (admins only).

The browser can't call TMDB itself without seeing our API key, so these endpoints do it for it.
- A scanned barcode (UPC) goes to UPCitemdb's free trial lookup (about 100 a day, no key), which gives a product
  name like "The Matrix (Blu-ray, 1999) Widescreen". We clean that up into "The Matrix" and search TMDB for it.
- A typed title searches TMDB directly.
- Picking a result fetches its details (directors, runtime, genres, poster) to fill in the form.

Lookups that miss or fail never error out: the page falls back to title search or typing the details in.
"""
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import SQLModel

from . import config
from .auth import require_admin
from .models import MovieCreate, MovieFormat, User, clean_formats, normalize_upc

log = logging.getLogger("homelibrary")

TMDB_API = "https://api.themoviedb.org/3"
TMDB_IMAGES = "https://image.tmdb.org/t/p"
UPC_API = "https://api.upcitemdb.com/prod/trial/lookup"
USER_AGENT = "HomeLibrary/1.0 (home library catalogue)"
MAX_RESULTS = 8
MAX_GENRES = 5

router = APIRouter(prefix="/lookup/movies", tags=["movie lookup"])


class Candidate(SQLModel):
    tmdb_id: int
    title: str
    year: int | None
    poster_thumb: str | None


class UpcResult(SQLModel):
    upc: str
    product_title: str | None    # what UPCitemdb calls it, e.g. "The Matrix (Blu-ray, 1999)"
    search_title: str | None     # the cleaned-up title we searched TMDB for
    guessed_formats: list[MovieFormat]  # from the product name, e.g. a combo pack's [bluray, uhd4k, digital]
    candidates: list[Candidate]
    message: str | None          # why there are no candidates, if there aren't


class LookupFailed(Exception):
    """The lookup service is down, rate-limited, or doesn't know the item."""


# ---------- Talking to the services ----------

def _get_json(url: str, headers: dict | None = None) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                                   **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise LookupFailed(str(error)) from error


def _tmdb(path: str, **params) -> dict:
    """A TMDB API call. Works with either the short API key or the long read access token."""
    key = config.TMDB_API_KEY
    if not key:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Movie lookups aren't set up (TMDB_API_KEY is missing). You can still enter the details yourself.")
    headers = {}
    if key.startswith("eyJ"):  # a read access token (a JWT)
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    return _get_json(f"{TMDB_API}{path}?{urllib.parse.urlencode(params)}", headers)


def _year(release_date: str | None) -> int | None:
    return int(release_date[:4]) if release_date and release_date[:4].isdigit() else None


def _poster(path: str | None, width: str) -> str | None:
    return f"{TMDB_IMAGES}/{width}{path}" if path else None


def search_tmdb(query: str) -> list[Candidate]:
    data = _tmdb("/search/movie", query=query, include_adult="false")
    return [
        Candidate(tmdb_id=r["id"], title=r.get("title") or r.get("original_title") or "",
                  year=_year(r.get("release_date")), poster_thumb=_poster(r.get("poster_path"), "w92"))
        for r in data.get("results", [])[:MAX_RESULTS]
    ]


# ---------- Turning a product name into a movie title ----------

# Words shops put in product names that aren't part of the movie's title.
_PACKAGING = re.compile(
    r"\b(4k|uhd|ultra[\s-]?hd|blu[\s-]?ray|dvd|((with|plus|includes?)\s+)?digital(\s+(copy|hd|code))?|"
    r"widescreen|full[\s-]?screen|steelbook|"
    r"(special|collector'?s|limited|anniversary|extended|deluxe|ultimate|theatrical)\s+(edition|cut)|"
    r"\d+[\s-]?discs?(\s+set)?|combo(\s+pack)?)\b",
    re.IGNORECASE,
)


def clean_product_title(product: str) -> str:
    """"The Matrix (Blu-ray, 1999) [Widescreen]" -> "The Matrix"."""
    title = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", product)  # anything in brackets
    title = _PACKAGING.sub(" ", title)
    title = re.sub(r"[+/|]", " ", title)
    title = re.sub(r"\s+", " ", title)
    return title.strip(" -:,.&")


_FORMAT_WORDS = {
    MovieFormat.dvd: r"\bdvd\b",
    MovieFormat.bluray: r"blu[\s-]?ray",
    MovieFormat.uhd4k: r"\b4k\b|\buhd\b|ultra[\s-]?hd",
    MovieFormat.digital: r"\bdigital\b",
}


def guess_formats(product: str) -> list[MovieFormat]:
    """Every format the product name mentions: "4K Ultra HD + Blu-ray + Digital" -> [bluray, uhd4k, digital]."""
    text = product.lower()
    return clean_formats([fmt for fmt, pattern in _FORMAT_WORDS.items() if re.search(pattern, text)])


def lookup_upc(upc: str) -> str | None:
    """The product name for a barcode, or None if UPCitemdb doesn't know it."""
    data = _get_json(f"{UPC_API}?{urllib.parse.urlencode({'upc': upc})}")
    items = data.get("items") or []
    return items[0].get("title") if items else None


# ---------- Endpoints ----------

@router.get("/search", response_model=list[Candidate])
def search(q: str, _: User = Depends(require_admin)):
    if not q.strip():
        return []
    try:
        return search_tmdb(q.strip())
    except LookupFailed as error:
        log.warning("TMDB search failed: %s", error)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "TMDB isn't answering right now. Try again, or enter the details yourself.")


@router.get("/upc/{upc}", response_model=UpcResult)
def by_barcode(upc: str, _: User = Depends(require_admin)):
    try:
        upc = normalize_upc(upc)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error))

    def miss(message, product=None, search_title=None):
        return UpcResult(upc=upc, product_title=product, search_title=search_title,
                         guessed_formats=guess_formats(product) if product else [], candidates=[], message=message)

    try:
        product = lookup_upc(upc)
    except LookupFailed as error:  # includes UPCitemdb's daily limit (HTTP 429)
        log.warning("UPC lookup failed for %s: %s", upc, error)
        return miss("The barcode lookup isn't available right now. Search by title instead.")
    if not product:
        return miss("We couldn't find that barcode. Search by title instead.")

    search_title = clean_product_title(product)
    try:
        candidates = search_tmdb(search_title) if search_title else []
    except LookupFailed as error:
        log.warning("TMDB search failed: %s", error)
        return miss("TMDB isn't answering right now. Search by title, or enter the details yourself.", product, search_title)
    if not candidates:
        return miss(f'The barcode says "{product}", but TMDB has no match. Search by title instead.', product, search_title)
    return UpcResult(upc=upc, product_title=product, search_title=search_title,
                     guessed_formats=guess_formats(product), candidates=candidates, message=None)


@router.get("/{tmdb_id}", response_model=MovieCreate)
def details(tmdb_id: int, _: User = Depends(require_admin)):
    """The form's starting values for this TMDB movie. Formats and barcode come from the page."""
    try:
        data = _tmdb(f"/movie/{tmdb_id}", append_to_response="credits")
    except LookupFailed as error:
        log.warning("TMDB details failed for %s: %s", tmdb_id, error)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "TMDB isn't answering right now. Try again, or enter the details yourself.")
    crew = (data.get("credits") or {}).get("crew") or []
    return MovieCreate(
        tmdb_id=data["id"],
        title=data.get("title") or data.get("original_title") or "Untitled",
        year=_year(data.get("release_date")),
        directors=[c["name"] for c in crew if c.get("job") == "Director"],
        genres=[g["name"] for g in data.get("genres") or []][:MAX_GENRES],
        runtime_minutes=data.get("runtime") or None,
        cover_url=_poster(data.get("poster_path"), "w342"),
    )
