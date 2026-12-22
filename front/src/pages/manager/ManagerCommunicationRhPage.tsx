import React, { useState } from 'react';
import { Clock, MessageSquare, Send } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';

export const ManagerCommunicationRhPage: React.FC = () => {
  const { candidates, messages, sendMessage } = useDoxa();
  const [collabInput, setCollabInput] = useState('');

  const reqMessages = messages.filter(
    (m) => m.threadId === 'req-001' || m.threadId === 'cand-001'
  );

  return (
    <div>
      <PageHeader
        eyebrow="HIRING MANAGER / COMMUNICATION WITH HR"
        title="Communication with HR"
        subtitle="Direct collaboration thread with DRH Samira Khelifi and joint validation tracking."
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <DoxaCard className="space-y-4">
          <h3 className="text-[16px] font-bold flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-[#f5a25d]" />
            HR Collaboration Thread (REQ-2026-041 & Shortlist)
          </h3>
          <div className="space-y-3 max-h-[360px] overflow-y-auto">
            {reqMessages.map((m) => (
              <div key={m.id} className="p-3 rounded-[12px] bg-[#fafafa] border border-[#eeeeee]">
                <div className="flex justify-between items-center text-[12px] mb-1">
                  <span className="font-bold">{m.senderName}</span>
                  <span className="text-[#8a8a8a]">{m.timestamp}</span>
                </div>
                <p className="text-[13px]">{m.content}</p>
              </div>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!collabInput.trim()) return;
              sendMessage('req-001', 'REQ-2026-041 · Account Manager', collabInput.trim(), 'MANAGER');
              setCollabInput('');
            }}
            className="flex gap-2"
          >
            <input
              value={collabInput}
              onChange={(e) => setCollabInput(e.target.value)}
              placeholder="Write a message to DRH..."
              className="flex-1 h-[40px] px-3 rounded-[12px] border border-[#eeeeee] text-[13px]"
            />
            <DoxaButton type="submit" size="sm">
              <Send className="w-4 h-4" /> Send
            </DoxaButton>
          </form>
        </DoxaCard>

        <DoxaCard peach className="space-y-4">
          <h3 className="text-[16px] font-bold">Joint Validation Queue (Manager + DRH)</h3>
          {candidates
            .filter((c) => c.stage === 'shortlisted' || c.stage === 'manager_approved')
            .map((c) => (
              <div key={c.id} className="p-4 rounded-[12px] bg-white border border-[#eeeeee] space-y-2">
                <div className="flex justify-between items-center">
                  <div>
                    <div className="font-bold text-[14px]">{c.candidateName}</div>
                    <div className="text-[12px] text-[#8a8a8a]">{c.jobTitle}</div>
                  </div>
                  <StatusBadge
                    status={c.managerOpinion?.decision === 'approved' ? 'approved' : 'pending'}
                    label={
                      c.managerOpinion?.decision === 'approved'
                        ? 'Manager Validated'
                        : 'Awaiting Manager'
                    }
                  />
                </div>
                <div className="text-[12px] text-[#8a8a8a] flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5" />
                  DRH Final Sign-off:{' '}
                  {c.drhFinalDecision?.decision && c.drhFinalDecision.decision !== 'pending'
                    ? c.drhFinalDecision.decision.toUpperCase()
                    : 'Pending DRH final decision'}
                </div>
              </div>
            ))}
        </DoxaCard>
      </div>
    </div>
  );
};
