import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, KpiCard, PageHeader, StatusBadge } from '../../components/ui';
import { CreateRequestModal } from './CreateRequestModal';

export const ManagerDashboardPage: React.FC = () => {
  const { setActiveView, requests, candidates } = useDoxa();
  const [createOpen, setCreateOpen] = useState(false);

  const openRequestsCount = requests.filter(
    (r) => r.status !== 'completed' && r.status !== 'rejected'
  ).length;
  const awaitingApprovalCount = requests.filter(
    (r) => r.status === 'pending_hr' || r.status === 'clarification_needed'
  ).length;
  const shortlistedCandidates = candidates.filter(
    (c) => c.stage === 'shortlisted' || c.stage === 'evaluated' || c.stage === 'manager_approved'
  );
  const decisionsDue = candidates.filter(
    (c) => c.stage === 'shortlisted' && (!c.managerOpinion || c.managerOpinion.decision === 'pending')
  );

  return (
    <div>
      <PageHeader
        eyebrow="HIRING MANAGER WORKSPACE"
        title="Manager Dashboard"
        subtitle="Track requests you own and candidates shortlisted for your roles."
        actions={
          <DoxaButton variant="secondary" onClick={() => setCreateOpen(true)}>
            <Plus className="w-4 h-4" /> New request
          </DoxaButton>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <KpiCard
          label="Open requests"
          value={openRequestsCount}
          onClick={() => setActiveView('manager-requests')}
        />
        <KpiCard
          label="Awaiting approval"
          value={awaitingApprovalCount}
          onClick={() => setActiveView('manager-requests')}
        />
        <KpiCard
          label="Shortlisted candidates"
          value={shortlistedCandidates.length}
          onClick={() => setActiveView('manager-shortlist')}
        />
        <KpiCard
          label="Decisions due"
          value={decisionsDue.length}
          onClick={() => setActiveView('manager-decisions')}
        />
      </div>

      <DoxaCard className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-[16px] font-bold">Recent Recruitment Requests</h2>
          <DoxaButton size="sm" variant="outline" onClick={() => setActiveView('manager-requests')}>
            View all
          </DoxaButton>
        </div>
        <div className="space-y-2.5">
          {requests.slice(0, 4).map((r) => (
            <div
              key={r.id}
              onClick={() => setActiveView('manager-requests')}
              className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] hover:border-[#f5a25d] flex flex-wrap items-center justify-between gap-3 cursor-pointer transition-colors"
            >
              <div>
                <div className="font-bold text-[14px]">
                  {r.code} · {r.title}
                </div>
                <div className="text-[12px] text-[#8a8a8a]">
                  {r.department} · {r.locations.join(', ')} · {r.headcount} position(s)
                </div>
              </div>
              <StatusBadge
                status={
                  r.status === 'in_recruitment' || r.status === 'approved'
                    ? 'approved'
                    : r.status === 'clarification_needed'
                    ? 'clarification'
                    : r.status === 'rejected'
                    ? 'rejected'
                    : 'pending'
                }
                label={r.status.replace('_', ' ').toUpperCase()}
              />
            </div>
          ))}
        </div>
      </DoxaCard>

      <CreateRequestModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
};
