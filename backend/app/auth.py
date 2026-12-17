"""Auth: admin-created accounts only (no self-signup), JWT bearer tokens.

Every profile/job/application in the app belongs to exactly one User. All
routes that touch that data require a valid token and scope queries to
`current_user.id` — there is no "global active profile" anymore, each user
has their own.
"""
import logging
import secrets
import string
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import User

logger = logging.getLogger("auth")

_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def generate_password(length: int = 10) -> str:
    """A readable-enough random password for admin-created accounts."""
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def create_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        # Float seconds, not PyJWT's whole-second datetime conversion: a login
        # in the same second the account was created must still pass the
        # "issued before this account existed" check in get_current_user.
        "iat": now.timestamp(),
        "exp": now + timedelta(hours=config.JWT_EXPIRES_HOURS),
    }
    return jwt.encode(payload, config.JWT_SECRET_KEY, algorithm=config.JWT_ALGORITHM)


_MAX_SQLITE_INTEGER = 2**63 - 1


def _subject_user_id(payload: dict) -> int | None:
    """The user id from `sub`, or None if it is missing or not a positive
    integer that fits SQLite's INTEGER (a larger value makes the lookup crash)."""
    sub = payload.get("sub")
    if not isinstance(sub, str) or not (sub.isascii() and sub.isdigit()):
        return None
    user_id = int(sub)
    return user_id if 0 < user_id <= _MAX_SQLITE_INTEGER else None


def _issued_before_account(issued_at: float, user: User) -> bool:
    """True if the token predates this user row. SQLite can give a deleted
    user's id to the next account created, so an older token naming that id
    belongs to the deleted account and must not act as the new one.

    `created_at` is written as an aware UTC datetime but SQLite stores it
    without a time zone, so it is read back naive and is interpreted as UTC
    here. Both values come from this server's own clock, so no clock-skew
    tolerance is allowed: any leeway would reopen the window for a token
    issued just before an account with the same id was created."""
    created_at = user.created_at
    if created_at is None:
        return True  # fail closed
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return issued_at < created_at.timestamp()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = jwt.decode(
            credentials.credentials,
            config.JWT_SECRET_KEY,
            algorithms=[config.JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")

    user_id = _subject_user_id(payload)
    if user_id is None:
        raise HTTPException(401, "Invalid token")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(401, "User no longer exists")
    if _issued_before_account(float(payload["iat"]), user):
        raise HTTPException(401, "Invalid token")
    return user


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    return user


def bootstrap_admin_and_backfill(SessionLocal) -> None:
    """Runs once at startup. If no users exist yet, create the first admin
    account (from ADMIN_PHONE/ADMIN_PASSWORD if set, else a generated
    password logged to the console). Then assign any orphaned profiles
    (user_id IS NULL — from before multi-user existed) to that admin, so
    existing local data isn't stranded behind a login it can't reach."""
    from .models import Profile

    db = SessionLocal()
    try:
        if db.query(User).count() > 0:
            return

        phone = config.ADMIN_PHONE or "admin"
        password = config.ADMIN_PASSWORD or generate_password(12)
        admin = User(
            phone=phone,
            password_hash=hash_password(password),
            display_name="Admin",
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

        logger.warning(
            "=" * 60 + "\n"
            "Created first admin account (no users existed yet):\n"
            "  phone:    %s\n"
            "  password: %s\n"
            "Log in with these, then create accounts for other people from\n"
            "the Admin page. Change this password if it wasn't set via\n"
            "ADMIN_PASSWORD in backend/.env.\n" + "=" * 60,
            phone,
            password,
        )

        orphaned = db.query(Profile).filter(Profile.user_id.is_(None)).all()
        if orphaned:
            for p in orphaned:
                p.user_id = admin.id
            db.commit()
            logger.info("Assigned %d pre-existing profile(s) to the new admin account.", len(orphaned))
    finally:
        db.close()
