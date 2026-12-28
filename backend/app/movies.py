from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from . import covers
from .auth import require_admin
from .db import get_session
from .models import (
    Loan, Movie, MovieCreate, MovieUpdate, User, WatchStatus, WatchStatusPublic, WatchStatusSet, utcnow,
)

router = APIRouter(tags=["movies"])


def _get_movie_or_404(session: Session, movie_id: int) -> Movie:
    movie = session.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Movie not found")
    return movie


def _commit_or_409(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That movie (or barcode) is already in the library")


# ---------- Public ----------

@router.get("/movies", response_model=list[Movie])
def list_movies(session: Session = Depends(get_session)):
    """Newest first. The frontend re-sorts for the other sort options."""
    return session.exec(select(Movie).order_by(Movie.added_at.desc(), Movie.id.desc())).all()


@router.get("/movies/{movie_id}", response_model=Movie)
def get_movie(movie_id: int, session: Session = Depends(get_session)):
    return _get_movie_or_404(session, movie_id)


@router.get("/watch-statuses", response_model=list[WatchStatusPublic])
def list_watch_statuses(session: Session = Depends(get_session)):
    """Everyone's watch status for every movie. Public to view; admins can change them."""
    rows = session.exec(select(WatchStatus, User).where(WatchStatus.user_id == User.id)).all()
    return [
        WatchStatusPublic(movie_id=ws.movie_id, user_id=u.id, user_name=u.name, status=ws.status) for ws, u in rows
    ]


# ---------- Admin only ----------

@router.post("/movies", response_model=Movie, status_code=status.HTTP_201_CREATED)
def create_movie(
    body: MovieCreate,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    movie = Movie.model_validate(body)
    if covers.is_local(movie.cover_url):
        movie.cover_url = None  # a saved poster belongs to another movie
    movie.no_cover = movie.cover_url is None  # no poster link: show a spine, don't go looking
    session.add(movie)
    _commit_or_409(session)
    session.refresh(movie)
    if not movie.no_cover:
        background.add_task(covers.fetch_cover_by_id, movie.id, Movie)  # save the poster after responding
    return movie


@router.patch("/movies/{movie_id}", response_model=Movie)
def update_movie(
    movie_id: int,
    body: MovieUpdate,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    movie = _get_movie_or_404(session, movie_id)
    old_cover = movie.cover_url
    movie.sqlmodel_update(body.model_dump(exclude_unset=True))

    # A new poster link means a different picture: forget the saved one and fetch the new one.
    if movie.cover_url != old_cover:
        covers.delete_files(movie.id, Movie)
        if covers.is_local(movie.cover_url):
            movie.cover_url = None
        movie.no_cover = movie.cover_url is None
        if not movie.no_cover:
            background.add_task(covers.fetch_cover_by_id, movie.id, Movie)

    session.add(movie)
    _commit_or_409(session)
    session.refresh(movie)
    return movie


@router.delete("/movies/{movie_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_movie(movie_id: int, session: Session = Depends(get_session), _: User = Depends(require_admin)):
    movie = _get_movie_or_404(session, movie_id)
    if session.exec(select(Loan).where(Loan.movie_id == movie_id, Loan.returned_at == None)).first():  # noqa: E711
        raise HTTPException(status.HTTP_409_CONFLICT, "That movie is checked out. Mark it returned before deleting it.")
    session.exec(delete(WatchStatus).where(WatchStatus.movie_id == movie_id))
    session.exec(delete(Loan).where(Loan.movie_id == movie_id))
    session.delete(movie)
    session.commit()
    covers.delete_files(movie_id, Movie)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/movies/{movie_id}/watch-status/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def set_watch_status(
    movie_id: int,
    user_id: int,
    body: WatchStatusSet,
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    """Set (or clear, with status=null) a person's watch status for a movie. Any admin can set anyone's."""
    _get_movie_or_404(session, movie_id)
    if session.get(User, user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    existing = session.exec(
        select(WatchStatus).where(WatchStatus.movie_id == movie_id, WatchStatus.user_id == user_id)
    ).first()

    if body.status is None:
        if existing:
            session.delete(existing)
    elif existing:
        existing.status = body.status
        existing.updated_at = utcnow()
        session.add(existing)
    else:
        session.add(WatchStatus(movie_id=movie_id, user_id=user_id, status=body.status))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
