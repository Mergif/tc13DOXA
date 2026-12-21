"""Shared building blocks for every table model.

Importing this module sets the constraint naming convention on
``SQLModel.metadata`` so foreign keys, unique constraints and indexes get
predictable names in migrations. There is deliberately no ``ck`` template:
CHECK constraints are always named explicitly (the existing
``check_positive_number_of_positions`` would otherwise be renamed).
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy import Column, DateTime, func, text
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlmodel import Field, SQLModel

SQLModel.metadata.naming_convention = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_pk() -> Any:
    return Field(default_factory=uuid.uuid4, primary_key=True)


def created_at_field() -> Any:
    return Field(
        default_factory=utcnow,
        sa_column_kwargs={"server_default": func.now()},
        sa_type=DateTime(timezone=True),
        nullable=False,
    )


def updated_at_field() -> Any:
    return Field(
        default_factory=utcnow,
        sa_column_kwargs={"server_default": func.now(), "onupdate": utcnow},
        sa_type=DateTime(timezone=True),
        nullable=False,
    )


def optional_datetime_field() -> Any:
    return Field(default=None, sa_type=DateTime(timezone=True), nullable=True)


def pg_enum(enum_cls: type[Enum], name: str) -> ENUM:
    """Native PostgreSQL enum storing member *names* (same convention as the
    existing ``userrole`` type). ``create_type=False``: migrations create and
    drop the types explicitly, so a type shared by two tables is created once."""
    return ENUM(enum_cls, name=name, create_type=False)


def enum_field(enum_cls: type[Enum], name: str, *, default: Any = None, nullable: bool = False, index: bool = False) -> Any:
    column_kwargs: dict[str, Any] = {"nullable": nullable, "index": index}
    if default is not None:
        column_kwargs["server_default"] = default.name
    return Field(
        default=default,
        sa_column=Column(pg_enum(enum_cls, name), **column_kwargs),
    )


def jsonb_field(*, nullable: bool = False, server_default: str | None = None, default_factory: Any = None) -> Any:
    column_kwargs: dict[str, Any] = {"nullable": nullable}
    if server_default is not None:
        column_kwargs["server_default"] = text(f"'{server_default}'::jsonb")
    # none_as_null: Python None must be SQL NULL, not the JSON value 'null'
    # (otherwise "column IS NULL" checks never match).
    field_kwargs: dict[str, Any] = {"sa_column": Column(JSONB(none_as_null=True), **column_kwargs)}
    if default_factory is not None:
        field_kwargs["default_factory"] = default_factory
    elif nullable:
        field_kwargs["default"] = None
    return Field(**field_kwargs)


__all__ = [
    "SQLModel",
    "created_at_field",
    "enum_field",
    "jsonb_field",
    "optional_datetime_field",
    "pg_enum",
    "updated_at_field",
    "utcnow",
    "uuid_pk",
]
