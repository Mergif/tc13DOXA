// Shapes returned by the Doxa backend (/api/v1). Mirrors backend/app/schemas.

export type BackendRole =
  | 'manager'
  | 'recruiter'
  | 'hr_director'
  | 'internal_evaluator'
  | 'operational_evaluator'
  | 'candidate';

export interface BUser {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  role: BackendRole;
  is_active: boolean;
  department: string | null;
}

export type BRequestStatus = 'draft' | 'pending' | 'approved' | 'rejected' | 'needs_clarification';
export type RequestReasonCode = 'replacement' | 'new_position' | 'activity_increase';

export interface JobRequestDraft {
  title?: string;
  reason?: string;
  positions?: { city: string; count: number }[];
  deadline?: string;
  responsibilities?: { id: string; text: string }[];
  requirements?: {
    id: string;
    label: string;
    category?: string;
    level: 'MUST_HAVE' | 'TEACHABLE' | 'NICE_TO_HAVE';
    reason: string;
    learn_time?: string | null;
  }[];
  learnable_discussed?: boolean;
  open_questions?: string[];
}

export interface AssistantChat {
  history: { who: 'manager' | 'assistant'; text: string }[];
  missing: string[];
  ready: boolean;
  quick_replies: string[];
  warnings?: string[];
  last_reply?: string;
}

export interface BRequest {
  id: string;
  title: string;
  description: string | null;
  reason: RequestReasonCode | null;
  responsibilities: string | null;
  required_skills: { name: string; essential: boolean }[];
  department: string | null;
  number_of_positions: number | null;
  job_request: JobRequestDraft | null;
  assistant: AssistantChat | null;
  evaluation_conditions: string | null; // only for the author of the request
  requested_by: string;
  status: BRequestStatus;
  hr_comment: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export type BPostingStatus = 'draft' | 'pending_hr' | 'hr_approved' | 'hr_refused' | 'published' | 'closed' | 'cancelled';
export type ReviewDecision = 'pending' | 'approved' | 'refused';

export interface Terms {
  contract_type: string;
  salary_range: string;
  work_mode: string;
  start_date: string;
}

export interface PostingContent {
  language: 'fr' | 'en';
  title: string;
  company?: string;
  summary: string;
  responsibilities: string[];
  required: { id: string; text: string; learn_time?: string | null }[];
  trainable: { id: string; text: string; learn_time?: string | null }[];
  bonus: { id: string; text: string }[];
  locations: string[];
  terms: Terms;
  how_to_apply: string;
  full_text: string;
}

export interface BVersion {
  id: string;
  posting_id: string;
  version_no: number;
  source: string;
  instruction: string | null;
  title: string;
  language: string;
  ready: boolean;
  missing: string[];
  decision: ReviewDecision;
  decision_comment: string | null;
  tokens: number;
  created_at: string;
  content?: PostingContent;
  terms?: Terms;
}

export interface BChannelEntry {
  channel_id: string;
  name: string;
  type: string;
  fit: 'high' | 'medium' | 'low';
  reason: string;
  recommended: boolean;
  ai_caption: string | null;
  selected: boolean;
  final_caption: string | null;
  published_at: string | null;
  external_url: string | null;
}

export interface BChannelPlan {
  id: string;
  posting_version_id: string;
  strategy_note: string;
  warnings: string[];
  channels: BChannelEntry[];
  decision: ReviewDecision;
  decision_comment: string | null;
  created_at: string;
}

export interface BPosting {
  id: string;
  recruitment_request_id: string;
  status: BPostingStatus;
  current_version_id: string | null;
  channel_plan_id: string | null;
  hr_comment: string | null;
  application_deadline: string | null;
  published_at: string | null;
  created_at: string;
  updated_at: string;
  current_title?: string | null;
  current_version?: BVersion | null;
  channel_plan?: BChannelPlan | null;
}

export interface BJob {
  id: string;
  title: string;
  language: string;
  application_deadline: string;
  published_at: string | null;
  required_document_types: string[];
  content: Partial<PostingContent>;
}

export type BApplicationStatus =
  | 'submitted'
  | 'under_review'
  | 'needs_information'
  | 'shortlisted'
  | 'interview_scheduled'
  | 'interview_completed'
  | 'pending_decision'
  | 'accepted'
  | 'rejected'
  | 'withdrawn';

export interface AiScreening {
  cv?: { status: 'indexed' | 'failed' | 'unsupported'; error?: string; chunks?: number; document_id?: string };
  screening?: {
    rank: number;
    score: number;
    judged: boolean;
    suggestion: 'shortlist' | 'to_review' | 'not_a_fit' | null;
    reason: string;
    summary: string;
    verdicts: {
      requirement_id: string;
      label: string;
      level: string;
      verdict: string;
      note: string;
      evidence: { item_id: string; text: string; quote: string }[];
    }[];
    run_at: string;
  };
}

export interface BApplication {
  id: string;
  job_posting_id: string;
  candidate_id: string;
  cv_document_id: string;
  status: BApplicationStatus;
  submitted_at: string;
  updated_at: string;
  job_title?: string | null;
  candidate_name?: string | null;
  candidate_email?: string | null;
  sent_to_evaluator_at?: string | null; // null = the coordinator does not see it yet
  recruiter_summary?: string | null;
  information_request?: string | null; // candidate's own list only
  ai_screening?: AiScreening | null;
  manager_decision?: 'select' | 'reject' | null;
  manager_comment?: string | null;
  decided_at?: string | null;
  decision_comment?: string | null;
}

export interface BInterview {
  id: string;
  application_id: string;
  round_number: number;
  interview_type: 'interview' | 'test' | 'role_play';
  interview_mode: 'in_person' | 'video' | 'phone';
  scheduled_start: string;
  scheduled_end: string;
  location: string | null;
  meeting_link: string | null;
  skills_to_assess: string[];
  status: 'scheduled' | 'confirmed' | 'reschedule_requested' | 'completed' | 'cancelled' | 'no_show';
  candidate_instructions: string | null;
  evaluator_ids: string[];
  evaluation_conditions: string | null; // evaluators only
}

export interface BEvaluator {
  id: string;
  first_name: string;
  last_name: string;
  email: string;
  department: string | null;
}

export interface BEvaluation {
  id: string;
  interview_id: string;
  evaluator_id: string;
  status: 'pending' | 'submitted' | 'cancelled';
  overall_score: number | null;
  criteria_scores: { criterion: string; score: number; comment?: string | null }[] | null;
  recommendation: 'strong_hire' | 'hire' | 'no_hire' | 'strong_no_hire' | null;
  comments: string | null;
  submitted_at: string | null;
}

export interface BNotification {
  id: string;
  notification_type: string;
  title: string;
  message: string;
  recruitment_request_id: string | null;
  application_id: string | null;
  interview_id: string | null;
  read_at: string | null;
  created_at: string;
}

export interface BCandidateProfile {
  id: string;
  user_id: string;
  location: string;
  headline: string | null;
  summary: string | null;
  years_of_experience: number | null;
  skills: string[];
}

export interface BDocument {
  id: string;
  document_type: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  application_id: string | null;
  is_archived: boolean;
  uploaded_at: string;
}

export interface ApplicantScreening {
  application_id: string;
  candidate_id: string;
  candidate_name: string;
  status: BApplicationStatus;
  cv: AiScreening['cv'] | null;
  screening: AiScreening['screening'] | null;
}

export interface SearchResult {
  answer: string;
  searched_cvs: number;
  warnings: string[];
  hits: {
    application_id: string;
    candidate_id: string;
    candidate_name: string;
    posting_id: string;
    match: string;
    why: string;
    evidence: { item_id: string; text: string; quote: string }[];
    score: number;
  }[];
}
