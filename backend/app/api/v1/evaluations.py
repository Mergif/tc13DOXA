from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.api.v1.applications import get_application
from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.models.application import ApplicationStatus, ApplicationStatusHistory
from app.models.condidate import Candidate
from app.models.evaluation import (
    Evaluation,
    EvaluationCriterion,
    EvaluationForm,
    FinalDecision,
    FinalDecisionValue,
)
from app.models.interview import (
    Evaluator,
    Interview,
    InterviewEvaluator,
    InterviewStatus,
)
from app.models.user import Permission, User, UserRole, utcnow
from app.schemas.evaluation import (
    DecisionManagerAssignment,
    DecisionVoteCreate,
    EvaluationCreate,
    EvaluationFormCreate,
    EvaluationFormRead,
    EvaluationRead,
    EvaluationSummaryRead,
    FinalDecisionRead,
)
from app.services.notifications import notify_users

router = APIRouter(tags=["evaluations"])

FormManager = Annotated[User, Depends(require_permission(Permission.EVALUATION_COORDINATE))]
EvaluatorUser = Annotated[User, Depends(require_permission(Permission.EVALUATION_SUBMIT))]
EvaluationViewer = Annotated[User, Depends(require_permission(Permission.EVALUATION_VIEW_ALL))]


def _read_form(session: Session, form: EvaluationForm) -> EvaluationFormRead:
    criteria = session.exec(
        select(EvaluationCriterion)
        .where(EvaluationCriterion.form_id == form.id)
        .order_by(EvaluationCriterion.position)
    ).all()
    return EvaluationFormRead(
        id=form.id,
        name=form.name,
        stage=form.stage,
        is_active=form.is_active,
        criteria=criteria,
    )


def _all_interviews_evaluated(session: Session, application_id: UUID) -> bool:
    interviews = session.exec(
        select(Interview).where(Interview.application_id == application_id)
    ).all()
    if not interviews:
        return False
    for interview in interviews:
        if interview.status in (InterviewStatus.PROPOSED, InterviewStatus.SCHEDULED):
            return False
        if interview.status != InterviewStatus.COMPLETED:
            continue
        assigned = set(session.exec(
            select(InterviewEvaluator.evaluator_id)
            .where(InterviewEvaluator.interview_id == interview.id)
        ).all())
        evaluated = set(session.exec(
            select(Evaluation.evaluator_id)
            .where(Evaluation.interview_id == interview.id)
        ).all())
        if not assigned or not assigned.issubset(evaluated):
            return False
    return bool(session.exec(
        select(Evaluation.id).where(Evaluation.application_id == application_id)
    ).first())


@router.post(
    "/evaluation-forms",
    response_model=EvaluationFormRead,
    status_code=status.HTTP_201_CREATED,
)
def create_evaluation_form(data: EvaluationFormCreate, session: SessionDep, user: FormManager):
    if session.exec(select(EvaluationForm).where(EvaluationForm.stage == data.stage)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An evaluation form already exists for this stage")
    form = EvaluationForm(name=data.name, stage=data.stage, created_by=user.id)
    session.add(form)
    session.flush()
    session.add_all([
        EvaluationCriterion(
            form_id=form.id,
            name=criterion.name,
            description=criterion.description,
            max_score=criterion.max_score,
            is_required=criterion.is_required,
            position=index,
        )
        for index, criterion in enumerate(data.criteria)
    ])
    session.commit()
    session.refresh(form)
    return _read_form(session, form)


@router.get("/evaluation-forms", response_model=list[EvaluationFormRead])
def list_evaluation_forms(session: SessionDep, user: CurrentUser):
    if user.role not in (
        UserRole.OPERATIONAL_EVALUATOR,
        UserRole.HR_EVALUATOR,
        UserRole.RECRUITER,
        UserRole.HR_DIRECTOR,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not enough permissions")
    forms = session.exec(
        select(EvaluationForm).where(EvaluationForm.is_active).order_by(EvaluationForm.stage)
    ).all()
    return [_read_form(session, form) for form in forms]


@router.post(
    "/evaluations",
    response_model=EvaluationRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_evaluation(data: EvaluationCreate, session: SessionDep, user: EvaluatorUser):
    interview = session.get(Interview, data.interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if interview.status != InterviewStatus.COMPLETED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Interview must be completed before evaluation")
    evaluator = session.exec(
        select(Evaluator).where(Evaluator.user_id == user.id)
    ).first()
    if evaluator is None or evaluator.id not in session.exec(
        select(InterviewEvaluator.evaluator_id)
        .where(InterviewEvaluator.interview_id == interview.id)
    ).all():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Evaluator is not assigned to this interview")
    if session.exec(
        select(Evaluation).where(
            Evaluation.interview_id == interview.id,
            Evaluation.evaluator_id == evaluator.id,
        )
    ).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Evaluation already submitted")
    form = session.get(EvaluationForm, data.form_id)
    if form is None or not form.is_active or form.stage != interview.stage:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Evaluation form does not match the interview stage")

    criteria = session.exec(
        select(EvaluationCriterion).where(EvaluationCriterion.form_id == form.id)
    ).all()
    by_id = {criterion.id: criterion for criterion in criteria}
    scores = {score.criterion_id: score for score in data.criteria}
    if len(scores) != len(data.criteria):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Duplicate criterion scores are not allowed")
    if not set(scores).issubset(by_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown evaluation criterion")
    required_ids = {criterion.id for criterion in criteria if criterion.is_required}
    if not required_ids.issubset(scores):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "All required criteria must be scored")
    for criterion_id, score in scores.items():
        if score.score > by_id[criterion_id].max_score:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Score exceeds maximum for {by_id[criterion_id].name}",
            )

    normalized = [
        {
            "criterion_id": str(criterion_id),
            "name": by_id[criterion_id].name,
            "score": score.score,
            "max_score": by_id[criterion_id].max_score,
            "comment": score.comment,
        }
        for criterion_id, score in scores.items()
    ]
    overall_score = round(
        sum(item["score"] / item["max_score"] for item in normalized)
        / len(normalized)
        * 100,
        2,
    )
    evaluation = Evaluation(
        application_id=interview.application_id,
        interview_id=interview.id,
        evaluator_id=evaluator.id,
        form_id=form.id,
        criteria=normalized,
        overall_score=overall_score,
        recommendation=data.recommendation,
        comments=data.comments,
    )
    session.add(evaluation)
    session.flush()
    if _all_interviews_evaluated(session, interview.application_id):
        application = get_application(session, interview.application_id)
        if application.status not in (
            ApplicationStatus.ACCEPTED,
            ApplicationStatus.REJECTED,
            ApplicationStatus.EVALUATION_PENDING,
        ):
            old_status = application.status
            application.status = ApplicationStatus.EVALUATION_PENDING
            session.add(application)
            session.add(ApplicationStatusHistory(
                application_id=application.id,
                old_status=old_status,
                new_status=application.status,
                changed_by=user.id,
                comment="All assigned evaluators submitted their evaluations",
            ))
    session.commit()
    session.refresh(evaluation)
    return evaluation


@router.get(
    "/applications/{application_id}/evaluation-summary",
    response_model=EvaluationSummaryRead,
)
def evaluation_summary(application_id: UUID, session: SessionDep, user: EvaluationViewer):
    get_application(session, application_id)
    evaluations = session.exec(
        select(Evaluation)
        .where(Evaluation.application_id == application_id)
        .order_by(Evaluation.submitted_at)
    ).all()
    scores = [item.overall_score for item in evaluations]
    return EvaluationSummaryRead(
        application_id=application_id,
        evaluation_count=len(evaluations),
        average_score=round(sum(scores) / len(scores), 2) if scores else None,
        evaluations=evaluations,
    )


@router.post(
    "/applications/{application_id}/decision-manager",
    response_model=FinalDecisionRead,
)
def assign_decision_manager(
    application_id: UUID,
    data: DecisionManagerAssignment,
    session: SessionDep,
    user: FormManager,
):
    if user.role != UserRole.HR_DIRECTOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only HR can assign the department head")
    get_application(session, application_id)
    manager = session.get(User, data.manager_id)
    if manager is None or manager.role != UserRole.MANAGER:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "User must be a department head")
    decision = session.exec(
        select(FinalDecision).where(FinalDecision.application_id == application_id)
    ).first()
    if decision is None:
        decision = FinalDecision(application_id=application_id)
    if decision.decision is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Decision is already final")
    if decision.manager_assigned_id != manager.id:
        decision.manager_decision = None
        decision.manager_comment = None
        decision.manager_decided_by = None
        decision.manager_decided_at = None
    decision.manager_assigned_id = manager.id
    session.add(decision)
    notify_users(
        session,
        [manager],
        "Final decision participation assigned",
        "You have been assigned to participate in the final hiring decision.",
        "application",
        application_id,
    )
    session.commit()
    session.refresh(decision)
    return decision


@router.post(
    "/applications/{application_id}/decision",
    response_model=FinalDecisionRead,
)
def submit_decision_vote(
    application_id: UUID,
    data: DecisionVoteCreate,
    session: SessionDep,
    user: CurrentUser,
):
    if user.role not in (UserRole.HR_DIRECTOR, UserRole.MANAGER):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only HR and the assigned department head may decide")
    application = get_application(session, application_id)
    if application.status in (ApplicationStatus.ACCEPTED, ApplicationStatus.REJECTED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Application already has a final status")
    if not _all_interviews_evaluated(session, application_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "All scheduled interviews and evaluations must be complete before a final decision",
        )
    decision = session.exec(
        select(FinalDecision).where(FinalDecision.application_id == application_id)
    ).first()
    if decision is None:
        decision = FinalDecision(application_id=application_id)
    if user.role == UserRole.HR_DIRECTOR:
        decision.hr_decision = data.decision
        decision.hr_comment = data.comment
        decision.hr_decided_by = user.id
        decision.hr_decided_at = utcnow()
    else:
        if decision.manager_assigned_id != user.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not the department head assigned to this application")
        decision.manager_decision = data.decision
        decision.manager_comment = data.comment
        decision.manager_decided_by = user.id
        decision.manager_decided_at = utcnow()

    decision.decision = None
    decision.finalized_at = None
    if (
        decision.hr_decision is not None
        and decision.manager_decision is not None
        and decision.hr_decision == decision.manager_decision
    ):
        decision.decision = decision.hr_decision
        decision.finalized_at = utcnow()
        new_status = (
            ApplicationStatus.ACCEPTED
            if decision.decision == FinalDecisionValue.ACCEPT
            else ApplicationStatus.REJECTED
        )
        session.add(ApplicationStatusHistory(
            application_id=application.id,
            old_status=application.status,
            new_status=new_status,
            changed_by=user.id,
            comment="; ".join(filter(None, (decision.hr_comment, decision.manager_comment))),
        ))
        application.status = new_status
        session.add(application)
        candidate = session.get(Candidate, application.candidate_id)
        candidate_user = session.get(User, candidate.user_id) if candidate is not None else None
        if candidate_user is not None:
            notify_users(
                session,
                [candidate_user],
                "Application decision",
                f"Your application has been {new_status.value}.",
                "application",
                application.id,
            )

    session.add(decision)
    session.commit()
    session.refresh(decision)
    return decision