import React, { useEffect, useState } from 'react';
import { CheckCircle2, FileText, HelpCircle, Loader2, Search, Sparkles, XCircle } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, ModalDialog, PageHeader, StatusBadge } from '../../components/ui';
import { CandidateApplication } from '../../types/doxa';
import * as B from '../../api/backend';
import { errorMessage, openFile } from '../../api/client';
import type { BDocument, SearchResult } from '../../api/types';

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

/** Files the candidate sent after "Ask for information". Reloaded with the page data. */
const SentDocuments: React.FC<{ c: CandidateApplication }> = ({ c }) => {
  const { showToast } = useDoxa();
  const [docs, setDocs] = useState<BDocument[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
B.applications
      .documents(c.id)
      .then((d) => {
        if (!alive) return;
        setDocs(d.filter((x) => x.application_id === c.id));
        setFailed(false);
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [c, attempt]);
  return (
    <div className="flex flex-wrap items-center gap-2 text-[13px]">
      <strong>Information requested.</strong>
      {failed && (
        <>
          <span className="text-[#a82414]">The documents could not be loaded.</span>
          <DoxaButton size="sm" variant="outline" onClick={() => setAttempt((n) => n + 1)}>Try again</DoxaButton>
        </>
      )}
      {!docs && !failed && <span className="text-[#8a8a8a]">Loading the documents…</span>}
      {docs?.length === 0 && <span className="text-[#8a8a8a]">The candidate has not sent a document yet.</span>}
      {docs?.map((d) => (
        <DoxaButton key={d.id} size="sm" variant="outline"
          onClick={() => openFile(`/applications/${c.id}/documents/${d.id}`).catch((e) => showToast('Cannot open the file', errorMessage(e), 'error'))}>
          <FileText className="w-4 h-4" /> {d.original_filename}
        </DoxaButton>
      ))}
    </div>
  );
};

export const RecruiterScreeningPage: React.FC = () => {
  const { candidates, postings, screenCandidate, act, showToast } = useDoxa();
  const [decision, setDecision] = useState<{ cand: CandidateApplication; action: 'shortlist' | 'reject' } | null>(null);
  const [reason, setReason] = useState('');
  const [score, setScore] = useState('');
  const [saving, setSaving] = useState(false);
  const [asking, setAsking] = useState<CandidateApplication | null>(null);
  const [ask, setAsk] = useState('');
  const rejecting = decision?.action === 'reject';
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

  const openDecision = (cand: CandidateApplication, action: 'shortlist' | 'reject') => {
    const ai = cand.aiScreening?.screening;
    setScore(ai ? String(Math.round(ai.score * 100)) : ''); // a starting point: the recruiter confirms it
    setReason(action === 'reject' && ai?.suggestion === 'not_a_fit' ? ai.reason ?? '' : '');
    setDecision({ cand, action });
  };

  const submitQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!asking || saving || ask.trim().length < 3) return;
    setSaving(true);
    const done = await act(async () => {
      await B.applications.requestInformation(asking.id, ask.trim());
      return true;
    }, 'Information requested', 'The candidate has been notified.');
    setSaving(false);
    if (done) setAsking(null);
  };

  const submitDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!decision || saving || score === '' || (rejecting && reason.trim().length < 3)) return;
    setSaving(true);
    try {
      if (await screenCandidate(decision.cand.id, decision.action, Number(score), reason.trim() || undefined)) setDecision(null);
    } finally {
      setSaving(false);
    }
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
                  {c.backendStatus !== 'needs_information' && (
                    <DoxaButton size="sm" variant="outline" onClick={() => { setAsk(''); setAsking(c); }}>
                      <HelpCircle className="w-4 h-4" /> Ask for information
                    </DoxaButton>
                  )}
                  <DoxaButton size="sm" variant="secondary" onClick={() => openDecision(c, 'shortlist')}>
                    <CheckCircle2 className="w-4 h-4" /> Shortlist
                  </DoxaButton>
                  <DoxaButton
                    size="sm"
                    variant="danger"
                    onClick={() => openDecision(c, 'reject')}
                  >
                    <XCircle className="w-4 h-4" /> Reject
                  </DoxaButton>
                </div>
              </div>
              {c.backendStatus === 'needs_information' && <SentDocuments c={c} />}
              <AiPanel c={c} />
            </DoxaCard>
          ))
        )}
      </div>

      <ModalDialog
        open={!!asking}
        onClose={() => setAsking(null)}
        title={`Ask ${asking?.candidateName ?? ''} for information`}
        subtitle="The candidate sees your message and can send documents on this application."
      >
        <form onSubmit={submitQuestion} className="space-y-4">
          <textarea
            rows={3}
            value={ask}
            onChange={(e) => setAsk(e.target.value)}
            placeholder="e.g. Please send a copy of your diploma."
            className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            required
            minLength={3}
            maxLength={2000}
          />
          <div className="flex justify-end gap-2">
            <DoxaButton type="button" variant="outline" onClick={() => setAsking(null)}>Cancel</DoxaButton>
            <DoxaButton type="submit" disabled={saving}>Send to the candidate</DoxaButton>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={!!decision}
        onClose={() => setDecision(null)}
        title={`${rejecting ? 'Reject' : 'Shortlist'} ${decision?.cand.candidateName ?? ''}`}
        subtitle={rejecting ? 'A score and a reason are mandatory for audit & candidate transparency.' : 'Your score is saved with the screening review.'}
      >
        <form onSubmit={submitDecision} className="space-y-4">
          <div>
            <label className="block text-[13px] font-semibold mb-1">Your score (0-100) *</label>
            <input
              type="number"
              min={0}
              max={100}
              step={1}
              required
              value={score}
              onChange={(e) => setScore(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
            {decision?.cand.aiScreening?.screening && (
              <p className="text-[12px] text-[#8a8a8a] mt-1">Pre-filled with the AI match: change it if you disagree.</p>
            )}
          </div>
          <div>
            <label className="block text-[13px] font-semibold mb-1">{rejecting ? 'Mandatory Rejection Reason *' : 'Comment (optional)'}</label>
            {rejecting && <select
              value=""
              onChange={(e) => e.target.value && setReason(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px] mb-2"
            >
              <option value="">Select a standard reason...</option>
              <option value="Missing essential day-1 requirement">Missing essential day-1 requirement</option>
              <option value="Insufficient relevant experience">Insufficient relevant experience</option>
              <option value="Profile does not match the position">Profile does not match the position</option>
            </select>}
            <textarea
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={rejecting ? 'Or enter a detailed reason...' : 'Why this candidate stands out...'}
              className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              required={rejecting}
              minLength={rejecting ? 3 : undefined}
            />
          </div>
          <div className="flex justify-end gap-2">
            <DoxaButton type="button" variant="outline" onClick={() => setDecision(null)}>
              Cancel
            </DoxaButton>
            <DoxaButton type="submit" variant={rejecting ? 'danger' : 'secondary'} disabled={saving}>
              {rejecting ? 'Confirm Rejection' : 'Confirm Shortlist'}
            </DoxaButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
