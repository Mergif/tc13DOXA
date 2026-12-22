// App state, loaded from the Doxa backend (/api/v1). Pages keep the same interface
// as the original mock context; every action now calls the API, then reloads.
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import {
  ActivityLogEntry,
  AppNotification,
  CandidateApplication,
  CandidateEvaluation,
  CollaborationMessage,
  InterviewSession,
  RecruitmentRequest,
  RoleId,
  SkillRequirement,
  UserAccount,
} from '../types/doxa';
import * as B from '../api/backend';
import { ApiError, errorMessage, getAuthToken, setAuthToken, setUnauthorizedHandler } from '../api/client';
import { toApplication, toInterview, toNotification, toRequest, toUser } from '../api/mappers';
import type { BCandidateProfile, BDocument, BEvaluation, BEvaluator, BJob, BPosting, JobRequestDraft, RequestReasonCode } from '../api/types';

export interface ToastItem {
  id: string;
  title: string;
  message?: string;
  type: 'success' | 'info' | 'warning' | 'error';
}

type AuthScreen = 'login' | 'forgot' | 'reset' | 'verify' | 'access_denied' | 'register';

interface DoxaContextValue {
  isAuthenticated: boolean;
  loading: boolean;
  /** Restoring the session failed because the server does not answer; it is being retried. */
  serverDown: boolean;
  authScreen: AuthScreen;
  setAuthScreen: (s: AuthScreen) => void;
  currentUser: UserAccount;
  users: UserAccount[];
  activeView: string;
  setActiveView: (view: string) => void;
  globalSearchQuery: string;
  setGlobalSearchQuery: (q: string) => void;
  requests: RecruitmentRequest[];
  candidates: CandidateApplication[];
  interviews: InterviewSession[];
  notifications: AppNotification[];
  messages: CollaborationMessage[];
  logs: ActivityLogEntry[];
  toasts: ToastItem[];
  showToast: (title: string, message?: string, type?: ToastItem['type']) => void;
  dismissToast: (id: string) => void;

  // Backend data with no equivalent in the original mock types
  postings: BPosting[];
  jobs: BJob[];
  documents: BDocument[];
  candidateProfile: BCandidateProfile | null;
  evaluators: BEvaluator[];
  myEvaluations: BEvaluation[];
  refresh: () => Promise<void>;
  /** Run an API call: success toast + reload, or an error toast with the backend's message. */
  act: <T>(fn: () => Promise<T>, success?: string, successMessage?: string) => Promise<T | undefined>;

  // Auth
  login: (email: string, password: string) => Promise<void>;
  register: (data: { email: string; password: string; first_name: string; last_name: string; phone?: string }) => Promise<void>;
  loginWithSession: (user: UserAccount) => void;
  loginWithEmail: (email: string) => void;
  logout: () => void;

  // Requests
  createRequest: (data: {
    title: string;
    department: string;
    locations: string[];
    headcount: number;
    urgency: 'Normal' | 'High' | 'Urgent';
    targetStartDate: string;
    reason: string;
    reasonCode?: RequestReasonCode;
    responsibilities: string[];
    minExperienceYears: number;
    languages: string[];
    skills: SkillRequirement[];
    evaluationConditions?: string;
  }) => Promise<boolean>; // false = not saved (the error was shown)
  updateRequest: (id: string, patch: Partial<RecruitmentRequest>, changeSummary: string) => void;
  drhReviewRequest: (id: string, decision: 'approved' | 'clarification_needed' | 'rejected', note: string) => Promise<void>;
  approveSearchStrategy: (id: string, channels: string[], externalFirm?: string, notes?: string) => void;

  // Candidates & Screening & Decisions
  applyToJob: (data: { postingId: string; cvFile?: File | null; location?: string }) => Promise<boolean>;
  screenCandidate: (candidateId: string, action: 'shortlist' | 'reject', reason?: string) => Promise<boolean>;
  submitEvaluation: (
    candidateId: string,
    evaluation: Omit<CandidateEvaluation, 'id' | 'evaluatorId' | 'evaluatorName' | 'evaluatorRole'>
  ) => Promise<void>;
  managerDecideCandidate: (candidateId: string, decision: 'approved' | 'rejected', comment: string) => Promise<void>;
  drhFinalDecideCandidate: (
    candidateId: string,
    decision: 'approved' | 'rejected' | 'additional_interview',
    comment: string
  ) => Promise<void>;

  // Interviews
  scheduleInterview: (data: Omit<InterviewSession, 'id' | 'status'>) => Promise<void>;
  confirmInterview: (interviewId: string) => Promise<void>;
  requestRescheduleInterview: (interviewId: string, reason: string, newSlot: string) => Promise<void>;
  resolveRescheduleInterview: (
    interviewId: string,
    newDate: string,
    newTime: string,
    evaluatorId?: string,
    evaluatorName?: string,
    assignedEvaluators?: { id: string; name: string }[],
    requiredEvaluatorsCount?: number
  ) => Promise<void>;
  /** The current evaluator leaves an interview; the coordinator is told to replace them. */
  declareUnavailability: (interviewId: string, reason: string, proposedSlot?: string) => Promise<boolean>;

  // Collaboration & Admin
  sendMessage: (threadId: string, threadTitle: string, content: string, tag?: string) => void;
  markNotificationRead: (id: string) => Promise<void>;
  markAllNotificationsRead: () => Promise<void>;
  toggleUserActive: (userId: string) => void;
  updateCurrentUser: (patch: Partial<UserAccount>) => void;
  resetDemoData: () => void;
}

const DoxaContext = createContext<DoxaContextValue | null>(null);

const VIEW_KEY = 'doxa_active_view';

const defaultViewForRole = (role: RoleId): string => {
  switch (role) {
    case 'manager':
      return 'manager-dashboard';
    case 'drh':
      return 'drh-dashboard';
    case 'recruiter':
      return 'recruiter-dashboard';
    case 'internal_evaluator':
      return 'internal-eval-calendar';
    case 'operational_evaluator':
      return 'op-eval-interviews';
    case 'candidate':
      return 'candidate-dashboard';
  }
};

const GUEST: UserAccount = {
  id: '',
  name: '',
  initials: '',
  email: '',
  role: 'candidate',
  roleLabel: '',
  department: '',
  title: '',
  active: true,
  twoFactorEnabled: false,
  lastLogin: '',
};

const RECOMMENDATION = {
  'Strong Hire': 'strong_hire',
  Hire: 'hire',
  Consider: 'no_hire',
  'Do Not Hire': 'strong_no_hire',
} as const;

const MODE = { 'On-site': 'in_person', 'Video Call': 'video' } as const;

/** Local date + time ("2026-01-15", "09:30") -> ISO with the browser's offset. */
const toIso = (date: string, time: string, plusMinutes = 0) =>
  new Date(new Date(`${date}T${time || '09:00'}`).getTime() + plusMinutes * 60000).toISOString();

/** The classic form in the AI service's format, needed to write the posting and screen CVs. */
const toJobRequest = (data: {
  title: string;
  reason: string;
  locations: string[];
  headcount: number;
  targetStartDate: string;
  responsibilities: string[];
  minExperienceYears: number;
  skills: SkillRequirement[];
}): JobRequestDraft => {
  const { locations, headcount, minExperienceYears: years } = data;
  return {
    title: data.title,
    reason: data.reason,
    // The form has one total: only split it when it is exactly one position per city.
    positions: !locations.length
      ? []
      : locations.length === headcount
      ? locations.map((city) => ({ city, count: 1 }))
      : [{ city: locations.join(' / ').slice(0, 100), count: headcount }],
    deadline: data.targetStartDate,
    responsibilities: data.responsibilities.map((text, i) => ({ id: `r${i + 1}`, text })),
    requirements: [
      ...data.skills.map((s) => ({
        label: s.name,
        category: 'skill',
        level: s.category === 'essential' ? ('MUST_HAVE' as const) : ('TEACHABLE' as const),
        reason: '',
      })),
      ...(years > 0
        ? [{ label: `${years} year${years > 1 ? 's' : ''} of relevant experience`, category: 'experience', level: 'MUST_HAVE' as const, reason: '' }]
        : []),
    ].map((q, i) => ({ id: `q${i + 1}`, ...q })),
  };
};

const settle = async <T,>(p: Promise<T>, fallback: T): Promise<T> => {
  try {
    return await p;
  } catch {
    return fallback; // a role without access to this list simply gets nothing
  }
};

export const DoxaProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [loading, setLoading] = useState<boolean>(!!getAuthToken());
  const [serverDown, setServerDown] = useState(false);
  const [authScreen, setAuthScreen] = useState<AuthScreen>('login');
  const [currentUser, setCurrentUser] = useState<UserAccount>(GUEST);
  const [activeView, setActiveViewState] = useState<string>(() => sessionStorage.getItem(VIEW_KEY) ?? '');
  const [globalSearchQuery, setGlobalSearchQuery] = useState('');
  const [requests, setRequests] = useState<RecruitmentRequest[]>([]);
  const [candidates, setCandidates] = useState<CandidateApplication[]>([]);
  const [interviews, setInterviews] = useState<InterviewSession[]>([]);
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [messages, setMessages] = useState<CollaborationMessage[]>([]);
  const [postings, setPostings] = useState<BPosting[]>([]);
  const [jobs, setJobs] = useState<BJob[]>([]);
  const [documents, setDocuments] = useState<BDocument[]>([]);
  const [candidateProfile, setCandidateProfile] = useState<BCandidateProfile | null>(null);
  const [evaluators, setEvaluators] = useState<BEvaluator[]>([]);
  const [myEvaluations, setMyEvaluations] = useState<BEvaluation[]>([]);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const userRef = useRef<UserAccount>(GUEST);

  const setActiveView = (view: string) => {
    setActiveViewState(view);
    sessionStorage.setItem(VIEW_KEY, view);
  };

  const showToast = useCallback((title: string, message?: string, type: ToastItem['type'] = 'success') => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { id, title, message, type }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), type === 'error' ? 7000 : 4200);
  }, []);
  const dismissToast = (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id));

  const clearData = () => {
    setRequests([]);
    setCandidates([]);
    setInterviews([]);
    setNotifications([]);
    setMessages([]);
    setPostings([]);
    setJobs([]);
    setDocuments([]);
    setCandidateProfile(null);
    setEvaluators([]);
    setMyEvaluations([]);
  };

  /** Reload everything the current role can see. Lists a role may not read come back empty. */
  const refresh = useCallback(async () => {
    const me = userRef.current;
    if (!me.id) return;
    const role = me.role;
    const staff = role !== 'candidate';
    const schedules = role === 'recruiter' || role === 'drh' || role === 'internal_evaluator';

    const [reqs, posts, apps, ivs, evals, mine, notes, openJobs, docs, profile] = await Promise.all([
      role === 'manager' || role === 'recruiter' || role === 'drh' ? settle(B.requests.list(), []) : [],
      role === 'manager' || role === 'recruiter' || role === 'drh' ? settle(B.postings.list(), []) : [],
      staff ? settle(B.applications.list(), []) : settle(B.applications.mine(), []),
      schedules
        ? settle(B.interviews.list(), [])
        : role === 'candidate' || role === 'operational_evaluator'
        ? settle(B.interviews.mine(), [])
        : [], // managers have no interview list
      schedules ? settle(B.interviews.evaluators(), []) : [],
      role === 'operational_evaluator' ? settle(B.evaluations.mine(), []) : [],
      settle(B.notifications.mine(), []),
      role === 'candidate' ? settle(B.jobs.list(), []) : [],
      role === 'candidate' ? settle(B.candidates.documents(), []) : [],
      role === 'candidate' ? settle<BCandidateProfile | null>(B.candidates.me(), null) : null,
    ]);

    // Latest posting of each request (a cancelled one is replaced by a new one).
    const postingOf = new Map<string, BPosting>();
    for (const p of [...posts].sort((a, b) => a.created_at.localeCompare(b.created_at))) {
      postingOf.set(p.recruitment_request_id, p);
    }
    const requestOfPosting = new Map(posts.map((p) => [p.id, p.recruitment_request_id]));
    const mappedApps = apps.map((a) =>
      toApplication(
        // a candidate's own list has no name: it is theirs
        role === 'candidate' ? { ...a, candidate_name: me.name, candidate_email: me.email } : a,
        requestOfPosting.get(a.job_posting_id) ?? ''
      )
    );
    for (const iv of ivs) {
      const app = mappedApps.find((a) => a.id === iv.application_id);
      if (app) app.assignedEvaluatorIds = [...new Set([...app.assignedEvaluatorIds, ...iv.evaluator_ids])];
    }
    const appById = new Map(mappedApps.map((a) => [a.id, a]));
    const evaluatorById = Object.fromEntries(evals.map((e) => [e.id, e]));

    setPostings(posts);
    setRequests(reqs.map((r) => toRequest(r, postingOf.get(r.id), r.requested_by === me.id ? me.name : '')));
    setCandidates(mappedApps);
    setInterviews(ivs.map((iv) => toInterview(iv, appById.get(iv.application_id), evaluatorById)));
    setEvaluators(evals);
    setMyEvaluations(mine);
    setNotifications(notes.map((n) => toNotification(n, role)));
    setJobs(openJobs);
    setDocuments(docs);
    setCandidateProfile(profile);
  }, []);

  const act: DoxaContextValue['act'] = async (fn, success, successMessage) => {
    try {
      const result = await fn();
      if (success) showToast(success, successMessage);
      await refresh();
      return result;
    } catch (e) {
      showToast('Action failed', errorMessage(e), 'error');
      // An action of several calls may have done its first steps: show the real state, so a retry works.
      await refresh().catch(() => undefined);
      return undefined;
    }
  };

  const startSession = async (welcome: boolean) => {
    const me = toUser(await B.auth.me());
    userRef.current = me;
    setCurrentUser(me);
    setIsAuthenticated(true);
    const saved = sessionStorage.getItem(VIEW_KEY);
    if (!saved || !(saved.startsWith('shared-') || saved.startsWith(me.role.replace('_evaluator', '-eval').replace('operational', 'op')))) {
      setActiveView(defaultViewForRole(me.role));
    }
    await refresh();
    if (welcome) showToast(`Welcome, ${me.name}`, `Signed in as ${me.roleLabel}`);
  };

  const logout = useCallback(() => {
    setAuthToken(null);
    sessionStorage.removeItem(VIEW_KEY);
    userRef.current = GUEST;
    setCurrentUser(GUEST);
    setIsAuthenticated(false);
    setAuthScreen('login');
    clearData();
  }, []);

  // Restore the session from a saved token; log out when the token expires.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      logout();
      showToast('Session expired', 'Please sign in again.', 'warning');
    });
    let retry: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    // Only a refusal ends the session. A page reload cancels these requests, and the server may be
    // restarting: keep the token and try again.
    const restore = () => {
      const token = getAuthToken();
      startSession(false)
        .then(() => {
          setServerDown(false);
          setLoading(false);
        })
        .catch((e) => {
          if (stopped) return;
          if (getAuthToken() && getAuthToken() !== token) {
            restore(); // signed in again meanwhile (another tab): the refusal was about the old token
          } else if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
            logout();
            setLoading(false);
          } else {
            setServerDown(true);
            retry = setTimeout(restore, 4000);
          }
        });
    };
    if (getAuthToken()) restore();
    return () => {
      stopped = true;
      clearTimeout(retry);
      setUnauthorizedHandler(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // AI work (posting drafts, channel plans, CV screening) finishes in the background:
  // poll so its results and notifications show up without reloading the page.
  useEffect(() => {
    if (!isAuthenticated) return;
    const timer = setInterval(() => {
      if (!document.hidden) refresh().catch(() => undefined);
    }, 20000);
    return () => clearInterval(timer);
  }, [isAuthenticated, refresh]);

  const login = async (email: string, password: string) => {
    const { access_token } = await B.auth.login(email, password);
    setAuthToken(access_token);
    await startSession(true);
  };

  const register: DoxaContextValue['register'] = async (data) => {
    const { access_token } = await B.auth.register(data);
    setAuthToken(access_token);
    await startSession(true);
  };

  // Kept for the old pages: the real session always comes from the backend.
  const loginWithSession = () => {
    startSession(true).catch((e) => showToast('Sign-in failed', errorMessage(e), 'error'));
  };
  const loginWithEmail = () => setAuthScreen('login');

  const unsupported = (what: string) =>
    showToast(`${what} is not available yet`, 'This feature is not connected to the server.', 'info');

  // ---- Requests
  const createRequest: DoxaContextValue['createRequest'] = async (data) => {
    const created = await act(
      () =>
        B.requests.create({
          title: data.title,
          description: data.reason,
          reason: data.reasonCode ?? 'new_position',
          responsibilities: data.responsibilities.map((r) => `- ${r}`).join('\n'),
          required_skills: data.skills.map((s) => ({ name: s.name, essential: s.category === 'essential' })),
          department: data.department,
          number_of_positions: data.headcount,
          job_request: toJobRequest(data),
          evaluation_conditions: data.evaluationConditions,
        }),
      'Request submitted',
      'The HR Director has been notified.'
    );
    return created !== undefined;
  };

  const updateRequest = () => unsupported('Editing a submitted request');

  const drhReviewRequest: DoxaContextValue['drhReviewRequest'] = async (id, decision, note) => {
    if (decision === 'approved') {
      await act(() => B.requests.approve(id, note || undefined), 'Request approved',
        'The AI is drafting the job posting; recruiters will be notified.');
    } else if (decision === 'rejected') {
      await act(() => B.requests.reject(id, note), 'Request rejected');
    } else {
      await act(() => B.requests.clarify(id, note), 'Clarification requested');
    }
  };

  // The search strategy is now the posting's channel plan (Campaigns page).
  const approveSearchStrategy = () => setActiveView(userRef.current.role === 'drh' ? 'drh-requests' : 'recruiter-campaigns');

  // ---- Applications
  const applyToJob: DoxaContextValue['applyToJob'] = async ({ postingId, cvFile, location }) => {
    const done = await act(
      async () => {
        // A candidate profile (with a location) is needed before uploading or applying.
        if (!candidateProfile) await B.candidates.createMe(location?.trim() || 'Not specified');
        const cv = cvFile ? await B.candidates.upload(cvFile, 'cv') : undefined;
        return B.applications.apply(postingId, cv?.id);
      },
      'Application sent',
      'You can follow it in My Applications.'
    );
    return done !== undefined;
  };

  const screenCandidate: DoxaContextValue['screenCandidate'] = async (id, action, reason) => {
    const done = await act(
      async () => {
        await B.applications.review(id, action, reason || undefined);
        if (action === 'shortlist') await B.applications.shortlist(id, reason || undefined);
        else await B.applications.reject(id, reason || 'Profile does not match the requirements');
        return true;
      },
      action === 'shortlist' ? 'Candidate shortlisted' : 'Candidate rejected',
      action === 'shortlist' ? 'Open the Shortlist page to send them to the internal evaluator.' : undefined
    );
    return done === true;
  };

  const submitEvaluation: DoxaContextValue['submitEvaluation'] = async (applicationId, evaluation) => {
    if (evaluation.status !== 'submitted') {
      showToast('Draft kept on this screen', 'Only submitted evaluations are saved on the server.', 'info');
      return;
    }
    const mine = new Set(myEvaluations.filter((e) => e.status === 'pending').map((e) => e.interview_id));
    const interview = interviews.find((i) => i.applicationId === applicationId && mine.has(i.id));
    if (!interview) {
      showToast('No interview to evaluate', 'You have no pending evaluation for this candidate.', 'warning');
      return;
    }
    await act(
      () =>
        B.evaluations.submit({
          interview_id: interview.id,
          criteria: evaluation.scores.map((s) => ({
            criterion: s.criterion,
            score: Math.max(0, Math.min(5, Math.round(s.score))),
            comment: s.comment || undefined,
          })),
          recommendation: RECOMMENDATION[evaluation.recommendation],
          comments: evaluation.observations || undefined,
        }),
      'Evaluation submitted'
    );
  };

  const managerDecideCandidate: DoxaContextValue['managerDecideCandidate'] = async (id, decision, comment) => {
    await act(
      () => B.applications.managerDecision(id, decision === 'approved' ? 'select' : 'reject', comment || undefined),
      decision === 'approved' ? 'Candidate validated' : 'Candidate not validated'
    );
  };

  const drhFinalDecideCandidate: DoxaContextValue['drhFinalDecideCandidate'] = async (id, decision, comment) => {
    if (decision === 'additional_interview') {
      setActiveView('drh-decisions');
      showToast('Schedule the extra interview', 'Use the interview planner to add another round.', 'info');
      return;
    }
    await act(
      () => B.applications.finalDecision(id, decision === 'approved' ? 'select' : 'reject', comment || undefined),
      'Final decision recorded'
    );
  };

  // ---- Interviews
  const scheduleInterview: DoxaContextValue['scheduleInterview'] = async (data) => {
    const ids = data.assignedEvaluators?.length ? data.assignedEvaluators.map((e) => e.id) : [data.evaluatorId];
    const link = data.locationOrLink?.trim();
    const online = data.mode === 'Video Call';
    await act(
      () =>
        B.interviews.create({
          application_id: data.applicationId,
          interview_mode: MODE[data.mode],
          starts_at: toIso(data.date, data.time),
          ends_at: toIso(data.date, data.time, data.durationMinutes || 60),
          evaluator_ids: ids.filter(Boolean),
          location: !online && link ? link : undefined,
          meeting_link: online && link ? link : undefined,
          candidate_instructions: data.preparationTips || undefined,
        }),
      'Interview scheduled',
      `${data.candidateName} on ${data.date} at ${data.time}`
    );
  };

  const confirmInterview = async (id: string) => {
    await act(() => B.interviews.confirm(id), 'Interview confirmed');
  };

  const requestRescheduleInterview: DoxaContextValue['requestRescheduleInterview'] = async (id, reason, newSlot) => {
    await act(
      () => B.interviews.requestReschedule(id, newSlot ? `${reason} (proposed: ${newSlot})` : reason),
      'Reschedule requested'
    );
  };

  const resolveRescheduleInterview: DoxaContextValue['resolveRescheduleInterview'] = async (
    id,
    newDate,
    newTime,
    _evaluatorId,
    _evaluatorName,
    assignedEvaluators
  ) => {
    const current = interviews.find((i) => i.id === id);
    const minutes = current?.durationMinutes ?? 60;
    const ids = assignedEvaluators?.map((e) => e.id).filter(Boolean) ?? [];
    // Same slot: only the evaluators change, so the candidate does not have to confirm again.
    if (current && current.date === newDate && current.time === newTime && current.status !== 'reschedule_requested') {
      await act(() => B.interviews.replaceEvaluators(id, ids), 'Changes saved',
        'All the evaluators have been notified of the date and time.');
      return;
    }
    await act(() => B.interviews.reschedule(id, toIso(newDate, newTime), toIso(newDate, newTime, minutes), ids), 'Interview rescheduled',
      'The evaluators and the candidate have been notified of the new date and time.');
  };

  const declareUnavailability: DoxaContextValue['declareUnavailability'] = async (id, reason, proposedSlot) => {
    const done = await act(
      async () => {
        await B.interviews.unavailable(id, reason, proposedSlot);
        return true;
      },
      'Unavailability declared',
      'The coordinator has been notified and will find a replacement or another slot.'
    );
    return done === true;
  };

  // ---- Collaboration (not on the server: kept in memory for this session only)
  const sendMessage: DoxaContextValue['sendMessage'] = (threadId, threadTitle, content, tag) => {
    const me = userRef.current;
    setMessages((prev) => [
      ...prev,
      {
        id: `msg-${Date.now()}`,
        threadId,
        threadTitle,
        senderName: me.name,
        senderRole: me.role,
        content,
        timestamp: new Date().toISOString().slice(0, 16).replace('T', ' '),
        tag,
      },
    ]);
  };

  const markNotificationRead = async (id: string) => {
    setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, read: true } : n)));
    await B.notifications.read(id).catch(() => undefined);
  };

  const markAllNotificationsRead = async () => {
    const unread = notifications.filter((n) => !n.read).map((n) => n.id);
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
    await Promise.all(unread.map((id) => B.notifications.read(id).catch(() => undefined)));
  };

  const toggleUserActive = () => unsupported('User administration');
  const updateCurrentUser = (patch: Partial<UserAccount>) => {
    userRef.current = { ...userRef.current, ...patch };
    setCurrentUser(userRef.current);
    showToast('Display settings updated', 'Account details themselves are managed by the server.', 'info');
  };
  const resetDemoData = () => {
    refresh().then(() => showToast('Data reloaded', 'Fresh data loaded from the server.', 'info'));
  };

  const users: UserAccount[] = [
    ...(currentUser.id ? [currentUser] : []),
    ...evaluators.map((e) =>
      toUser({
        id: e.id,
        email: e.email,
        first_name: e.first_name,
        last_name: e.last_name,
        role: 'operational_evaluator',
        is_active: true,
        department: e.department,
      })
    ),
  ];

  return (
    <DoxaContext.Provider
      value={{
        isAuthenticated,
        loading,
        serverDown,
        authScreen,
        setAuthScreen,
        currentUser,
        users,
        activeView,
        setActiveView,
        globalSearchQuery,
        setGlobalSearchQuery,
        requests,
        candidates,
        interviews,
        notifications,
        messages,
        logs: [],
        toasts,
        showToast,
        dismissToast,
        postings,
        jobs,
        documents,
        candidateProfile,
        evaluators,
        myEvaluations,
        refresh,
        act,
        login,
        register,
        loginWithSession,
        loginWithEmail,
        logout,
        createRequest,
        updateRequest,
        drhReviewRequest,
        approveSearchStrategy,
        applyToJob,
        screenCandidate,
        submitEvaluation,
        managerDecideCandidate,
        drhFinalDecideCandidate,
        scheduleInterview,
        confirmInterview,
        requestRescheduleInterview,
        resolveRescheduleInterview,
        declareUnavailability,
        sendMessage,
        markNotificationRead,
        markAllNotificationsRead,
        toggleUserActive,
        updateCurrentUser,
        resetDemoData,
      }}
    >
      {children}
    </DoxaContext.Provider>
  );
};

export const useDoxa = () => {
  const ctx = useContext(DoxaContext);
  if (!ctx) throw new Error('useDoxa must be used inside DoxaProvider');
  return ctx;
};
