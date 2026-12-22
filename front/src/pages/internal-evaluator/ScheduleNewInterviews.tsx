import React, { useState } from 'react';
import { CalendarPlus, CheckCircle2 } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, StatusBadge } from '../../components/ui';
import * as B from '../../api/backend';

type Form = { date: string; time: string; duration: number; mode: 'On-site' | 'Video Call'; place: string; evaluators: string[]; tips: string };
const blank = (): Form => ({ date: '', time: '10:00', duration: 60, mode: 'Video Call', place: '', evaluators: [], tips: '' });
const field = 'h-[36px] px-2 rounded-[8px] border border-[#e7e5e0] text-[13px] bg-white';

/** Shortlisted candidates without an interview yet, and past interviews to close. */
export const ScheduleNewInterviews: React.FC = () => {
  const { candidates, interviews, evaluators, scheduleInterview, act } = useDoxa();
  const [forms, setForms] = useState<Record<string, Form>>({});

  const planned = new Set(interviews.filter((i) => i.status !== 'cancelled').map((i) => i.applicationId));
  const toSchedule = candidates.filter((c) => c.backendStatus === 'shortlisted' && !planned.has(c.id));
  const toComplete = interviews.filter(
    (i) => (i.status === 'scheduled' || i.status === 'confirmed') && new Date(`${i.date}T${i.time}`).getTime() <= Date.now()
  );
  const form = (id: string) => forms[id] ?? blank();
  const set = (id: string, patch: Partial<Form>) => setForms({ ...forms, [id]: { ...form(id), ...patch } });

  return (
    <div className="space-y-4 mb-6">
      {toSchedule.length > 0 && <h3 className="text-[17px] font-bold">To schedule ({toSchedule.length})</h3>}
      {toSchedule.map((c) => {
        const f = form(c.id);
        return (
          <DoxaCard key={c.id} className="space-y-3">
            <div className="flex items-center gap-2">
              <h4 className="text-[16px] font-bold">{c.candidateName}</h4>
              <StatusBadge status="approved" label="SHORTLISTED" />
              <span className="text-[13px] text-[#8a8a8a]">{c.jobTitle}</span>
            </div>
            <div className="flex flex-wrap gap-2">
              <input type="date" className={field} value={f.date} min={new Date().toISOString().slice(0, 10)} onChange={(e) => set(c.id, { date: e.target.value })} />
              <input type="time" className={field} value={f.time} onChange={(e) => set(c.id, { time: e.target.value })} />
              <select className={field} value={f.duration} onChange={(e) => set(c.id, { duration: Number(e.target.value) })}>
                {[30, 45, 60, 90, 120].map((m) => (
                  <option key={m} value={m}>{m} min</option>
                ))}
              </select>
              <select className={field} value={f.mode} onChange={(e) => set(c.id, { mode: e.target.value as Form['mode'] })}>
                <option value="Video Call">Video call</option>
                <option value="On-site">On site</option>
              </select>
              <input className={`${field} flex-1 min-w-[200px]`} placeholder={f.mode === 'Video Call' ? 'Meeting link' : 'Address / room'}
                value={f.place} onChange={(e) => set(c.id, { place: e.target.value })} />
            </div>
            <div className="flex flex-wrap gap-2 text-[13px]">
              <span className="font-semibold">Evaluators:</span>
              {evaluators.length === 0 && <span className="text-[#8a8a8a]">no active operational evaluator</span>}
              {evaluators.map((e) => (
                <label key={e.id} className="flex items-center gap-1">
                  <input type="checkbox" checked={f.evaluators.includes(e.id)}
                    onChange={(ev) => set(c.id, { evaluators: ev.target.checked ? [...f.evaluators, e.id] : f.evaluators.filter((x) => x !== e.id) })} />
                  {e.first_name} {e.last_name}
                </label>
              ))}
            </div>
            <input className={`${field} w-full`} placeholder="Instructions for the candidate (optional)" value={f.tips} onChange={(e) => set(c.id, { tips: e.target.value })} />
            <DoxaButton size="sm" disabled={!f.date || !f.time || f.evaluators.length === 0}
              onClick={() => scheduleInterview({
                applicationId: c.id, candidateName: c.candidateName, jobTitle: c.jobTitle,
                evaluatorId: f.evaluators[0], evaluatorName: '',
                assignedEvaluators: f.evaluators.map((id) => ({ id, name: '' })),
                interviewType: 'HR Screening', date: f.date, time: f.time, durationMinutes: f.duration,
                mode: f.mode, locationOrLink: f.place, preparationTips: f.tips,
              })}>
              <CalendarPlus className="w-4 h-4" /> Schedule and notify
            </DoxaButton>
          </DoxaCard>
        );
      })}

      {toComplete.length > 0 && <h3 className="text-[17px] font-bold">Interviews held: mark them completed ({toComplete.length})</h3>}
      {toComplete.map((i) => (
        <DoxaCard key={i.id} className="flex flex-wrap justify-between items-center gap-3">
          <div className="text-[13px]">
            <strong>{i.candidateName}</strong> · {i.jobTitle} · {i.date} {i.time}
          </div>
          <DoxaButton size="sm" onClick={() => act(() => B.interviews.complete(i.id), 'Interview completed', 'The evaluators can now submit their forms.')}>
            <CheckCircle2 className="w-4 h-4" /> Mark as completed
          </DoxaButton>
        </DoxaCard>
      ))}
    </div>
  );
};
