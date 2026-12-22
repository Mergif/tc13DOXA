import React, { useEffect, useState } from 'react';
import { ClipboardCheck } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader } from '../../components/ui';
import * as B from '../../api/backend';
import type { Rubric } from '../../api/backend';
import type { CandidateEvaluation } from '../../types/doxa';

type Recommendation = CandidateEvaluation['recommendation'];

/** Operational evaluator: score the candidate on the manager's rubric for the posting. */
export const OpEvalRubricPage: React.FC = () => {
  const { candidates, interviews, myEvaluations, submitEvaluation } = useDoxa();

  // Candidates I still have to evaluate (a pending evaluation on one of their interviews).
  const pendingInterviews = new Set(myEvaluations.filter((e) => e.status === 'pending').map((e) => e.interview_id));
  const scopedCandidates = candidates.filter((c) => interviews.some((i) => i.applicationId === c.id && pendingInterviews.has(i.id)));
  const [selectedCandId, setSelectedCandId] = useState<string>('');
  const activeCand = scopedCandidates.find((c) => c.id === selectedCandId) ?? scopedCandidates[0];
  const interview = interviews.find((i) => i.applicationId === activeCand?.id && pendingInterviews.has(i.id));

  const [rubric, setRubric] = useState<Rubric | null>(null);
  const [scores, setScores] = useState<Record<string, { score: number; comment: string }>>({});
  const [recommendation, setRecommendation] = useState<Recommendation>('Hire');
  const [observations, setObservations] = useState('');

  useEffect(() => {
    setRubric(null);
    setScores({});
    if (!activeCand?.postingId) return;
    B.evaluations.rubric(activeCand.postingId).then(setRubric).catch(() => setRubric(null));
  }, [activeCand?.id, activeCand?.postingId]);

  const criteria = rubric?.criteria ?? [];
  const score = (name: string) => scores[name] ?? { score: 3, comment: '' };

  const handleSubmit = () => {
    if (!activeCand) return;
    const rows = criteria.map((c) => ({ criterion: c.criterion, score: score(c.criterion).score, reasoningScore: 0, comment: score(c.criterion).comment }));
    submitEvaluation(activeCand.id, {
      assignedSkills: criteria.map((c) => c.criterion),
      rubricVersion: 1,
      scores: rows,
      overallScore: rows.length ? Number((rows.reduce((n, r) => n + r.score, 0) / rows.length).toFixed(1)) : 0,
      recommendation,
      observations,
      status: 'submitted',
    });
  };

  return (
    <div>
      <PageHeader
        eyebrow="OPERATIONAL EVALUATOR / STANDARDIZED RUBRIC"
        title="Interview Evaluation Form"
        subtitle="Score each criterion of the manager's rubric from 0 to 5, then give your recommendation."
      />

      {scopedCandidates.length === 0 ? (
        <DoxaCard className="text-center py-10 space-y-1.5">
          <ClipboardCheck className="w-7 h-7 text-[#a9b77e] mx-auto" />
          <p className="text-[15px] font-bold">All evaluations submitted!</p>
          <p className="text-[13px] text-[#8a8a8a]">You have no evaluation to fill in.</p>
        </DoxaCard>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="space-y-3">
            {scopedCandidates.map((c) => (
              <DoxaCard key={c.id} onClick={() => setSelectedCandId(c.id)} className={activeCand?.id === c.id ? 'border-[#f5a25d] bg-[#fdebdd]/40' : ''}>
                <div className="font-bold text-[15px]">{c.candidateName}</div>
                <div className="text-[12px] text-[#8a8a8a]">{c.jobTitle}</div>
              </DoxaCard>
            ))}
          </div>

          <div className="lg:col-span-2">
            {activeCand && (
              <DoxaCard className="space-y-4">
                <div>
                  <h3 className="text-[19px] font-bold">{activeCand.candidateName}</h3>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {activeCand.jobTitle}
                    {interview ? ` · interview ${interview.date} ${interview.time} (${interview.status})` : ''}
                  </p>
                </div>
                {interview?.evaluationConditions && (
                  <div className="p-3 rounded-[10px] bg-[#fdebdd]/70 border border-[#f5a25d]/40 text-[13px]">
                    <strong>Manager's evaluation conditions:</strong> {interview.evaluationConditions}
                  </div>
                )}
                {interview && interview.status !== 'completed' && (
                  <div className="p-3 rounded-[10px] bg-[#fff6e8] border border-[#f5d4a8] text-[13px]">
                    The interview must be marked as completed by the coordinator before you can submit.
                  </div>
                )}
                {rubric && !criteria.length && (
                  <div className="p-3 rounded-[10px] bg-[#fff6e8] border border-[#f5d4a8] text-[13px]">
                    The manager has not prepared the evaluation rubric yet.
                  </div>
                )}
                {criteria.map((c) => (
                  <div key={c.criterion} className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee] space-y-1.5">
                    <label className="block text-[13px] font-bold">
                      {c.criterion} <span className="font-normal text-[#8a8a8a]">({c.weight}%)</span>: {score(c.criterion).score}/5
                    </label>
                    {c.description && <p className="text-[12px] text-[#8a8a8a]">{c.description}</p>}
                    <input type="range" min={0} max={5} value={score(c.criterion).score}
                      onChange={(e) => setScores({ ...scores, [c.criterion]: { ...score(c.criterion), score: Number(e.target.value) } })}
                      className="w-full accent-[#f5a25d]" />
                    <input value={score(c.criterion).comment} placeholder="Comment (optional)"
                      onChange={(e) => setScores({ ...scores, [c.criterion]: { ...score(c.criterion), comment: e.target.value } })}
                      className="w-full h-[34px] px-2 rounded-[8px] border border-[#eeeeee] text-[13px]" />
                  </div>
                ))}
                <div>
                  <label className="block text-[13px] font-semibold mb-1">Overall Recommendation</label>
                  <select value={recommendation} onChange={(e) => setRecommendation(e.target.value as Recommendation)}
                    className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]">
                    <option value="Strong Hire">Strong hire</option>
                    <option value="Hire">Hire</option>
                    <option value="Consider">No hire (could reconsider)</option>
                    <option value="Do Not Hire">Strong no hire</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[13px] font-semibold mb-1">Observations & Comments</label>
                  <textarea rows={3} value={observations} onChange={(e) => setObservations(e.target.value)}
                    className="w-full p-3 rounded-[12px] border border-[#eeeeee] text-[13px]" />
                </div>
                <DoxaButton variant="secondary" disabled={!criteria.length || interview?.status !== 'completed'} onClick={handleSubmit}>
                  <ClipboardCheck className="w-4 h-4" /> Submit Evaluation
                </DoxaButton>
              </DoxaCard>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
