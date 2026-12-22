import React, { useState } from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaCard, PageHeader } from '../../components/ui';

export const AuditLogsPage: React.FC = () => {
  const { logs } = useDoxa();
  const [logFilter, setLogFilter] = useState<string>('all');

  const filteredLogs = logs.filter((l) => (logFilter === 'all' ? true : l.category === logFilter));

  return (
    <div>
      <PageHeader
        eyebrow="SHARED / AUDIT & TRACEABILITY"
        title="Complete Activity Logs (Audit Trail)"
        subtitle="Reconstruct any recruitment process end-to-end in seconds."
      />
      <div className="flex gap-2 mb-4">
        {['all', 'request', 'evaluation', 'interview', 'decision'].map((cat) => (
          <button
            key={cat}
            onClick={() => setLogFilter(cat)}
            className={`px-3 py-1.5 rounded-[10px] text-[12px] font-semibold border cursor-pointer ${
              logFilter === cat
                ? 'bg-[#f5a25d] border-[#f5a25d]'
                : 'bg-white border-[#eeeeee] text-[#8a8a8a]'
            }`}
          >
            {cat.toUpperCase()}
          </button>
        ))}
      </div>
      <div className="space-y-2.5">
        {filteredLogs.map((l) => (
          <DoxaCard key={l.id} className="py-3.5">
            <div className="flex flex-wrap justify-between items-center gap-2 text-[13px]">
              <div>
                <span className="font-bold">{l.actorName}</span>{' '}
                <span className="text-[#8a8a8a]">({l.actorRole})</span> ·{' '}
                <span className="font-semibold text-[#135cb0]">{l.action}</span> ·{' '}
                <span className="font-semibold">{l.target}</span>
              </div>
              <span className="text-[12px] text-[#8a8a8a]">{l.timestamp}</span>
            </div>
            <p className="text-[12px] text-[#8a8a8a] mt-1">{l.details}</p>
          </DoxaCard>
        ))}
      </div>
    </div>
  );
};
