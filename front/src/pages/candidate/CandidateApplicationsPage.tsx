import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';
import * as B from '../../api/backend';

export const CandidateApplicationsPage: React.FC = () => {
  const { currentUser, candidates, act } = useDoxa();

  const myApplications = candidates.filter(
    (c) =>
      c.candidateEmail.toLowerCase() === currentUser.email.toLowerCase() ||
      c.candidateName === currentUser.name
  );

  return (
    <div>
      <PageHeader
        eyebrow="CANDIDATE / APPLICATION TRACKING"
        title="My Applications"
        subtitle="Real-time status for every role you applied to."
      />
      <div className="space-y-4">
        {myApplications.length === 0 && (
          <DoxaCard>
            <p className="text-[13px] text-[#8a8a8a]">You have not applied yet: see the open positions on your home page.</p>
          </DoxaCard>
        )}
        {myApplications.map((app) => (
          <DoxaCard key={app.id} className="space-y-2.5">
            <div className="flex flex-wrap justify-between items-start gap-3">
              <div>
                <h3 className="text-[18px] font-bold">{app.jobTitle}</h3>
                <p className="text-[13px] text-[#8a8a8a]">Applied on {app.appliedAt}</p>
              </div>
              <StatusBadge
                status={
                  app.stage === 'rejected' || app.stage === 'hr_final_rejected'
                    ? 'rejected'
                    : app.stage === 'hr_final_approved'
                    ? 'approved'
                    : 'info'
                }
                label={(app.backendStatus ?? app.stage).replace(/_/g, ' ').toUpperCase()}
              />
            </div>
            {app.backendStatus && !['accepted', 'rejected', 'withdrawn'].includes(app.backendStatus) && (
              <DoxaButton
                size="sm"
                variant="outline"
                onClick={() => window.confirm('Withdraw this application?') && act(() => B.applications.withdraw(app.id), 'Application withdrawn')}
              >
                Withdraw
              </DoxaButton>
            )}
            {app.rejectionReason && (
              <p className="text-[13px] text-[#a82414]">
                <strong>Feedback:</strong> {app.rejectionReason}
              </p>
            )}
          </DoxaCard>
        ))}
      </div>
    </div>
  );
};
