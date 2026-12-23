from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlmodel import Session, SQLModel, delete, select

from . import config
from .db import get_session
from .models import AuthSession, User, UserPublic, utcnow
from .security import DUMMY_HASH, hash_token, new_session_token, verify_password

COOKIE_NAME = "hl_session"
SESSION_LENGTH = timedelta(days=30)
LOCAL_HOSTS = {"localhost", "127.0.0.1"}


def cookie_secure(request: Request) -> bool:
    """Whether cookies should be HTTPS-only. nginx talks plain http to the backend, so the request scheme can't be
    trusted to detect HTTPS; go by hostname instead (plus ALLOW_HTTP_LOGIN for the home network, see config.py)."""
    return not config.ALLOW_HTTP_LOGIN and request.url.hostname not in LOCAL_HOSTS

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(SQLModel):
    email: str
    password: str


# ---------- Dependencies used by other routers ----------

def current_user(
    hl_session: str | None = Cookie(default=None),
    session: Session = Depends(get_session),
) -> User | None:
    """The logged-in user, or None for public visitors."""
    if not hl_session:
        return None
    auth = session.exec(select(AuthSession).where(AuthSession.token_hash == hash_token(hl_session))).first()
    if auth is None:
        return None
    if auth.expires_at < utcnow():
        session.delete(auth)
        session.commit()
        return None
    return session.get(User, auth.user_id)


def require_admin(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Log in to do that")
    return user


# ---------- Routes ----------

@router.post("/login", response_model=UserPublic)
def login(body: LoginRequest, request: Request, response: Response, session: Session = Depends(get_session)):
    user = session.exec(select(User).where(User.email == body.email.strip().lower())).first()
    # Always run a hash check so unknown emails and wrong passwords take the same time.
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")

    token = new_session_token()
    session.add(AuthSession(user_id=user.id, token_hash=hash_token(token), expires_at=utcnow() + SESSION_LENGTH))
    session.commit()

    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(SESSION_LENGTH.total_seconds()),
        httponly=True,  # page JavaScript can't read it
        samesite="lax",  # not sent on cross-site POSTs, which blocks CSRF
        secure=cookie_secure(request),  # HTTPS-only, except local development
        path="/",
    )
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    hl_session: str | None = Cookie(default=None),
    session: Session = Depends(get_session),
):
    if hl_session:
        session.exec(delete(AuthSession).where(AuthSession.token_hash == hash_token(hl_session)))
        session.commit()
    response.delete_cookie(COOKIE_NAME, path="/", secure=cookie_secure(request), httponly=True,
                           samesite="lax")


@router.get("/me", response_model=UserPublic)
def me(user: User = Depends(require_admin)):
    return user


class UserName(SQLModel):
    id: int
    name: str


# Separate router so the path is /api/users rather than /api/auth/users.
users_router = APIRouter(tags=["auth"])


@users_router.get("/users", response_model=list[UserName])
def list_users(session: Session = Depends(get_session), _: User = Depends(require_admin)):
    """The admins (names only), for the read-status dropdowns."""
    return session.exec(select(User).order_by(User.name)).all()
