import { apiRequest } from './apiClient';
import { CandidateEvaluation } from '../types/doxa';

export const candidateService = {
  apply: (payload: {
    requestId: string;
    jobTitle: string;
    resumeSummary: string;
    coverLetter: string;
  }) =>
    apiRequest(
      '/applications',
      { method: 'POST', body: JSON.stringify(payload) },
      () => payload
    ),

  screen: (candidateId: string, action: 'shortlist' | 'reject' | 'schedule', reason?: string) =>
    apiRequest(
      `/applications/${candidateId}/screen`,
      { method: 'PATCH', body: JSON.stringify({ action, reason }) },
      () => ({ candidateId, action, reason })
    ),

  submitEvaluation: (
    candidateId: string,
    evaluation: Omit<CandidateEvaluation, 'id' | 'evaluatorId' | 'evaluatorName' | 'evaluatorRole'>
  ) =>
    apiRequest(
      `/applications/${candidateId}/evaluations`,
      { method: 'POST', body: JSON.stringify(evaluation) },
      () => evaluation
    ),

  drhFinalDecision: (
    candidateId: string,
    decision: 'approved' | 'rejected' | 'additional_interview',
    comment: string
  ) =>
    apiRequest(
      `/applications/${candidateId}/drh-decision`,
      { method: 'PATCH', body: JSON.stringify({ decision, comment }) },
      () => ({ candidateId, decision, comment })
    ),
};
