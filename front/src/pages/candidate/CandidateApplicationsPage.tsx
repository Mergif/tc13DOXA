import React, { useState } from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';
import * as B from '../../api/backend';

const DOCUMENT_TYPES = [
  ['cover_letter', 'Cover letter'],
  ['diploma', 'Diploma'],
  ['transcript', 'Transcript'],
  ['certificate', 'Certificate'],
  ['recommendation_letter', 'Recommendation letter'],
  ['other', 'Other'],
] as const;

/** The recruiter needs something: their message, the files already sent, and an upload form. */
const InformationRequest: React.FC<{ applicationId: string; message: string }> = ({ applicationId, message }) => {
  const { act, documents, showToast } = useDoxa();
  const [type, setType] = useState<string>('diploma');
  const [file, setFile] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [inputKey, setInputKey] = useState(0); // a new key empties the file input
  const sent = documents.filter((d) => d.application_id === applicationId);

  const pick = (f: File | null) => {
    const problem = !f ? '' : !/\.(pdf|docx)$/i.test(f.name) ? 'Only PDF or DOCX files are accepted.' : f.size > 5 * 1024 * 1024 ? 'The file must be under 5 MB.' : '';
    if (problem) showToast('File refused', problem, 'warning');
    setFile(problem ? null : f);
    if (problem) setInputKey((k) => k + 1);
  };
  const send = async () => {
    if (!file) return;
    setSending(true);
    const done = await act(() => B.applications.uploadDocument(applicationId, file, type), 'Document sent', 'The recruiter has been notified.');
    setSending(false);
    if (done) {
      setFile(null);
      setInputKey((k) => k + 1);
    }
  };

  return (
    <div className="p-3 rounded-[10px] bg-[#fff6e8] border border-[#f5d4a8] text-[13px] space-y-2">
      <p><strong>The recruiter needs information:</strong> {message}</p>
      {!!sent.length && <p>Already sent: {sent.map((d) => d.original_filename).join(', ')}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <select value={type} onChange={(e) => setType(e.target.value)} className="h-[36px] px-2 rounded-[8px] border border-[#e7e5e0] bg-white">
          {DOCUMENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <input key={inputKey} type="file" accept=".pdf,.docx" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        <DoxaButton size="sm" disabled={!file || sending} onClick={send}>{sending ? 'Sending…' : 'Send the document'}</DoxaButton>
      </div>
    </div>
  );
};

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
            {app.informationRequest && <InformationRequest applicationId={app.id} message={app.informationRequest} />}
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
