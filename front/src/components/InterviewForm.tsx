import React, { useState } from 'react';
import { CalendarPlus } from 'lucide-react';
import { useDoxa } from '../context/DoxaContext';
import { DoxaButton } from './ui';
import type { CandidateApplication } from '../types/doxa';

type Form = { date: string; time: string; duration: number; mode: 'On-site' | 'Video Call'; place: string; evaluators: string[]; tips: string };
const field = 'h-[36px] px-2 rounded-[8px] border border-[#e7e5e0] text-[13px] bg-white';

/** Plan one interview of a candidate: first round (coordinator) or additional round (HR, final decision). */
export const InterviewForm: React.FC<{ candidate: CandidateApplication }> = ({ candidate: c }) => {
  const { evaluators, scheduleInterview } = useDoxa();
  const [f, setForm] = useState<Form>({ date: '', time: '10:00', duration: 60, mode: 'Video Call', place: '', evaluators: [], tips: '' });
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<Form>) => setForm({ ...f, ...patch });

  // Same rules as the backend: a https link for a video call, a place for an on-site interview.
  const place = f.place.trim();
  const placeOk = f.mode === 'Video Call' ? place.toLowerCase().startsWith('https://') : !!place;
  const ready = !!f.date && !!f.time && f.evaluators.length > 0 && placeOk;

  const submit = async () => {
    setSaving(true);
    await scheduleInterview({
      applicationId: c.id, candidateName: c.candidateName, jobTitle: c.jobTitle,
      evaluatorId: f.evaluators[0], evaluatorName: '',
      assignedEvaluators: f.evaluators.map((id) => ({ id, name: '' })),
      interviewType: 'HR Screening', date: f.date, time: f.time, durationMinutes: f.duration,
      mode: f.mode, locationOrLink: place, preparationTips: f.tips,
    });
    setSaving(false);
  };

  return (
    <div className="space-y-3">
    <div className="flex flex-wrap gap-2">
      <input type="date" className={field} value={f.date} min={new Date().toISOString().slice(0, 10)} onChange={(e) => set({ date: e.target.value })} />
      <input type="time" className={field} value={f.time} onChange={(e) => set({ time: e.target.value })} />
      <select className={field} value={f.duration} onChange={(e) => set({ duration: Number(e.target.value) })}>
        {[30, 45, 60, 90, 120].map((m) => (
          <option key={m} value={m}>{m} min</option>
        ))}
      </select>
      <select className={field} value={f.mode} onChange={(e) => set({ mode: e.target.value as Form['mode'] })}>
        <option value="Video Call">Video call</option>
        <option value="On-site">On site</option>
      </select>
      <input className={`${field} flex-1 min-w-[200px]`} placeholder={f.mode === 'Video Call' ? 'Meeting link (https://…) *' : 'Address / room *'}
        value={f.place} onChange={(e) => set({ place: e.target.value })} />
    </div>
    <div className="flex flex-wrap gap-2 text-[13px]">
      <span className="font-semibold">Evaluators:</span>
      {evaluators.length === 0 && <span className="text-[#8a8a8a]">no active operational evaluator</span>}
      {evaluators.map((e) => (
        <label key={e.id} className="flex items-center gap-1">
          <input type="checkbox" checked={f.evaluators.includes(e.id)}
            onChange={(ev) => set({ evaluators: ev.target.checked ? [...f.evaluators, e.id] : f.evaluators.filter((x) => x !== e.id) })} />
          {e.first_name} {e.last_name}
        </label>
      ))}
    </div>
    <input className={`${field} w-full`} placeholder="Instructions for the candidate (optional)" value={f.tips} onChange={(e) => set({ tips: e.target.value })} />
    <DoxaButton size="sm" disabled={!ready || saving}
      onClick={submit}>
      <CalendarPlus className="w-4 h-4" /> Schedule and notify
    </DoxaButton>
    </div>
  );
};
