import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaCard, PageHeader } from '../../components/ui';

export const SearchResultsPage: React.FC = () => {
  const { requests, candidates, globalSearchQuery } = useDoxa();
  const q = globalSearchQuery.trim().toLowerCase();

  const matchedReqs = requests.filter(
    (r) => r.title.toLowerCase().includes(q) || r.code.toLowerCase().includes(q)
  );
  const matchedCands = candidates.filter(
    (c) => c.candidateName.toLowerCase().includes(q) || c.jobTitle.toLowerCase().includes(q)
  );

  return (
    <div>
      <PageHeader
        eyebrow="SHARED / GLOBAL SEARCH"
        title={`Search Results for "${globalSearchQuery}"`}
        subtitle="Results across recruitment requests and candidate applications."
      />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <DoxaCard className="space-y-3">
          <h3 className="font-bold text-[15px]">Requests ({matchedReqs.length})</h3>
          {matchedReqs.map((r) => (
            <div key={r.id} className="p-3 rounded-[10px] bg-[#fafafa] border border-[#eeeeee]">
              <div className="font-bold text-[13px]">
                {r.code} · {r.title}
              </div>
              <div className="text-[12px] text-[#8a8a8a]">{r.department}</div>
            </div>
          ))}
        </DoxaCard>
        <DoxaCard className="space-y-3">
          <h3 className="font-bold text-[15px]">Candidates ({matchedCands.length})</h3>
          {matchedCands.map((c) => (
            <div key={c.id} className="p-3 rounded-[10px] bg-[#fafafa] border border-[#eeeeee]">
              <div className="font-bold text-[13px]">{c.candidateName}</div>
              <div className="text-[12px] text-[#8a8a8a]">{c.jobTitle}</div>
            </div>
          ))}
        </DoxaCard>
      </div>
    </div>
  );
};
