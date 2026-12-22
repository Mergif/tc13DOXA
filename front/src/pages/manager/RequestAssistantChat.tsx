import React, { useEffect, useRef, useState } from 'react';
import { Loader2, Plus, Send, Trash2 } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';
import * as B from '../../api/backend';
import { errorMessage } from '../../api/client';
import type { RequestReasonCode } from '../../api/types';

const REASONS: { value: RequestReasonCode; label: string }[] = [
  { value: 'new_position', label: 'New position' },
  { value: 'replacement', label: 'Replacement' },
  { value: 'activity_increase', label: 'Activity increase' },
];

const LEVEL_LABEL = { MUST_HAVE: 'Essential', TEACHABLE: 'Trainable', NICE_TO_HAVE: 'Bonus' } as const;

/**
 * The manager writes a recruitment request by chatting with the AI assistant (backend
 * /recruitment/requests/assistant). The conversation is saved on a DRAFT request, so it
 * survives a reload. When the assistant says the request is complete, the manager submits it.
 */
export const RequestAssistantChat: React.FC<{ compact?: boolean }> = ({ compact = false }) => {
  const { requests, currentUser, refresh, showToast, setActiveView } = useDoxa();
  const [activeId, setActiveId] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [pending, setPending] = useState<string | null>(null); // message being answered
  const [reason, setReason] = useState<RequestReasonCode>('new_position');
  const [department, setDepartment] = useState(currentUser.department);
  const [conditions, setConditions] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  // Chats in progress: my drafts, and my requests HR sent back for clarification.
  const open = requests.filter(
    (r) => r.managerId === currentUser.id && (r.status === 'draft' || r.status === 'clarification_needed')
  );
  const active = open.find((r) => r.id === activeId) ?? (activeId === 'new' ? undefined : open[0]);
  const chat = active?.assistant;
  const history = chat?.history ?? [];

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth' });
  }, [history.length, pending]);

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || pending) return;
    setInput('');
    setPending(message);
    try {
      const updated = active ? await B.requests.chat(active.id, message) : await B.requests.startChat(message);
      setActiveId(updated.id);
      await refresh();
    } catch (e) {
      setInput(message);
      showToast('The assistant could not answer', errorMessage(e), 'error');
    } finally {
      setPending(null);
    }
  };

  const submit = async () => {
    if (!active) return;
    setSubmitting(true);
    try {
      await B.requests.submit(active.id, reason, department || undefined, conditions.trim() || undefined);
      setConditions('');
      showToast('Request submitted', 'The HR Director has been notified.');
      setActiveId(null);
      await refresh();
      setActiveView('manager-requests');
    } catch (e) {
      showToast('Cannot submit yet', errorMessage(e), 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const discard = async () => {
    if (!active || active.status !== 'draft') return;
    try {
      await B.requests.discard(active.id);
      setActiveId('new');
      await refresh();
    } catch (e) {
      showToast('Cannot delete the draft', errorMessage(e), 'error');
    }
  };

  const job = active?.jobRequest;
  const text = compact ? 'text-[13px]' : 'text-[14px]';

  return (
    <div className="flex flex-col h-full min-h-0 gap-3">
      <div className="flex items-center gap-2 flex-wrap">
        {open.length > 1 && (
          <select
            value={active?.id ?? 'new'}
            onChange={(e) => setActiveId(e.target.value)}
            className="h-[34px] px-2 rounded-[8px] border border-[#eeeeee] bg-white text-[13px] max-w-[60%]"
          >
            {open.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title} {r.status === 'clarification_needed' ? '(to clarify)' : ''}
              </option>
            ))}
            <option value="new">New request…</option>
          </select>
        )}
        <DoxaButton size="sm" variant="outline" onClick={() => setActiveId('new')} disabled={!!pending}>
          <Plus className="w-3.5 h-3.5" /> New request
        </DoxaButton>
        {active?.status === 'draft' && (
          <DoxaButton size="sm" variant="outline" onClick={discard} disabled={!!pending}>
            <Trash2 className="w-3.5 h-3.5" /> Delete draft
          </DoxaButton>
        )}
      </div>

      {active?.status === 'clarification_needed' && active.hrComment && (
        <div className="p-3 rounded-[10px] bg-[#fff6e8] border border-[#f5d4a8] text-[13px]">
          <strong>HR asks:</strong> {active.hrComment}
        </div>
      )}

      <div className="flex-1 space-y-3 overflow-y-auto pr-1 min-h-0">
        {history.length === 0 && !pending && (
          <div className={`px-4 py-2.5 rounded-[14px] bg-white border border-[#eeeeee] ${text} max-w-[85%]`}>
            Describe the person you need to hire: the role, where, how many, and what they will do. I will ask the
            missing questions and separate essential skills from skills that can be learned on the job.
          </div>
        )}
        {history.map((m, i) => (
          <div key={i} className={`flex ${m.who === 'manager' ? 'justify-end' : 'justify-start'}`}>
            <div
              className={`px-4 py-2.5 rounded-[14px] ${text} max-w-[85%] whitespace-pre-wrap ${
                m.who === 'manager' ? 'bg-[#a9b77e] text-[#2b2b2b] font-medium' : 'bg-white border border-[#eeeeee]'
              }`}
            >
              {m.text}
            </div>
          </div>
        ))}
        {pending && (
          <>
            <div className="flex justify-end">
              <div className={`px-4 py-2.5 rounded-[14px] ${text} max-w-[85%] bg-[#a9b77e]/70 font-medium`}>{pending}</div>
            </div>
            <div className={`flex items-center gap-2 text-[#8a8a8a] ${text}`}>
              <Loader2 className="w-4 h-4 animate-spin" /> The assistant is thinking…
            </div>
          </>
        )}
        <div ref={bottom} />
      </div>

      {!!chat?.warnings?.length && (
        <ul className="text-[12px] text-[#9b5a12] list-disc pl-5">
          {chat.warnings.map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      )}

      {!compact && job && (job.title || job.requirements?.length) && (
        <div className="p-3 rounded-[10px] bg-white border border-[#eeeeee] text-[13px] space-y-1">
          <div className="font-bold">{job.title || 'Request in progress'}</div>
          {!!job.positions?.length && (
            <div>Positions: {job.positions.map((p) => `${p.count} × ${p.city}`).join(', ')}</div>
          )}
          {!!job.requirements?.length && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {job.requirements.map((q) => (
                <span key={q.id} title={q.reason} className="px-2 py-0.5 rounded-full bg-[#f4f2ee] text-[12px]">
                  {q.label} · {LEVEL_LABEL[q.level]}
                  {q.learn_time ? ` (${q.learn_time})` : ''}
                </span>
              ))}
            </div>
          )}
          {!chat?.ready && !!chat?.missing.length && (
            <div className="text-[#8a8a8a]">Still missing: {chat.missing.join(', ')}</div>
          )}
        </div>
      )}

      {chat?.ready ? (
        <div className="p-3 rounded-[10px] bg-[#eef3e2] border border-[#cfdcae] space-y-2">
          <div className="text-[13px] font-semibold">The request is complete. Submit it to HR?</div>
          <div className="flex flex-wrap gap-2">
            <select
              value={reason}
              onChange={(e) => setReason(e.target.value as RequestReasonCode)}
              className="h-[36px] px-2 rounded-[8px] border border-[#eeeeee] bg-white text-[13px]"
            >
              {REASONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
            <input
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              placeholder="Department"
              className="h-[36px] px-2 rounded-[8px] border border-[#eeeeee] bg-white text-[13px] flex-1 min-w-[120px]"
            />
            <DoxaButton size="sm" onClick={submit} disabled={submitting || !!pending}>
              {submitting ? 'Submitting…' : 'Submit to HR'}
            </DoxaButton>
          </div>
          <input
            value={conditions}
            onChange={(e) => setConditions(e.target.value)}
            maxLength={4000}
            placeholder={active?.evaluationConditions ? `For the evaluators: ${active.evaluationConditions}` : 'Conditions for the evaluators only (optional)'}
            className="w-full h-[36px] px-2 rounded-[8px] border border-[#eeeeee] bg-white text-[13px]"
          />
          <div className="text-[12px] text-[#6e6c67]">You can still send messages to change the request before submitting.</div>
        </div>
      ) : (
        !!chat?.quick_replies.length && (
          <div className="flex flex-wrap gap-1.5">
            {chat.quick_replies.map((q) => (
              <button
                key={q}
                type="button"
                disabled={!!pending}
                onClick={() => send(q)}
                className="px-3 py-1 rounded-full border border-[#e7e5e0] bg-white text-[12.5px] hover:border-[#f5a25d] cursor-pointer"
              >
                {q}
              </button>
            ))}
          </div>
        )
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
        className="flex gap-2 pt-2 border-t border-[#eeeeee]/60"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          maxLength={2000}
          disabled={!!pending}
          placeholder={history.length ? 'Answer the assistant…' : 'e.g. I need 2 data analysts in Algiers by March'}
          className={`flex-1 min-w-0 h-[42px] px-3.5 rounded-[12px] bg-white border border-[#eeeeee] ${text} focus:outline-none focus:border-[#f5a25d]`}
        />
        <DoxaButton type="submit" disabled={!!pending || !input.trim()}>
          <Send className="w-3.5 h-3.5" />
        </DoxaButton>
      </form>
    </div>
  );
};
