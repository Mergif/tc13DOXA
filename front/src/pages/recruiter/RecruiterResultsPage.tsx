import React, { useState } from 'react';
import { CheckCircle2, Send } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';
import { EvaluationList } from '../../components/EvaluationList';
import * as B from '../../api/backend';
import { useEvaluationSummaries } from '../../api/useEvaluationSummaries';

export const RecruiterResultsPage: React.FC = () => {
  const { candidates, act } = useDoxa();
  const [summaries, setSummaries] = useState<Record<string, string>>({});

  const ready = candidates.filter((c) => c.backendStatus === 'interview_completed');
  const inProgress = candidates.filter((c) => c.backendStatus === 'shortlisted' || c.backendStatus === 'interview_scheduled');
  const evals = useEvaluationSummaries(ready.map((c) => c.id));

  return (
    <div>
      <PageHeader
        eyebrow="RECRUITER / SHORTLIST"
        title="Shortlist & results"
        subtitle="When the evaluators have scored a candidate, write a short summary and send it to the manager and the HR Director."
      />

      <h3 className="text-[17px] font-bold mb-3">Ready to send ({ready.length})</h3>
      {ready.length === 0 ? (
        <DoxaCard className="text-center py-10 space-y-2 mb-6">
          <CheckCircle2 className="w-8 h-8 text-[#a9b77e] mx-auto" />
          <p className="text-[13px] text-[#8a8a8a]">No evaluated candidate waiting to be sent.</p>
        </DoxaCard>
      ) : (
        <div className="space-y-4 mb-6">
          {ready.map((c) => {
            const s = evals[c.id];
            const text = summaries[c.id] ?? '';
            return (
              <DoxaCard key={c.id} className="space-y-3">
                <div className="flex flex-wrap justify-between gap-2">
                  <div>
                    <h3 className="text-[17px] font-bold">{c.candidateName}</h3>
                    <p className="text-[13px] text-[#8a8a8a]">{c.jobTitle}</p>
                  </div>
                </div>
                <EvaluationList summary={s} />
                <textarea
                  rows={3}
                  value={text}
                  onChange={(e) => setSummaries({ ...summaries, [c.id]: e.target.value })}
                  placeholder="Your summary for the manager and the HR Director (10 characters minimum)"
                  className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
                />
                <DoxaButton
                  size="sm"
                  disabled={text.trim().length < 10}
                  onClick={() => act(() => B.applications.forward(c.id, text.trim()), 'Sent for decision', 'The manager and the HR Director have been notified.')}
                >
                  <Send className="w-4 h-4" /> Send for decision
                </DoxaButton>
              </DoxaCard>
            );
          })}
        </div>
      )}

      <h3 className="text-[17px] font-bold mb-3">Shortlisted, in interviews ({inProgress.length})</h3>
      <DoxaCard className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-[13px]">
          <thead>
            <tr className="border-b border-[#eeeeee] text-[#8a8a8a]">
              <th className="py-2.5 px-3">Candidate</th>
              <th className="py-2.5 px-3">Position</th>
              <th className="py-2.5 px-3">AI match</th>
              <th className="py-2.5 px-3">Stage</th>
            </tr>
          </thead>
          <tbody>
            {inProgress.map((c) => (
              <tr key={c.id} className="border-b border-[#f5f5f5]">
                <td className="py-2.5 px-3 font-semibold">{c.candidateName}</td>
                <td className="py-2.5 px-3">{c.jobTitle}</td>
                <td className="py-2.5 px-3">{c.aiScreening?.screening ? `${c.aiMatchScore}%` : '—'}</td>
                <td className="py-2.5 px-3">{(c.backendStatus ?? '').replace(/_/g, ' ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </DoxaCard>
    </div>
  );
};
