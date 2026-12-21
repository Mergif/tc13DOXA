"""Données de test (DEV uniquement), écrites dans la base du .env.
Lancer depuis backend/ :  python -m scripts.seed_demo"""
from sqlmodel import Session, select

from app.core.security import hash_password
from app.database.init_db import init_db
from app.database.session import engine
from app.models.job_profile import JobProfile
from app.models.user import User, UserRole

init_db()
with Session(engine) as session:
    for email, role in (("recruiter@example.com", UserRole.RECRUITER),
                        ("candidate@example.com", UserRole.CANDIDATE)):
        if not session.exec(select(User).where(User.email == email)).first():
            session.add(User(email=email, first_name="Demo", last_name=role.value,
                             role=role, hashed_password=hash_password("Demo1234!")))
    job = session.exec(select(JobProfile).where(JobProfile.title == "Demo job")).first()
    if job is None:
        job = JobProfile(title="Demo job")
        session.add(job)
    session.commit()
    print("job_profile_id =", job.id)
