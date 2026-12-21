from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class CandidateDocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_name: str
    document_type: str
    size_bytes: int
    uploaded_at: datetime