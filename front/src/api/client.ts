// HTTP client for the Doxa backend (FastAPI, /api/v1).
// Set VITE_API_BASE_URL in .env, e.g. http://localhost:8000/api/v1
// The browser never talks to the AI service: the backend does.

export const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1').replace(/\/$/, '');
const TOKEN_KEY = 'doxa_auth_token';

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // storage unavailable: the session only lasts for this tab
  }
}

/** An error answered by the backend, with its human-readable `detail`. */
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** FastAPI errors: {"detail": "text"} or {"detail": [{loc, msg}, ...]} (validation). */
function readableDetail(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown })?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = (d.loc ?? []).filter((x) => x !== 'body').join('.');
        return field ? `${field}: ${d.msg}` : d.msg ?? '';
      })
      .join('; ');
  }
  return fallback;
}

let onUnauthorized: (() => void) | null = null;
/** Called when a request answers 401 (expired or invalid token). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

type Body = { json?: unknown; form?: Record<string, string>; formData?: FormData };

export async function api<T>(path: string, method = 'GET', body: Body = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getAuthToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body.json);
  } else if (body.form) {
    headers['Content-Type'] = 'application/x-www-form-urlencoded';
    payload = new URLSearchParams(body.form).toString();
  } else if (body.formData) {
    payload = body.formData; // the browser sets the multipart boundary
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, `Cannot reach the server at ${API_BASE_URL}`);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && token === getAuthToken() && token && onUnauthorized) onUnauthorized();
    throw new ApiError(res.status, readableDetail(data, `${res.status} ${res.statusText}`));
  }
  return data as T;
}

export const errorMessage = (e: unknown): string =>
  e instanceof Error ? e.message : 'Unexpected error';

/** Open a protected file (e.g. a CV) in a new tab: the token cannot go in a plain link. */
export async function openFile(path: string): Promise<void> {
  const tab = window.open('', '_blank'); // opened now, before the await, so pop-up blockers allow it
  const token = getAuthToken();
  const res = await fetch(`${API_BASE_URL}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) {
    tab?.close();
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, readableDetail(data, `${res.status} ${res.statusText}`));
  }
  const url = URL.createObjectURL(await res.blob());
  if (tab) tab.location.href = url;
  else window.location.href = url;
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
