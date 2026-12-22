import React, { useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader } from '../../components/ui';

export const OpEvalUnavailabilityPage: React.FC = () => {
  const { interviews, declareUnavailability } = useDoxa();
  const [unavailDate, setUnavailDate] = useState('2026-12-22');
  const [unavailReason, setUnavailReason] = useState('Emergency client site visit');

  const handleSubmit = async () => {
    const planned = interviews.filter((i) => i.date === unavailDate && ['scheduled', 'confirmed', 'reschedule_requested'].includes(i.status));
    for (const i of planned) await declareUnavailability(i.id, unavailReason);
  };

  return (
    <div>
      <PageHeader
        eyebrow="OPERATIONAL EVALUATOR / AVAILABILITY"
        title="Declare Emergency Unavailability"
        subtitle="Automatically flags affected interviews and notifies the Recruiter & Candidates before anyone travels to the office."
      />
      <DoxaCard peach className="max-w-xl space-y-4">
        <div>
          <label className="block text-[13px] font-semibold mb-1">Unavailable Date *</label>
          <input
            type="date"
            value={unavailDate}
            onChange={(e) => setUnavailDate(e.target.value)}
            className="w-full h-[42px] px-3 rounded-[12px] bg-white border border-[#eeeeee] text-[14px]"
          />
        </div>
        <div>
          <label className="block text-[13px] font-semibold mb-1">Reason *</label>
          <input
            value={unavailReason}
            onChange={(e) => setUnavailReason(e.target.value)}
            className="w-full h-[42px] px-3 rounded-[12px] bg-white border border-[#eeeeee] text-[14px]"
          />
        </div>
        <DoxaButton variant="danger" onClick={handleSubmit}>
          <AlertTriangle className="w-4 h-4" /> Declare Unavailability & Notify All
        </DoxaButton>
      </DoxaCard>
    </div>
  );
};
