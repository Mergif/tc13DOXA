// Backend shapes -> the front's existing types (src/types/doxa.ts), so pages keep working.
// Fields the backend does not have get a neutral value (never invented data).
import type {
  AppNotification,
  CandidateApplication,
  CandidateStage,
  InterviewSession,
  RecruitmentRequest,
  RequestStatus,
  RoleId,
  SkillRequirement,
  UserAccount,
} from '../types/doxa';
import type { BApplication, BEvaluator, BInterview, BNotification, BPosting, BRequest, BUser } from './types';

const ROLE: Record<BUser['role'], RoleId> = {
  manager: 'manager',
  recruiter: 'recruiter',
  hr_director: 'drh',
  internal_evaluator: 'internal_evaluator',
  operational_evaluator: 'operational_evaluator',
  candidate: 'candidate',
};

const ROLE_LABEL: Record<RoleId, string> = {
  manager: 'Manager',
  drh: 'HR Director',
  recruiter: 'Recruiter',
  internal_evaluator: 'Interview Coordinator',
  operational_evaluator: 'Operational Evaluator',
  candidate: 'Candidate',
};

export const day = (iso?: string | null) => (iso ? iso.slice(0, 10) : '');
const pad = (n: number) => String(n).padStart(2, '0');
const localDate = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const localTime = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
export const stamp = (iso?: string | null) => {
  if (!iso) return '';
  const d = new Date(iso);
  return `${localDate(d)} ${localTime(d)}`;
};

export function toUser(u: BUser): UserAccount {
  const role = ROLE[u.role];
  const name = `${u.first_name} ${u.last_name}`.trim();
  return {
    id: u.id,
    name,
    initials: `${u.first_name[0] ?? ''}${u.last_name[0] ?? ''}`.toUpperCase(),
    email: u.email,
    role,
    roleLabel: ROLE_LABEL[role],
    department: u.department ?? '',
    title: ROLE_LABEL[role],
    active: u.is_active,
    twoFactorEnabled: false,
    lastLogin: '',
  };
}

const REQUEST_STATUS: Record<BRequest['status'], RequestStatus> = {
  draft: 'draft',
  pending: 'pending_hr',
  needs_clarification: 'clarification_needed',
  approved: 'approved',
  rejected: 'rejected',
};

export function toRequest(r: BRequest, posting?: BPosting, managerName = ''): RecruitmentRequest {
  const job = r.job_request ?? {};
  const skills: SkillRequirement[] = job.requirements?.length
    ? job.requirements.map((q) => ({
        id: q.id,
        name: q.label,
        category: q.level === 'MUST_HAVE' ? 'essential' : 'trainable',
        level: 'Intermediate',
        weight: q.level === 'MUST_HAVE' ? 5 : q.level === 'TEACHABLE' ? 3 : 2,
      }))
    : r.required_skills.map((s, i) => ({
        id: `s${i + 1}`,
        name: s.name,
        category: s.essential ? 'essential' : 'trainable',
        level: 'Intermediate',
        weight: s.essential ? 5 : 3,
      }));
  let status = REQUEST_STATUS[r.status];
  if (status === 'approved' && posting) {
    status = posting.status === 'closed' ? 'completed' : posting.status === 'published' ? 'in_recruitment' : status;
  }
  return {
    id: r.id,
    code: `REQ-${r.id.slice(0, 6).toUpperCase()}`,
    title: r.title || job.title || 'Untitled draft',
    department: r.department ?? '',
    locations: (job.positions ?? []).map((p) => p.city).filter(Boolean),
    headcount: r.number_of_positions ?? (job.positions ?? []).reduce((n, p) => n + (p.count || 0), 0),
    urgency: 'Normal',
    targetStartDate: job.deadline ?? '',
    reason: r.description ?? job.reason ?? '',
    responsibilities: job.responsibilities?.length
      ? job.responsibilities.map((x) => x.text)
      : (r.responsibilities ?? '').split('\n').map((x) => x.replace(/^-\s*/, '').trim()).filter(Boolean),
    minExperienceYears: 0,
    languages: [],
    skills,
    status,
    clarificationNote: r.status === 'needs_clarification' ? r.hr_comment ?? undefined : undefined,
    rejectionNote: r.status === 'rejected' ? r.hr_comment ?? undefined : undefined,
    managerId: r.requested_by,
    managerName,
    createdAt: day(r.created_at),
    updatedAt: day(r.updated_at),
    currentVersion: 1,
    versions: [],
    reasonCode: r.reason,
    evaluationConditions: r.evaluation_conditions ?? undefined,
    hrComment: r.hr_comment,
    assistant: r.assistant,
    jobRequest: r.job_request,
    postingId: posting?.id,
    postingStatus: posting?.status,
  };
}

function stage(a: BApplication): CandidateStage {
  switch (a.status) {
    case 'submitted':
      return 'applied';
    case 'under_review':
    case 'needs_information':
      return 'screening';
    case 'shortlisted':
      return 'shortlisted';
    case 'interview_scheduled':
      return 'interview_scheduled';
    case 'interview_completed':
      return 'evaluated';
    case 'pending_decision':
      return a.manager_decision === 'select' ? 'manager_approved' : 'evaluated';
    case 'accepted':
      return 'hr_final_approved';
    case 'rejected':
      return a.decided_at ? 'hr_final_rejected' : 'rejected';
    case 'withdrawn':
      return 'rejected';
  }
}

export function toApplication(a: BApplication, requestId = ''): CandidateApplication {
  const ai = a.ai_screening?.screening;
  return {
    id: a.id,
    candidateName: a.candidate_name ?? 'Candidate',
    candidateEmail: a.candidate_email ?? '',
    phone: '',
    location: '',
    requestId,
    jobTitle: a.job_title ?? '',
    appliedAt: day(a.submitted_at),
    stage: stage(a),
    rejectionReason: a.status === 'withdrawn' ? 'Withdrawn by the candidate' : a.decision_comment ?? undefined,
    resumeSummary: ai?.summary ?? '',
    coverLetter: '',
    verifiedProjects: [],
    certifications: [],
    aiMatchScore: ai ? Math.round(ai.score * 100) : 0,
    aiAnalysisNote: ai?.reason ?? '',
    assignedEvaluatorIds: [],
    evaluations: [],
    managerOpinion: a.manager_decision
      ? {
          decision: a.manager_decision === 'select' ? 'approved' : 'rejected',
          comment: a.manager_comment ?? '',
          updatedAt: '',
        }
      : undefined,
    drhFinalDecision: a.decided_at
      ? {
          decision: a.status === 'accepted' ? 'approved' : 'rejected',
          comment: a.decision_comment ?? '',
          decidedAt: day(a.decided_at),
        }
      : undefined,
    postingId: a.job_posting_id,
    cvDocumentId: a.cv_document_id,
    backendStatus: a.status,
    sentToEvaluator: !!a.sent_to_evaluator_at,
    aiScreening: a.ai_screening ?? null,
    recruiterSummary: a.recruiter_summary ?? null,
    informationRequest: a.information_request ?? null,
  };
}

const MODE = { in_person: 'On-site', video: 'Video Call', phone: 'Video Call' } as const;
const TYPE = { interview: 'HR Screening', test: 'Technical Assessment', role_play: 'Department Head Meeting' } as const;

export function toInterview(
  iv: BInterview,
  application?: CandidateApplication,
  evaluators: Record<string, BEvaluator> = {}
): InterviewSession {
  const start = new Date(iv.scheduled_start);
  const end = new Date(iv.scheduled_end);
  const people = iv.evaluator_ids.map((id) => ({
    id,
    name: evaluators[id] ? `${evaluators[id].first_name} ${evaluators[id].last_name}` : 'Evaluator',
  }));
  return {
    id: iv.id,
    applicationId: iv.application_id,
    candidateName: application?.candidateName ?? '',
    jobTitle: application?.jobTitle ?? '',
    evaluatorId: people[0]?.id ?? '',
    evaluatorName: people[0]?.name ?? '',
    requiredEvaluatorsCount: Math.max(1, people.length),
    assignedEvaluators: people,
    interviewType: TYPE[iv.interview_type],
    date: localDate(start),
    time: localTime(start),
    durationMinutes: Math.max(15, Math.round((end.getTime() - start.getTime()) / 60000)),
    mode: MODE[iv.interview_mode],
    locationOrLink: iv.meeting_link ?? iv.location ?? '',
    preparationTips: iv.candidate_instructions ?? '',
    status: iv.status === 'no_show' ? 'cancelled' : iv.status,
    evaluatorIds: iv.evaluator_ids,
    evaluationConditions: iv.evaluation_conditions ?? undefined,
  };
}

const NOTIFICATION_TYPE: Record<string, AppNotification['type']> = {
  ai_task_failed: 'warning',
  request_rejected: 'warning',
  request_clarification_needed: 'urgent',
  final_decision: 'success',
  request_approved: 'success',
  ai_task_completed: 'success',
};

export function toNotification(n: BNotification, role: RoleId): AppNotification {
  return {
    id: n.id,
    targetRoles: [role],
    title: n.title,
    message: n.message,
    type: NOTIFICATION_TYPE[n.notification_type] ?? 'info',
    read: n.read_at !== null,
    createdAt: stamp(n.created_at),
  };
}
