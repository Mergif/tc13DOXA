import React from 'react';
import { CheckCircle2, FileText } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, StatusBadge } from '../../components/ui';
import { InterviewForm } from '../../components/InterviewForm';
import * as B from '../../api/backend';
import { errorMessage, openFile } from '../../api/client';

/** Candidates sent by the recruiter without an interview yet, and past interviews to close. */
export const ScheduleNewInterviews: React.FC = () => {
  const { candidates, interviews, act, showToast } = useDoxa();

  const planned = new Set(interviews.filter((i) => i.status !== 'cancelled').map((i) => i.applicationId));
  const toSchedule = candidates.filter((c) => c.backendStatus === 'shortlisted' && !planned.has(c.id));
  const toComplete = interviews.filter(
    (i) => (i.status === 'scheduled' || i.status === 'confirmed') && new Date(`${i.date}T${i.time}`).getTime() <= Date.now()
  );

  return (
    <div className="space-y-4 mb-6">
      {toSchedule.length > 0 && <h3 className="text-[17px] font-bold">To schedule ({toSchedule.length})</h3>}
      {toSchedule.map((c) => {
        return (
          <DoxaCard key={c.id} className="space-y-3">
            <div className="flex items-center gap-2">
              <h4 className="text-[16px] font-bold">{c.candidateName}</h4>
              <StatusBadge status="approved" label="SHORTLISTED" />
              <span className="text-[13px] text-[#8a8a8a]">{c.jobTitle}</span>
              {c.cvDocumentId && (
                <DoxaButton size="sm" variant="outline"
                  onClick={() => openFile(`/applications/${c.id}/documents/${c.cvDocumentId}`).catch((e) => showToast('Cannot open the CV', errorMessage(e), 'error'))}>
                  <FileText className="w-4 h-4" /> CV
                </DoxaButton>
              )}
            </div>
            <InterviewForm candidate={c} />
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
