import { apiRequest } from './apiClient';
import { InterviewSession } from '../types/doxa';

export const interviewService = {
  schedule: (payload: Omit<InterviewSession, 'id' | 'status'>) =>
    apiRequest(
      '/interviews',
      { method: 'POST', body: JSON.stringify(payload) },
      () => payload
    ),

  confirm: (interviewId: string) =>
    apiRequest(
      `/interviews/${interviewId}/confirm`,
      { method: 'PATCH' },
      () => ({ ok: true })
    ),

  requestReschedule: (interviewId: string, reason: string, newSlot: string) =>
    apiRequest(
      `/interviews/${interviewId}/reschedule-request`,
      { method: 'POST', body: JSON.stringify({ reason, newSlot }) },
      () => ({ ok: true })
    ),

  resolveReschedule: (
    interviewId: string,
    date: string,
    time: string,
    evaluatorId?: string,
    assignedEvaluators?: { id: string; name: string }[],
    requiredEvaluatorsCount?: number
  ) =>
    apiRequest(
      `/interviews/${interviewId}/reschedule`,
      {
        method: 'PATCH',
        body: JSON.stringify({
          date,
          time,
          evaluatorId,
          assignedEvaluators,
          requiredEvaluatorsCount,
        }),
      },
      () => ({ ok: true })
    ),

  declareUnavailability: (date: string, reason: string, proposedSlot?: string) =>
    apiRequest(
      '/evaluators/unavailability',
      { method: 'POST', body: JSON.stringify({ date, reason, proposedSlot }) },
      () => ({ ok: true })
    ),
};
