import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaCard, PageHeader, StatusBadge } from '../../components/ui';

export const DrhVersionAuditPage: React.FC = () => {
  const { requests } = useDoxa();

  return (
    <div>
      <PageHeader
        eyebrow="DRH / CONSISTENCY & VERSION AUDIT"
        title="Job Description Version History"
        subtitle="Track every modification to job descriptions and criteria so evaluators always assess against the exact locked version."
      />
      <div className="space-y-4">
        {requests.map((r) => (
          <DoxaCard key={r.id} className="space-y-3">
            <div className="flex justify-between items-center">
              <h3 className="text-[17px] font-bold">
                {r.code} · {r.title}
              </h3>
              <StatusBadge status="info" label={`Locked at v${r.currentVersion}`} />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {r.versions.map((v) => (
                <div
                  key={v.version}
                  className="p-3.5 rounded-[12px] border border-[#eeeeee] bg-[#fafafa] text-[13px]"
                >
                  <div className="flex justify-between font-bold">
                    <span>Version {v.version}</span>
                    <span className="text-[#8a8a8a] text-[12px]">{v.updatedAt}</span>
                  </div>
                  <div className="text-[12px] text-[#8a8a8a] mb-1">By {v.updatedBy}</div>
                  <p>{v.summary}</p>
                </div>
              ))}
            </div>
          </DoxaCard>
        ))}
      </div>
    </div>
  );
};
