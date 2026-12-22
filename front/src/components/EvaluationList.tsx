import React from 'react';
import { useDoxa } from '../context/DoxaContext';
import type { EvaluationSummary } from '../api/useEvaluationSummaries';

const REC = { strong_hire: 'Strong hire', hire: 'Hire', no_hire: 'No hire', strong_no_hire: 'Strong no hire' } as const;

/** The submitted evaluation forms of one application: overall score out of 100, criteria out of 5. */
export const EvaluationList: React.FC<{ summary?: EvaluationSummary }> = ({ summary }) => {
  const { evaluators } = useDoxa(); // empty for managers: they see "Evaluator 1, 2..."
  if (!summary) return <p className="text-[13px] text-[#8a8a8a]">Loading the evaluations…</p>;
  if (!summary.evaluations.length) return <p className="text-[13px] text-[#8a8a8a]">No evaluations submitted yet.</p>;
  return (
    <div className="space-y-2">
      <p className="text-[13px] font-semibold">
        Average {summary.average_score ?? '—'}/100 · {summary.evaluation_count} evaluation(s)
      </p>
      {summary.evaluations.map((e, i) => {
        const person = evaluators.find((x) => x.id === e.evaluator_id);
        return (
          <div key={e.id} className="text-[13px] p-2.5 rounded-[8px] bg-[#fafafa] border border-[#eeeeee]">
            <strong>{person ? `${person.first_name} ${person.last_name}` : `Evaluator ${i + 1}`}</strong> ·{' '}
            {e.recommendation ? REC[e.recommendation] : '—'} · {e.overall_score ?? '—'}/100
            {!!e.criteria_scores?.length && (
              <div className="text-[#6e6c67]">
                {e.criteria_scores.map((c) => `${c.criterion} ${c.score}/5${c.comment ? ` (${c.comment})` : ''}`).join(' · ')}
              </div>
            )}
            {e.comments && <div className="text-[#6e6c67]">{e.comments}</div>}
          </div>
        );
      })}
    </div>
  );
};
