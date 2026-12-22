// One function per backend route used by the front (paths: backend/app/api/v1).
import { api } from './client';
import type {
  ApplicantScreening,
  BApplication,
  BCandidateProfile,
  BChannelPlan,
  BDocument,
  BEvaluation,
  BEvaluator,
  BInterview,
  BJob,
  BNotification,
  BPosting,
  BRequest,
  BUser,
  BVersion,
  JobRequestDraft,
  PostingContent,
  RequestReasonCode,
  SearchResult,
  Terms,
} from './types';

const R = '/recruitment/requests';

export const auth = {
  login: (email: string, password: string) =>
    api<{ access_token: string }>('/auth/login', 'POST', { form: { username: email, password } }),
  register: (data: { email: string; password: string; first_name: string; last_name: string; phone?: string }) =>
    api<{ access_token: string; user: BUser }>('/auth/register', 'POST', { json: data }),
  me: () => api<BUser>('/auth/me'),
};

export const requests = {
  list: () => api<BRequest[]>(R),
  get: (id: string) => api<BRequest>(`${R}/${id}`),
  create: (data: {
    title: string;
    description: string;
    reason: RequestReasonCode;
    responsibilities: string;
    required_skills: { name: string; essential: boolean }[];
    department: string;
    number_of_positions: number;
    job_request?: JobRequestDraft;
    evaluation_conditions?: string;
  }) => api<BRequest>(R, 'POST', { json: data }),
  approve: (id: string, comment?: string) => api<BRequest>(`${R}/${id}/approve`, 'POST', { json: { comment } }),
  reject: (id: string, comment: string) => api<BRequest>(`${R}/${id}/reject`, 'POST', { json: { comment } }),
  clarify: (id: string, comment: string) => api<BRequest>(`${R}/${id}/clarification`, 'POST', { json: { comment } }),
  // AI request assistant
  startChat: (message: string) => api<BRequest>(`${R}/assistant`, 'POST', { json: { message } }),
  chat: (id: string, message: string) => api<BRequest>(`${R}/${id}/assistant`, 'POST', { json: { message } }),
  submit: (id: string, reason: RequestReasonCode, department?: string, evaluationConditions?: string) =>
    api<BRequest>(`${R}/${id}/submit`, 'POST', {
      json: { reason, department: department || null, evaluation_conditions: evaluationConditions ?? null },
    }),
  discard: (id: string) => api<void>(`${R}/${id}`, 'DELETE'),
};

const P = '/postings';
export const postings = {
  list: () => api<BPosting[]>(P),
  get: (id: string) => api<BPosting>(`${P}/${id}`),
  create: (requestId: string) => api<BPosting>(P, 'POST', { json: { recruitment_request_id: requestId } }),
  versions: (id: string) => api<BVersion[]>(`${P}/${id}/versions`),
  draft: (id: string, terms: Terms) => api<BVersion>(`${P}/${id}/draft`, 'POST', { json: { terms } }),
  regenerate: (id: string, instruction: string, terms?: Terms) =>
    api<BVersion>(`${P}/${id}/regenerate`, 'POST', { json: { instruction, terms: terms ?? null } }),
  edit: (id: string, content: PostingContent) => api<BVersion>(`${P}/${id}/versions`, 'POST', { json: { content } }),
  approveVersion: (id: string, versionId: string) =>
    api<BVersion>(`${P}/${id}/versions/${versionId}/approve`, 'POST', { json: {} }),
  refuseVersion: (id: string, versionId: string, comment: string) =>
    api<BVersion>(`${P}/${id}/versions/${versionId}/refuse`, 'POST', { json: { comment } }),
  plans: (id: string, versionId: string) => api<BChannelPlan[]>(`${P}/${id}/versions/${versionId}/channel-plans`),
  newPlan: (id: string, versionId: string, channels: string[] = []) =>
    api<BChannelPlan>(`${P}/${id}/versions/${versionId}/channel-plans`, 'POST', { json: { channels } }),
  updatePlan: (id: string, planId: string, channels: { channel_id: string; selected?: boolean; final_caption?: string }[]) =>
    api<BChannelPlan>(`${P}/${id}/channel-plans/${planId}`, 'PATCH', { json: { channels } }),
  approvePlan: (id: string, planId: string) =>
    api<BChannelPlan>(`${P}/${id}/channel-plans/${planId}/approve`, 'POST', { json: {} }),
  submit: (id: string, planId?: string) => api<BPosting>(`${P}/${id}/submit`, 'POST', { json: { channel_plan_id: planId ?? null } }),
  hrApprove: (id: string, comment?: string) => api<BPosting>(`${P}/${id}/hr-approve`, 'POST', { json: { comment } }),
  hrRefuse: (id: string, comment: string) => api<BPosting>(`${P}/${id}/hr-refuse`, 'POST', { json: { comment } }),
  publish: (id: string, deadlineIso: string) =>
    api<BPosting>(`${P}/${id}/publish`, 'POST', { json: { application_deadline: deadlineIso } }),
  recordPublication: (id: string, channelId: string, externalUrl?: string) =>
    api<BPosting>(`${P}/${id}/publications`, 'POST', { json: { channel_id: channelId, external_url: externalUrl || null } }),
  close: (id: string) => api<BPosting>(`${P}/${id}/close`, 'POST'),
  // AI screening of the applicants
  runScreening: (id: string, topN = 30) => api<{ applications: number; message: string }>(
    `${P}/${id}/ai-screening`, 'POST', { json: { top_n: topN } }),
  screening: (id: string) => api<ApplicantScreening[]>(`${P}/${id}/ai-screening`),
};

export const jobs = {
  list: () => api<BJob[]>('/jobs'),
};

export const candidates = {
  me: () => api<BCandidateProfile>('/candidates/me'),
  createMe: (location: string) => api<BCandidateProfile>('/candidates/me', 'POST', { json: { location } }),
  updateMe: (patch: Partial<BCandidateProfile>) => api<BCandidateProfile>('/candidates/me', 'PATCH', { json: patch }),
  documents: () => api<BDocument[]>('/candidates/me/documents'),
  upload: (file: File, documentType = 'cv') => {
    const data = new FormData();
    data.append('file', file);
    data.append('document_type', documentType);
    return api<BDocument>('/candidates/me/documents', 'POST', { formData: data });
  },
};

export const applications = {
  mine: () => api<BApplication[]>('/applications/me'),
  apply: (postingId: string, cvDocumentId?: string) =>
    api<BApplication>('/applications', 'POST', { json: { job_posting_id: postingId, cv_document_id: cvDocumentId ?? null } }),
  withdraw: (id: string) => api<BApplication>(`/applications/me/${id}/withdraw`, 'POST'),
  list: () => api<BApplication[]>('/applications?limit=100'),
  review: (id: string, result: 'shortlist' | 'reject' | 'needs_information', comments?: string) =>
    api(`/applications/${id}/reviews`, 'POST', { json: { result, comments } }),
  shortlist: (id: string, comment?: string) => api(`/applications/${id}/shortlist`, 'POST', { json: { comment } }),
  /** The candidate and their CV appear in the internal evaluator's Schedule Interviews page. */
  sendToEvaluator: (id: string) => api(`/applications/${id}/send-to-evaluator`, 'POST'),
  requestInformation: (id: string, reason: string) => api(`/applications/${id}/request-information`, 'POST', { json: { reason } }),
  documents: async (id: string) => (await api<{ documents: BDocument[] }>(`/applications/${id}`)).documents,
  uploadDocument: (id: string, file: File, documentType: string) => {
    const data = new FormData();
    data.append('file', file);
    data.append('document_type', documentType);
    return api<BDocument>(`/applications/me/${id}/documents`, 'POST', { formData: data });
  },
  reject: (id: string, reason: string) => api(`/applications/${id}/reject`, 'POST', { json: { reason } }),
  evaluationSummary: (id: string) =>
    api<{ application_id: string; evaluation_count: number; average_score: number | null; evaluations: BEvaluation[] }>(
      `/applications/${id}/evaluation-summary`),
  forward: (id: string, summary: string) => api(`/applications/${id}/forward`, 'POST', { json: { summary } }),
  managerDecision: (id: string, decision: 'select' | 'reject', comment?: string) =>
    api(`/applications/${id}/manager-decision`, 'POST', { json: { decision, comment } }),
  finalDecision: (id: string, decision: 'select' | 'reject', comment?: string) =>
    api(`/applications/${id}/decision`, 'POST', { json: { decision, comment } }),
};

export const interviews = {
  list: () => api<BInterview[]>('/interviews'),
  mine: () => api<BInterview[]>('/interviews/me'),
  evaluators: () => api<BEvaluator[]>('/evaluators'),
  create: (data: {
    application_id: string;
    interview_mode: 'in_person' | 'video' | 'phone';
    starts_at: string;
    ends_at: string;
    evaluator_ids: string[];
    location?: string;
    meeting_link?: string;
    candidate_instructions?: string;
  }) => api<BInterview>('/interviews', 'POST', { json: data }),
  confirm: (id: string) => api<BInterview>(`/interviews/${id}/confirm`, 'POST'),
  complete: (id: string) => api<BInterview>(`/interviews/${id}/complete`, 'POST'),
  /** Exactly these evaluators, same slot. */
  replaceEvaluators: (id: string, evaluatorIds: string[]) =>
    api<BInterview>(`/interviews/${id}/evaluators`, 'PUT', { json: { evaluator_ids: evaluatorIds } }),
  unavailable: (id: string, reason: string, proposedSlot?: string) =>
    api<void>(`/interviews/${id}/unavailable`, 'POST', { json: { reason, proposed_slot: proposedSlot || null } }),
  requestReschedule: (id: string, reason: string) =>
    api<BInterview>(`/interviews/${id}/request-reschedule`, 'POST', { json: { reason } }),
  reschedule: (id: string, startsAt: string, endsAt: string, evaluatorIds?: string[]) =>
    api<BInterview>(`/interviews/${id}/reschedule`, 'POST', {
      json: { starts_at: startsAt, ends_at: endsAt, evaluator_ids: evaluatorIds?.length ? evaluatorIds : null },
    }),
};

export interface Rubric {
  posting_id: string;
  criteria: { criterion: string; description?: string | null; weight: number }[] | null;
  locked: boolean;
}

export const evaluations = {
  rubric: (postingId: string) => api<Rubric>(`/postings/${postingId}/rubric`),
  setRubric: (postingId: string, criteria: { criterion: string; description?: string; weight: number }[]) =>
    api<Rubric>(`/postings/${postingId}/rubric`, 'PUT', { json: { criteria } }),
  mine: () => api<BEvaluation[]>('/evaluations/me'),
  submit: (data: {
    interview_id: string;
    criteria: { criterion: string; score: number; comment?: string }[];
    recommendation: 'strong_hire' | 'hire' | 'no_hire' | 'strong_no_hire';
    comments?: string;
  }) => api<BEvaluation>('/evaluations', 'POST', { json: data }),
};

export const notifications = {
  mine: () => api<BNotification[]>('/notifications/me'),
  read: (id: string) => api<BNotification>(`/notifications/${id}/read`, 'POST'),
};

export const search = {
  cvs: (question: string, postingId?: string) =>
    api<SearchResult>('/search/cvs', 'POST', { json: { question, posting_id: postingId ?? null } }),
};
