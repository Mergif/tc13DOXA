import React, { useState } from 'react';
import { Calendar, ExternalLink, RefreshCw } from 'lucide-react';
import { InterviewSession } from '../../types/doxa';
import {
  buildGoogleCalendarEventUrl,
  getGoogleCalendarEmbedUrl,
} from '../../services/googleCalendarService';
import { DoxaButton, StatusBadge } from './Primitives';

interface GoogleAgendaViewProps {
  title?: string;
  interviews: InterviewSession[];
  renderActions?: (interview: InterviewSession) => React.ReactNode;
}

export const GoogleAgendaView: React.FC<GoogleAgendaViewProps> = ({
  title = 'Google Agenda',
  interviews,
  renderActions,
}) => {
  const [viewMode, setViewMode] = useState<'agenda' | 'embed'>('agenda');
  const [connected, setConnected] = useState(true);
  const embedUrl = getGoogleCalendarEmbedUrl();

  // Group interviews chronologically by date (Google Agenda style)
  const sorted = [...interviews].sort((a, b) =>
    `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`)
  );

  const groupedByDate = sorted.reduce<Record<string, InterviewSession[]>>((acc, item) => {
    if (!acc[item.date]) acc[item.date] = [];
    acc[item.date].push(item);
    return acc;
  }, {});

  const formatDayHeader = (dateStr: string) => {
    const d = new Date(`${dateStr}T00:00:00`);
    if (Number.isNaN(d.getTime())) return dateStr;
    return d.toLocaleDateString('en-US', {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  };

  return (
    <div className="bg-white border border-[#eeeeee] rounded-[16px] overflow-hidden">
      {/* Google Calendar Toolbar */}
      <div className="px-5 py-3.5 border-b border-[#eeeeee] bg-[#fafafa] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-[8px] bg-white border border-[#eeeeee] flex items-center justify-center">
            <Calendar className="w-4 h-4 text-[#1a73e8]" />
          </div>
          <div>
            <div className="text-[14px] font-bold text-[#2b2b2b] flex items-center gap-2">
              {title}
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#e8f0fe] text-[#1a73e8]">
                {connected ? 'Google Calendar Synced' : 'Disconnected'}
              </span>
            </div>
            <div className="text-[11px] text-[#8a8a8a]">
              Events sync directly with Google Calendar
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-[10px] border border-[#eeeeee] bg-white p-0.5 text-[12px]">
            <button
              type="button"
              onClick={() => setViewMode('agenda')}
              className={`px-3 py-1 rounded-[8px] font-semibold cursor-pointer ${
                viewMode === 'agenda' ? 'bg-[#1a73e8] text-white' : 'text-[#8a8a8a]'
              }`}
            >
              Agenda List
            </button>
            <button
              type="button"
              onClick={() => setViewMode('embed')}
              className={`px-3 py-1 rounded-[8px] font-semibold cursor-pointer ${
                viewMode === 'embed' ? 'bg-[#1a73e8] text-white' : 'text-[#8a8a8a]'
              }`}
            >
              Google Calendar Embed
            </button>
          </div>

          <DoxaButton
            size="sm"
            variant="outline"
            onClick={() => setConnected((c) => !c)}
          >
            <RefreshCw className="w-3.5 h-3.5" />
            {connected ? 'Synced' : 'Connect Google'}
          </DoxaButton>

          <a
            href="https://calendar.google.com"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 h-[34px] px-3 rounded-[10px] border border-[#eeeeee] bg-white text-[12px] font-semibold text-[#1a73e8] hover:bg-[#e8f0fe]/40"
          >
            Open Google Calendar <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>
      </div>

      {/* Body */}
      {viewMode === 'embed' ? (
        embedUrl ? (
          <iframe
            title="Google Calendar"
            src={embedUrl}
            className="w-full h-[540px] border-0"
          />
        ) : (
          <div className="p-8 text-center space-y-2">
            <Calendar className="w-8 h-8 text-[#1a73e8] mx-auto" />
            <h4 className="text-[15px] font-bold">Google Calendar Embed Ready</h4>
            <p className="text-[13px] text-[#8a8a8a] max-w-md mx-auto">
              Set <code className="px-1.5 py-0.5 bg-[#f4f4f4] rounded">VITE_GOOGLE_CALENDAR_ID</code>{' '}
              in your <code className="px-1.5 py-0.5 bg-[#f4f4f4] rounded">.env</code> file to
              render your live Google Calendar iframe here, or use Agenda List to open/add events
              directly in Google Calendar.
            </p>
          </div>
        )
      ) : Object.keys(groupedByDate).length === 0 ? (
        <div className="p-8 text-center text-[13px] text-[#8a8a8a]">
          No interviews scheduled on Google Agenda.
        </div>
      ) : (
        <div className="divide-y divide-[#eeeeee]">
          {Object.entries(groupedByDate).map(([date, dayInterviews]) => (
            <div key={date} className="p-4 flex flex-col md:flex-row gap-4">
              <div className="w-44 shrink-0">
                <div className="text-[13px] font-bold text-[#1a73e8]">
                  {formatDayHeader(date)}
                </div>
                <div className="text-[11px] text-[#8a8a8a]">
                  {dayInterviews.length} event(s)
                </div>
              </div>

              <div className="flex-1 space-y-2.5">
                {dayInterviews.map((intv) => (
                  <div
                    key={intv.id}
                    className="p-3.5 rounded-[12px] border border-[#eeeeee] bg-[#fafafa]/60 flex flex-wrap justify-between items-center gap-3"
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="inline-block w-2.5 h-2.5 rounded-full bg-[#1a73e8]" />
                        <span className="font-bold text-[14px]">
                          {intv.time} ({intv.durationMinutes}m) — {intv.candidateName}
                        </span>
                        <StatusBadge
                          status={
                            intv.status === 'confirmed'
                              ? 'approved'
                              : intv.status === 'reschedule_requested'
                              ? 'warning'
                              : 'info'
                          }
                          label={intv.status.replace('_', ' ').toUpperCase()}
                        />
                      </div>
                      <div className="text-[12.5px] text-[#8a8a8a]">
                        {intv.interviewType} · {intv.jobTitle} · Evaluator: {intv.evaluatorName}
                      </div>
                      <div className="text-[12px] text-[#2b2b2b]">
                        Location: {intv.locationOrLink}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <a
                        href={buildGoogleCalendarEventUrl(intv)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 h-[34px] px-3 rounded-[10px] border border-[#eeeeee] bg-white text-[12px] font-semibold text-[#1a73e8] hover:bg-[#e8f0fe]/50"
                      >
                        + Add to Google Agenda <ExternalLink className="w-3 h-3" />
                      </a>
                      {renderActions && renderActions(intv)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
