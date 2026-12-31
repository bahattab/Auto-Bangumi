"""Password hashing: bcrypt, compatible with passlib-era 72-byte truncation."""

import bcrypt


def _truncate_password(password: str) -> bytes:
    # bcrypt uses only the first 72 bytes; the passlib era truncated silently, while
    # bcrypt 5.x raises ValueError on overlong input. Truncate explicitly here to
    # keep passlib-compatible behaviour: users who registered before the upgrade with
    # an overlong password (Chinese in UTF-8 easily exceeds 72 bytes) can still log
    # in with it, and setting a new overlong password does not fail either.
    return password.encode("utf-8")[:72]


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        _truncate_password(plain_password), hashed_password.encode("utf-8")
    )


def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(_truncate_password(password), bcrypt.gensalt()).decode("utf-8")
