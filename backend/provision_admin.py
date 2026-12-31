"""Provision a V2 staff account locally, without running DDL or starting the API."""
import getpass
import os
import re
import secrets
import warnings
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.database.connection import SessionLocal
from backend.app.database.models import ActivityLog, Role, User
from backend.app.services.admin_auth import OFFICER, ROLES, hasher

ENV_FILE = Path(__file__).resolve().with_name(".env")


def ensure_signing_key():
    config = {**dotenv_values(ENV_FILE), **os.environ}
    if "ADMIN_JWT_SECRET" in config:
        if len(config["ADMIN_JWT_SECRET"] or "") < 43:
            raise SystemExit("Check the configured JWT signing key.")
        return
    with ENV_FILE.open("a", encoding="utf-8") as output:
        output.write(f"\nADMIN_JWT_SECRET='{secrets.token_urlsafe(48)}'\n")


def read_password_hash():
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("New password (15-1024 characters): ")
        if not 15 <= len(password) <= 1024:
            raise SystemExit("Password must contain 15-1024 characters.")
        if password != getpass.getpass("Confirm password: "):
            raise SystemExit("Passwords do not match.")
    return hasher.hash(password)


def manage_account(db, reset=False):
    if db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() != "0002":
        raise SystemExit("Expected a migrated Day 2 database.")
    username = input("Staff username: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", username):
        raise SystemExit("Use 3-100 letters, digits, underscores, dots or hyphens.")
    user = db.query(User).filter_by(username=username).one_or_none()
    if reset:
        if not user or user.username != username:
            raise SystemExit("No matching staff account.")
        user.password_hash = read_password_hash()
        action = "STAFF_PASSWORD_RESET"
    else:
        if user:
            raise SystemExit("Account already exists. No changes made.")
        role_name = input("Role (" + " / ".join(ROLES) + "): ").strip()
        if role_name not in ROLES:
            raise SystemExit("Unsupported role.")
        department = None
        if role_name == OFFICER:
            department = input("Exact department name: ").strip()
            if not 1 <= len(department) <= 150:
                raise SystemExit("Department required (up to 150 characters).")
        role = db.query(Role).filter_by(name=role_name).one_or_none()
        if role and role.name != role_name:
            raise SystemExit("Existing role name differs. Verify the role before provisioning.")
        if not role:
            role = Role(name=role_name)
            db.add(role)
            db.flush()
        db.add(User(username=username, role_id=role.id, department=department,
                    password_hash=read_password_hash(), is_active=True))
        action = "STAFF_PROVISIONED"
    ensure_signing_key()
    db.add(ActivityLog(admin_username=username, action_type=action))
    db.commit()


def main(reset=False):
    try:
        with SessionLocal() as db:
            manage_account(db, reset)
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("Cancelled. Use a trusted interactive terminal.") from None
    except (OSError, SQLAlchemyError):
        raise SystemExit("Unable to save. Check the configuration, permissions and migration revision.") from None
    print("Staff account updated. Restart workers if signing settings changed.")


if __name__ == "__main__":
    main()
