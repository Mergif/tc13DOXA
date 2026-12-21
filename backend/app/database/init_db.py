from sqlmodel import SQLModel

from app.database.session import engine
from app.models import (  # noqa: F401  (enregistre les tables)
    application, candidate_document, condidate, evaluation, interview,
    job_profile, notification, screening, user,
)


def init_db() -> None:
    """Crée les tables manquantes. Ne modifie pas une table qui existe déjà."""
    SQLModel.metadata.create_all(engine)
