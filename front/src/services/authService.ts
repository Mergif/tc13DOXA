import { apiRequest } from './apiClient';
import { UserAccount } from '../types/doxa';

export const authService = {
  login: (email: string, password: string, users: UserAccount[]) =>
    apiRequest<{ user: UserAccount; token: string }>(
      '/auth/login',
      { method: 'POST', body: JSON.stringify({ email, password }) },
      () => {
        const user =
          users.find((u) => u.email.toLowerCase() === email.trim().toLowerCase()) ?? users[0];
        return { user, token: 'mock-jwt-token' };
      }
    ),

  requestPasswordReset: (email: string) =>
    apiRequest<{ ok: boolean }>(
      '/auth/forgot-password',
      { method: 'POST', body: JSON.stringify({ email }) },
      () => ({ ok: true })
    ),

  resetPassword: (email: string, newPassword: string) =>
    apiRequest<{ ok: boolean }>(
      '/auth/reset-password',
      { method: 'POST', body: JSON.stringify({ email, newPassword }) },
      () => ({ ok: true })
    ),

  verifyAccount: (email: string, code: string) =>
    apiRequest<{ verified: boolean }>(
      '/auth/verify',
      { method: 'POST', body: JSON.stringify({ email, code }) },
      () => ({ verified: true })
    ),
};
