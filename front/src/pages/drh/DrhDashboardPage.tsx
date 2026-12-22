import React, { useState } from 'react';
import { CheckCircle2, MessageSquarePlus, XCircle } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, KpiCard, ModalDialog, PageHeader } from '../../components/ui';
import { RecruitmentRequest } from '../../types/doxa';

export const DrhDashboardPage: React.FC = () => {
  const { setActiveView, requests, candidates, logs, drhReviewRequest, approveSearchStrategy } =
    useDoxa();

  const [reviewTarget, setReviewTarget] = useState<RecruitmentRequest | null>(null);
  const [reviewNote, setReviewNote] = useState('');

  const pendingRequests = requests.filter(
    (r) => r.status === 'pending_hr' || r.status === 'clarification_needed'
  );
  const activeCampaigns = requests.filter((r) => r.status === 'in_recruitment');
  const finalDecisionQueue = candidates.filter(
    (c) => c.stage === 'manager_approved' || c.stage === 'shortlisted' || c.stage === 'evaluated'
  );

  const handleReview = async (
    req: RecruitmentRequest,
    decision: 'approved' | 'clarification_needed' | 'rejected',
    note: string
  ) => {
    drhReviewRequest(req.id, decision, note);
    setReviewTarget(null);
    setReviewNote('');
  };

  return (
    <div>
      <PageHeader
        eyebrow="DRH EXECUTIVE WORKSPACE"
        title="DRH Executive Dashboard"
        subtitle="Validate hiring needs, enforce consistent evaluation criteria, and maintain a complete audit trail."
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 mb-6">
        <KpiCard
          label="Pending HR Review"
          value={pendingRequests.length}
          onClick={() => setActiveView('drh-requests')}
        />
        <KpiCard
          label="Active Campaigns"
          value={activeCampaigns.length}
          onClick={() => setActiveView('drh-requests')}
        />
        <KpiCard
          label="Final Decisions Due"
          value={finalDecisionQueue.length}
          onClick={() => setActiveView('drh-decisions')}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <DoxaCard peach className="space-y-3">
          <h3 className="text-[16px] font-bold">Requests Awaiting DRH Validation</h3>
          {pendingRequests.length === 0 ? (
            <p className="text-[13px] text-[#8a8a8a]">All requests have been reviewed.</p>
          ) : (
            pendingRequests.map((r) => (
              <div
                key={r.id}
                className="p-3.5 rounded-[12px] bg-white border border-[#eeeeee] flex items-center justify-between gap-3"
              >
                <div>
                  <div className="font-bold text-[14px]">
                    {r.code} · {r.title}
                  </div>
                  <div className="text-[12px] text-[#8a8a8a]">
                    {r.managerName} · {r.headcount} position(s)
                  </div>
                </div>
                <DoxaButton size="sm" onClick={() => setReviewTarget(r)}>
                  Review
                </DoxaButton>
              </div>
            ))
          )}
        </DoxaCard>

        <DoxaCard className="space-y-3">
          <h3 className="text-[16px] font-bold">Recent Audit & Version Control</h3>
          <div className="space-y-2.5">
            {logs.slice(0, 4).map((l) => (
              <div key={l.id} className="p-3 rounded-[12px] bg-[#fafafa] border border-[#eeeeee]">
                <div className="flex justify-between text-[12px] font-semibold">
                  <span>
                    {l.actorName} · {l.action}
                  </span>
                  <span className="text-[#8a8a8a]">{l.timestamp}</span>
                </div>
                <p className="text-[12px] text-[#8a8a8a] mt-0.5">
                  {l.target} — {l.details}
                </p>
              </div>
            ))}
          </div>
        </DoxaCard>
      </div>

      <ModalDialog
        open={!!reviewTarget}
        onClose={() => setReviewTarget(null)}
        title={reviewTarget ? `Review ${reviewTarget.code} · ${reviewTarget.title}` : ''}
        subtitle="Approve, return for clarification (without rejecting), or reject."
        maxWidth="max-w-xl"
      >
        {reviewTarget && (
          <div className="space-y-4">
            <div className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] text-[13px] space-y-1">
              <p>
                <strong>Justification:</strong> {reviewTarget.reason}
              </p>
              <p>
                <strong>Min Experience:</strong> {reviewTarget.minExperienceYears} year(s)
              </p>
              <p>
                <strong>Skills:</strong>{' '}
                {reviewTarget.skills.map((s) => `${s.name} (${s.category})`).join(', ')}
              </p>
            </div>

            <div>
              <label className="block text-[13px] font-semibold mb-1">
                DRH Note / Clarification Message
              </label>
              <textarea
                rows={3}
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
                placeholder="Specify missing details or confirm trainable skills..."
                className="w-full p-3 rounded-[12px] border border-[#eeeeee] text-[13px]"
              />
            </div>

            <div className="flex flex-wrap gap-2 justify-end">
              <DoxaButton
                variant="danger"
                size="sm"
                onClick={() =>
                  handleReview(
                    reviewTarget,
                    'rejected',
                    reviewNote || 'Hiring need not approved for current quarter.'
                  )
                }
              >
                <XCircle className="w-4 h-4" /> Reject
              </DoxaButton>
              <DoxaButton
                variant="outline"
                size="sm"
                onClick={() =>
                  handleReview(
                    reviewTarget,
                    'clarification_needed',
                    reviewNote || 'Please clarify essential vs trainable skills (NOT rejected).'
                  )
                }
              >
                <MessageSquarePlus className="w-4 h-4" /> Request Clarification
              </DoxaButton>
              <DoxaButton
                variant="secondary"
                size="sm"
                onClick={() =>
                  handleReview(reviewTarget, 'approved', reviewNote || 'Approved for recruitment.')
                }
              >
                <CheckCircle2 className="w-4 h-4" /> Approve & Launch
              </DoxaButton>
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
};
