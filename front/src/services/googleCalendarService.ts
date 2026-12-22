import { InterviewSession } from '../types/doxa';

export interface GoogleCalendarConfig {
  calendarId?: string;
  apiBaseUrl?: string;
}

const pad = (n: number) => String(n).padStart(2, '0');

/**
 * Formats YYYY-MM-DD + HH:mm into Google Calendar UTC-like basic ISO format (YYYYMMDDTHHMMSS).
 */
function toGCalDateTime(date: string, time: string, addMinutes = 0): string {
  const [y, m, d] = date.split('-').map(Number);
  const [hh, mm] = time.split(':').map(Number);
  const dt = new Date(y, (m || 1) - 1, d || 1, hh || 0, (mm || 0) + addMinutes, 0);
  return `${dt.getFullYear()}${pad(dt.getMonth() + 1)}${pad(dt.getDate())}T${pad(
    dt.getHours()
  )}${pad(dt.getMinutes())}00`;
}

/**
 * Builds a direct "Add to Google Calendar" URL for any interview session.
 */
export function buildGoogleCalendarEventUrl(interview: InterviewSession): string {
  const start = toGCalDateTime(interview.date, interview.time, 0);
  const end = toGCalDateTime(interview.date, interview.time, interview.durationMinutes || 45);
  const title = `${interview.interviewType}: ${interview.candidateName} (${interview.jobTitle})`;
  const details = [
    `Position: ${interview.jobTitle}`,
    `Candidate: ${interview.candidateName}`,
    `Evaluator: ${interview.evaluatorName}`,
    `Type: ${interview.interviewType}`,
    `Prep: ${interview.preparationTips}`,
  ].join('\n');

  const params = new URLSearchParams({
    action: 'TEMPLATE',
    text: title,
    dates: `${start}/${end}`,
    details,
    location: interview.locationOrLink,
  });

  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

/**
 * Returns the Google Calendar embed URL if VITE_GOOGLE_CALENDAR_ID is configured.
 */
export function getGoogleCalendarEmbedUrl(): string | null {
  const calId = import.meta.env.VITE_GOOGLE_CALENDAR_ID;
  if (!calId) return null;
  const params = new URLSearchParams({
    src: calId,
    mode: 'AGENDA',
    showTitle: '0',
    showNav: '1',
    showPrint: '0',
    showTabs: '1',
    showCalendars: '0',
  });
  return `https://calendar.google.com/calendar/embed?${params.toString()}`;
}
