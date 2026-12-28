from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlmodel import Session, SQLModel, select

from . import config
from .auth import cookie_secure, current_user, require_admin
from .db import get_session
from .loan_rules import extensions_left, item_kind, loan_item, loan_status
from .models import (
    Book, ExtendRequest, ItemKind, KioskCreate, KioskDevice, KioskPublic, Loan, LoanAdmin, LoanCreate, LoanReceipt,
    LoanState, Movie, OnLoan, Ownership, User, physical_formats, utcnow,
)
from .reminders import new_extend_token, send_checkout_confirmation
from .security import hash_token, new_session_token

KIOSK_COOKIE = "hl_kiosk"
KIOSK_COOKIE_LIFETIME = timedelta(days=3650)  # effectively permanent; revoke from the Loans page

router = APIRouter(tags=["loans"])


# ---------- Who may check books out ----------

def current_kiosk(hl_kiosk: str | None = Cookie(default=None), session: Session = Depends(get_session)) -> KioskDevice | None:
    if not hl_kiosk:
        return None
    return session.exec(select(KioskDevice).where(KioskDevice.token_hash == hash_token(hl_kiosk))).first()


def checkout_actor(user: User | None = Depends(current_user), kiosk: KioskDevice | None = Depends(current_kiosk)) -> str:
    """Admins and kiosk devices can check books and movies out. Returns who did it, for the loan record."""
    if user:
        return user.name
    if kiosk:
        return f"Kiosk: {kiosk.name}"
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Books are checked out on the kiosk by our shelves")


# ---------- Kiosk devices ----------

class KioskStatus(SQLModel):
    kiosk: str | None  # this device's kiosk name, or None if it isn't a kiosk


@router.get("/kiosk", response_model=KioskStatus)
def this_device(kiosk: KioskDevice | None = Depends(current_kiosk)):
    return KioskStatus(kiosk=kiosk.name if kiosk else None)


@router.post("/kiosk", response_model=KioskPublic, status_code=status.HTTP_201_CREATED)
def make_this_device_a_kiosk(
    body: KioskCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    user: User = Depends(require_admin),
):
    """Turn the browser making this request into a kiosk. It keeps check-out rights after the admin logs out."""
    token = new_session_token()
    kiosk = KioskDevice(name=body.name, token_hash=hash_token(token), created_by=user.name)
    session.add(kiosk)
    session.commit()
    session.refresh(kiosk)
    response.set_cookie(
        KIOSK_COOKIE, token, max_age=int(KIOSK_COOKIE_LIFETIME.total_seconds()), httponly=True, samesite="lax",
        secure=cookie_secure(request), path="/",
    )
    return kiosk


@router.delete("/kiosk", status_code=status.HTTP_204_NO_CONTENT)
def stop_being_a_kiosk(
    request: Request,
    response: Response,
    kiosk: KioskDevice | None = Depends(current_kiosk),
    session: Session = Depends(get_session),
    _: User = Depends(require_admin),
):
    if kiosk:
        session.delete(kiosk)
        session.commit()
    response.delete_cookie(KIOSK_COOKIE, path="/", secure=cookie_secure(request), httponly=True,
                           samesite="lax")


@router.get("/kiosks", response_model=list[KioskPublic])
def list_kiosks(session: Session = Depends(get_session), _: User = Depends(require_admin)):
    return session.exec(select(KioskDevice).order_by(KioskDevice.created_at)).all()


@router.delete("/kiosks/{kiosk_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_kiosk(kiosk_id: int, session: Session = Depends(get_session), _: User = Depends(require_admin)):
    """For a lost or replaced device: it can no longer check books out."""
    kiosk = session.get(KioskDevice, kiosk_id)
    if kiosk is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kiosk not found")
    session.delete(kiosk)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Checking out ----------

def open_loan_for(session: Session, item: Book | Movie) -> Loan | None:
    column = Loan.movie_id if isinstance(item, Movie) else Loan.book_id
    return session.exec(select(Loan).where(column == item.id, Loan.returned_at == None)).first()  # noqa: E711


def _receipt(loan: Loan, item: Book | Movie) -> LoanReceipt:
    return LoanReceipt(
        item_kind=item_kind(item), item_title=item.title, borrower_name=loan.borrower_name, due_at=loan.due_at,
        extensions_left=extensions_left(loan), status=loan_status(loan, utcnow()),
    )


@router.post("/loans", response_model=LoanReceipt, status_code=status.HTTP_201_CREATED)
def check_out(
    body: LoanCreate,
    session: Session = Depends(get_session),
    actor: str = Depends(checkout_actor),
    kiosk: KioskDevice | None = Depends(current_kiosk),
):
    if body.book_id is not None:
        item = session.get(Book, body.book_id)
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That book isn't in our library")
    else:
        item = session.get(Movie, body.movie_id)
        if item is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That movie isn't in our library")
        if not physical_formats(item.formats):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f'"{item.title}" is a digital copy, so it can\'t be lent')
    if item.ownership == Ownership.wishlist:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f'"{item.title}" is on our wishlist, not on our shelves')
    if open_loan_for(session, item):
        raise HTTPException(status.HTTP_409_CONFLICT, f'"{item.title}" is already checked out')

    now = utcnow()
    loan = Loan(
        book_id=body.book_id, movie_id=body.movie_id,
        borrower_name=body.borrower_name, borrower_email=body.borrower_email,
        borrowed_at=now, due_at=now + config.LOAN_LENGTH, checked_out_by=actor, extend_token_hash="",
    )
    new_extend_token(loan)  # placeholder secret; a fresh one is emailed with the reminder
    session.add(loan)
    if kiosk:
        kiosk.last_used_at = now
        session.add(kiosk)
    session.commit()
    session.refresh(loan)

    send_checkout_confirmation(loan, item)
    return _receipt(loan, item)


# ---------- Public: which books and movies are out ----------

@router.get("/on-loan", response_model=list[OnLoan])
def books_on_loan(session: Session = Depends(get_session)):
    """For the "On loan" stamp on the shelf. No borrower details."""
    loans = session.exec(select(Loan).where(Loan.returned_at == None)).all()  # noqa: E711
    return [OnLoan(book_id=loan.book_id, movie_id=loan.movie_id, due_at=loan.due_at) for loan in loans]


# ---------- Admin: loan list and returns ----------

def _admin_view(loan: Loan, item: Book | Movie, now) -> LoanAdmin:
    return LoanAdmin(
        id=loan.id, item_kind=item_kind(item), item_id=item.id, item_title=item.title,
        item_code=item.upc if isinstance(item, Movie) else item.isbn,
        item_cover_url=item.cover_url, item_no_cover=item.no_cover,
        borrower_name=loan.borrower_name, borrower_email=loan.borrower_email, borrowed_at=loan.borrowed_at,
        due_at=loan.due_at, extensions_used=loan.extensions_used, extensions_left=extensions_left(loan),
        returned_at=loan.returned_at, status=loan_status(loan, now), checked_out_by=loan.checked_out_by,
    )


@router.get("/loans", response_model=list[LoanAdmin])
def list_loans(session: Session = Depends(get_session), _: User = Depends(require_admin)):
    """Every loan: open ones first (soonest due first), then the history (most recently returned first)."""
    now = utcnow()
    books = {b.id: b for b in session.exec(select(Book)).all()}
    movies = {m.id: m for m in session.exec(select(Movie)).all()}
    views = [
        _admin_view(loan, books[loan.book_id] if loan.book_id is not None else movies[loan.movie_id], now)
        for loan in session.exec(select(Loan)).all()
    ]
    open_loans = sorted((v for v in views if v.returned_at is None), key=lambda v: v.due_at)
    history = sorted((v for v in views if v.returned_at is not None), key=lambda v: v.returned_at, reverse=True)
    return open_loans + history


@router.post("/loans/{loan_id}/return", response_model=LoanAdmin)
def mark_returned(loan_id: int, session: Session = Depends(get_session), _: User = Depends(require_admin)):
    loan = session.get(Loan, loan_id)
    if loan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loan not found")
    if loan.returned_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That loan was already returned")
    loan.returned_at = utcnow()
    session.add(loan)
    session.commit()
    session.refresh(loan)
    return _admin_view(loan, loan_item(session, loan), utcnow())


# ---------- Borrowers: extend from the reminder email ----------

class ExtendInfo(LoanReceipt):
    can_extend: bool
    message: str | None  # why it can't be extended, if it can't


def _loan_from_token(session: Session, token: str) -> Loan:
    loan = session.exec(select(Loan).where(Loan.extend_token_hash == hash_token(token))).first()
    if loan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link has expired. Use the link in your most recent reminder.")
    return loan


def _extend_info(loan: Loan, item: Book | Movie) -> ExtendInfo:
    state = loan_status(loan, utcnow())
    noun = "movie" if item_kind(item) == ItemKind.movie else "book"
    message = None
    if state == LoanState.returned:
        message = f"This {noun} has already been returned. Thank you!"
    elif extensions_left(loan) == 0:
        message = f"You've used all your extensions. Please bring the {noun} back as soon as you can."
    elif state == LoanState.green:
        message = "You can extend once it's within a week of the due date."
    return ExtendInfo(**_receipt(loan, item).model_dump(), can_extend=message is None, message=message)


@router.get("/loans/extend", response_model=ExtendInfo)
def extend_info(token: str, session: Session = Depends(get_session)):
    loan = _loan_from_token(session, token)
    return _extend_info(loan, loan_item(session, loan))


@router.post("/loans/extend", response_model=ExtendInfo)
def extend(body: ExtendRequest, session: Session = Depends(get_session)):
    """Push the due date back a week. Needs a button press on the page, so email link-scanners can't trigger it."""
    loan = _loan_from_token(session, body.token)
    item = loan_item(session, loan)
    info = _extend_info(loan, item)
    if not info.can_extend:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, info.message)

    loan.due_at += config.EXTENSION_LENGTH
    loan.extensions_used += 1
    loan.reminder_sent_at = None  # remind again before the new due date
    loan.alert_sent_at = None
    session.add(loan)
    session.commit()
    session.refresh(loan)
    return _extend_info(loan, item)
