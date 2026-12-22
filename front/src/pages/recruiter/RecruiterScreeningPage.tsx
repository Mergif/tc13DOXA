import React, { useState } from 'react';
import { CheckCircle2, FileText, Loader2, Search, Sparkles, XCircle } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, ModalDialog, PageHeader, StatusBadge } from '../../components/ui';
import { CandidateApplication } from '../../types/doxa';
import * as B from '../../api/backend';
import { errorMessage, openFile } from '../../api/client';
import type { SearchResult } from '../../api/types';

const SUGGESTION = {
  shortlist: { label: 'AI: SHORTLIST', badge: 'approved' },
  to_review: { label: 'AI: TO REVIEW', badge: 'pending' },
  not_a_fit: { label: 'AI: NOT A FIT', badge: 'rejected' },
} as const;
const VERDICT_COLOR: Record<string, string> = { met: 'text-[#4d6b1f]', partial: 'text-[#9b5a12]', not_met: 'text-[#a82414]' };

const AiPanel: React.FC<{ c: CandidateApplication }> = ({ c }) => {
  const [open, setOpen] = useState(false);
  const cv = c.aiScreening?.cv;
  const s = c.aiScreening?.screening;
  if (!s) {
    return (
      <div className="p-3 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] text-[13px] text-[#8a8a8a] flex items-center gap-2">
        <Sparkles className="w-4 h-4 text-[#f5a25d]" />
        {cv?.status === 'indexed'
          ? 'CV read by the AI. Run the AI screening of this posting to rank it.'
          : cv?.status === 'failed'
          ? `The AI could not read this CV${cv.error ? `: ${cv.error}` : ''}.`
          : cv?.status === 'unsupported'
          ? 'This CV format cannot be read by the AI (PDF only).'
          : 'The AI is reading the CV…'}
      </div>
    );
  }
  return (
    <div className="p-3 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] text-[13px] space-y-1.5">
      <div className="flex flex-wrap items-center gap-2 font-semibold">
        <Sparkles className="w-4 h-4 text-[#f5a25d]" />
        Rank #{s.rank} · match {Math.round(s.score * 100)}%
        {s.suggestion && <StatusBadge status={SUGGESTION[s.suggestion].badge} label={SUGGESTION[s.suggestion].label} />}
      </div>
      {s.reason && <p>{s.reason}</p>}
      {s.summary && <p className="text-[#8a8a8a]">{s.summary}</p>}
      {!!s.verdicts?.length && (
        <>
          <button type="button" className="text-[12.5px] underline cursor-pointer" onClick={() => setOpen((v) => !v)}>
            {open ? 'Hide' : 'Show'} requirement by requirement ({s.verdicts.length})
          </button>
          {open && (
            <ul className="space-y-1.5 pt-1">
              {s.verdicts.map((v) => (
                <li key={v.requirement_id}>
                  <span className={`font-semibold ${VERDICT_COLOR[v.verdict] ?? ''}`}>{v.verdict.replace('_', ' ')}</span> ·{' '}
                  {v.label} <span className="text-[#8a8a8a]">({v.level.toLowerCase().replace('_', ' ')})</span>
                  {v.note && <div className="text-[#6e6c67]">{v.note}</div>}
                  {v.evidence.map((e, i) => (
                    <blockquote key={i} className="border-l-2 border-[#f5a25d] pl-2 text-[12.5px] text-[#6e6c67] italic">
                      “{e.quote}”
                    </blockquote>
                  ))}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <p className="text-[11.5px] text-[#8a8a8a]">AI suggestion only: you make the decision.</p>
    </div>
  );
};

export const RecruiterScreeningPage: React.FC = () => {
  const { candidates, postings, screenCandidate, act, showToast } = useDoxa();
  const [rejectModalCand, setRejectModalCand] = useState<CandidateApplication | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [postingFilter, setPostingFilter] = useState<string>('all');
  const [question, setQuestion] = useState('');
  const [searching, setSearching] = useState(false);
  const [result, setResult] = useState<SearchResult | null>(null);

  const screenable = postings.filter((p) => ['published', 'closed'].includes(p.status));
  const queue = candidates
    .filter((c) => c.backendStatus === 'submitted' || c.backendStatus === 'under_review' || c.backendStatus === 'needs_information')
    .filter((c) => postingFilter === 'all' || c.postingId === postingFilter)
    .sort((a, b) => (a.aiScreening?.screening?.rank ?? 1e9) - (b.aiScreening?.screening?.rank ?? 1e9));
  const byId = new Map(candidates.map((c) => [c.id, c]));

  const runScreening = async (postingId: string) => {
    await act(() => B.postings.runScreening(postingId), 'AI screening started', 'Results appear here in a minute or two (you will be notified).');
  };

  const search = async (e: React.FormEvent) => {
    e.preventDefault();
    if (question.trim().length < 3) return;
    setSearching(true);
    try {
      setResult(await B.search.cvs(question.trim(), postingFilter === 'all' ? undefined : postingFilter));
    } catch (err) {
      showToast('Search failed', errorMessage(err), 'error');
    } finally {
      setSearching(false);
    }
  };

  const openCv = (c: CandidateApplication) =>
    c.cvDocumentId && openFile(`/applications/${c.id}/documents/${c.cvDocumentId}`).catch((e) => showToast('Cannot open the CV', errorMessage(e), 'error'));

  const handleRejectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rejectReason.trim() || !rejectModalCand) return;
    await screenCandidate(rejectModalCand.id, 'reject', rejectReason.trim());
    setRejectModalCand(null);
  };

  return (
    <div>
      <PageHeader
        eyebrow="RECRUITER / AI CV SCREENING"
        title="Candidate Applications & AI CV Analysis"
        subtitle="The AI reads each CV against the posting's requirements and quotes its evidence. It suggests; you decide. Rejections require a reason."
      />

      <div className="flex flex-wrap items-center gap-2 mb-4">
        <select
          value={postingFilter}
          onChange={(e) => setPostingFilter(e.target.value)}
          className="h-[38px] px-3 rounded-[10px] border border-[#eeeeee] bg-white text-[13px]"
        >
          <option value="all">All postings ({candidates.length} applications)</option>
          {postings.map((p) => (
            <option key={p.id} value={p.id}>
              {p.current_title ?? 'Posting'} ({candidates.filter((c) => c.postingId === p.id).length})
            </option>
          ))}
        </select>
        {screenable
          .filter((p) => postingFilter === 'all' || p.id === postingFilter)
          .map((p) => (
            <DoxaButton key={p.id} size="sm" onClick={() => runScreening(p.id)}>
              <Sparkles className="w-4 h-4" /> Rank with AI{postingFilter === 'all' ? `: ${p.current_title ?? ''}` : ''}
            </DoxaButton>
          ))}
      </div>

      <DoxaCard className="mb-5 space-y-3">
        <form onSubmit={search} className="flex flex-wrap gap-2">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask the CVs, e.g. Who has worked with Power BI in a bank?"
            className="flex-1 min-w-[260px] h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
          />
          <DoxaButton type="submit" disabled={searching || question.trim().length < 3}>
            {searching ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />} Search CVs
          </DoxaButton>
        </form>
        {result && (
          <div className="space-y-2 text-[13px]">
            <p>
              <strong>{result.answer}</strong> <span className="text-[#8a8a8a]">({result.searched_cvs} CVs searched)</span>
            </p>
            {result.warnings.map((w, i) => (
              <p key={i} className="text-[#9b5a12]">⚠ {w}</p>
            ))}
            {result.hits.map((h) => (
              <div key={h.application_id} className="p-2.5 rounded-[8px] border border-[#eeeeee]">
                <div className="font-semibold">
                  {h.candidate_name} · {h.match} · {byId.get(h.application_id)?.jobTitle}
                </div>
                <div className="text-[#6e6c67]">{h.why}</div>
                {h.evidence.slice(0, 3).map((e, i) => (
                  <blockquote key={i} className="border-l-2 border-[#f5a25d] pl-2 text-[12.5px] italic text-[#6e6c67]">
                    “{e.quote}”
                  </blockquote>
                ))}
              </div>
            ))}
          </div>
        )}
      </DoxaCard>

      <div className="space-y-4">
        {queue.length === 0 ? (
          <DoxaCard className="text-center py-10 space-y-1.5">
            <CheckCircle2 className="w-7 h-7 text-[#a9b77e] mx-auto" />
            <p className="text-[15px] font-bold">All applications screened!</p>
            <p className="text-[13px] text-[#8a8a8a]">Screened candidates have moved out of this queue.</p>
          </DoxaCard>
        ) : (
          queue.map((c) => (
            <DoxaCard key={c.id} className="space-y-3">
              <div className="flex flex-wrap justify-between items-start gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-[17px] font-bold">{c.candidateName}</h3>
                    <StatusBadge status="info" label={(c.backendStatus ?? c.stage).replace('_', ' ').toUpperCase()} />
                  </div>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {c.jobTitle} · {c.candidateEmail} · Applied {c.appliedAt}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <DoxaButton size="sm" variant="outline" onClick={() => openCv(c)} disabled={!c.cvDocumentId}>
                    <FileText className="w-4 h-4" /> CV
                  </DoxaButton>
                  <DoxaButton size="sm" variant="secondary" onClick={() => screenCandidate(c.id, 'shortlist')}>
                    <CheckCircle2 className="w-4 h-4" /> Shortlist
                  </DoxaButton>
                  <DoxaButton
                    size="sm"
                    variant="danger"
                    onClick={() => {
                      setRejectModalCand(c);
                      setRejectReason(c.aiScreening?.screening?.suggestion === 'not_a_fit' ? c.aiScreening.screening.reason : '');
                    }}
                  >
                    <XCircle className="w-4 h-4" /> Reject
                  </DoxaButton>
                </div>
              </div>
              <AiPanel c={c} />
            </DoxaCard>
          ))
        )}
      </div>

      <ModalDialog
        open={!!rejectModalCand}
        onClose={() => setRejectModalCand(null)}
        title={`Reject ${rejectModalCand?.candidateName ?? ''}`}
        subtitle="A rejection reason is mandatory for audit & candidate transparency."
      >
        <form onSubmit={handleRejectSubmit} className="space-y-4">
          <div>
            <label className="block text-[13px] font-semibold mb-1">Mandatory Rejection Reason *</label>
            <select
              value=""
              onChange={(e) => e.target.value && setRejectReason(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px] mb-2"
            >
              <option value="">Select a standard reason...</option>
              <option value="Missing essential day-1 requirement">Missing essential day-1 requirement</option>
              <option value="Insufficient relevant experience">Insufficient relevant experience</option>
              <option value="Profile does not match the position">Profile does not match the position</option>
            </select>
            <textarea
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Or enter a detailed reason..."
              className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              required
              minLength={3}
            />
          </div>
          <div className="flex justify-end gap-2">
            <DoxaButton type="button" variant="outline" onClick={() => setRejectModalCand(null)}>
              Cancel
            </DoxaButton>
            <DoxaButton type="submit" variant="danger">
              Confirm Rejection
            </DoxaButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
