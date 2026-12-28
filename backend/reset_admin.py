"""Reset the existing local admin from a trusted interactive terminal."""
import getpass
import io
import os
import re
import secrets
import tempfile
import warnings
from pathlib import Path

from dotenv.parser import parse_stream

from backend.app.services.admin_auth import hasher


ENV_FILE = Path(__file__).resolve().with_name(".env")
KEYS = {"ADMIN_USERNAME", "ADMIN_PASSWORD_HASH", "ADMIN_JWT_SECRET"}


def reset_admin(target):
    if KEYS.intersection(os.environ):
        raise SystemExit("Remove admin overrides from the shell or root .env first.")

    original = target.read_bytes()
    entries = list(parse_stream(io.StringIO(original.decode("utf-8"))))
    if any(entry.error for entry in entries):
        raise SystemExit("Fix invalid backend/.env syntax before resetting.")
    for key in KEYS:
        if sum(entry.key == key for entry in entries) != 1:
            raise SystemExit(f"Expected exactly one {key} entry in backend/.env.")

    current = next(entry.value for entry in entries if entry.key == "ADMIN_USERNAME")
    pattern = r"[A-Za-z0-9_.-]{3,100}"
    if not re.fullmatch(pattern, current or ""):
        raise SystemExit("Invalid existing admin username.")
    username = input(f"New username (Enter to keep {current}): ").strip() or current
    if not re.fullmatch(pattern, username):
        raise SystemExit("Use 3-100 letters, digits, underscores, dots or hyphens.")

    # Refuse getpass's visible-input fallback.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("New password (15-1024 characters): ")
        if not 15 <= len(password) <= 1024:
            raise SystemExit("Password must contain 15-1024 characters.")
        if password != getpass.getpass("Confirm new password: "):
            raise SystemExit("Passwords do not match.")

    replacements = {
        "ADMIN_USERNAME": username,
        "ADMIN_PASSWORD_HASH": hasher.hash(password),
        "ADMIN_JWT_SECRET": secrets.token_urlsafe(48),
    }
    # Keep unrelated dotenv entries intact, including multiline values.
    parts = []
    for entry in entries:
        raw = entry.original.string
        if entry.key in replacements:
            prefix = raw[:len(raw) - len(raw.lstrip())]
            ending = raw[len(raw.rstrip("\r\n")):]
            raw = f"{prefix}{entry.key}='{replacements[entry.key]}'{ending}"
        parts.append(raw)

    # Publish all three changes together after the temporary file closes.
    output = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            output.write("".join(parts).encode("utf-8"))
        if target.read_bytes() != original:
            raise SystemExit("Configuration changed during reset. Try again.")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    print("Admin credentials reset. Restart all FastAPI workers.")


if __name__ == "__main__":
    try:
        reset_admin(ENV_FILE)
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit("Reset cancelled. Use an interactive terminal.") from None
    except (OSError, UnicodeError):
        raise SystemExit("Reset failed. Check backend/.env encoding and permissions.") from None
