from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from . import covers
from .auth import require_admin
from .db import get_session
from .models import (
    Book, BookCreate, BookUpdate, Loan, ReadStatus, ReadStatusPublic, ReadStatusSet, User, utcnow,
)

router = APIRouter(tags=["books"])


def _get_book_or_404(session: Session, book_id: int) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return book


def _commit_or_409(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A book with that ISBN is already in the library")


# ---------- Public ----------

@router.get("/books", response_model=list[Book])
def list_books(session: Session = Depends(get_session)):
    """Newest first. The frontend re-sorts for the other sort options."""
    return session.exec(select(Book).order_by(Book.added_at.desc(), Book.id.desc())).all()


@router.get("/books/{book_id}", response_model=Book)
def get_book(book_id: int, session: Session = Depends(get_session)):
    return _get_book_or_404(session, book_id)


@router.get("/read-statuses", response_model=list[ReadStatusPublic])
def list_read_statuses(session: Session = Depends(get_session)):
    """Everyone's read status for every book. Public to view; admins can change them."""
    rows = session.exec(select(ReadStatus, User).where(ReadStatus.user_id == User.id)).all()
    return [
        ReadStatusPublic(book_id=rs.book_id, user_id=u.id, user_name=u.name, status=rs.status) for rs, u in rows
    ]


# ---------- Admin only ----------

@router.post("/books", response_model=Book, status_code=status.HTTP_201_CREATED)
def create_book(
    body: BookCreate,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    book = Book.model_validate(body)
    if covers.is_local(book.cover_url):
        book.cover_url = None  # a saved cover belongs to another book
    session.add(book)
    _commit_or_409(session)
    session.refresh(book)
    background.add_task(covers.fetch_cover_by_id, book.id)  # save the cover after responding
    return book


@router.patch("/books/{book_id}", response_model=Book)
def update_book(
    book_id: int,
    body: BookUpdate,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    book = _get_book_or_404(session, book_id)
    old_isbn, old_cover = book.isbn, book.cover_url
    book.sqlmodel_update(body.model_dump(exclude_unset=True))

    # A new ISBN or cover link means a different picture: forget the saved one and fetch again.
    new_cover = book.cover_url != old_cover
    if book.isbn != old_isbn or new_cover:
        if not new_cover or covers.is_local(book.cover_url):
            book.cover_url = None  # get the cover for the new ISBN
        book.no_cover = False
        covers.delete_files(book.id)
        background.add_task(covers.fetch_cover_by_id, book.id)

    session.add(book)
    _commit_or_409(session)
    session.refresh(book)
    return book


@router.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, session: Session = Depends(get_session), _: User = Depends(require_admin)):
    book = _get_book_or_404(session, book_id)
    if session.exec(select(Loan).where(Loan.book_id == book_id, Loan.returned_at == None)).first():  # noqa: E711
        raise HTTPException(status.HTTP_409_CONFLICT, "That book is checked out. Mark it returned before deleting it.")
    session.exec(delete(ReadStatus).where(ReadStatus.book_id == book_id))
    session.exec(delete(Loan).where(Loan.book_id == book_id))
    session.delete(book)
    session.commit()
    covers.delete_files(book_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/books/{book_id}/read-status/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def set_read_status(
    book_id: int,
    user_id: int,
    body: ReadStatusSet,
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    """Set (or clear, with status=null) a person's read status for a book.

    Any admin can set anyone's status, so you two can catalogue together without switching logins.
    """
    _get_book_or_404(session, book_id)
    if session.get(User, user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    existing = session.exec(
        select(ReadStatus).where(ReadStatus.book_id == book_id, ReadStatus.user_id == user_id)
    ).first()

    if body.status is None:
        if existing:
            session.delete(existing)
    elif existing:
        existing.status = body.status
        existing.updated_at = utcnow()
        session.add(existing)
    else:
        session.add(ReadStatus(book_id=book_id, user_id=user_id, status=body.status))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
