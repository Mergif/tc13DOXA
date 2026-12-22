import React, { useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import {
  DoxaButton,
  GoogleAgendaView,
  ModalDialog,
  PageHeader,
} from '../../components/ui';
import { InterviewSession } from '../../types/doxa';

export const CandidateInterviewsPage: React.FC = () => {
  const { currentUser, interviews, confirmInterview, requestRescheduleInterview } = useDoxa();
  const [reschedTarget, setReschedTarget] = useState<InterviewSession | null>(null);
  const [reschedReason, setReschedReason] = useState('University exam conflict');
  const [reschedSlot, setReschedSlot] = useState('Thursday morning at 10:00');

  const myInterviews = interviews.filter((i) => i.candidateName === currentUser.name);

  const handleConfirm = async (id: string) => {
    confirmInterview(id);
  };

  const handleResched = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reschedTarget) return;
    requestRescheduleInterview(reschedTarget.id, reschedReason, reschedSlot);
    setReschedTarget(null);
  };

  return (
    <div>
      <PageHeader
        eyebrow="CANDIDATE / GOOGLE AGENDA"
        title="My Interviews & Preparation"
        subtitle="View your interviews on Google Agenda, confirm attendance, or request another date."
      />

      <GoogleAgendaView
        title="My Interview Google Agenda"
        interviews={myInterviews}
        renderActions={(intv) => (
          <>
            {intv.status === 'scheduled' && (
              <DoxaButton size="sm" onClick={() => handleConfirm(intv.id)}>
                <CheckCircle2 className="w-4 h-4" /> Confirm Attendance
              </DoxaButton>
            )}
            {(intv.status === 'scheduled' || intv.status === 'confirmed') && (
              <DoxaButton size="sm" variant="outline" onClick={() => setReschedTarget(intv)}>
                Request Another Date
              </DoxaButton>
            )}
          </>
        )}
      />

      <ModalDialog
        open={!!reschedTarget}
        onClose={() => setReschedTarget(null)}
        title="Request Another Interview Date"
        subtitle="Your request notifies the Internal Evaluator immediately."
      >
        <form onSubmit={handleResched} className="space-y-3">
          <div>
            <label className="block text-[13px] font-semibold mb-1">Preferred New Slot *</label>
            <input
              required
              value={reschedSlot}
              onChange={(e) => setReschedSlot(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>
          <div>
            <label className="block text-[13px] font-semibold mb-1">Reason *</label>
            <input
              required
              value={reschedReason}
              onChange={(e) => setReschedReason(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <DoxaButton type="button" variant="outline" onClick={() => setReschedTarget(null)}>
              Cancel
            </DoxaButton>
            <DoxaButton type="submit">Send Reschedule Request</DoxaButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
