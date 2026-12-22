import React, { useState } from 'react';
import { CheckCircle2, XCircle } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';

export const ManagerShortlistPage: React.FC = () => {
  const { candidates, managerDecideCandidate } = useDoxa();
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [feedbackComment, setFeedbackComment] = useState('');

  // Candidates the recruiter sent for decision, on which I have not given my position yet.
  const shortlistedCandidates = candidates.filter((c) => c.backendStatus === 'pending_decision' && !c.managerOpinion);
  const activeCand =
    candidates.find((c) => c.id === selectedCandidateId) ?? shortlistedCandidates[0];

  return (
    <div>
      <PageHeader
        eyebrow="HIRING MANAGER / CANDIDATE SHORTLIST"
        title="My Shortlists & Evaluations"
        subtitle="Review standardized evaluator rubrics and submit your manager recommendation."
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="space-y-3">
          {shortlistedCandidates.map((c) => (
            <DoxaCard
              key={c.id}
              onClick={() => setSelectedCandidateId(c.id)}
              className={activeCand?.id === c.id ? 'border-[#f5a25d] bg-[#fdebdd]/35' : ''}
            >
              <div className="flex justify-between items-start">
                <div>
                  <div className="font-bold text-[15px]">{c.candidateName}</div>
                  <div className="text-[12px] text-[#8a8a8a]">{c.jobTitle}</div>
                </div>
                {c.aiScreening?.screening && <StatusBadge status="approved" label={`${c.aiMatchScore}% Match`} />}
              </div>
              <p className="text-[12px] text-[#8a8a8a] mt-2 line-clamp-2">{c.resumeSummary}</p>
            </DoxaCard>
          ))}
        </div>

        <div className="lg:col-span-2">
          {activeCand ? (
            <DoxaCard className="space-y-4">
              <div className="flex flex-wrap justify-between items-start gap-3">
                <div>
                  <h3 className="text-[20px] font-bold">{activeCand.candidateName}</h3>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {activeCand.jobTitle} · {activeCand.location} · {activeCand.candidateEmail}
                  </p>
                </div>
                <StatusBadge
                  status={activeCand.stage === 'manager_approved' ? 'approved' : 'pending'}
                  label={activeCand.stage.replace('_', ' ').toUpperCase()}
                />
              </div>

              <div className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] text-[13px]">
                <strong>Recruiter summary:</strong> {activeCand.recruiterSummary || activeCand.resumeSummary || '—'}
              </div>

              <div>
                <h4 className="text-[14px] font-bold mb-2">Standardized Evaluator Rubrics</h4>
                {activeCand.evaluations.length === 0 ? (
                  <p className="text-[13px] text-[#8a8a8a]">No evaluator rubrics submitted yet.</p>
                ) : (
                  <div className="space-y-2.5">
                    {activeCand.evaluations.map((ev) => (
                      <div key={ev.id} className="p-3.5 rounded-[12px] border border-[#eeeeee] space-y-2">
                        <div className="flex justify-between items-center">
                          <span className="font-semibold text-[13px]">
                            {ev.evaluatorName} ({ev.evaluatorRole})
                          </span>
                          <StatusBadge
                            status="approved"
                            label={`${ev.overallScore}/5 · ${ev.recommendation}`}
                          />
                        </div>
                        <p className="text-[12px] text-[#8a8a8a]">
                          Skills assessed: {ev.assignedSkills.join(', ')}
                        </p>
                        <p className="text-[13px]">{ev.observations}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="pt-2 border-t border-[#eeeeee] space-y-3">
                <label className="block text-[13px] font-semibold">
                  Manager Feedback & Joint Decision
                </label>
                <textarea
                  rows={2}
                  value={feedbackComment}
                  onChange={(e) => setFeedbackComment(e.target.value)}
                  placeholder="Add your assessment note for DRH..."
                  className="w-full p-3 rounded-[12px] border border-[#eeeeee] text-[13px]"
                />
                <div className="flex gap-2.5">
                  <DoxaButton
                    variant="secondary"
                    onClick={() => {
                      managerDecideCandidate(
                        activeCand.id,
                        'approved',
                        feedbackComment || 'Approved by Manager'
                      );
                      setFeedbackComment('');
                    }}
                  >
                    <CheckCircle2 className="w-4 h-4" /> APPROVE (Send to DRH)
                  </DoxaButton>
                  <DoxaButton
                    variant="danger"
                    onClick={() => {
                      managerDecideCandidate(
                        activeCand.id,
                        'rejected',
                        feedbackComment || 'Not validated by Manager'
                      );
                      setFeedbackComment('');
                    }}
                  >
                    <XCircle className="w-4 h-4" /> REJECT
                  </DoxaButton>
                </div>
              </div>
            </DoxaCard>
          ) : (
            <DoxaCard className="text-center py-10 space-y-1.5">
              <CheckCircle2 className="w-7 h-7 text-[#a9b77e] mx-auto" />
              <p className="text-[14px] font-bold">All shortlisted candidates reviewed!</p>
              <p className="text-[13px] text-[#8a8a8a]">
                No candidates are currently awaiting your manager decision.
              </p>
            </DoxaCard>
          )}
        </div>
      </div>
    </div>
  );
};
