import re
from datetime import datetime, timezone
from enum import Enum

from pydantic import field_validator
from sqlalchemy import JSON, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Current time in UTC, timezone-aware (SQLModel requires aware datetimes)."""
    return datetime.now(timezone.utc)


def normalize_isbn(value: str) -> str:
    """Strip spaces/hyphens and check the result is an ISBN-10 or ISBN-13."""
    isbn = re.sub(r"[\s-]", "", value).upper()
    if not re.fullmatch(r"\d{9}[\dX]|\d{13}", isbn):
        raise ValueError("ISBN must be 10 or 13 digits")
    return isbn


# ---------- Books ----------

class Ownership(str, Enum):
    owned = "owned"
    wishlist = "wishlist"


class BookBase(SQLModel):
    isbn: str = Field(index=True, unique=True)
    title: str
    authors: list[str] = Field(default_factory=list, sa_type=JSON)
    genres: list[str] = Field(default_factory=list, sa_type=JSON)
    pages: int | None = None
    # An Open Library link, or our saved copy (/api/covers/..., see covers.py). None = not saved yet;
    # the frontend uses Open Library's cover for the ISBN until the server saves one.
    cover_url: str | None = None
    ownership: Ownership = Ownership.owned


class Book(BookBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    added_at: datetime = Field(default_factory=utcnow)
    no_cover: bool = False  # Open Library has no cover: the site shows a spine instead of asking again


def _clean_list(values: list[str]) -> list[str]:
    return [v.strip() for v in values if v and v.strip()]


class BookCreate(BookBase):
    @field_validator("isbn")
    @classmethod
    def _isbn(cls, v: str) -> str:
        return normalize_isbn(v)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Title is required")
        return v.strip()

    @field_validator("authors", "genres")
    @classmethod
    def _lists(cls, v: list[str]) -> list[str]:
        return _clean_list(v)


class BookUpdate(SQLModel):
    """Every field optional: only the fields sent are changed."""
    isbn: str | None = None
    title: str | None = None
    authors: list[str] | None = None
    genres: list[str] | None = None
    pages: int | None = None
    cover_url: str | None = None
    ownership: Ownership | None = None

    @field_validator("isbn")
    @classmethod
    def _isbn(cls, v: str | None) -> str | None:
        return None if v is None else normalize_isbn(v)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("Title cannot be empty")
        return None if v is None else v.strip()

    @field_validator("authors", "genres")
    @classmethod
    def _lists(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _clean_list(v)


# ---------- Users and login sessions ----------

class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    email: str = Field(index=True, unique=True)
    password_hash: str
    created_at: datetime = Field(default_factory=utcnow)


class UserPublic(SQLModel):
    """What the API returns about a user (never the password hash)."""
    id: int
    name: str
    email: str


class AuthSession(SQLModel, table=True):
    __tablename__ = "auth_session"
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    token_hash: str = Field(index=True, unique=True)  # sha256 of the cookie value; the raw token is never stored
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime


# ---------- Read status (one row per person per book) ----------

class ReadState(str, Enum):
    want = "want"
    reading = "reading"
    read = "read"


class ReadStatus(SQLModel, table=True):
    __tablename__ = "read_status"
    __table_args__ = (UniqueConstraint("user_id", "book_id"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    book_id: int = Field(foreign_key="book.id", index=True)
    status: ReadState
    updated_at: datetime = Field(default_factory=utcnow)


class ReadStatusPublic(SQLModel):
    book_id: int
    user_id: int
    user_name: str
    status: ReadState


class ReadStatusSet(SQLModel):
    status: ReadState | None  # None clears your status for the book


# ---------- Kiosk devices ----------

class KioskDevice(SQLModel, table=True):
    """A device (e.g. the Pi by the shelves) allowed to check books out, and nothing else."""
    __tablename__ = "kiosk_device"
    id: int | None = Field(default=None, primary_key=True)
    name: str
    token_hash: str = Field(index=True, unique=True)  # sha256 of the device's cookie; the raw token is never stored
    created_by: str
    created_at: datetime = Field(default_factory=utcnow)
    last_used_at: datetime | None = None


class KioskCreate(SQLModel):
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Give the kiosk a name, e.g. Living room")
        return v.strip()


class KioskPublic(SQLModel):
    id: int
    name: str
    created_by: str
    created_at: datetime
    last_used_at: datetime | None


# ---------- Loans ----------

class LoanState(str, Enum):
    green = "green"        # out, not due for over a week
    yellow = "yellow"      # due within a week, or overdue with extensions left
    red = "red"            # out of extensions and due/overdue: admins are emailed
    returned = "returned"


class Loan(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    book_id: int = Field(foreign_key="book.id", index=True)
    borrower_name: str
    borrower_email: str = Field(index=True)
    borrowed_at: datetime = Field(default_factory=utcnow)
    due_at: datetime
    extensions_used: int = 0
    returned_at: datetime | None = None
    # sha256 of the secret in the borrower's "extend" link; the raw token only ever exists in their email.
    extend_token_hash: str = Field(index=True, unique=True)
    reminder_sent_at: datetime | None = None   # yellow reminder for the current due date
    alert_sent_at: datetime | None = None      # red alert to the admins
    checked_out_by: str                        # "Kade" or "Kiosk: Living room"


class LoanCreate(SQLModel):
    isbn: str
    borrower_name: str
    borrower_email: str

    @field_validator("isbn")
    @classmethod
    def _isbn(cls, v: str) -> str:
        return normalize_isbn(v)

    @field_validator("borrower_name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Please enter your name")
        return v.strip()

    @field_validator("borrower_email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Please enter a valid email address")
        return v


class LoanAdmin(SQLModel):
    """Full loan details, for the admins' Loans page."""
    id: int
    book_id: int
    book_title: str
    book_isbn: str
    book_cover_url: str | None
    book_no_cover: bool = False
    borrower_name: str
    borrower_email: str
    borrowed_at: datetime
    due_at: datetime
    extensions_used: int
    extensions_left: int
    returned_at: datetime | None
    status: LoanState
    checked_out_by: str


class LoanReceipt(SQLModel):
    """What the person checking out sees (and what the extend page shows): no other borrowers' details."""
    book_title: str
    borrower_name: str
    due_at: datetime
    extensions_left: int
    status: LoanState


class OnLoan(SQLModel):
    """Public: which books are out (no borrower details)."""
    book_id: int
    due_at: datetime


class ExtendRequest(SQLModel):
    token: str
