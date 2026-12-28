import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from . import auth, books, config, covers, loans, movie_lookup, movies
from .db import create_db, engine
from .reminders import process_loans

log = logging.getLogger("homelibrary")


def _run_background_jobs() -> None:
    with Session(engine) as session:
        emails = process_loans(session)
    if any(emails.values()):
        log.info("Loan emails sent: %s", emails)
    with Session(engine) as session:
        saved = covers.process_covers(session)
    if any(saved.values()):
        log.info("Covers: %s", saved)


async def _background_loop() -> None:
    """Every REMINDER_CHECK_MINUTES, starting right away: send loan emails that are due, and save any
    covers and posters that haven't been downloaded yet (e.g. Open Library was down when the book was added)."""
    while True:
        try:
            await asyncio.to_thread(_run_background_jobs)
        except Exception:  # keep the loop alive; the next run tries again
            log.exception("Background job failed")
        await asyncio.sleep(config.REMINDER_CHECK_MINUTES * 60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db()
    task = asyncio.create_task(_background_loop()) if config.RUN_SCHEDULER else None
    yield
    if task:
        task.cancel()


# nginx only forwards /api/... to this container, so the interactive docs live under /api too.
app = FastAPI(
    title="HomeLibrary API",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

# nginx keeps the /api prefix when proxying, so every route sits under this router.
api = APIRouter(prefix="/api")


@api.get("/health")
def health():
    return {"status": "ok"}


api.include_router(auth.router)
api.include_router(auth.users_router)
api.include_router(books.router)
api.include_router(covers.router)
api.include_router(loans.router)
api.include_router(movies.router)
api.include_router(movie_lookup.router)
app.include_router(api)


class NoCacheStaticFiles(StaticFiles):
    """Tell browsers to re-check files before reusing them, so code changes show up on a normal refresh.
    (Re-checking is cheap: unchanged files come back as a tiny "304 Not Modified".)"""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


# Local development without nginx: FRONTEND_DIR=../frontend makes this server serve the web pages as well.
# Never set in Docker, where nginx serves the frontend.
frontend_dir = os.environ.get("FRONTEND_DIR")
if frontend_dir:
    app.mount("/", NoCacheStaticFiles(directory=frontend_dir, html=True), name="frontend")
