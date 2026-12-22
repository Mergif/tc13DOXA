export type RoleId =
  | 'manager'
  | 'drh'
  | 'recruiter'
  | 'internal_evaluator'
  | 'operational_evaluator'
  | 'candidate';

export interface UserAccount {
  id: string;
  name: string;
  initials: string;
  email: string;
  role: RoleId;
  roleLabel: string;
  department: string;
  title: string;
  active: boolean;
  twoFactorEnabled: boolean;
  lastLogin: string;
}

export type RequestStatus =
  | 'draft' // being written with the AI request assistant (only the manager sees it)
  | 'pending_hr'
  | 'clarification_needed'
  | 'approved'
  | 'rejected'
  | 'in_recruitment'
  | 'completed';

export interface SkillRequirement {
  id: string;
  name: string;
  category: 'essential' | 'trainable';
  level: 'Beginner' | 'Intermediate' | 'Advanced' | 'Expert';
  weight: number; // 1-5
}

export interface JobDescriptionVersion {
  version: number;
  updatedAt: string;
  updatedBy: string;
  summary: string;
  changes: string;
  skillsSnapshot: SkillRequirement[];
}

export interface RecruitmentRequest {
  id: string;
  code: string;
  title: string;
  department: string;
  locations: string[];
  headcount: number;
  urgency: 'Normal' | 'High' | 'Urgent';
  targetStartDate: string;
  reason: string;
  responsibilities: string[];
  minExperienceYears: number;
  languages: string[];
  skills: SkillRequirement[];
  evaluationConditions?: string;
  status: RequestStatus;
  clarificationNote?: string;
  rejectionNote?: string;
  managerId: string;
  managerName: string;
  createdAt: string;
  updatedAt: string;
  currentVersion: number;
  versions: JobDescriptionVersion[];
  // ---- backend links (filled from the API)
  reasonCode?: 'replacement' | 'new_position' | 'activity_increase' | null;
  hrComment?: string | null;
  assistant?: import('../api/types').AssistantChat | null;
  jobRequest?: import('../api/types').JobRequestDraft | null;
  postingId?: string;
  postingStatus?: import('../api/types').BPostingStatus;
  searchStrategy?: {
    channels: string[];
    externalFirm?: string;
    approvedByDrh: boolean;
    notes?: string;
  };
}

export type CandidateStage =
  | 'applied'
  | 'screening'
  | 'rejected'
  | 'interview_scheduled'
  | 'evaluated'
  | 'shortlisted'
  | 'manager_approved'
  | 'hr_final_approved'
  | 'hr_final_rejected';

export interface CandidateEvaluation {
  id: string;
  evaluatorId: string;
  evaluatorName: string;
  evaluatorRole: string;
  assignedSkills: string[];
  rubricVersion: number;
  scores: {
    criterion: string;
    score: number; // 1-5
    reasoningScore: number; // 1-5
    comment: string;
  }[];
  overallScore: number;
  recommendation: 'Strong Hire' | 'Hire' | 'Consider' | 'Do Not Hire';
  observations: string;
  status: 'draft' | 'submitted';
  submittedAt?: string;
}

export interface CandidateApplication {
  id: string;
  candidateName: string;
  candidateEmail: string;
  phone: string;
  location: string;
  requestId: string;
  jobTitle: string;
  appliedAt: string;
  stage: CandidateStage;
  rejectionReason?: string;
  resumeSummary: string;
  coverLetter: string;
  verifiedProjects: {
    title: string;
    sector: string;
    tools: string[];
    duration: string;
    verified: boolean;
  }[];
  certifications: {
    name: string;
    type: 'degree' | 'project' | 'short_course';
    duration: string;
  }[];
  aiMatchScore: number;
  aiAnalysisNote: string;
  assignedEvaluatorIds: string[];
  evaluations: CandidateEvaluation[];
  managerOpinion?: {
    decision: 'approved' | 'rejected' | 'pending';
    comment: string;
    updatedAt: string;
  };
  drhFinalDecision?: {
    decision: 'approved' | 'rejected' | 'additional_interview' | 'pending';
    comment: string;
    decidedAt: string;
  };
  // ---- backend links (filled from the API)
  postingId?: string;
  cvDocumentId?: string;
  backendStatus?: import('../api/types').BApplicationStatus;
  sentToEvaluator?: boolean;
  aiScreening?: import('../api/types').AiScreening | null;
  informationRequest?: string | null;
  recruiterSummary?: string | null;
}

export interface InterviewSession {
  id: string;
  applicationId: string;
  candidateName: string;
  jobTitle: string;
  evaluatorId: string;
  evaluatorName: string;
  requiredEvaluatorsCount?: number;
  assignedEvaluators?: { id: string; name: string }[];
  interviewType: 'HR Screening' | 'Technical Assessment' | 'Department Head Meeting' | 'Final DRH Review';
  date: string;
  time: string;
  durationMinutes: number;
  mode: 'On-site' | 'Video Call';
  locationOrLink: string;
  preparationTips: string;
  status: 'scheduled' | 'confirmed' | 'reschedule_requested' | 'rescheduled' | 'cancelled' | 'completed';
  evaluatorIds?: string[];
  rescheduleReason?: string;
  requestedNewSlot?: string;
  evaluationConditions?: string;
  conflictDetected?: boolean;
}

export interface AppNotification {
  id: string;
  targetRoles: RoleId[];
  title: string;
  message: string;
  type: 'info' | 'success' | 'warning' | 'urgent';
  read: boolean;
  createdAt: string;
  linkView?: string;
}

export interface CollaborationMessage {
  id: string;
  threadId: string;
  threadTitle: string;
  senderName: string;
  senderRole: RoleId;
  content: string;
  timestamp: string;
  tag?: string;
}

export interface ActivityLogEntry {
  id: string;
  timestamp: string;
  actorName: string;
  actorRole: string;
  action: string;
  target: string;
  details: string;
  category: 'request' | 'evaluation' | 'interview' | 'decision' | 'security';
}
