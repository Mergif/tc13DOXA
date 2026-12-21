from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.core.dependencies import CurrentUser, SessionDep
from app.core.security import DUMMY_HASH, create_access_token, hash_password, verify_password
from app.models.user import User, UserRole
from app.schemas.auth import CandidateRegister, RegisterResponse, Token, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: SessionDep,
) -> Token:
    email = form.username.strip().lower()  # emails are stored in lowercase
    user = session.exec(select(User).where(User.email == email)).first()
    stored_hash = user.hashed_password if user else DUMMY_HASH

    if not verify_password(form.password, stored_hash) or user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive account")

    return Token(access_token=create_access_token(str(user.id)))


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register_candidate(data: CandidateRegister, session: SessionDep) -> RegisterResponse:
    """Candidate sign-up (candidate space). Staff accounts are not created here.
    Returns a token, so the candidate is logged in right away; the next step is
    the profile (POST /candidates/me) and the CV (POST /candidates/me/documents)."""
    if session.exec(select(User.id).where(User.email == data.email)).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
    user = User(email=data.email, first_name=data.first_name, last_name=data.last_name, phone=data.phone,
                role=UserRole.CANDIDATE, hashed_password=hash_password(data.password), is_active=True)
    session.add(user)
    try:
        session.commit()
    except IntegrityError:  # same email registered at the same moment
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="An account with this email already exists") from None
    session.refresh(user)
    return RegisterResponse(access_token=create_access_token(str(user.id)), user=UserRead.model_validate(user))


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser) -> User:
    return user