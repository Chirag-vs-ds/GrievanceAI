"""Database-backed staff identities and revocable, signed sessions."""
import hashlib
import json
import os
import secrets
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from dotenv import dotenv_values
from fastapi import Depends, HTTPException, Request
from sqlalchemy import LargeBinary, cast
from sqlalchemy.orm import Session

from ..database.connection import get_db
from ..database.models import AdminSession, Grievance, Role, User

COOKIE = "grievanceai_admin"
TTL = 1800
SUPER_ADMIN = "Super Admin"
OFFICER = "Department Officer"
ANALYST = "Analyst"
ROLES = (SUPER_ADMIN, OFFICER, ANALYST)
hasher = PasswordHasher()
# Keep the expensive verification step for unknown and disabled accounts too.
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))


@dataclass(frozen=True)
class Staff:
    user_id: int
    username: str
    role: str
    department: str | None
    session_id: str
    expires_at: int


@lru_cache
def settings():
    config = {**dotenv_values(Path(__file__).resolve().parents[2] / ".env"), **os.environ}
    secret = config.get("ADMIN_JWT_SECRET") or ""
    if len(secret) < 43:
        raise HTTPException(503, "Sign-in is temporarily unavailable.")
    origins = config.get("ADMIN_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return {
        "secret": secret,
        "secure": config.get("ADMIN_COOKIE_SECURE", "true").lower() != "false",
        "origins": {origin.strip() for origin in origins.split(",") if origin.strip()},
    }


def check_origin(request: Request):
    if request.headers.get("origin") not in settings()["origins"]:
        raise HTTPException(403, "Untrusted request origin.")


def account(db: Session, condition):
    row = db.query(User, Role.name).join(Role, User.role_id == Role.id).filter(
        condition, User.is_active.is_(True)
    ).one_or_none()
    if row is None:
        return None
    user, role = row
    if role not in ROLES or not user.password_hash.startswith("$argon2id$"):
        return None
    if role == OFFICER and not (user.department or "").strip():
        return None
    return user, role


def verify_credentials(db: Session, username: str, password: str):
    row = account(db, User.username == username)
    password_hash = row[0].password_hash if row else DUMMY_HASH
    try:
        valid = hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        valid = False
    if not valid or not row or row[0].username != username:
        raise HTTPException(401, "Invalid username or password.")
    return row


def session_id(token_id: str, user: User, role: str):
    # Bind the server-side lookup to the account without putting its hash or
    # permissions in the cookie. A password reset invalidates previous keys.
    binding = [token_id, user.id, user.username, user.password_hash, role, user.department]
    return hashlib.sha256(json.dumps(binding).encode()).hexdigest()


def issue_session(db: Session, user: User, role: str):
    now = int(time.time())
    token_id = secrets.token_urlsafe(32)
    token = jwt.encode({
        "sub": str(user.id), "jti": token_id, "iat": now, "exp": now + TTL,
        "iss": "grievanceai", "aud": "grievanceai-admin",
    }, settings()["secret"], algorithm="HS256")
    db.add(AdminSession(id=session_id(token_id, user, role), expires_at=now + TTL))
    db.commit()
    return token


def require_staff(request: Request, db: Session = Depends(get_db)) -> Staff:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in required.")
    try:
        claims = jwt.decode(token, settings()["secret"], algorithms=["HS256"],
                            issuer="grievanceai", audience="grievanceai-admin",
                            options={"require": ["exp", "iat", "sub", "jti", "iss", "aud"]})
        if not isinstance(claims["jti"], str) or not claims["sub"].isdigit():
            raise ValueError()
        row = account(db, User.id == int(claims["sub"]))
        if not row:
            raise ValueError()
        user, role = row
        session = db.get(AdminSession, session_id(claims["jti"], user, role))
        if session is None or session.expires_at <= time.time():
            raise ValueError()
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        raise HTTPException(401, "Session expired or invalid. Please sign in again.") from None
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
    return Staff(user.id, user.username, role, user.department, session.id, session.expires_at)


def require_manager(staff: Staff = Depends(require_staff)):
    if staff.role not in (SUPER_ADMIN, OFFICER):
        raise HTTPException(403, "Access denied.")
    return staff


def require_admin(staff: Staff = Depends(require_staff)):
    if staff.role != SUPER_ADMIN:
        raise HTTPException(403, "Access denied.")
    return staff


def department_scope(query, staff: Staff):
    """Apply to both aggregate queries and manager-only record queries."""
    if staff.role == OFFICER:
        # MySQL's default collation ignores case, accents and trailing spaces.
        return query.filter(
            Grievance.department == staff.department,
            cast(Grievance.department, LargeBinary) == staff.department.encode(),
        )
    if staff.role not in (SUPER_ADMIN, ANALYST):
        raise HTTPException(403, "Access denied.")
    return query
