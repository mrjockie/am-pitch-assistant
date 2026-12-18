"""Login, logout, current user, own password change. Failed logins are throttled per email and per IP."""
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.schemas import LoginIn, PasswordChangeIn, UserOut
from app.security import COOKIE_NAME, create_token, get_current_user, hash_password, verify_password
from app.services.usage import track_now

router = APIRouter(prefix="/api/auth", tags=["auth"])

# In-process throttle (one API process in the standard deployment): after MAX_FAILURES failed logins within
# WINDOW seconds for the same email or the same client IP, further attempts are refused until the window passes.
MAX_FAILURES = 8
WINDOW = 15 * 60
_failures: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _client_ip(request: Request) -> str:
    # The reverse proxy (Caddy) sets X-Forwarded-For; the API port is not exposed outside the server.
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "?")


def _blocked(keys: list[str]) -> bool:
    now = time.monotonic()
    with _lock:
        for k in keys:
            q = _failures[k]
            while q and now - q[0] > WINDOW:
                q.popleft()
            if len(q) >= MAX_FAILURES:
                return True
    return False


def _fail(keys: list[str]) -> None:
    with _lock:
        for k in keys:
            _failures[k].append(time.monotonic())


def reset_throttle() -> None:
    with _lock:
        _failures.clear()


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    keys = [f"email:{email}", f"ip:{_client_ip(request)}"]
    if _blocked(keys):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed sign-in attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        _fail(keys)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    s = get_settings()
    response.set_cookie(
        COOKIE_NAME, create_token(user), httponly=True, samesite="lax", secure=s.cookie_secure,
        max_age=s.jwt_expire_minutes * 60, path="/",
    )
    track_now(db, user.id, "login")
    return user


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/password", status_code=204)
def change_password(body: PasswordChangeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every user can change their own password (admins reset other users' passwords on the Users page)."""
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "The current password is not correct")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a new password that differs from the current one")
    user = db.get(User, user.id)
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return Response(status_code=204)
