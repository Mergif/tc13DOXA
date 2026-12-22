import React, { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { useDoxa } from '../context/DoxaContext';
import { DoxaButton } from './ui';
import * as B from '../api/backend';

type Row = { criterion: string; weight: number };
const DEFAULT: Row[] = [
  { criterion: 'Technical skills', weight: 50 },
  { criterion: 'Communication', weight: 25 },
  { criterion: 'Motivation', weight: 25 },
];

/** The manager prepares the evaluation rubric of a posting (criteria whose weights add up to 100). */
export const RubricEditor: React.FC<{ postingId: string }> = ({ postingId }) => {
  const { act } = useDoxa();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [locked, setLocked] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    B.evaluations
      .rubric(postingId)
      .then((r) => {
        setRows(r.criteria?.map((c) => ({ criterion: c.criterion, weight: c.weight })) ?? DEFAULT);
        setSaved(!!r.criteria);
        setLocked(r.locked);
      })
      .catch(() => setRows(DEFAULT));
  }, [postingId]);

  if (!rows) return null;
  const total = rows.reduce((n, r) => n + (Number(r.weight) || 0), 0);
  const set = (i: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <div className="space-y-2 text-[13px]">
      <div className="font-semibold">
        Evaluation rubric {saved ? '' : <span className="text-[#9b5a12]">(not saved yet: evaluators need it)</span>}
        {locked && <span className="text-[#8a8a8a]"> · locked (evaluations were submitted)</span>}
      </div>
      {rows.map((r, i) => (
        <div key={i} className="flex gap-2 items-center">
          <input disabled={locked} value={r.criterion} onChange={(e) => set(i, { criterion: e.target.value })}
            className="flex-1 h-[34px] px-2 rounded-[8px] border border-[#e7e5e0]" />
          <input disabled={locked} type="number" min={1} max={100} value={r.weight} onChange={(e) => set(i, { weight: Number(e.target.value) })}
            className="w-[72px] h-[34px] px-2 rounded-[8px] border border-[#e7e5e0]" />
          <span className="text-[#8a8a8a]">%</span>
          {!locked && rows.length > 1 && (
            <button type="button" onClick={() => setRows(rows.filter((_, j) => j !== i))} className="text-[#8a8a8a] cursor-pointer">
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      ))}
      {!locked && (
        <div className="flex items-center gap-2">
          <DoxaButton size="sm" variant="outline" onClick={() => setRows([...rows, { criterion: '', weight: 0 }])}>
            <Plus className="w-3.5 h-3.5" /> Criterion
          </DoxaButton>
          <DoxaButton
            size="sm"
            disabled={total !== 100 || rows.some((r) => r.criterion.trim().length < 2)}
            onClick={async () => {
              const ok = await act(() => B.evaluations.setRubric(postingId, rows.map((r) => ({ ...r, criterion: r.criterion.trim() }))), 'Rubric saved');
              if (ok) setSaved(true);
            }}
          >
            Save rubric
          </DoxaButton>
          <span className={total === 100 ? 'text-[#4d6b1f]' : 'text-[#a82414]'}>Total {total}/100</span>
        </div>
      )}
    </div>
  );
};
