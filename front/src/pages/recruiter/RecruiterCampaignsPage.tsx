import React, { useState } from 'react';
import { ChevronDown, ChevronUp, Sparkles } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';
import { PostingWorkspace } from '../../components/PostingWorkspace';
import * as B from '../../api/backend';

/** Recruiter: one card per approved request, with its job posting workspace. */
export const RecruiterCampaignsPage: React.FC = () => {
  const { requests, postings, act } = useDoxa();
  const [openId, setOpenId] = useState<string | null>(null);

  const approved = requests.filter((r) => ['approved', 'in_recruitment', 'completed'].includes(r.status));
  const postingOf = (requestId: string) =>
    postings
      .filter((p) => p.recruitment_request_id === requestId && p.status !== 'cancelled')
      .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];

  return (
    <div>
      <PageHeader
        eyebrow="RECRUITER / CAMPAIGNS & JOB OFFERS"
        title="Job postings"
        subtitle="Each approved request gets an AI-written posting. Review it, choose the channels, send it to HR, then publish."
      />
      {approved.length === 0 && (
        <DoxaCard>
          <p className="text-[13px] text-[#8a8a8a]">No approved request yet. Postings appear here once the HR Director approves a request.</p>
        </DoxaCard>
      )}
      <div className="space-y-4">
        {approved.map((r) => {
          const posting = postingOf(r.id);
          const open = openId === r.id;
          return (
            <DoxaCard key={r.id} className="space-y-3">
              <div className="flex flex-wrap justify-between items-start gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-[12px] font-bold text-[#8a8a8a]">{r.code}</span>
                    <StatusBadge status={posting ? 'info' : 'pending'} label={posting ? (posting.current_title ? 'POSTING' : 'AI DRAFTING') : 'NO POSTING'} />
                  </div>
                  <h3 className="text-[18px] font-bold mt-1">{posting?.current_title || r.title}</h3>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {r.department} · {r.locations.join(', ') || 'location to define'} · {r.headcount} position(s)
                  </p>
                </div>
                {posting ? (
                  <DoxaButton size="sm" variant={open ? 'outline' : 'secondary'} onClick={() => setOpenId(open ? null : r.id)}>
                    {open ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />} {open ? 'Close' : 'Open workspace'}
                  </DoxaButton>
                ) : (
                  <DoxaButton size="sm" onClick={() => act(() => B.postings.create(r.id), 'Posting created', 'The AI draft can now be generated.')}>
                    <Sparkles className="w-4 h-4" /> Create the posting
                  </DoxaButton>
                )}
              </div>
              {open && posting && <PostingWorkspace postingId={posting.id} mode="recruiter" />}
            </DoxaCard>
          );
        })}
      </div>
    </div>
  );
};
