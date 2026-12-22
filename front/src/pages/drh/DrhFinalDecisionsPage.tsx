import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, FileCheck } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';

export const DrhFinalDecisionsPage: React.FC = () => {
  const { candidates, drhFinalDecideCandidate } = useDoxa();
  const [finalComment, setFinalComment] = useState('');

  const handleDecision = async (
    candidateId: string,
    decision: 'approved' | 'rejected' | 'additional_interview',
    comment: string
  ) => {
    drhFinalDecideCandidate(candidateId, decision, comment);
    setFinalComment('');
  };

  // Waiting for the final decision: sent by the recruiter (the manager gives their position first).
  const pendingFinalCandidates = candidates.filter((c) => c.backendStatus === 'pending_decision');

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
          const hasDivergence =
            c.evaluations.length > 0 && c.managerOpinion?.decision === 'rejected';
          return (
            <DoxaCard key={c.id} className="space-y-3">
              <div className="flex flex-wrap justify-between items-start gap-3">
                <div>
                  <h3 className="text-[18px] font-bold">{c.candidateName}</h3>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {c.jobTitle} · AI Match: {c.aiMatchScore}% · Stage: {c.stage.toUpperCase()}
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
                  <strong>Evaluator Rubrics ({c.evaluations.length}):</strong>{' '}
                  {c.evaluations.length > 0
                    ? c.evaluations
                        .map((e) => `${e.evaluatorName}: ${e.overallScore}/5 (${e.recommendation})`)
                        .join(' | ')
                    : 'No evaluations submitted yet'}
                </div>
              </div>

              {hasDivergence && (
                <div className="p-3 rounded-[12px] bg-[#fdebdd] text-[13px] flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-[#f5a25d] shrink-0" />
                  <span>
                    Evaluator scored positively while Manager disagreed — consider requesting an
                    additional joint interview.
                  </span>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <input
                  value={finalComment}
                  onChange={(e) => setFinalComment(e.target.value)}
                  placeholder="Optional DRH decision note..."
                  className="flex-1 min-w-[220px] h-[38px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
                />
                <DoxaButton
                  size="sm"
                  variant="secondary"
                  onClick={() =>
                    handleDecision(
                      c.id,
                      'approved',
                      finalComment || 'Final HR approval granted; offer letter triggered.'
                    )
                  }
                >
                  <FileCheck className="w-4 h-4" /> Final Hire Approval
                </DoxaButton>
                <DoxaButton
                  size="sm"
                  variant="danger"
                  onClick={() =>
                    handleDecision(c.id, 'rejected', finalComment || 'Closed without hire.')
                  }
                >
                  Do Not Hire
                </DoxaButton>
              </div>
            </DoxaCard>
          );
        })}
        </div>
      )}
    </div>
  );
};
