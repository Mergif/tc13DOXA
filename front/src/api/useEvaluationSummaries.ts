import { useEffect, useState } from 'react';
import * as B from './backend';
import type { BEvaluation } from './types';

export interface EvaluationSummary {
  evaluation_count: number;
  average_score: number | null;
  evaluations: BEvaluation[];
}

/** Evaluation summaries (scores, recommendations) of the given applications, loaded on demand. */
export function useEvaluationSummaries(applicationIds: string[]): Record<string, EvaluationSummary> {
  const [summaries, setSummaries] = useState<Record<string, EvaluationSummary>>({});
  const key = [...applicationIds].sort().join(',');
  useEffect(() => {
    let alive = true;
    Promise.all(applicationIds.map((id) => B.applications.evaluationSummary(id).then((s) => [id, s] as const).catch(() => null))).then(
      (rows) => alive && setSummaries(Object.fromEntries(rows.filter((r): r is NonNullable<typeof r> => r !== null)))
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return summaries;
}
