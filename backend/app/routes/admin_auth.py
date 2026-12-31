from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from ..database.connection import get_db
from ..services.activity_service import log_auth_activity
from ..services.admin_auth import (
    AdminSession, COOKIE, TTL, Staff, check_origin, issue_session, require_staff,
    settings, verify_credentials,
)
from ..services.rate_limit import login_limit

router = APIRouter(prefix="/api/admin", tags=["Staff Authentication"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=1024)


@router.post("/login", dependencies=[Depends(check_origin), Depends(login_limit)])
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)):
    try:
        user, role = verify_credentials(db, body.username, body.password.get_secret_value())
    except HTTPException as error:
        if error.status_code == 401:
            log_auth_activity(db, body.username, "ADMIN_LOGIN_FAILED")
        raise
    username = user.username
    token = issue_session(db, user, role)
    log_auth_activity(db, username, "ADMIN_LOGIN")
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True,
                        secure=settings()["secure"], samesite="lax", path="/api")
    return {"username": username, "role": role, "expires_in": TTL}


@router.get("/me")
def me(staff: Staff = Depends(require_staff)):
    return {"username": staff.username, "role": staff.role, "department": staff.department,
            "expires_at": staff.expires_at}


@router.post("/logout")
def logout(response: Response, staff: Staff = Depends(require_staff), db: Session = Depends(get_db)):
    # Commit revocation first so an audit failure cannot restore the session.
    try:
        revoked = db.query(AdminSession).filter(
            AdminSession.id == staff.session_id
        ).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(503, "Unable to log out. Please try again.") from None
    if revoked:
        log_auth_activity(db, staff.username, "ADMIN_LOGOUT")
    response.delete_cookie(COOKIE, path="/api", secure=settings()["secure"], httponly=True, samesite="lax")
    return {"message": "Logged out."}
