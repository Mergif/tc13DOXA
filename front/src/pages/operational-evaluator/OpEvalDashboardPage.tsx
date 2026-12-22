import React, { useState } from 'react';
import { AlertTriangle, Lock } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import {
  DoxaButton,
  GoogleAgendaView,
  KpiCard,
  ModalDialog,
  PageHeader,
} from '../../components/ui';
import { InterviewSession } from '../../types/doxa';

export const OpEvalDashboardPage: React.FC = () => {
  const { currentUser, setActiveView, candidates, interviews, declareUnavailability } = useDoxa();
  const [unavailTarget, setUnavailTarget] = useState<InterviewSession | null>(null);
  const [freeDate, setFreeDate] = useState('2026-12-27');
  const [freeTime, setFreeTime] = useState('10:00');
  const [reason, setReason] = useState('Schedule conflict');

  const scopedCandidates = candidates.filter((c) => c.assignedEvaluatorIds.includes(currentUser.id));
  const myInterviews = interviews.filter((i) => i.evaluatorIds?.includes(currentUser.id) ?? i.evaluatorId === currentUser.id);

  const handleSubmitUnavailable = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!unavailTarget) return;
    const proposedSlot = `${freeDate} at ${freeTime}`;
    const fullReason = `${reason} (${unavailTarget.candidateName} · ${unavailTarget.time})`;
    declareUnavailability(unavailTarget.date, fullReason, proposedSlot);
    setUnavailTarget(null);
  };

  return (
    <div>
      <PageHeader
        eyebrow="OPERATIONAL EVALUATOR WORKSPACE / GOOGLE AGENDA"
        title="My Scheduled Interviews"
        subtitle="Your interviews synced with Google Agenda. Scoped access hides past recruitment drives."
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <KpiCard label="Assigned Candidates" value={scopedCandidates.length} />
        <KpiCard label="My Interviews" value={myInterviews.length} />
        <KpiCard
          label="Submitted Rubrics"
          value={candidates.reduce(
            (acc, c) =>
              acc + c.evaluations.filter((e) => e.evaluatorId === currentUser.id).length,
            0
          )}
        />
      </div>

      <div className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] text-[13px] flex items-center gap-2.5 mb-5">
        <Lock className="w-4 h-4 text-[#8a8a8a]" />
        <span>
          <strong>Data Access Scope Active:</strong> Previous year recruitment drives are
          automatically hidden. Only active assigned candidates are visible.
        </span>
      </div>

      <GoogleAgendaView
        title="My Google Agenda"
        interviews={myInterviews}
        renderActions={(i) => (
          <div className="flex flex-col gap-1.5">
            <DoxaButton size="sm" onClick={() => setActiveView('op-eval-rubric')}>
              Evaluate
            </DoxaButton>
            <DoxaButton
              size="sm"
              variant="danger"
              onClick={() => {
                setUnavailTarget(i);
                setFreeDate('2026-12-27');
                setFreeTime('10:00');
                setReason('Schedule conflict');
              }}
            >
              <AlertTriangle className="w-3.5 h-3.5" /> I am not available
            </DoxaButton>
          </div>
        )}
      />

      <ModalDialog
        open={!!unavailTarget}
        onClose={() => setUnavailTarget(null)}
        title={`Declare Unavailability · ${unavailTarget?.candidateName ?? ''}`}
        subtitle="Suggest a date and time when you are free. The Internal Evaluator will be notified."
      >
        <form onSubmit={handleSubmitUnavailable} className="space-y-3.5">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[13px] font-semibold mb-1">
                Date I might be free *
              </label>
              <input
                type="date"
                required
                value={freeDate}
                onChange={(e) => setFreeDate(e.target.value)}
                className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              />
            </div>
            <div>
              <label className="block text-[13px] font-semibold mb-1">
                Time I might be free *
              </label>
              <input
                type="time"
                required
                value={freeTime}
                onChange={(e) => setFreeTime(e.target.value)}
                className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              />
            </div>
          </div>

          <div>
            <label className="block text-[13px] font-semibold mb-1">Reason *</label>
            <input
              required
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Emergency client visit"
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <DoxaButton type="button" variant="outline" onClick={() => setUnavailTarget(null)}>
              Cancel
            </DoxaButton>
            <DoxaButton type="submit" variant="danger">
              Notify Internal Evaluator
            </DoxaButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
