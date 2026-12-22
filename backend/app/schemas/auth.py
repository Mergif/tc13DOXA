import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.user import UserRole


EMAIL_RE = re.compile(r"[a-z0-9._%+'-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}")
PHONE_RE = re.compile(r"\+?[0-9 ()-]{6,30}")


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    first_name: str
    last_name: str
    role: UserRole
    is_active: bool
    department: str | None = None

class CandidateRegister(BaseModel):
    """Self sign-up. Always creates a CANDIDATE: there is no role field, and unknown
    fields are refused, so nobody can sign up as staff."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=255, examples=["sarah.candidate@example.com"])
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.lower()
        if not EMAIL_RE.fullmatch(value):
            raise ValueError("is not a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def strong_enough(cls, value: str) -> str:
        if not (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)):
            raise ValueError("must contain at least one letter and one digit")
        return value

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value: str | None) -> str | None:
        if value and not PHONE_RE.fullmatch(value):
            raise ValueError("is not a valid phone number")
        return value or None


class RegisterResponse(Token):
    user: UserRead
