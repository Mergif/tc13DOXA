"""Populate the database through SQLModel ORM models."""

import os

from sqlmodel import Session, select

from app.core.security import hash_password
from app.database.session import engine
from app.models.user import User, UserRole


SEED_USERS = (
    ("manager@doxa.local", "Nassim", "Manager", UserRole.MANAGER, "Management"),
    ("recruiter@doxa.local", "Inès", "Recruiter", UserRole.RECRUITER, "Human Resources"),
    ("hr.director@doxa.local", "Samira", "Director", UserRole.HR_DIRECTOR, "Human Resources"),
    ("coordinator@doxa.local", "Internal", "Evaluator", UserRole.INTERNAL_EVALUATOR, "Human Resources"),
    ("operational@doxa.local", "Mehdi", "Evaluator", UserRole.OPERATIONAL_EVALUATOR, "Operations"),
    ("candidate@doxa.local", "Sarah", "Candidate", UserRole.CANDIDATE, None),
)


def seed_database() -> tuple[int, int]:
    password = os.environ.get("SEED_PASSWORD", "password123")
    created = 0
    existing = 0

    with Session(engine) as session:
        for email, first_name, last_name, role, department in SEED_USERS:
            user = session.exec(select(User).where(User.email == email)).first()
            if user is not None:
                existing += 1
                continue

            session.add(
                User(
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    role=role,
                    department=department,
                    hashed_password=hash_password(password),
                    is_active=True,
                )
            )
            created += 1

        session.commit()

    return created, existing


if __name__ == "__main__":
    created, existing = seed_database()
    print(f"Seed complete: {created} created, {existing} already existed")
