"""FastAPI dependencies: database session, current user, and role checks.

This is where the six roles are enforced. Protect a route with either:

    Depends(require_permission(Permission.DECISION_MAKE))     # preferred
    Depends(require_roles(UserRole.HR_DIRECTOR))              # when you really mean a role
"""

import os
import uuid
from collections.abc import Callable, Iterator
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

import core.config  # noqa: F401  (loads .env before the settings below are read)
from core.security import decode_access_token
from models.user import Permission, User, UserRole

def normalize_database_url(url: str) -> str:
    """Make a hosting provider's Postgres URL usable with the driver we ship.

    Providers hand out ``postgres://...`` or ``postgresql://...``. SQLAlchemy
    rejects the first, and picks its own default driver for the second, so the
    driver (psycopg 3, see requirements.txt) is named explicitly.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


# If you already have a database module, move `engine` and `get_session` there.
DATABASE_URL = normalize_database_url(os.environ.get("DATABASE_URL", "sqlite:///./doxa.db"))
if DATABASE_URL.startswith("sqlite"):
    _connect_args = {"check_same_thread": False}
elif DATABASE_URL.startswith("postgresql+psycopg://"):
    # Poolers such as Neon's "-pooler" host (PgBouncer) can reject the server-side
    # prepared statements psycopg 3 creates by default. Turn them off: harmless
    # on a direct connection, and avoids "prepared statement already exists".
    _connect_args = {"prepare_threshold": None}
else:
    _connect_args = {}

engine: Engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,  # hosted databases close idle connections; reconnect instead of failing
    connect_args=_connect_args,
)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_current_user(session: SessionDep, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = uuid.UUID(decode_access_token(token))
    except (jwt.PyJWTError, ValueError):
        raise credentials_error

    user = session.get(User, user_id)
    if user is None:
        raise credentials_error
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive account")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(permission: Permission) -> Callable[[User], User]:
    """Allow the request only if the user's role grants ``permission``."""

    def checker(user: CurrentUser) -> User:
        if not user.can(permission):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")
        return user

    return checker


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    """Allow the request only for the listed roles."""

    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")
        return user

    return checker