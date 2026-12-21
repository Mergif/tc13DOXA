from collections.abc import Iterator

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

from app.core.config import settings


def normalize_database_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


database_url = normalize_database_url(settings.DATABASE_URL)

if database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
elif database_url.startswith("postgresql+psycopg://"):
    connect_args = {"prepare_threshold": None}
else:
    connect_args = {}

engine: Engine = create_engine(
    database_url,
    echo=settings.DEBUG,
    pool_pre_ping=True,
    connect_args=connect_args,
)


@event.listens_for(engine, "connect")
def announce_database_connection(dbapi_connection, connection_record) -> None:
    print("Database connection established successfully.", flush=True)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session