import React, { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronUp } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';
import { PostingWorkspace } from '../../components/PostingWorkspace';

const REASON_LABEL = { replacement: 'Replacement', new_position: 'New position', activity_increase: 'Activity increase' };

export const DrhRequestsPage: React.FC = () => {
  const { requests, postings, drhReviewRequest } = useDoxa();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [openPosting, setOpenPosting] = useState<string | null>(null);

  const pendingReviewRequests = requests.filter((r) => r.status === 'pending_hr');
  const postingsToReview = postings.filter((p) => p.status === 'pending_hr');
  const note = (id: string) => (notes[id] ?? '').trim();

  return (
    <div>
      <PageHeader
        eyebrow="DRH / REQUESTS & REVIEW"
        title="Requests & Review"
        subtitle="Approve hiring requests (the AI then drafts the job posting), and approve the postings recruiters send you before they are published."
      />

      <h3 className="text-[17px] font-bold mb-3">Recruitment requests</h3>
      {pendingReviewRequests.length === 0 ? (
        <DoxaCard className="text-center py-10 space-y-2 mb-6">
          <CheckCircle2 className="w-8 h-8 text-[#a9b77e] mx-auto" />
          <h3 className="text-[16px] font-bold">All caught up!</h3>
          <p className="text-[13px] text-[#8a8a8a]">No recruitment request is waiting for your review.</p>
        </DoxaCard>
      ) : (
        <div className="space-y-4 mb-6">
          {pendingReviewRequests.map((r) => (
            <DoxaCard key={r.id} className="space-y-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-bold text-[#8a8a8a]">{r.code}</span>
                  <StatusBadge status="pending" label="PENDING HR" />
                  {r.reasonCode && <span className="text-[12px] text-[#8a8a8a]">{REASON_LABEL[r.reasonCode]}</span>}
                </div>
                <h3 className="text-[18px] font-bold mt-1">{r.title}</h3>
                <p className="text-[13px] text-[#8a8a8a]">
                  {r.department} · {r.locations.join(', ') || '—'} · {r.headcount} position(s)
                  {r.targetStartDate ? ` · needed by ${r.targetStartDate}` : ''}
                </p>
              </div>
              {r.reason && <p className="text-[13px]">{r.reason}</p>}
              {!!r.responsibilities.length && (
                <ul className="list-disc pl-5 text-[13px]">
                  {r.responsibilities.map((x, i) => (
                    <li key={i}>{x}</li>
                  ))}
                </ul>
              )}
              <div className="flex flex-wrap gap-2">
                {r.skills.map((s) => (
                  <span
                    key={s.id}
                    className={`px-2.5 py-1 rounded-[8px] text-[12px] font-semibold ${
                      s.category === 'essential' ? 'bg-[#fdebdd]' : 'bg-[#f4f4f4] text-[#8a8a8a]'
                    }`}
                  >
                    {s.name} ({s.category})
                  </span>
                ))}
              </div>
              <textarea
                rows={2}
                value={notes[r.id] ?? ''}
                onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })}
                placeholder="Comment for the manager (required to reject or ask for clarification)"
                className="w-full px-3 py-2 rounded-[8px] border border-[#e7e5e0] text-[13px]"
              />
              <div className="flex flex-wrap gap-2">
                <DoxaButton size="sm" variant="outline" disabled={!note(r.id)} onClick={() => drhReviewRequest(r.id, 'clarification_needed', note(r.id))}>
                  Return for Clarification
                </DoxaButton>
                <DoxaButton size="sm" variant="danger" disabled={!note(r.id)} onClick={() => drhReviewRequest(r.id, 'rejected', note(r.id))}>
                  Reject
                </DoxaButton>
                <DoxaButton size="sm" variant="secondary" onClick={() => drhReviewRequest(r.id, 'approved', note(r.id))}>
                  Approve & Open
                </DoxaButton>
              </div>
            </DoxaCard>
          ))}
        </div>
      )}

      <h3 className="text-[17px] font-bold mb-3">Job postings to approve</h3>
      {postingsToReview.length === 0 ? (
        <DoxaCard>
          <p className="text-[13px] text-[#8a8a8a]">No posting is waiting for your approval.</p>
        </DoxaCard>
      ) : (
        <div className="space-y-4">
          {postingsToReview.map((p) => (
            <DoxaCard key={p.id} className="space-y-3">
              <div className="flex justify-between items-center gap-3">
                <h3 className="text-[17px] font-bold">{p.current_title ?? 'Job posting'}</h3>
                <DoxaButton size="sm" variant="outline" onClick={() => setOpenPosting(openPosting === p.id ? null : p.id)}>
                  {openPosting === p.id ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />} Review
                </DoxaButton>
              </div>
              {openPosting === p.id && <PostingWorkspace postingId={p.id} mode="hr" />}
            </DoxaCard>
          ))}
        </div>
      )}
    </div>
  );
};
