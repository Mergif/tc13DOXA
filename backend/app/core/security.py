"""Password hashing and JWT access tokens."""

import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
import app.core.config  # noqa: F401  (loads .env before the settings below are read)
from pwdlib import PasswordHash

# In production set SECRET_KEY (e.g. `openssl rand -hex 32`). Without it a
# random key is generated at startup, so tokens stop working on restart and
# differ between workers.
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_urlsafe(32)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

_password_hash = PasswordHash.recommended()  # Argon2

# Verified against when the email is unknown, so a login attempt takes the same
# time whether or not the account exists.
DUMMY_HASH = _password_hash.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return _password_hash.verify(plain_password, hashed_password)


def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    """The token only carries the user id. Role and permissions are read from
    the database on every request, so a role change or a deactivation applies
    immediately instead of when the token expires."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    return jwt.encode({"sub": subject, "iat": now, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> str:
    """Return the user id (``sub``). Raises ``jwt.PyJWTError`` if the token is
    invalid, tampered with, or expired."""
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    return payload["sub"]