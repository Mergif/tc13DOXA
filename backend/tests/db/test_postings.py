"""Steps 3-4 in the database: postings, immutable versions, channel plans,
recruiter decisions and the HR workflow. Every test checks that the database
itself refuses an invalid state, whatever code tries to write it."""

from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.models import JobPosting, JobPostingVersion, RecruitmentRequest, RecruitmentRequestStatus
from app.models.enums import JobPostingStatus as S
from app.models.enums import PostingVersionSource, ReviewDecision
from app.models.user import UserRole
from tests.conftest import now


def refused(session, action, match=None):
    """Run ``action`` in a savepoint; the database must refuse it (optionally with ``match`` in the message)."""
    with pytest.raises(IntegrityError) as error:
        with session.begin_nested():
            action()
            session.flush()
    if match:
        assert match in str(error.value.orig), str(error.value.orig)


def set_(session, obj, **values):
    def action():
        for key, value in values.items():
            setattr(obj, key, value)
    return action


# --------------------------------------------------------------------------- #
# Happy path
# --------------------------------------------------------------------------- #
def test_full_workflow_up_to_closed(session, make):
    posting = make.posting(status=S.CLOSED)
    assert posting.status == S.CLOSED
    version = session.get(JobPostingVersion, posting.current_version_id)
    assert version.decision == ReviewDecision.APPROVED and version.ready


def test_hr_refusal_then_new_version_and_resubmission(session, make):
    posting = make.posting(status=S.HR_REFUSED)
    v1 = session.get(JobPostingVersion, posting.current_version_id)
    v2 = make.version(posting, source=PostingVersionSource.AI_REGENERATE, base_version_id=v1.id,
                      instruction="Préciser le salaire")
    make.decide(v2)
    plan = make.decide(make.plan(v2))
    assert posting.status == S.DRAFT and posting.hr_comment  # back to the recruiter, HR comment kept
    posting.channel_plan_id, posting.status, posting.submitted_at = plan.id, S.PENDING_HR, now()
    session.flush()
    assert (v2.version_no, posting.status) == (2, S.PENDING_HR)


def test_switching_version_while_hr_refused_needs_draft(session, make):
    posting = make.posting(status=S.HR_REFUSED)
    v2 = make.version(posting, make_current=False)
    refused(session, set_(session, posting, current_version_id=v2.id, channel_plan_id=None), "ck_job_postings_submitted")


def test_hr_refusal_then_new_plan_for_same_version(session, make):
    posting = make.posting(status=S.HR_REFUSED)
    version = session.get(JobPostingVersion, posting.current_version_id)
    plan2 = make.decide(make.plan(version))
    posting.channel_plan_id, posting.status = plan2.id, S.PENDING_HR
    session.flush()


# --------------------------------------------------------------------------- #
# Posting header
# --------------------------------------------------------------------------- #
def test_posting_for_pending_request_refused(session, make):
    request = make.approved_request()
    session.execute(update(RecruitmentRequest).where(RecruitmentRequest.id == request.id).values(
        status=RecruitmentRequestStatus.PENDING))
    refused(session, lambda: make.draft_posting(request), "APPROVED recruitment request")


def test_posting_must_start_as_draft(session, make):
    refused(session, lambda: make.draft_posting(status=S.PUBLISHED), "created as DRAFT")


def test_second_active_posting_for_same_request_refused(session, make):
    posting = make.draft_posting()
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    refused(session, lambda: make.draft_posting(request), "ux_job_postings_one_active")


def test_new_posting_allowed_after_cancellation(session, make):
    posting = make.posting(status=S.CANCELLED)
    make.draft_posting(session.get(RecruitmentRequest, posting.recruitment_request_id))


def test_posting_request_cannot_change(session, make):
    posting = make.draft_posting()
    other = make.approved_request()
    refused(session, set_(session, posting, recruitment_request_id=other.id), "cannot change")


def test_posting_must_require_cv(session, make):
    refused(session, lambda: make.draft_posting(required_document_types=["COVER_LETTER"]), "required_docs")


def test_rubric_needs_author(session, make):
    posting = make.draft_posting()
    refused(session, set_(session, posting, evaluation_rubric=[{"criterion": "SQL", "weight": 50}]), "rubric_author")


def test_current_version_of_another_posting_refused(session, make):
    posting = make.draft_posting()
    foreign = make.version()
    refused(session, set_(session, posting, current_version_id=foreign.id), "fk_job_postings_current_version")


def test_channel_plan_of_another_version_refused(session, make):
    posting = make.draft_posting()
    make.decide(make.version(posting))
    foreign_plan = make.plan()
    refused(session, set_(session, posting, channel_plan_id=foreign_plan.id), "fk_job_postings_channel_plan")


# --------------------------------------------------------------------------- #
# Status workflow
# --------------------------------------------------------------------------- #
def test_draft_cannot_jump_to_published(session, make):
    posting = make.draft_posting()
    refused(session, set_(session, posting, status=S.PUBLISHED, published_at=now(), published_by=posting.created_by,
                          application_deadline=now() + timedelta(days=5)))


def test_submit_without_approved_version_refused(session, make):
    posting = make.draft_posting()
    version = make.version(posting)  # still PENDING
    refused(session, lambda: make.plan(version), "APPROVED version")


def test_submit_with_pending_plan_refused(session, make):
    posting = make.draft_posting()
    plan = make.plan(make.decide(make.version(posting)))  # plan still PENDING
    refused(session, set_(session, posting, channel_plan_id=plan.id, status=S.PENDING_HR, submitted_at=now()),
            "must both be APPROVED")


def test_submit_without_plan_refused(session, make):
    posting = make.draft_posting()
    make.decide(make.version(posting))
    refused(session, set_(session, posting, status=S.PENDING_HR, submitted_at=now()), "must both be APPROVED")


def test_hr_refusal_needs_comment(session, make):
    posting = make.posting(status=S.PENDING_HR)
    refused(session, set_(session, posting, status=S.HR_REFUSED, hr_decided_by=posting.created_by, hr_decided_at=now()),
            "hr_refusal_comment")


def test_hr_decision_needs_author(session, make):
    posting = make.posting(status=S.PENDING_HR)
    refused(session, set_(session, posting, status=S.HR_APPROVED), "hr_decided")


def test_publish_before_hr_approval_refused(session, make):
    posting = make.posting(status=S.PENDING_HR)
    refused(session, set_(session, posting, status=S.PUBLISHED, published_at=now(), published_by=posting.created_by,
                          application_deadline=now() + timedelta(days=5), hr_decided_by=posting.created_by,
                          hr_decided_at=now()),
            "cannot go from PENDING_HR to PUBLISHED")


def test_publish_with_past_deadline_refused(session, make):
    refused(session, lambda: make.posting(application_deadline=now() - timedelta(days=1)))


def test_publish_needs_deadline(session, make):
    posting = make.posting(status=S.HR_APPROVED)
    refused(session, set_(session, posting, status=S.PUBLISHED, published_at=now(), published_by=posting.created_by),
            "deadline")


def test_closed_posting_cannot_reopen(session, make):
    posting = make.posting(status=S.CLOSED)
    refused(session, set_(session, posting, status=S.PUBLISHED), "cannot go from CLOSED")


def test_version_frozen_while_with_hr(session, make):
    posting = make.posting(status=S.PENDING_HR)
    refused(session, lambda: make.version(posting), "DRAFT or HR_REFUSED")


def test_pointer_change_while_with_hr_refused(session, make):
    posting = make.posting(status=S.HR_APPROVED)
    refused(session, set_(session, posting, channel_plan_id=None), "frozen once submitted")


# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #
def test_version_numbers_are_unique_per_posting(session, make):
    v1 = make.version()
    posting = session.get(JobPosting, v1.posting_id)
    refused(session, lambda: make.version(posting, version_no=1), "uq_job_posting_versions_posting_id_version_no")


def test_version_content_cannot_be_overwritten(session, make):
    version = make.version()
    refused(session, set_(session, version, content={**version.content, "title": "Changed"}),
            "cannot be modified")


def test_version_title_cannot_be_overwritten(session, make):
    version = make.version()
    refused(session, set_(session, version, title="Changed"), "cannot be modified")


def test_approve_not_ready_version_refused(session, make):
    version = make.version(ready=False)
    refused(session, lambda: make.decide(version), "approve_only_ready")


def test_ready_must_match_missing(session, make):
    refused(session, lambda: make.version(ready=True, missing=["no location"]), "ready_matches_missing")


def test_refuse_not_ready_version_allowed(session, make):
    version = make.version(ready=False)
    make.decide(version, ReviewDecision.REFUSED, decision_comment="Ton trop familier")


def test_decision_is_final(session, make):
    version = make.decide(make.version())
    refused(session, lambda: make.decide(version, ReviewDecision.REFUSED), "already APPROVED")


def test_only_current_version_can_be_decided(session, make):
    v1 = make.version()
    v2 = make.version(session.get(JobPosting, v1.posting_id))
    refused(session, lambda: make.decide(v1), "Only the current version")
    make.decide(v2)


def test_new_version_cannot_start_approved(session, make):
    refused(session, lambda: make.version(decision=ReviewDecision.APPROVED, decided_by=make.user(UserRole.RECRUITER).id,
                                          decided_at=now()), "starts PENDING")


def test_regenerate_needs_instruction_and_base(session, make):
    v1 = make.version()
    posting = session.get(JobPosting, v1.posting_id)
    refused(session, lambda: make.version(posting, source=PostingVersionSource.AI_REGENERATE, base_version_id=v1.id),
            "regenerate")
    refused(session, lambda: make.version(posting, source=PostingVersionSource.AI_REGENERATE, instruction="Plus court"),
            "regenerate")


def test_base_version_of_another_posting_refused(session, make):
    foreign = make.version()
    refused(session, lambda: make.version(source=PostingVersionSource.MANUAL_EDIT, base_version_id=foreign.id),
            "fk_job_posting_versions_base_same_posting")


def test_language_must_be_fr_or_en(session, make):
    refused(session, lambda: make.version(language="de"), "language")


# --------------------------------------------------------------------------- #
# Channel plans
# --------------------------------------------------------------------------- #
def test_recruiter_can_select_and_edit_caption(session, make):
    plan = make.plan()
    channels = [dict(c) for c in plan.channels]
    channels[0]["final_caption"] = "Edited by the recruiter"
    channels[1]["selected"] = True
    plan.channels = channels
    session.flush()
    assert plan.channels[0]["ai_caption"] == "AI caption for linkedin"


def test_ai_caption_cannot_be_changed(session, make):
    plan = make.plan()
    channels = [dict(c) for c in plan.channels]
    channels[0]["ai_caption"] = "Rewritten"
    refused(session, set_(session, plan, channels=channels), "AI recommendations and captions cannot be modified")


def test_ai_recommendation_cannot_be_changed(session, make):
    plan = make.plan()
    channels = [dict(c) for c in plan.channels]
    channels[1]["recommended"] = False
    refused(session, set_(session, plan, channels=channels), "AI recommendations")


def test_channel_cannot_be_removed_or_added(session, make):
    plan = make.plan()
    refused(session, set_(session, plan, channels=plan.channels[:1]), "AI recommendations")
    refused(session, set_(session, plan, channels=[*plan.channels, make.channel("indeed")]), "AI recommendations")


def test_strategy_note_cannot_be_changed(session, make):
    plan = make.plan()
    refused(session, set_(session, plan, strategy_note="Mine"), "AI part")


def test_approved_plan_needs_a_selected_channel(session, make):
    plan = make.plan(channels=[make.channel("linkedin", selected=False)])
    refused(session, lambda: make.decide(plan), "approved_has_selection")


def test_selection_frozen_after_approval(session, make):
    plan = make.decide(make.plan())
    channels = [dict(c) for c in plan.channels]
    channels[0]["final_caption"] = "Late edit"
    refused(session, set_(session, plan, channels=channels), "frozen once the plan is APPROVED")


def test_publication_record_allowed_after_approval(session, make):
    posting = make.posting()
    from app.models import ChannelPlan

    plan = session.get(ChannelPlan, posting.channel_plan_id)
    channels = [dict(c) for c in plan.channels]
    channels[0]["published_at"] = now().isoformat()
    channels[0]["external_url"] = "https://www.linkedin.com/jobs/view/1"
    plan.channels = channels
    session.flush()


def test_plan_of_old_version_cannot_be_approved(session, make):
    posting = make.draft_posting()
    v1 = make.decide(make.version(posting))
    plan = make.plan(v1)
    make.version(posting)  # v2 becomes current
    refused(session, lambda: make.decide(plan), "current version")
