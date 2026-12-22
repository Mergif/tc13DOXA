import React, { useRef } from 'react';
import { FileText, Upload } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader } from '../../components/ui';
import * as B from '../../api/backend';

export const CandidateProfilePage: React.FC = () => {
  const { currentUser, documents, candidateProfile, act, showToast } = useDoxa();
  const fileInput = useRef<HTMLInputElement>(null);

  const upload = async (file?: File) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      showToast('PDF only', 'Please upload your CV as a PDF file.', 'warning');
      return;
    }
    await act(async () => {
      if (!candidateProfile) await B.candidates.createMe('Not specified');
      return B.candidates.upload(file, 'cv');
    }, 'CV uploaded', 'It will be used for your next applications.');
    if (fileInput.current) fileInput.current.value = '';
  };

  const cvs = documents.filter((d) => !d.is_archived).sort((a, b) => b.uploaded_at.localeCompare(a.uploaded_at));

  return (
    <div>
      <PageHeader eyebrow="CANDIDATE / DOCUMENTS & PROFILE" title="My Profile & CV" subtitle="Your latest CV is used when you apply." />
      <DoxaCard className="max-w-xl space-y-4">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-full bg-[#fdebdd] flex items-center justify-center font-bold">{currentUser.initials}</div>
          <div>
            <div className="font-bold text-[16px]">{currentUser.name}</div>
            <div className="text-[13px] text-[#8a8a8a]">
              {currentUser.email}
              {candidateProfile?.location ? ` · ${candidateProfile.location}` : ''}
            </div>
          </div>
        </div>
        <div className="space-y-2">
          {cvs.length === 0 && <p className="text-[13px] text-[#8a8a8a]">No document yet.</p>}
          {cvs.map((d, i) => (
            <div key={d.id} className="flex items-center gap-2 text-[13px]">
              <FileText className="w-4 h-4 text-[#8a8a8a]" />
              <span className="font-semibold">{d.original_filename}</span>
              <span className="text-[#8a8a8a]">
                {d.document_type.replace('_', ' ')} · {new Date(d.uploaded_at).toLocaleDateString()}
                {i === 0 && d.document_type === 'cv' ? ' · used for applications' : ''}
              </span>
            </div>
          ))}
        </div>
        <input ref={fileInput} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => upload(e.target.files?.[0])} />
        <DoxaButton size="sm" variant="outline" onClick={() => fileInput.current?.click()}>
          <Upload className="w-3.5 h-3.5" /> Upload a new CV (PDF)
        </DoxaButton>
      </DoxaCard>
    </div>
  );
};
