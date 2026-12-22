import React from 'react';
import { FileSearch, Sparkles } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, KpiCard, PageHeader, StatusBadge } from '../../components/ui';

export const RecruiterDashboardPage: React.FC = () => {
  const { setActiveView, requests, candidates, interviews } = useDoxa();

  const activeCampaigns = requests.filter(
    (r) => r.status === 'in_recruitment' || r.status === 'approved'
  );
  const toScreen = candidates.filter((c) => c.stage === 'applied' || c.stage === 'screening');
  const evaluatedOrShortlisted = candidates.filter(
    (c) => c.stage === 'evaluated' || c.stage === 'shortlisted' || c.stage === 'manager_approved'
  );

  return (
    <div>
      <PageHeader
        eyebrow="INTERNAL RECRUITER WORKSPACE"
        title="Recruiter Dashboard"
        subtitle="Manage active campaigns, verify real CV experience, and compile standardized rubrics for DRH."
        actions={
          <DoxaButton onClick={() => setActiveView('recruiter-screening')}>
            <FileSearch className="w-4 h-4" /> Screen Applications
          </DoxaButton>
        }
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <KpiCard
          label="Active Campaigns"
          value={activeCampaigns.length}
          onClick={() => setActiveView('recruiter-campaigns')}
        />
        <KpiCard
          label="To Screen"
          value={toScreen.length}
          onClick={() => setActiveView('recruiter-screening')}
        />
        <KpiCard
          label="Scheduled Interviews"
          value={interviews.length}
          onClick={() => setActiveView('recruiter-screening')}
        />
        <KpiCard
          label="Ready for DRH"
          value={evaluatedOrShortlisted.length}
          onClick={() => setActiveView('recruiter-results')}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <DoxaCard peach className="space-y-3">
          <h3 className="text-[16px] font-bold flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-[#f5a25d]" />
            AI CV Analysis Highlights (Verified Projects vs Short Courses)
          </h3>
          {candidates.slice(0, 3).map((c) => (
            <div key={c.id} className="p-3.5 rounded-[12px] bg-white border border-[#eeeeee] space-y-1">
              <div className="flex justify-between items-center">
                <span className="font-bold text-[14px]">
                  {c.candidateName} · {c.jobTitle}
                </span>
                <StatusBadge status={c.aiMatchScore >= 80 ? 'approved' : 'pending'} label={`${c.aiMatchScore}%`} />
              </div>
              <p className="text-[12px] text-[#8a8a8a]">{c.aiAnalysisNote}</p>
            </div>
          ))}
        </DoxaCard>

        <DoxaCard className="space-y-3">
          <h3 className="text-[16px] font-bold">Active Hiring Campaigns</h3>
          {activeCampaigns.map((r) => (
            <div
              key={r.id}
              className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] flex justify-between items-center"
            >
              <div>
                <div className="font-bold text-[14px]">
                  {r.code} · {r.title}
                </div>
                <div className="text-[12px] text-[#8a8a8a]">
                  Channels: {r.searchStrategy?.channels.join(', ') ?? 'Doxa Portal'}
                </div>
              </div>
              <StatusBadge status="approved" label="LIVE" />
            </div>
          ))}
        </DoxaCard>
      </div>
    </div>
  );
};
