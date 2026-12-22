import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, FileCheck } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { EvaluationList } from '../../components/EvaluationList';
import { InterviewForm } from '../../components/InterviewForm';
import { useEvaluationSummaries } from '../../api/useEvaluationSummaries';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';

export const DrhFinalDecisionsPage: React.FC = () => {
  const { candidates, drhFinalDecideCandidate } = useDoxa();
  const [comments, setComments] = useState<Record<string, string>>({});
  const [planning, setPlanning] = useState<string | null>(null);

  // Waiting for the final decision: sent by the recruiter (the manager gives their position first).
  const pendingFinalCandidates = candidates.filter((c) => c.backendStatus === 'pending_decision');
  const evals = useEvaluationSummaries(pendingFinalCandidates.map((c) => c.id));

  return (
    <div>
      <PageHeader
        eyebrow="DRH / FINAL DECISION & DOUBLE VALIDATION"
        title="Candidate Comparison & Final DRH Sign-off"
        subtitle="Review manager opinion and issue final hiring decision. Decided candidates move out of this queue."
      />

      {pendingFinalCandidates.length === 0 ? (
        <DoxaCard className="text-center py-12 space-y-2">
          <CheckCircle2 className="w-8 h-8 text-[#a9b77e] mx-auto" />
          <h3 className="text-[16px] font-bold">All final decisions completed!</h3>
          <p className="text-[13px] text-[#8a8a8a]">
            No candidates are currently awaiting a final DRH decision.
          </p>
        </DoxaCard>
      ) : (
        <div className="space-y-4">
          {pendingFinalCandidates.map((c) => {
          const manager = c.managerOpinion?.decision;
          const average = evals[c.id]?.average_score;
          const hasDivergence = !!manager && average != null && (manager === 'approved') !== average >= 50;
          const comment = (comments[c.id] ?? '').trim();
          return (
            <DoxaCard key={c.id} className="space-y-3">
              <div className="flex flex-wrap justify-between items-start gap-3">
                <div>
                  <h3 className="text-[18px] font-bold">{c.candidateName}</h3>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {c.jobTitle} · AI Match: {c.aiScreening?.screening ? `${c.aiMatchScore}%` : 'not screened'} · Stage: {c.stage.toUpperCase()}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {hasDivergence && <StatusBadge status="warning" label="Divergent Evaluation" />}
                  <StatusBadge
                    status={
                      c.drhFinalDecision?.decision === 'approved'
                        ? 'approved'
                        : c.drhFinalDecision?.decision === 'rejected'
                        ? 'rejected'
                        : 'pending'
                    }
                    label={
                      c.drhFinalDecision?.decision && c.drhFinalDecision.decision !== 'pending'
                        ? `DRH: ${c.drhFinalDecision.decision.toUpperCase()}`
                        : 'Awaiting DRH Decision'
                    }
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[13px]">
                <div className="p-3 rounded-[12px] bg-[#fafafa] border border-[#eeeeee]">
                  <strong>Manager Opinion:</strong>{' '}
                  {c.managerOpinion?.decision
                    ? `${c.managerOpinion.decision.toUpperCase()} — ${c.managerOpinion.comment}`
                    : 'Pending Manager review'}
                </div>
                <div className="p-3 rounded-[12px] bg-[#fafafa] border border-[#eeeeee]">
                  <strong>Recruiter summary:</strong> {c.recruiterSummary || '—'}
                </div>
              </div>
              <div>
                <h4 className="text-[14px] font-bold mb-2">Evaluations</h4>
                <EvaluationList summary={evals[c.id]} />
              </div>

              {hasDivergence && (
                <div className="p-3 rounded-[12px] bg-[#fdebdd] text-[13px] flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-[#f5a25d] shrink-0" />
                  <span>
                    The evaluators' average and the manager's position point in different directions: discuss it,
                    or plan an additional interview.
                  </span>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <input
                  value={comments[c.id] ?? ''}
                  onChange={(e) => setComments({ ...comments, [c.id]: e.target.value })}
                  placeholder="Optional DRH decision note..."
                  className="flex-1 min-w-[220px] h-[38px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
                />
                <DoxaButton size="sm" variant="secondary" disabled={manager !== 'approved'} onClick={() => drhFinalDecideCandidate(c.id, 'approved', comment)}>
                  <FileCheck className="w-4 h-4" /> Final Hire Approval
                </DoxaButton>
                <DoxaButton size="sm" variant="danger" disabled={manager !== 'rejected'} onClick={() => drhFinalDecideCandidate(c.id, 'rejected', comment)}>
                  Do Not Hire
                </DoxaButton>
                <DoxaButton size="sm" variant="outline" onClick={() => setPlanning(planning === c.id ? null : c.id)}>
                  Additional interview
                </DoxaButton>
              </div>
              <p className="text-[12px] text-[#8a8a8a]">
                {manager
                  ? `Both must agree: the manager's position is "${manager === 'approved' ? 'hire' : 'do not hire'}".`
                  : 'Waiting for the manager: they give their position first, then you record the final decision.'}
              </p>
              {planning === c.id && (
                <div className="p-3 rounded-[12px] border border-[#eeeeee] space-y-2">
                  <p className="text-[13px]">The candidate goes back to the interviews; the manager will give a new position afterwards.</p>
                  <InterviewForm candidate={c} />
                </div>
              )}
            </DoxaCard>
          );
        })}
        </div>
      )}
    </div>
  );
};
