"""Demo data for the frontend and AI teams.

    python -m app.database.seed_demo             # users, requests, candidates, notifications
    python -m app.database.seed_demo --with-ai   # + the Data Analyst posting written by the AI service,
                                                 #   published, with applications at every stage

Safe to run several times: it only adds what is missing and never deletes.
It writes to the database of DATABASE_URL in .env.

The posting text and channel captions are NOT invented here: with --with-ai they are
produced by the real AI service through the normal backend services, exactly as if a
recruiter clicked the buttons. Without --with-ai, no posting is created, and steps 5-9
(applications, screening, interviews, evaluations) cannot be seeded, because candidates
can only apply to a published posting.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, func, select

from app.core.security import hash_password
from app.integrations import object_storage
from app.integrations.ai_client import AIClient, AIServiceError
from app.integrations.ai_schemas import AssessorProfileIn, JobRequest, Terms, Unavailability
from app.models import (
    Application,
    ApplicationStatusHistory,
    CandidateDocument,
    CandidateProfile,
    ChannelPlan,
    Evaluation,
    Interview,
    JobPosting,
    JobPostingVersion,
    Notification,
    RecruitmentRequest,
    ScreeningReview,
)
from app.models.enums import (
    ApplicationStatus as AS,
    DocumentType,
    EducationLevel,
    EvaluationRecommendation,
    EvaluationStatus,
    HiringDecision,
    InterviewMode,
    InterviewStatus,
    InterviewType,
    JobPostingStatus as PS,
    NotificationType as NT,
    RequestReason,
    ReviewDecision,
    ScreeningResult,
)
from app.models.recruitment import RecruitmentRequestStatus as RS
from app.models.user import User, UserRole
from app.services import assessor_proposals, channel_plans, posting_workflow, postings
from app.services.errors import ServiceError

DEFAULT_PASSWORD = "password123"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Users
# --------------------------------------------------------------------------- #
STAFF = {
    # key: (email, first, last, role, department)
    "manager": ("manager@doxa.local", "Nassim", "Manager", UserRole.MANAGER, "Finance"),
    "manager_it": ("karim.haddad@doxa.local", "Karim", "Haddad", UserRole.MANAGER, "IT"),
    "recruiter": ("recruiter@doxa.local", "Inès", "Recruiter", UserRole.RECRUITER, "Human Resources"),
    "hrd": ("hr.director@doxa.local", "Samira", "Director", UserRole.HR_DIRECTOR, "Human Resources"),
    "coordinator": ("coordinator@doxa.local", "Internal", "Evaluator", UserRole.INTERNAL_EVALUATOR, "Human Resources"),
    "operational": ("operational@doxa.local", "Mehdi", "Evaluator", UserRole.OPERATIONAL_EVALUATOR, "Operations"),
    "operational2": ("lina.benali@doxa.local", "Lina", "Benali", UserRole.OPERATIONAL_EVALUATOR, "Finance"),
    "operational3": ("yacine.ferhat@doxa.local", "Yacine", "Ferhat", UserRole.OPERATIONAL_EVALUATOR, "IT"),
    "operational4": ("amel.zerrouki@doxa.local", "Amel", "Zerrouki", UserRole.OPERATIONAL_EVALUATOR, "Finance"),
    "operational5": ("riad.belkacem@doxa.local", "Riad", "Belkacem", UserRole.OPERATIONAL_EVALUATOR, "Sales"),
    "operational6": ("sofia.meziane@doxa.local", "Sofia", "Meziane", UserRole.OPERATIONAL_EVALUATOR,
                     "Human Resources"),
    "operational7": ("walid.cherif@doxa.local", "Walid", "Cherif", UserRole.OPERATIONAL_EVALUATOR, "IT"),
    "operational8": ("nadia.kaci@doxa.local", "Nadia", "Kaci", UserRole.OPERATIONAL_EVALUATOR, "Marketing"),
}

# What each operational evaluator can assess (kept by the AI service, used to suggest evaluators).
# unavailable: (days from now, length in days, reason)
ASSESSOR_PROFILES = {
    "operational": (["Power BI", "Excel", "Reporting", "Gestion des stocks"], ["français", "arabe"],
                    "Responsable des opérations, tableaux de bord de suivi logistique.", []),
    "operational2": (["Analyse financière", "Contrôle de gestion", "Excel", "Budget"], ["français", "anglais"],
                     "Contrôleuse de gestion, explique les écarts aux managers.", [(1, 3, "congé")]),
    "operational3": (["SQL", "Python", "Modélisation de données", "PostgreSQL"], ["français", "anglais"],
                     "Lead data engineer, entretiens techniques data.", []),
    "operational4": (["Audit", "Comptabilité", "IFRS"], ["français"], "Auditrice interne.", []),
    "operational5": (["Négociation commerciale", "Prospection", "CRM"], ["français", "arabe"],
                     "Directeur commercial régional.", [(2, 1, "salon professionnel")]),
    "operational6": (["Communication", "Savoir-être", "Entretien comportemental"], ["français", "anglais", "arabe"],
                     "Chargée de développement RH, évalue la communication et le savoir-être.", []),
    "operational7": (["Power BI", "SQL", "DAX", "Data visualisation"], ["français", "anglais"],
                     "Développeur BI senior.", [(0, 2, "formation")]),
    "operational8": (["Marketing digital", "Communication", "Réseaux sociaux"], ["français", "anglais"],
                     "Responsable marketing.", []),
}

CANDIDATES = [
    # key, email, first, last, location, headline, years, education, skills, CV text
    ("sarah", "candidate@doxa.local", "Sarah", "Candidate", "Algiers", "Junior data analyst", 2,
     EducationLevel.MASTER, ["SQL", "Excel", "Power BI", "Python"],
     "Sarah Candidate - Junior data analyst. Master in statistics (USTHB, 2024). "
     "2 years at a retail company: monthly sales dashboards in Power BI, SQL queries on PostgreSQL, "
     "Excel models for stock forecasting. Languages: French, English, Arabic."),
    ("amine", "amine.khelifi@example.com", "Amine", "Khelifi", "Oran", "Business intelligence developer", 4,
     EducationLevel.MASTER, ["SQL", "Power BI", "DAX", "SSIS"],
     "Amine Khelifi - BI developer. 4 years in banking: data warehouse on SQL Server, ETL with SSIS, "
     "Power BI reports for risk and finance teams. Master in computer science (Oran 1)."),
    ("yasmine", "yasmine.saadi@example.com", "Yasmine", "Saadi", "Algiers", "Financial analyst", 3,
     EducationLevel.MASTER, ["Excel", "Financial modelling", "SQL"],
     "Yasmine Saadi - Financial analyst. 3 years in an audit firm: budget follow-up, variance analysis, "
     "advanced Excel, basic SQL. Master in finance (ESC Algiers)."),
    ("karim", "karim.bouzid@example.com", "Karim", "Bouzid", "Constantine", "Sales assistant", 1,
     EducationLevel.BACHELOR, ["Customer relations", "Excel"],
     "Karim Bouzid - Sales assistant. 1 year in retail sales, customer follow-up, Excel lists. "
     "Bachelor in commerce."),
    ("lydia", "lydia.mansouri@example.com", "Lydia", "Mansouri", "Algiers", "Data analyst", 3,
     EducationLevel.MASTER, ["SQL", "Python", "Power BI", "Statistics"],
     "Lydia Mansouri - Data analyst. 3 years in telecom: churn analysis in Python, SQL on Oracle, "
     "Power BI dashboards for the marketing team. Master in applied mathematics."),
    ("nour", "nour.hamidi@example.com", "Nour", "Hamidi", "Algiers", "Senior data analyst", 6,
     EducationLevel.MASTER, ["SQL", "Power BI", "Python", "Data modelling", "Team lead"],
     "Nour Hamidi - Senior data analyst. 6 years in banking and insurance: led a team of 3 analysts, "
     "finance reporting in Power BI, SQL performance tuning, Python automation. Master in statistics."),
]


def _user(session: Session, email: str, first: str, last: str, role: UserRole, department: str | None,
          password_hash: str, report: dict) -> User:
    user = session.exec(select(User).where(User.email == email)).first()
    if user is None:
        user = User(email=email, first_name=first, last_name=last, role=role, department=department,
                    hashed_password=password_hash, is_active=True)
        session.add(user)
        session.flush()
        report["users"] += 1
    return user


# --------------------------------------------------------------------------- #
# Recruitment requests
# --------------------------------------------------------------------------- #
DATA_ANALYST_JOB_REQUEST = {
    "title": "Data Analyst",
    "reason": "Replacement of an analyst who left the finance team",
    "positions": [{"city": "Algiers", "count": 1}],
    "deadline": "2027-03-01",
    "responsibilities": [
        {"id": "r1", "text": "Build and maintain the monthly finance dashboards in Power BI"},
        {"id": "r2", "text": "Write SQL queries and reports for the finance and risk teams"},
        {"id": "r3", "text": "Check data quality and explain variances to managers"},
    ],
    "requirements": [
        {"id": "q1", "label": "SQL", "category": "skill", "level": "MUST_HAVE",
         "reason": "Daily reporting on the finance database"},
        {"id": "q2", "label": "Power BI", "category": "tool", "level": "MUST_HAVE",
         "reason": "All finance dashboards are in Power BI"},
        {"id": "q3", "label": "Python", "category": "skill", "level": "TEACHABLE",
         "reason": "Used to automate a few reports", "learn_time": "a few weeks"},
        {"id": "q4", "label": "French and English", "category": "language", "level": "MUST_HAVE",
         "reason": "Reports are shared with the head office"},
        {"id": "q5", "label": "Banking experience", "category": "experience", "level": "NICE_TO_HAVE",
         "reason": "Helps understand risk indicators"},
    ],
    "learnable_discussed": True,
    "open_questions": [],
}

SUPPORT_JOB_REQUEST = {
    "title": "Customer Support Agent",
    "reason": "More customer calls since the new online service was launched",
    "positions": [{"city": "Algiers", "count": 2}, {"city": "Oran", "count": 1}],
    "deadline": "2027-02-15",
    "responsibilities": [
        {"id": "r1", "text": "Answer customer calls and emails about the online service"},
        {"id": "r2", "text": "Record every request in the ticketing tool and follow it up"},
    ],
    "requirements": [
        {"id": "q1", "label": "Arabic and French", "category": "language", "level": "MUST_HAVE",
         "reason": "Customers call in both languages"},
        {"id": "q2", "label": "Ticketing tool", "category": "tool", "level": "TEACHABLE",
         "reason": "Internal tool, trained on arrival", "learn_time": "one week"},
        {"id": "q3", "label": "Patience and clear communication", "category": "soft_skill", "level": "MUST_HAVE",
         "reason": "Customers are often upset when they call"},
    ],
    "learnable_discussed": True,
    "open_questions": [],
}

DEVELOPER_JOB_REQUEST = {
    "title": "Full-Stack Developer",
    "reason": "New internal HR platform project",
    "positions": [{"city": "Algiers", "count": 1}],
    "deadline": "2027-04-01",
    "responsibilities": [
        {"id": "r1", "text": "Develop the backend API in Python (FastAPI)"},
        {"id": "r2", "text": "Develop screens in React"},
    ],
    "requirements": [
        {"id": "q1", "label": "Python", "category": "skill", "level": "MUST_HAVE", "reason": "Backend language"},
        {"id": "q2", "label": "React", "category": "skill", "level": "MUST_HAVE", "reason": "Frontend framework"},
        {"id": "q3", "label": "Docker", "category": "tool", "level": "TEACHABLE",
         "reason": "Deployment", "learn_time": "a few weeks"},
    ],
    "learnable_discussed": True,
    "open_questions": ["Is remote work possible?"],
}

# key: (title, manager key, department, reason, positions, description, responsibilities,
#       required_skills, job_request, status, hr_comment)
REQUESTS = {
    "data_analyst": (
        "Data Analyst", "manager", "Finance", RequestReason.REPLACEMENT, 1,
        "Our data analyst left in November; the monthly finance reporting is late.",
        "Monthly finance dashboards in Power BI, SQL reports, data quality checks.",
        [{"name": "SQL", "essential": True}, {"name": "Power BI", "essential": True},
         {"name": "Python", "essential": False}],
        DATA_ANALYST_JOB_REQUEST, RS.APPROVED, "Approved: budget confirmed for 2027.",
    ),
    "support": (
        "Customer Support Agent", "manager", "Customer Service", RequestReason.ACTIVITY_INCREASE, 3,
        "Calls doubled since the online service launch; the team cannot answer in time.",
        "Answer calls and emails, record and follow tickets.",
        [{"name": "Arabic and French", "essential": True}, {"name": "Ticketing tool", "essential": False}],
        SUPPORT_JOB_REQUEST, RS.APPROVED, None,
    ),
    "developer": (
        "Full-Stack Developer", "manager_it", "IT", RequestReason.NEW_POSITION, 1,
        "We need a versatile developer for the new internal HR platform.",
        "Backend in FastAPI, frontend in React, deployment with Docker.",
        [{"name": "Python", "essential": True}, {"name": "React", "essential": True},
         {"name": "Docker", "essential": False}],
        DEVELOPER_JOB_REQUEST, RS.PENDING, None,
    ),
    "sales": (
        "Sales Representative", "manager", "Sales", RequestReason.ACTIVITY_INCREASE, 2,
        "Two sales representatives for the eastern region.",
        "Visit customers, prepare offers, follow up orders.",
        [{"name": "Negotiation", "essential": True}, {"name": "Driving licence", "essential": True}],
        None, RS.NEEDS_CLARIFICATION,
        "Which cities exactly, and is a company car provided? Please also give the expected start date.",
    ),
    "accountant": (
        "Junior Accountant", "manager", "Finance", RequestReason.NEW_POSITION, 1,
        "A junior accountant to help with the closing.",
        "Bookkeeping, supplier invoices, monthly closing support.",
        [{"name": "Accounting", "essential": True}],
        None, RS.REJECTED, "Rejected: the closing workload is covered by the new accounting software in 2027.",
    ),
}

REQUEST_NOTIFICATIONS = {
    RS.APPROVED: (NT.REQUEST_APPROVED, "Recruitment request approved"),
    RS.REJECTED: (NT.REQUEST_REJECTED, "Recruitment request rejected"),
    RS.NEEDS_CLARIFICATION: (NT.REQUEST_CLARIFICATION_NEEDED, "Clarification needed on your request"),
}


def _requests(session: Session, users: dict[str, User], report: dict) -> dict[str, RecruitmentRequest]:
    out = {}
    hrd = users["hrd"]
    for key, (title, mgr, dept, reason, n, desc, resp, skills, job_request, status, comment) in REQUESTS.items():
        manager = users[mgr]
        req = session.exec(select(RecruitmentRequest).where(
            RecruitmentRequest.title == title, RecruitmentRequest.requested_by == manager.id)).first()
        if req is None:
            if job_request is not None:
                JobRequest.model_validate(job_request)  # same check as the API
            reviewed = status != RS.PENDING
            req = RecruitmentRequest(
                title=title, description=desc, reason=reason, responsibilities=resp, required_skills=skills,
                job_request=job_request, department=dept, number_of_positions=n, requested_by=manager.id,
                status=status, hr_comment=comment,
                reviewed_by=hrd.id if reviewed else None, reviewed_at=_now() if reviewed else None,
            )
            session.add(req)
            session.flush()
            report["recruitment_requests"] += 1
            if status == RS.PENDING:
                _notify(session, hrd, NT.REQUEST_SUBMITTED, "New recruitment request",
                        f"{manager.first_name} {manager.last_name} asks to hire: {title}.", report,
                        recruitment_request_id=req.id)
            else:
                ntype, ntitle = REQUEST_NOTIFICATIONS[status]
                _notify(session, manager, ntype, ntitle, f"{title}: {comment or 'approved.'}", report,
                        recruitment_request_id=req.id)
        out[key] = req
    return out


# --------------------------------------------------------------------------- #
# Candidates and documents
# --------------------------------------------------------------------------- #
def text_pdf(text: str) -> bytes:
    """A real (minimal) PDF of the given text: one Helvetica text block per page, Latin-1 accents
    kept (WinAnsiEncoding). Enough for the AI service to read the demo CVs like uploaded ones."""
    def escape(line: str) -> str:
        line = line.encode("cp1252", "replace").decode("cp1252")
        return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lines: list[str] = []
    for paragraph in text.replace("\r", "").split("\n"):
        words, current = paragraph.split(), ""
        for word in words:
            if current and len(current) + 1 + len(word) > 90:
                lines.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        lines.append(current)
    pages = [lines[i:i + 50] for i in range(0, max(len(lines), 1), 50)]

    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for page in pages:
        stream = "BT /F1 10 Tf 14 TL 50 800 Td " + " ".join(f"({escape(line)}) Tj T*" for line in page) + " ET"
        objects.append(f"<< /Length {len(stream.encode('cp1252'))} >>\nstream\n{stream}\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"

    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("cp1252")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _cv_layout(session: Session, candidate: CandidateProfile, text: str) -> str:
    """What a real CV looks like at the top: name, then target role and city, then the content."""
    user = session.get(User, candidate.user_id)
    name = f"{user.first_name} {user.last_name}" if user else ""
    role = f"{candidate.headline} | " if candidate.headline else ""
    return f"{name}\n{role}{candidate.location}, Algérie\n\nPROFIL\n{text}"


def _document(candidate: CandidateProfile, doc_type: DocumentType, filename: str, text: str,
              application_id: uuid.UUID | None = None, session: Session | None = None) -> CandidateDocument:
    """A demo document with a real PDF file in the configured storage (local folder or Neon bucket)."""
    body = text_pdf(_cv_layout(session, candidate, text) if session and doc_type == DocumentType.CV else text)
    key = f"seed/candidates/{candidate.id}/{uuid.uuid4()}-{filename}"
    object_storage.put(key, body, "application/pdf")
    return CandidateDocument(
        candidate_id=candidate.id, document_type=doc_type, application_id=application_id,
        original_filename=filename, storage_key=key,
        mime_type="application/pdf", size_bytes=len(body),
        checksum_sha256=hashlib.sha256(body).hexdigest(), extracted_text=text,
    )


def _store_missing_files(session: Session, report: dict) -> None:
    """Demo documents saved by older versions of this script had no file: write it now."""
    for document in session.exec(select(CandidateDocument).where(CandidateDocument.storage_key.startswith("seed/"))):
        if object_storage.open_stream(document.storage_key) is not None or not document.extracted_text:
            continue
        text = document.extracted_text
        if document.document_type == DocumentType.CV:
            text = _cv_layout(session, session.get(CandidateProfile, document.candidate_id), text)
        body = text_pdf(text)
        object_storage.put(document.storage_key, body, "application/pdf")
        document.size_bytes, document.checksum_sha256 = len(body), hashlib.sha256(body).hexdigest()
        session.add(document)
        report["stored_files"] += 1


def _candidates(session: Session, password_hash: str, report: dict) -> dict[str, tuple[User, CandidateProfile]]:
    out = {}
    for key, email, first, last, city, headline, years, education, skills, cv_text in CANDIDATES:
        user = _user(session, email, first, last, UserRole.CANDIDATE, None, password_hash, report)
        profile = session.exec(select(CandidateProfile).where(CandidateProfile.user_id == user.id)).first()
        if profile is None:
            profile = CandidateProfile(
                user_id=user.id, location=city, headline=headline, years_of_experience=years,
                highest_education_level=education, skills=skills,
                linkedin_url=f"https://www.linkedin.com/in/{first.lower()}-{last.lower()}-demo",
                summary=cv_text.split(". ", 1)[1] if ". " in cv_text else None,
            )
            session.add(profile)
            session.flush()
            report["candidate_profiles"] += 1
        has_cv = session.exec(select(CandidateDocument.id).where(
            CandidateDocument.candidate_id == profile.id, CandidateDocument.document_type == DocumentType.CV)).first()
        if has_cv is None:
            session.add(_document(profile, DocumentType.CV, f"CV_{first}_{last}.pdf", cv_text, session=session))
            session.flush()
            report["candidate_documents"] += 1
        out[key] = (user, profile)
    return out


def _cv_of(session: Session, profile: CandidateProfile) -> CandidateDocument:
    return session.exec(select(CandidateDocument).where(
        CandidateDocument.candidate_id == profile.id, CandidateDocument.document_type == DocumentType.CV,
        CandidateDocument.application_id.is_(None)).order_by(CandidateDocument.uploaded_at.desc())).first()


def _notify(session: Session, recipient: User, ntype: NT, title: str, message: str, report: dict, **link) -> None:
    session.add(Notification(recipient_id=recipient.id, notification_type=ntype, title=title, message=message, **link))
    report["notifications"] += 1


# --------------------------------------------------------------------------- #
# Posting through the real services and the real AI service
# --------------------------------------------------------------------------- #
DATA_ANALYST_TERMS = Terms(contract_type="CDI", salary_range="120 000 - 150 000 DZD / month",
                           work_mode="Hybrid (3 days on site)", start_date="2027-03-01")


def _posting_with_ai(session: Session, ai: AIClient, users: dict[str, User], request: RecruitmentRequest,
                     report: dict) -> JobPosting | None:
    """Walk the Data Analyst posting up to PUBLISHED. Resumes where a previous run stopped.
    Returns None (with a message in the report) when a human has to step in."""
    recruiter, hrd = users["recruiter"], users["hrd"]
    request_id = request.id
    posting = session.exec(select(JobPosting).where(
        JobPosting.recruitment_request_id == request_id,
        JobPosting.status.not_in([PS.CLOSED, PS.CANCELLED]))).first()
    if posting is None:
        posting = postings.create_posting(session, recruiter, request_id,
                                          [DocumentType.CV, DocumentType.COVER_LETTER])
        report["steps"].append("posting created")
    pid = posting.id

    if posting.status in (PS.DRAFT, PS.HR_REFUSED):
        if posting.current_version_id is None:
            postings.generate_draft(session, ai, recruiter, pid, DATA_ANALYST_TERMS)
            report["steps"].append("AI draft saved as version 1")
        posting = session.get(JobPosting, pid)
        version = session.get(JobPostingVersion, posting.current_version_id)
        if version.decision == ReviewDecision.PENDING:
            if not version.ready:
                report["stopped"] = (
                    f"The AI says version {version.version_no} is incomplete: {'; '.join(version.missing)}. "
                    "Fix it in /docs (regenerate or manual edit, as recruiter), then run the seed again.")
                return None
            channel_plans.decide_version(session, recruiter, pid, version.id, ReviewDecision.APPROVED, None)
            report["steps"].append(f"version {version.version_no} approved")
        elif version.decision == ReviewDecision.REFUSED:
            report["stopped"] = "The current version was refused: save a new one in /docs, then run the seed again."
            return None
        vid = version.id
        plan = session.exec(select(ChannelPlan).where(
            ChannelPlan.posting_version_id == vid, ChannelPlan.decision != ReviewDecision.REFUSED)
            .order_by(ChannelPlan.created_at.desc())).first()
        if plan is None:
            plan = channel_plans.generate_plan(session, ai, recruiter, pid, vid, [])
            report["steps"].append("AI channel plan saved")
        if plan.decision == ReviewDecision.PENDING:
            # The recruiter keeps the AI's choice: recommended channels selected, AI captions as final.
            channel_plans.decide_plan(session, recruiter, pid, plan.id, ReviewDecision.APPROVED, None)
            report["steps"].append("channel plan approved")
        posting_workflow.submit_to_hr(session, recruiter, pid, None)
        report["steps"].append("submitted to HR")

    posting = session.get(JobPosting, pid)
    if posting.status == PS.PENDING_HR:
        posting_workflow.hr_decide(session, hrd, pid, True, "Approved, good balance between must-have and teachable skills.")
        report["steps"].append("approved by the HR Director")
    posting = session.get(JobPosting, pid)
    if posting.status == PS.HR_APPROVED:
        posting_workflow.publish(session, recruiter, pid, _now() + timedelta(days=45))
        report["steps"].append("published (deadline in 45 days)")
    manager_id = users["manager"].id  # loaded before the change below (autoflush)
    posting = session.get(JobPosting, pid)
    if posting.evaluation_rubric is None:
        posting.evaluation_rubric = [
            {"criterion": "SQL", "description": "Writes correct queries with joins and aggregations", "weight": 35},
            {"criterion": "Power BI", "description": "Builds a clear dashboard from a dataset", "weight": 35},
            {"criterion": "Communication", "description": "Explains a variance to a non-technical manager", "weight": 30},
        ]
        posting.rubric_prepared_by, posting.rubric_prepared_at = manager_id, _now()
        session.commit()
        report["steps"].append("evaluation rubric prepared by the manager")
    return posting if posting.status == PS.PUBLISHED else None


# --------------------------------------------------------------------------- #
# Applications at every stage (steps 5-9)
# --------------------------------------------------------------------------- #
def _walk(session: Session, app: Application, steps: list[tuple[AS, User | None, str | None]],
          start: datetime, report: dict, every: timedelta = timedelta(days=1)) -> datetime:
    """Write the status history: NULL -> SUBMITTED, then each step, ``every`` apart."""
    previous, at = None, start
    for status, by, comment in [(AS.SUBMITTED, None, None), *steps]:
        session.add(ApplicationStatusHistory(application_id=app.id, from_status=previous, to_status=status,
                                             changed_by=by.id if by else None, comment=comment, changed_at=at))
        report["application_status_history"] += 1
        previous, at = status, at + every
    app.status = previous
    return at


def _applications(session: Session, users: dict[str, User], cands: dict, posting: JobPosting, report: dict) -> bool:
    """False when already seeded (nothing added)."""
    if session.exec(select(func.count()).select_from(Application)
                    .where(Application.job_posting_id == posting.id)).one():
        return False  # already seeded
    rec, mgr, hrd = users["recruiter"], users["manager"], users["hrd"]
    coord, ev1, ev2 = users["coordinator"], users["operational"], users["operational2"]
    criteria = [c["criterion"] for c in posting.evaluation_rubric]
    # Applications are spread over the last 10 days: date the publication before them.
    if posting.published_at > _now() - timedelta(days=12):
        posting.published_at = _now() - timedelta(days=12)

    def apply(key: str, days_ago: float) -> Application:
        user, profile = cands[key]
        app = Application(job_posting_id=posting.id, candidate_id=profile.id, cv_document_id=_cv_of(session, profile).id)
        session.add(app)
        session.flush()
        app.submitted_at = _now() - timedelta(days=days_ago)
        session.add(_document(profile, DocumentType.COVER_LETTER, f"Cover_letter_{user.first_name}.pdf",
                              f"{user.first_name} {user.last_name} - motivation for the Data Analyst position "
                              "in the finance team.", application_id=app.id))
        report["applications"] += 1
        report["candidate_documents"] += 1
        return app

    def screen(app: Application, result: ScreeningResult, score: int | None, comments: str | None, reviewer: User = rec):
        session.add(ScreeningReview(application_id=app.id, reviewer_id=reviewer.id, result=result, score=score,
                                    comments=comments))
        report["screening_reviews"] += 1

    def interview(app: Application, start: datetime, status: InterviewStatus, mode: InterviewMode,
                  itype: InterviewType = InterviewType.INTERVIEW, round_number: int = 1) -> Interview:
        iv = Interview(
            application_id=app.id, round_number=round_number, interview_type=itype, skills_to_assess=criteria,
            interview_mode=mode, scheduled_start=start, scheduled_end=start + timedelta(hours=1), status=status,
            location="Doxa head office, Algiers - meeting room 2" if mode == InterviewMode.IN_PERSON else None,
            meeting_link="https://meet.example.com/doxa-demo" if mode == InterviewMode.VIDEO else None,
            candidate_instructions="Please bring a copy of your diploma.", scheduled_by=coord.id,
        )
        session.add(iv)
        session.flush()
        report["interviews"] += 1
        return iv

    def evaluation(iv: Interview, evaluator: User, scores: list[int] | None = None,
                   recommendation: EvaluationRecommendation | None = None, comments: str | None = None):
        submitted = scores is not None
        session.add(Evaluation(
            interview_id=iv.id, evaluator_id=evaluator.id, assigned_by=coord.id,
            status=EvaluationStatus.SUBMITTED if submitted else EvaluationStatus.PENDING,
            overall_score=round(sum(s * c["weight"] for s, c in zip(scores, posting.evaluation_rubric)) / 5)
            if submitted else None,
            criteria_scores=[{"criterion": c, "score": s} for c, s in zip(criteria, scores)] if submitted else None,
            recommendation=recommendation, comments=comments,
            submitted_at=iv.scheduled_end + timedelta(hours=2) if submitted else None,
        ))
        report["evaluations"] += 1

    # 1. Amine: just applied
    amine = apply("amine", 0.5)
    _walk(session, amine, [], amine.submitted_at, report)
    _notify(session, rec, NT.APPLICATION_RECEIVED, "New application",
            "Amine Khelifi applied to Data Analyst.", report, application_id=amine.id)

    # 2. Yasmine: the recruiter is reviewing it
    yasmine = apply("yasmine", 3)
    _walk(session, yasmine, [(AS.UNDER_REVIEW, rec, None)], yasmine.submitted_at, report)

    # 3. Karim: rejected at screening, with the reason (spec step 6)
    karim = apply("karim", 8)
    screen(karim, ScreeningResult.REJECT, 30, "No SQL or Power BI experience; profile is closer to sales.")
    _walk(session, karim, [(AS.UNDER_REVIEW, rec, None),
                           (AS.REJECTED, rec, "No SQL or Power BI experience")], karim.submitted_at, report)
    _notify(session, cands["karim"][0], NT.APPLICATION_STATUS_CHANGED, "Your application",
            "Thank you for your application to Data Analyst. We will not continue with it.", report,
            application_id=karim.id)

    # 4. Lydia: shortlisted, waiting for the internal evaluator to schedule an interview
    lydia = apply("lydia", 7)
    lydia.sent_to_evaluator_at = _now()
    screen(lydia, ScreeningResult.SHORTLIST, 80, "Strong SQL and Power BI; Python already known.")
    _walk(session, lydia, [(AS.UNDER_REVIEW, rec, None), (AS.SHORTLISTED, rec, "Matches all must-have skills")],
          lydia.submitted_at, report)

    # 5. Sarah (the demo candidate login): interview in 3 days, to confirm; evaluator assigned
    sarah = apply("sarah", 6)
    sarah.sent_to_evaluator_at = _now()
    screen(sarah, ScreeningResult.SHORTLIST, 72, "Good Power BI; SQL to check in the interview.")
    _walk(session, sarah, [(AS.UNDER_REVIEW, rec, None), (AS.SHORTLISTED, rec, None),
                           (AS.INTERVIEW_SCHEDULED, coord, None)], sarah.submitted_at, report)
    start = (_now() + timedelta(days=3)).replace(hour=9, minute=0, second=0, microsecond=0)
    iv = interview(sarah, start, InterviewStatus.SCHEDULED, InterviewMode.VIDEO)
    evaluation(iv, ev1)
    _notify(session, cands["sarah"][0], NT.INTERVIEW_SCHEDULED, "Interview invitation",
            f"Interview for Data Analyst on {start:%d/%m/%Y at %H:%M} (UTC), by video. Please confirm the time slot.",
            report, interview_id=iv.id)
    _notify(session, ev1, NT.EVALUATION_ASSIGNED, "New evaluation assigned",
            "You evaluate Sarah Candidate for Data Analyst.", report, interview_id=iv.id)

    # 6. Nour: interviewed, two evaluations, summary sent to HR, manager agrees; HR has to record the decision
    nour = apply("nour", 10)
    nour.sent_to_evaluator_at = _now()
    screen(nour, ScreeningResult.SHORTLIST, 90, "6 years of finance reporting in banking; team lead experience.")
    screen(nour, ScreeningResult.SHORTLIST, 85, "Agree, strong profile.", reviewer=mgr)  # manager's input (advisory)
    start = (_now() - timedelta(days=4)).replace(hour=10, minute=0, second=0, microsecond=0)
    iv = interview(nour, start, InterviewStatus.COMPLETED, InterviewMode.IN_PERSON)
    evaluation(iv, ev1, [5, 4, 4], EvaluationRecommendation.STRONG_HIRE,
               "Very fast on the SQL exercise; clear dashboard.")
    evaluation(iv, ev2, [4, 4, 3], EvaluationRecommendation.HIRE,
               "Solid technically; explanations a bit long for managers.")
    evaluation(iv, users["operational3"], [5, 3, 4], EvaluationRecommendation.HIRE,
               "Excellent SQL; Power BI less advanced than the CV suggests.")
    nour.recruiter_summary = (
        "Best candidate so far: both evaluators recommend hiring (strong hire / hire). "
        "Strengths: SQL, Power BI, banking context. Point to check: communication with non-technical managers.")
    nour.manager_decision, nour.manager_decision_by, nour.manager_decision_at = HiringDecision.SELECT, mgr.id, _now()
    nour.manager_comment = "I agree, Nour fits the team."
    _walk(session, nour, [(AS.UNDER_REVIEW, rec, None), (AS.SHORTLISTED, rec, None),
                          (AS.INTERVIEW_SCHEDULED, coord, None), (AS.INTERVIEW_COMPLETED, coord, None),
                          (AS.PENDING_DECISION, rec, "Summary sent to HR")], nour.submitted_at, report,
          every=timedelta(days=1.5))
    for who in (hrd, mgr):
        _notify(session, who, NT.APPLICATIONS_FORWARDED_TO_HR, "Candidate ready for decision",
                "Nour Hamidi (Data Analyst): evaluations and summary are ready.", report, application_id=nour.id)
    _notify(session, hrd, NT.MANAGER_DECISION_RECORDED, "Manager's position recorded",
            "The manager selects Nour Hamidi for Data Analyst. Your final decision is needed.", report,
            application_id=nour.id)
    session.commit()
    return True


def _assessor_profiles_and_proposals(session: Session, ai: AIClient, user_ids: dict, posting_id: uuid.UUID,
                                     report: dict) -> None:
    """Profiles of the operational evaluators (AI service) and AI interview proposals for Lydia (shortlisted).
    Best effort: the rest of the demo does not depend on it."""
    now = _now().replace(minute=0, second=0, microsecond=0)
    for key, (skills, languages, description, off) in ASSESSOR_PROFILES.items():
        unavailable = [Unavailability(start=now + timedelta(days=d), end=now + timedelta(days=d + n), reason=r)
                       for d, n, r in off]
        try:
            ai.put_assessor_profile(str(user_ids[key]), AssessorProfileIn(
                skills=skills, languages=languages, description=description, unavailable=unavailable),
                updated_by=str(user_ids["coordinator"]))
            report["assessor_profiles"] += 1
        except AIServiceError as exc:
            report["steps"].append(f"evaluator profiles skipped ({exc.detail})")
            return
    lydia = session.exec(select(Application).where(Application.job_posting_id == posting_id,
                                                   Application.status == AS.SHORTLISTED)).first()
    if lydia is None:
        return
    try:
        data = assessor_proposals.generate(session, ai, lydia.id, user_ids["coordinator"])
        session.commit()
        report["steps"].append(f"{len(data['options'])} AI interview proposals for the shortlisted candidate")
    except (AIServiceError, ServiceError) as exc:
        session.rollback()
        report["steps"].append(f"AI interview proposals skipped ({getattr(exc, 'detail', exc)})")


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def seed_demo(session: Session, ai: AIClient | None = None, password: str = DEFAULT_PASSWORD) -> dict:
    report: dict = {k: 0 for k in (
        "users", "recruitment_requests", "candidate_profiles", "candidate_documents", "notifications",
        "applications", "application_status_history", "screening_reviews", "interviews", "evaluations",
        "stored_files", "assessor_profiles")}
    report["steps"], report["stopped"] = [], None
    password_hash = hash_password(password)

    users = {key: _user(session, *values, password_hash, report) for key, values in STAFF.items()}
    requests = _requests(session, users, report)
    cands = _candidates(session, password_hash, report)
    _store_missing_files(session, report)
    session.commit()
    user_ids = {k: u.id for k, u in users.items()}

    if ai is None:
        return report
    try:
        posting = _posting_with_ai(session, ai, users, requests["data_analyst"], report)
    except (AIServiceError, ServiceError) as exc:
        session.rollback()
        report["stopped"] = f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}"
        return report
    if posting is not None:
        users = {k: session.get(User, i) for k, i in user_ids.items()}
        cands = {k: (session.get(User, u.id), session.get(CandidateProfile, p.id)) for k, (u, p) in cands.items()}
        posting_id = posting.id
        if _applications(session, users, cands, posting, report):
            _assessor_profiles_and_proposals(session, ai, user_ids, posting_id, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Fill the database with demo data (only adds, never deletes).")
    parser.add_argument("--with-ai", action="store_true",
                        help="also create the Data Analyst posting with the AI service (needs it running with its LLM key)")
    args = parser.parse_args()

    from app.core.config import settings
    from app.database.session import engine
    from app.integrations.ai_client import get_ai_client

    print(f"Database: {engine.url.database} on {engine.url.host or engine.url.query.get('host', 'localhost')}")
    if args.with_ai:
        print(f"AI service: {settings.AI_SERVICE_URL} (this can take a few minutes)")
    with Session(engine) as session:
        report = seed_demo(session, get_ai_client() if args.with_ai else None,
                           os.environ.get("SEED_PASSWORD", DEFAULT_PASSWORD))

    steps, stopped = report.pop("steps"), report.pop("stopped")
    for step in steps:
        print(f"  posting: {step}")
    print("Added:", ", ".join(f"{k} {v}" for k, v in report.items() if v) or "nothing (already seeded)")
    if stopped:
        print(f"Stopped: {stopped}")
        return 1
    if not args.with_ai:
        print("No posting created. Run again with --with-ai once the AI service runs with its LLM key "
              "to add the published posting and applications at every stage.")
    print("Log in with any seeded email and the password 'password123' (or SEED_PASSWORD if you set it).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
