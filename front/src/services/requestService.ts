import { apiRequest } from './apiClient';
import { RecruitmentRequest, SkillRequirement } from '../types/doxa';

export interface CreateRequestPayload {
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
}

export const requestService = {
  list: () => apiRequest<RecruitmentRequest[]>('/requests', { method: 'GET' }),

  create: (payload: CreateRequestPayload) =>
    apiRequest<CreateRequestPayload>(
      '/requests',
      { method: 'POST', body: JSON.stringify(payload) },
      () => payload
    ),

  reviewByDrh: (
    requestId: string,
    decision: 'approved' | 'clarification_needed' | 'rejected',
    note: string
  ) =>
    apiRequest<{ requestId: string; decision: string; note: string }>(
      `/requests/${requestId}/review`,
      { method: 'PATCH', body: JSON.stringify({ decision, note }) },
      () => ({ requestId, decision, note })
    ),

  approveStrategy: (
    requestId: string,
    channels: string[],
    externalFirm?: string,
    notes?: string
  ) =>
    apiRequest<{ ok: boolean }>(
      `/requests/${requestId}/strategy`,
      { method: 'PATCH', body: JSON.stringify({ channels, externalFirm, notes }) },
      () => ({ ok: true })
    ),
};
