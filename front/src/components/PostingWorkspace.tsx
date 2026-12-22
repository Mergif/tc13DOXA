import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, ExternalLink, Loader2, RefreshCw, Sparkles } from 'lucide-react';
import { useDoxa } from '../context/DoxaContext';
import { DoxaButton, StatusBadge } from './ui';
import * as B from '../api/backend';
import { errorMessage } from '../api/client';
import type { BChannelPlan, BPosting, BVersion, PostingContent, Terms } from '../api/types';

const STATUS_LABEL: Record<BPosting['status'], string> = {
  draft: 'Draft',
  pending_hr: 'Waiting for HR',
  hr_approved: 'Approved by HR',
  hr_refused: 'Refused by HR',
  published: 'Published',
  closed: 'Closed',
  cancelled: 'Cancelled',
};
const STATUS_BADGE: Record<BPosting['status'], 'pending' | 'approved' | 'rejected' | 'info' | 'neutral' | 'warning'> = {
  draft: 'info',
  pending_hr: 'pending',
  hr_approved: 'approved',
  hr_refused: 'rejected',
  published: 'approved',
  closed: 'neutral',
  cancelled: 'neutral',
};
const DECISION_BADGE = { pending: 'pending', approved: 'approved', refused: 'rejected' } as const;

const input = 'w-full px-3 py-2 rounded-[8px] border border-[#e7e5e0] text-[13px] bg-white';
const EMPTY_TERMS: Terms = { contract_type: '', salary_range: '', work_mode: '', start_date: '' };

const Section: React.FC<{ title: string; children: React.ReactNode; right?: React.ReactNode }> = ({ title, children, right }) => (
  <div className="rounded-[10px] border border-[#eeeeee] bg-white p-3.5 space-y-2.5">
    <div className="flex items-center justify-between gap-2">
      <h4 className="text-[14px] font-bold">{title}</h4>
      {right}
    </div>
    {children}
  </div>
);

const Lines: React.FC<{ label: string; items?: { id?: string; text: string; learn_time?: string | null }[] }> = ({ label, items }) =>
  items?.length ? (
    <div>
      <div className="text-[12px] font-semibold uppercase text-[#8a8a8a]">{label}</div>
      <ul className="list-disc pl-5 text-[13px]">
        {items.map((x, i) => (
          <li key={x.id ?? i}>
            {x.text}
            {x.learn_time ? <span className="text-[#8a8a8a]"> · learnable in {x.learn_time}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  ) : null;

/**
 * One job posting, end to end: AI draft -> versions -> channel plan -> HR review -> publication.
 * mode "recruiter" edits and drives it; mode "hr" reviews what the recruiter submitted.
 */
export const PostingWorkspace: React.FC<{ postingId: string; mode: 'recruiter' | 'hr' }> = ({ postingId, mode }) => {
  const { refresh, showToast } = useDoxa();
  const [posting, setPosting] = useState<BPosting | null>(null);
  const [versions, setVersions] = useState<BVersion[]>([]);
  const [plans, setPlans] = useState<BChannelPlan[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [showFull, setShowFull] = useState(false);
  const [instruction, setInstruction] = useState('');
  const [terms, setTerms] = useState<Terms>(EMPTY_TERMS);
  const [editing, setEditing] = useState<PostingContent | null>(null);
  const [refuseNote, setRefuseNote] = useState('');
  const [hrNote, setHrNote] = useState('');
  const [deadline, setDeadline] = useState('');
  const [captions, setCaptions] = useState<Record<string, { selected: boolean; caption: string }>>({});
  const [links, setLinks] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    const p = await B.postings.get(postingId);
    setPosting(p);
    setVersions(await B.postings.versions(postingId).catch(() => []));
    if (p.current_version_id) {
      setPlans(await B.postings.plans(postingId, p.current_version_id).catch(() => []));
    } else {
      setPlans([]);
    }
    if (p.current_version?.terms) setTerms((t) => (t.contract_type || t.salary_range ? t : { ...EMPTY_TERMS, ...p.current_version!.terms }));
  }, [postingId]);

  useEffect(() => {
    load().catch((e) => showToast('Cannot load the posting', errorMessage(e), 'error'));
  }, [load, showToast]);

  const version = posting?.current_version ?? null;
  const plan = plans.find((x) => x.decision !== 'refused') ?? plans[0] ?? null;
  // The AI works in the background after a request/version approval: poll until its result is there.
  const waitingForAi =
    !!posting && posting.status === 'draft' && (!version || (version.decision === 'approved' && plans.length === 0));
  useEffect(() => {
    if (!waitingForAi) return;
    const t = setInterval(() => load().catch(() => undefined), 6000);
    return () => clearInterval(t);
  }, [waitingForAi, load]);

  useEffect(() => {
    if (!plan) return;
    setCaptions(
      Object.fromEntries(plan.channels.map((c) => [c.channel_id, { selected: c.selected, caption: c.final_caption ?? c.ai_caption ?? '' }]))
    );
  }, [plan?.id, plan?.channels]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (label: string, fn: () => Promise<unknown>, success?: string) => {
    setBusy(label);
    try {
      await fn();
      if (success) showToast(success);
      await load();
      await refresh();
      return true;
    } catch (e) {
      showToast('Action failed', errorMessage(e), 'error');
      return false;
    } finally {
      setBusy(null);
    }
  };

  if (!posting) {
    return (
      <div className="flex items-center gap-2 text-[13px] text-[#8a8a8a]">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading the posting…
      </div>
    );
  }

  const editable = mode === 'recruiter' && (posting.status === 'draft' || posting.status === 'hr_refused');
  const c = version?.content;
  const termsFilled = Object.values(terms).some((v) => v.trim());
  const spinner = (label: string) => (busy === label ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={STATUS_BADGE[posting.status]} label={STATUS_LABEL[posting.status]} />
        {version && <span className="text-[12px] text-[#8a8a8a]">Version {version.version_no} of {versions.length}</span>}
        {posting.application_deadline && (
          <span className="text-[12px] text-[#8a8a8a]">
            Deadline {new Date(posting.application_deadline).toLocaleDateString()}
          </span>
        )}
        <button type="button" onClick={() => load()} className="ml-auto text-[#8a8a8a] hover:text-[#232220] cursor-pointer" title="Reload">
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>

      {posting.status === 'hr_refused' && posting.hr_comment && (
        <div className="p-3 rounded-[10px] bg-[#fdf1f0] border border-[#f0c0bc] text-[13px]">
          <strong>HR refused:</strong> {posting.hr_comment}
        </div>
      )}

      {/* ---------- 1. The text of the posting */}
      {!version ? (
        <Section title="Job posting">
          <div className="flex items-center gap-2 text-[13px] text-[#8a8a8a]">
            <Sparkles className="w-4 h-4 text-[#f5a25d]" /> The AI is writing the first draft from the approved request…
          </div>
          {editable && (
            <DoxaButton size="sm" variant="outline" disabled={!!busy} onClick={() => run('draft', () => B.postings.draft(postingId, terms), 'Draft generated')}>
              {spinner('draft')} Generate it now
            </DoxaButton>
          )}
        </Section>
      ) : (
        <Section
          title={c?.title ?? version.title}
          right={<StatusBadge status={DECISION_BADGE[version.decision]} label={`Version ${version.decision}`} />}
        >
          {version.instruction && <div className="text-[12px] text-[#8a8a8a]">Instruction: “{version.instruction}”</div>}
          {!version.ready && !!version.missing.length && (
            <div className="text-[12.5px] text-[#9b5a12]">Missing before approval: {version.missing.join(', ')}</div>
          )}
          {editing ? (
            <div className="space-y-2">
              <input className={input} value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} />
              <textarea className={input} rows={3} value={editing.summary} onChange={(e) => setEditing({ ...editing, summary: e.target.value })} />
              <input
                className={input}
                placeholder="Locations, separated by commas (required before approval)"
                defaultValue={(editing.locations ?? []).join(', ')}
                onChange={(e) => setEditing({ ...editing, locations: e.target.value.split(',').map((x) => x.trim()).filter(Boolean) })}
              />
              <textarea className={input} rows={12} value={editing.full_text} onChange={(e) => setEditing({ ...editing, full_text: e.target.value })} />
              <div className="flex gap-2">
                <DoxaButton size="sm" disabled={!!busy} onClick={async () => (await run('edit', () => B.postings.edit(postingId, editing), 'New version saved')) && setEditing(null)}>
                  {spinner('edit')} Save as new version
                </DoxaButton>
                <DoxaButton size="sm" variant="outline" onClick={() => setEditing(null)}>Cancel</DoxaButton>
              </div>
            </div>
          ) : (
            <>
              <p className="text-[13px]">{c?.summary}</p>
              {!!c?.locations?.length && <div className="text-[12.5px] text-[#8a8a8a]">{c.locations.join(' · ')}</div>}
              <Lines label="Responsibilities" items={c?.responsibilities?.map((t) => ({ text: t }))} />
              <Lines label="Required" items={c?.required} />
              <Lines label="Trainable on the job" items={c?.trainable} />
              <Lines label="Bonus" items={c?.bonus} />
              {c?.terms && (
                <div className="text-[12.5px] text-[#6e6c67]">
                  {[c.terms.contract_type, c.terms.work_mode, c.terms.salary_range, c.terms.start_date].filter(Boolean).join(' · ')}
                </div>
              )}
              <button type="button" className="text-[12.5px] underline cursor-pointer" onClick={() => setShowFull((v) => !v)}>
                {showFull ? 'Hide' : 'Show'} the full text
              </button>
              {showFull && <pre className="whitespace-pre-wrap font-sans text-[13px] bg-[#faf9f7] p-3 rounded-[8px]">{c?.full_text}</pre>}
            </>
          )}

          {editable && !editing && (
            <div className="space-y-2 pt-2 border-t border-[#f0eee9]">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                {(['contract_type', 'work_mode', 'salary_range', 'start_date'] as const).map((k) => (
                  <input
                    key={k}
                    className={input}
                    placeholder={k.replace('_', ' ')}
                    value={terms[k]}
                    onChange={(e) => setTerms({ ...terms, [k]: e.target.value })}
                  />
                ))}
              </div>
              <div className="flex gap-2">
                <input
                  className={input}
                  value={instruction}
                  onChange={(e) => setInstruction(e.target.value)}
                  placeholder="Ask the AI for changes, e.g. shorter, more welcoming, in English…"
                />
                <DoxaButton
                  size="sm"
                  disabled={!!busy || (!instruction.trim() && !termsFilled)}
                  onClick={async () =>
                    (await run('regen', () => B.postings.regenerate(postingId, instruction.trim() || 'Update the terms', termsFilled ? terms : undefined), 'New version generated')) &&
                    setInstruction('')
                  }
                >
                  {spinner('regen')} <Sparkles className="w-3.5 h-3.5" /> Regenerate
                </DoxaButton>
              </div>
              <div className="flex flex-wrap gap-2">
                {version.decision === 'pending' && (
                  <DoxaButton size="sm" disabled={!!busy || !version.ready} onClick={() => run('approve', () => B.postings.approveVersion(postingId, version.id), 'Version approved: the AI is now proposing channels')}>
                    {spinner('approve')} <CheckCircle2 className="w-3.5 h-3.5" /> Approve this version
                  </DoxaButton>
                )}
                {c && <DoxaButton size="sm" variant="outline" onClick={() => setEditing({ ...c })}>Edit manually</DoxaButton>}
                {version.decision === 'pending' && (
                  <>
                    <input className={`${input} max-w-[260px]`} placeholder="Why refuse? (required)" value={refuseNote} onChange={(e) => setRefuseNote(e.target.value)} />
                    <DoxaButton size="sm" variant="danger" disabled={!!busy || refuseNote.trim().length < 3}
                      onClick={async () => (await run('refuse', () => B.postings.refuseVersion(postingId, version.id, refuseNote.trim()), 'Version refused')) && setRefuseNote('')}>
                      Refuse
                    </DoxaButton>
                  </>
                )}
              </div>
            </div>
          )}
        </Section>
      )}

      {/* ---------- 2. Where to publish (AI channel plan) */}
      {version?.decision === 'approved' && (
        <Section title="Publication channels" right={plan && <StatusBadge status={DECISION_BADGE[plan.decision]} label={`Plan ${plan.decision}`} />}>
          {!plan ? (
            <div className="flex flex-wrap items-center gap-2 text-[13px] text-[#8a8a8a]">
              <Sparkles className="w-4 h-4 text-[#f5a25d]" /> The AI is choosing the channels and writing the captions…
              {editable && (
                <DoxaButton size="sm" variant="outline" disabled={!!busy} onClick={() => run('plan', () => B.postings.newPlan(postingId, version.id), 'Channel plan generated')}>
                  {spinner('plan')} Generate it now
                </DoxaButton>
              )}
            </div>
          ) : (
            <>
              {plan.strategy_note && <p className="text-[13px]">{plan.strategy_note}</p>}
              {plan.warnings.map((w, i) => (
                <div key={i} className="text-[12.5px] text-[#9b5a12]">⚠ {w}</div>
              ))}
              <div className="space-y-2">
                {plan.channels.map((ch) => {
                  const local = captions[ch.channel_id] ?? { selected: ch.selected, caption: ch.final_caption ?? ch.ai_caption ?? '' };
                  const canEdit = editable && plan.decision === 'pending';
                  return (
                    <div key={ch.channel_id} className={`p-2.5 rounded-[8px] border ${local.selected ? 'border-[#cfdcae] bg-[#f7faf0]' : 'border-[#eeeeee]'}`}>
                      <label className="flex items-center gap-2 text-[13px] font-semibold">
                        <input
                          type="checkbox"
                          disabled={!canEdit}
                          checked={local.selected}
                          onChange={(e) => setCaptions({ ...captions, [ch.channel_id]: { ...local, selected: e.target.checked } })}
                        />
                        {ch.name}
                        <span className="font-normal text-[#8a8a8a]">· {ch.type} · fit {ch.fit}{ch.recommended ? ' · recommended' : ''}</span>
                        {ch.published_at && <StatusBadge status="approved" label="Posted" />}
                      </label>
                      <div className="text-[12px] text-[#8a8a8a] pl-6">{ch.reason}</div>
                      {local.selected &&
                        (canEdit ? (
                          <textarea
                            className={`${input} mt-1.5`}
                            rows={3}
                            value={local.caption}
                            onChange={(e) => setCaptions({ ...captions, [ch.channel_id]: { ...local, caption: e.target.value } })}
                          />
                        ) : (
                          <p className="text-[12.5px] whitespace-pre-wrap pl-6 mt-1">{ch.final_caption ?? ch.ai_caption}</p>
                        ))}
                      {mode === 'recruiter' && posting.status === 'published' && ch.selected && !ch.published_at && (
                        <div className="flex gap-2 pl-6 mt-1.5">
                          <input className={input} placeholder="Link to the post (optional)" value={links[ch.channel_id] ?? ''}
                            onChange={(e) => setLinks({ ...links, [ch.channel_id]: e.target.value })} />
                          <DoxaButton size="sm" variant="outline" disabled={!!busy}
                            onClick={() => run('pub-' + ch.channel_id, () => B.postings.recordPublication(postingId, ch.channel_id, links[ch.channel_id]), `Marked as posted on ${ch.name}`)}>
                            <ExternalLink className="w-3.5 h-3.5" /> Mark as posted
                          </DoxaButton>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
              {editable && plan.decision === 'pending' && (
                <div className="flex flex-wrap gap-2">
                  <DoxaButton size="sm" variant="outline" disabled={!!busy}
                    onClick={() => run('save-plan', () => B.postings.updatePlan(postingId, plan.id,
                      Object.entries(captions).map(([channel_id, v]) => ({ channel_id, selected: v.selected, final_caption: v.selected ? v.caption : undefined }))), 'Channels saved')}>
                    {spinner('save-plan')} Save changes
                  </DoxaButton>
                  <DoxaButton size="sm" disabled={!!busy}
                    onClick={() => run('approve-plan', async () => {
                      await B.postings.updatePlan(postingId, plan.id,
                        Object.entries(captions).map(([channel_id, v]) => ({ channel_id, selected: v.selected, final_caption: v.selected ? v.caption : undefined })));
                      await B.postings.approvePlan(postingId, plan.id);
                    }, 'Channel plan approved')}>
                    {spinner('approve-plan')} <CheckCircle2 className="w-3.5 h-3.5" /> Approve the plan
                  </DoxaButton>
                </div>
              )}
            </>
          )}
        </Section>
      )}

      {/* ---------- 3. HR review and publication */}
      {editable && version?.decision === 'approved' && plan?.decision === 'approved' && (
        <DoxaButton disabled={!!busy} onClick={() => run('submit', () => B.postings.submit(postingId, plan.id), 'Sent to the HR Director')}>
          {spinner('submit')} Submit to HR for approval
        </DoxaButton>
      )}

      {mode === 'hr' && posting.status === 'pending_hr' && (
        <Section title="Your decision">
          <textarea className={input} rows={2} placeholder="Comment (required to refuse: tell the recruiter what to change)" value={hrNote} onChange={(e) => setHrNote(e.target.value)} />
          <div className="flex gap-2">
            <DoxaButton size="sm" disabled={!!busy} onClick={() => run('hr-approve', () => B.postings.hrApprove(postingId, hrNote.trim() || undefined), 'Posting approved')}>
              {spinner('hr-approve')} Approve the posting
            </DoxaButton>
            <DoxaButton size="sm" variant="danger" disabled={!!busy || !hrNote.trim()} onClick={() => run('hr-refuse', () => B.postings.hrRefuse(postingId, hrNote.trim()), 'Posting sent back to the recruiter')}>
              {spinner('hr-refuse')} Refuse
            </DoxaButton>
          </div>
        </Section>
      )}

      {mode === 'recruiter' && posting.status === 'hr_approved' && (
        <Section title="Publish">
          <div className="flex flex-wrap items-center gap-2">
            <label className="text-[13px]">Applications close on</label>
            <input type="date" className={`${input} max-w-[180px]`} value={deadline} min={new Date(Date.now() + 86400000).toISOString().slice(0, 10)} onChange={(e) => setDeadline(e.target.value)} />
            <DoxaButton size="sm" disabled={!!busy || !deadline}
              onClick={() => run('publish', () => B.postings.publish(postingId, new Date(`${deadline}T23:59:00`).toISOString()), 'Published: candidates can apply now')}>
              {spinner('publish')} Publish on the career page
            </DoxaButton>
          </div>
        </Section>
      )}

      {mode === 'recruiter' && posting.status === 'published' && (
        <DoxaButton size="sm" variant="outline" disabled={!!busy} onClick={() => run('close', () => B.postings.close(postingId), 'Applications closed')}>
          Close applications
        </DoxaButton>
      )}
    </div>
  );
};
