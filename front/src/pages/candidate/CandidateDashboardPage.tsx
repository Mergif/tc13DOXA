import React, { useState } from 'react';
import { CalendarClock, FileText, MapPin, Send } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, KpiCard, ModalDialog, PageHeader, StatusBadge } from '../../components/ui';
import type { BJob } from '../../api/types';

const MAX_CV_BYTES = 5 * 1024 * 1024; // same limit as the backend (MAX_UPLOAD_BYTES)

export const CandidateDashboardPage: React.FC = () => {
  const { currentUser, setActiveView, jobs, candidates, interviews, documents, candidateProfile, applyToJob, showToast } =
    useDoxa();
  const [applyTarget, setApplyTarget] = useState<BJob | null>(null);
  const [openJob, setOpenJob] = useState<BJob | null>(null);
  const [cvFile, setCvFile] = useState<File | null>(null);
  const [location, setLocation] = useState('');
  const [sending, setSending] = useState(false);

  const latestCv = documents
    .filter((d) => d.document_type === 'cv' && !d.is_archived)
    .sort((a, b) => b.uploaded_at.localeCompare(a.uploaded_at))[0];
  const appliedTo = new Set(candidates.map((c) => c.postingId)); // one application per job, even withdrawn
  const upcoming = interviews.filter((i) => i.status === 'scheduled' || i.status === 'confirmed');

  const pickFile = (file: File | null) => {
    if (file && !file.name.toLowerCase().endsWith('.pdf')) {
      showToast('PDF only', 'Please upload your CV as a PDF file.', 'warning');
      return;
    }
    if (file && file.size > MAX_CV_BYTES) {
      showToast('File too large', 'The CV must be under 5 MB.', 'warning');
      return;
    }
    setCvFile(file);
  };

  const handleApply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!applyTarget) return;
    if (!cvFile && !latestCv) {
      showToast('CV required', 'Attach your CV (PDF) to apply.', 'warning');
      return;
    }
    setSending(true);
    const ok = await applyToJob({ postingId: applyTarget.id, cvFile, location });
    setSending(false);
    if (ok) setApplyTarget(null);
  };

  return (
    <div>
      <PageHeader
        eyebrow="CANDIDATE PORTAL"
        title={`Welcome, ${currentUser.name}`}
        subtitle="Browse open positions, apply with your CV, and follow every application transparently."
      />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <KpiCard label="My Applications" value={candidates.length} onClick={() => setActiveView('candidate-applications')} />
        <KpiCard label="Upcoming Interviews" value={upcoming.length} onClick={() => setActiveView('candidate-interviews')} />
        <KpiCard label="Open Positions" value={jobs.length} />
      </div>

      <h3 className="text-[18px] font-bold mb-3">Open Positions at Doxa</h3>
      {jobs.length === 0 && (
        <DoxaCard>
          <p className="text-[13px] text-[#8a8a8a]">No open positions right now. Come back soon!</p>
        </DoxaCard>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {jobs.map((job) => {
          const applied = appliedTo.has(job.id);
          return (
            <DoxaCard key={job.id} className="flex flex-col justify-between gap-3">
              <div>
                <div className="flex justify-between items-start">
                  <span className="text-[12px] font-bold text-[#8a8a8a] flex items-center gap-1">
                    <CalendarClock className="w-3.5 h-3.5" /> Apply before{' '}
                    {new Date(job.application_deadline).toLocaleDateString()}
                  </span>
                  <StatusBadge status="approved" label={applied ? 'APPLIED' : 'OPEN'} />
                </div>
                <h4 className="text-[17px] font-bold mt-1">{job.title}</h4>
                {!!job.content.locations?.length && (
                  <p className="text-[13px] text-[#8a8a8a] flex items-center gap-1">
                    <MapPin className="w-3.5 h-3.5" /> {job.content.locations.join(', ')}
                  </p>
                )}
                <p className="text-[13px] mt-2 line-clamp-4">{job.content.summary}</p>
              </div>
              <div className="flex gap-2">
                <DoxaButton size="sm" variant="outline" onClick={() => setOpenJob(job)}>
                  <FileText className="w-3.5 h-3.5" /> Details
                </DoxaButton>
                <DoxaButton
                  size="sm"
                  disabled={applied}
                  onClick={() => {
                    setApplyTarget(job);
                    setCvFile(null);
                    setLocation('');
                  }}
                >
                  <Send className="w-3.5 h-3.5" /> {applied ? 'Already applied' : 'Apply'}
                </DoxaButton>
              </div>
            </DoxaCard>
          );
        })}
      </div>

      <ModalDialog open={!!openJob} onClose={() => setOpenJob(null)} title={openJob?.title ?? ''} subtitle="Job description">
        <pre className="whitespace-pre-wrap font-sans text-[13px] leading-relaxed max-h-[60vh] overflow-y-auto">
          {openJob?.content.full_text || openJob?.content.summary}
        </pre>
      </ModalDialog>

      <ModalDialog
        open={!!applyTarget}
        onClose={() => setApplyTarget(null)}
        title={`Apply for ${applyTarget?.title ?? ''}`}
        subtitle="Your CV is read by our recruiters (with AI assistance). Only PDF files are accepted."
      >
        <form onSubmit={handleApply} className="space-y-3">
          {!candidateProfile && (
            <div>
              <label className="block text-[13px] font-semibold mb-1">Your city *</label>
              <input
                required
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="e.g. Algiers"
                className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              />
            </div>
          )}
          <div>
            <label className="block text-[13px] font-semibold mb-1">CV (PDF){latestCv ? '' : ' *'}</label>
            {latestCv && !cvFile && (
              <p className="text-[12px] text-[#8a8a8a] mb-1">
                Your latest CV will be used: <strong>{latestCv.original_filename}</strong>. Choose a file to send a new one.
              </p>
            )}
            <input
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
              className="w-full text-[13px]"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <DoxaButton type="button" variant="outline" onClick={() => setApplyTarget(null)}>
              Cancel
            </DoxaButton>
            <DoxaButton type="submit" disabled={sending}>
              {sending ? 'Sending…' : 'Submit Application'}
            </DoxaButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};
