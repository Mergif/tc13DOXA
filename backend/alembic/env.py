import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from logging.config import fileConfig

from alembic import context
from sqlmodel import SQLModel
import app.models.condidate
from app.core.config import settings
from app.database.session import engine
import app.models.user  # Enregistre User dans SQLModel.metadata.
import app.models.application
import app.models.evaluation
import app.models.interview
import app.models.job_profile
import app.models.notification
import app.models.screening

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)
import app.models.candidate_document
target_metadata = SQLModel.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()