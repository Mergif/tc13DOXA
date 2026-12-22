import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import {
  DoxaButton,
  DoxaCard,
  ModalDialog,
  PageHeader,
  StatusBadge,
} from '../../components/ui';
import { RecruitmentRequest } from '../../types/doxa';
import { CreateRequestModal } from './CreateRequestModal';
import { RubricEditor } from '../../components/RubricEditor';

export const ManagerRequestsPage: React.FC = () => {
  const { requests, setActiveView } = useDoxa();
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [createOpen, setCreateOpen] = useState(false);
  const [selectedRequest, setSelectedRequest] = useState<RecruitmentRequest | null>(null);

  const filtered = requests.filter((r) =>
    statusFilter === 'all' ? true : r.status === statusFilter
  );

  const statusBadgeForRequest = (status: RecruitmentRequest['status']) => {
    switch (status) {
      case 'draft':
        return <StatusBadge status="info" label="DRAFT (AI ASSISTANT)" />;
      case 'pending_hr':
        return <StatusBadge status="pending" label="PENDING HR" />;
      case 'clarification_needed':
        return <StatusBadge status="clarification" label="CLARIFICATION (NOT REJECTED)" />;
      case 'approved':
      case 'in_recruitment':
        return <StatusBadge status="approved" label="APPROVED / ACTIVE" />;
      case 'rejected':
        return <StatusBadge status="rejected" label="REJECTED" />;
      case 'completed':
        return <StatusBadge status="neutral" label="COMPLETED" />;
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="HIRING MANAGER / RECRUITMENT REQUESTS"
        title="My Recruitment Requests"
        subtitle="Track submitted requests. Once sent to HR, requests are locked against direct edits to preserve audit consistency."
        actions={
          <DoxaButton onClick={() => setCreateOpen(true)}>
            <Plus className="w-4 h-4" /> New request
          </DoxaButton>
        }
      />

      <div className="flex flex-wrap gap-2 mb-5">
        {[
          { id: 'all', label: 'All' },
          { id: 'clarification_needed', label: 'Clarification Needed' },
          { id: 'pending_hr', label: 'Pending HR' },
          { id: 'in_recruitment', label: 'In Recruitment' },
        ].map((f) => (
          <button
            key={f.id}
            onClick={() => setStatusFilter(f.id)}
            className={`px-3.5 py-1.5 rounded-[10px] text-[13px] font-semibold border cursor-pointer ${
              statusFilter === f.id
                ? 'bg-[#f5a25d] border-[#f5a25d] text-[#2b2b2b]'
                : 'bg-white border-[#eeeeee] text-[#8a8a8a] hover:text-[#2b2b2b]'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="space-y-4">
        {filtered.map((req) => (
          <DoxaCard key={req.id} className="flex flex-col gap-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2.5">
                  <span className="text-[12px] font-bold text-[#8a8a8a]">{req.code}</span>
                  {statusBadgeForRequest(req.status)}
                  <span className="text-[12px] text-[#8a8a8a]">v{req.currentVersion}</span>
                </div>
                <h3 className="text-[18px] font-bold mt-1">{req.title}</h3>
                <p className="text-[13px] text-[#8a8a8a]">
                  {req.department} · {req.locations.join(', ')} · {req.headcount} position(s) · Min{' '}
                  {req.minExperienceYears} yr(s) exp
                </p>
              </div>

              <DoxaButton size="sm" variant="outline" onClick={() => setSelectedRequest(req)}>
                Timeline & Details
              </DoxaButton>
            </div>

            {req.status === 'clarification_needed' && req.clarificationNote && (
              <div className="p-3.5 rounded-[12px] bg-[#dcebfd] text-[#135cb0] text-[13px] font-medium">
                <strong>DRH Clarification Note:</strong> {req.clarificationNote}
              </div>
            )}
            {(req.status === 'draft' || req.status === 'clarification_needed') && (
              <DoxaButton size="sm" variant="outline" onClick={() => setActiveView('manager-ai')}>
                Continue with the AI assistant
              </DoxaButton>
            )}
            {req.evaluationConditions && (
              <p className="text-[13px]"><strong>For the evaluators:</strong> {req.evaluationConditions}</p>
            )}
            {req.postingId && <RubricEditor postingId={req.postingId} />}

            <div className="flex flex-wrap gap-2">
              {req.skills.map((s) => (
                <span
                  key={s.id}
                  className={`px-2.5 py-1 rounded-[8px] text-[12px] font-semibold ${
                    s.category === 'essential'
                      ? 'bg-[#fdebdd] text-[#2b2b2b]'
                      : 'bg-[#f4f4f4] text-[#8a8a8a]'
                  }`}
                >
                  {s.name} · {s.category === 'essential' ? 'Essential' : 'Trainable'}
                </span>
              ))}
            </div>
          </DoxaCard>
        ))}
      </div>

      <CreateRequestModal open={createOpen} onClose={() => setCreateOpen(false)} />

      <ModalDialog
        open={!!selectedRequest}
        onClose={() => setSelectedRequest(null)}
        title={selectedRequest ? `${selectedRequest.code} · ${selectedRequest.title}` : ''}
        subtitle="Full Request Timeline & Version History"
      >
        {selectedRequest && (
          <div className="space-y-4">
            <p className="text-[13px] text-[#2b2b2b]">{selectedRequest.reason}</p>
            <div className="space-y-2.5">
              <h4 className="text-[13px] font-bold uppercase text-[#8a8a8a]">Version History</h4>
              {selectedRequest.versions.map((v) => (
                <div
                  key={v.version}
                  className="p-3 rounded-[12px] border border-[#eeeeee] bg-[#fafafa] text-[13px]"
                >
                  <div className="flex justify-between font-semibold">
                    <span>
                      Version {v.version} · {v.updatedBy}
                    </span>
                    <span className="text-[#8a8a8a] text-[12px]">{v.updatedAt}</span>
                  </div>
                  <p className="text-[#8a8a8a] mt-1">{v.summary}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
};
