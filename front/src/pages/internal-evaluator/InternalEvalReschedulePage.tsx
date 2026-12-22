import React, { useState } from 'react';
import { Check, ChevronDown, ExternalLink, UserCheck, Users } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';
import { ScheduleNewInterviews } from './ScheduleNewInterviews';
import { buildGoogleCalendarEventUrl } from '../../services/googleCalendarService';

/** Completed and cancelled interviews can no longer be moved. */
const PLANNED = new Set(['scheduled', 'confirmed', 'reschedule_requested']);

export const InternalEvalReschedulePage: React.FC = () => {
  const { interviews, users, resolveRescheduleInterview, showToast } =
    useDoxa();
  const [newDateMap, setNewDateMap] = useState<Record<string, string>>({});
  const [newTimeMap, setNewTimeMap] = useState<Record<string, string>>({});
  const [evaluatorCountMap, setEvaluatorCountMap] = useState<Record<string, number>>({});
  const [openCountMenuId, setOpenCountMenuId] = useState<string | null>(null);
  const [selectedEvaluatorsMap, setSelectedEvaluatorsMap] = useState<
    Record<string, { id: string; name: string }[]>
  >({});
  const [openEvaluatorMenuId, setOpenEvaluatorMenuId] = useState<string | null>(null);

  const availableEvaluators = users.filter(
    (u) => u.active && u.role === 'operational_evaluator'
  );

  const getSelectedList = (
    interviewId: string,
    fallbackId: string,
    fallbackName: string,
    existing?: { id: string; name: string }[]
  ) =>
    selectedEvaluatorsMap[interviewId] ??
    existing ?? [{ id: fallbackId, name: fallbackName }];

  const toggleEvaluatorSelection = (
    interviewId: string,
    ev: { id: string; name: string },
    maxCount: number,
    currentList: { id: string; name: string }[]
  ) => {
    const exists = currentList.some((x) => x.id === ev.id);
    if (exists) {
      setSelectedEvaluatorsMap((prev) => ({
        ...prev,
        [interviewId]: currentList.filter((x) => x.id !== ev.id),
      }));
      return;
    }

    if (maxCount === 1) {
      setSelectedEvaluatorsMap((prev) => ({ ...prev, [interviewId]: [ev] }));
      setOpenEvaluatorMenuId(null);
      return;
    }

    if (currentList.length >= maxCount) {
      showToast(
        `Limit reached (${maxCount})`,
        `Increase the evaluator count or deselect one first.`,
        'warning'
      );
      return;
    }

    setSelectedEvaluatorsMap((prev) => ({
      ...prev,
      [interviewId]: [...currentList, ev],
    }));
  };

  const handleConfirm = async (
    id: string,
    fallbackEvalId: string,
    fallbackEvalName: string,
    existing: { id: string; name: string }[] | undefined,
    requiredCount: number | undefined,
    current: { date: string; time: string }
  ) => {
    const d = newDateMap[id] ?? current.date;
    const t = newTimeMap[id] ?? current.time;
    const count = evaluatorCountMap[id] ?? requiredCount ?? 1;
    const chosenList = getSelectedList(id, fallbackEvalId, fallbackEvalName, existing);
    if (!chosenList.length) return;
    await resolveRescheduleInterview(
      id,
      d,
      t,
      chosenList[0].id,
      chosenList.map((e) => e.name).join(', '),
      chosenList,
      count
    );
    // Show the server's list again.
    setSelectedEvaluatorsMap(({ [id]: _saved, ...rest }) => rest);
  };

  return (
    <div>
      <PageHeader
        eyebrow="INTERNAL EVALUATOR / SCHEDULE INTERVIEWS"
        title="Schedule Interviews"
        subtitle="Set the number of evaluators per candidate, select available evaluators, set the date and time, and notify everyone."
      />

      <ScheduleNewInterviews />

      <div className="space-y-4">
        {interviews.filter((i) => PLANNED.has(i.status)).length === 0 ? (
          <DoxaCard className="text-center py-10 space-y-1.5">
            <Check className="w-7 h-7 text-[#a9b77e] mx-auto" />
            <p className="text-[15px] font-bold">No planned interview</p>
            <p className="text-[13px] text-[#8a8a8a]">
              Confirmed slots are visible in your Interview Calendar (Google Agenda).
            </p>
          </DoxaCard>
        ) : (
        interviews
          .filter((i) => PLANNED.has(i.status))
          .map((i) => {
          const requiredCount = evaluatorCountMap[i.id] ?? i.requiredEvaluatorsCount ?? 1;
          const currentList = getSelectedList(
            i.id,
            i.evaluatorId,
            i.evaluatorName,
            i.assignedEvaluators
          );

          return (
            <DoxaCard key={i.id} className="space-y-3">
              <div className="flex flex-wrap justify-between items-start gap-4">
                <div className="space-y-1 max-w-xl">
                  <div className="flex items-center gap-2">
                    <h3 className="text-[17px] font-bold">{i.candidateName}</h3>
                    <StatusBadge
                      status={
                        i.status === 'reschedule_requested' || i.conflictDetected
                          ? 'warning'
                          : 'approved'
                      }
                      label={i.status.replace('_', ' ').toUpperCase()}
                    />
                  </div>
                  <p className="text-[13px] text-[#8a8a8a]">
                    {i.jobTitle} · {i.interviewType} · Assigned Evaluators ({currentList.length}/
                    {requiredCount}):{' '}
                    <strong className="text-[#2b2b2b]">
                      {currentList.map((e) => e.name).join(', ') || 'none'}
                    </strong>
                  </p>
                  <p className="text-[13px]">
                    Current Slot:{' '}
                    <strong>
                      {i.date} at {i.time}
                    </strong>{' '}
                    {i.locationOrLink && `(${i.locationOrLink})`}
                  </p>
                  {i.evaluatorIds?.length === 0 && (
                    <p className="text-[13px] text-[#a82414] font-semibold">
                      No evaluator left (unavailable): select a replacement or another slot, then save.
                    </p>
                  )}
                  {i.rescheduleReason && (
                    <p className="text-[12px] text-[#a82414]">
                      Reason: {i.rescheduleReason}{' '}
                      {i.requestedNewSlot ? `· Suggested free slot: ${i.requestedNewSlot}` : ''}
                    </p>
                  )}
                  {i.evaluationConditions && (
                    <div className="mt-2 p-2.5 rounded-[10px] bg-[#fdebdd]/70 border border-[#f5a25d]/40 text-[12px]">
                      <strong>Manager Evaluation Conditions:</strong> {i.evaluationConditions}
                    </div>
                  )}
                </div>

                <div className="flex flex-col items-end gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="date"
                      value={newDateMap[i.id] ?? i.date}
                      onChange={(e) =>
                        setNewDateMap((prev) => ({ ...prev, [i.id]: e.target.value }))
                      }
                      className="h-[36px] px-2.5 rounded-[10px] border border-[#eeeeee] text-[13px]"
                    />
                    <input
                      type="time"
                      value={newTimeMap[i.id] ?? i.time}
                      onChange={(e) =>
                        setNewTimeMap((prev) => ({ ...prev, [i.id]: e.target.value }))
                      }
                      className="h-[36px] px-2.5 rounded-[10px] border border-[#eeeeee] text-[13px]"
                    />
                    <DoxaButton
                      size="sm"
                      disabled={!currentList.length}
                      onClick={() =>
                        handleConfirm(
                          i.id,
                          i.evaluatorId,
                          i.evaluatorName,
                          i.assignedEvaluators,
                          i.requiredEvaluatorsCount,
                          i
                        )
                      }
                    >
                      Save Changes & Notify
                    </DoxaButton>
                  </div>

                  {/* Evaluator count selector (1-10) + Select Evaluator + Google Agenda */}
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="relative">
                      <button
                        type="button"
                        onClick={() =>
                          setOpenCountMenuId((prev) => (prev === i.id ? null : i.id))
                        }
                        title="Number of evaluators for this candidate"
                        className="inline-flex items-center gap-1.5 h-[34px] px-2.5 rounded-[10px] border border-[#eeeeee] bg-[#fafafa] hover:border-[#f5a25d] text-[13px] font-bold cursor-pointer"
                      >
                        <Users className="w-3.5 h-3.5 text-[#f5a25d]" />
                        <span>{requiredCount}</span>
                        <ChevronDown className="w-3 h-3 text-[#8a8a8a]" />
                      </button>

                      {openCountMenuId === i.id && (
                        <div className="absolute right-0 mt-1.5 w-20 bg-white border border-[#eeeeee] rounded-[12px] shadow-lg z-30 py-1 max-h-56 overflow-y-auto">
                          {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((num) => (
                            <button
                              key={num}
                              type="button"
                              onClick={() => {
                                setEvaluatorCountMap((prev) => ({ ...prev, [i.id]: num }));
                                setOpenCountMenuId(null);
                              }}
                              className={`w-full px-3 py-1.5 text-center text-[13px] hover:bg-[#fdebdd]/60 cursor-pointer ${
                                requiredCount === num ? 'bg-[#fdebdd]/50 font-bold' : ''
                              }`}
                            >
                              {num}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="relative">
                      <DoxaButton
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          setOpenEvaluatorMenuId((prev) => (prev === i.id ? null : i.id))
                        }
                      >
                        <UserCheck className="w-3.5 h-3.5" />
                        Select Evaluator ({currentList.length}/{requiredCount})
                        <ChevronDown className="w-3.5 h-3.5" />
                      </DoxaButton>

                      {openEvaluatorMenuId === i.id && (
                        <div className="absolute right-0 mt-1.5 w-64 bg-white border border-[#eeeeee] rounded-[12px] shadow-lg z-30 py-1.5">
                          <p className="px-3 py-1 text-[11px] font-semibold uppercase text-[#8a8a8a]">
                            Select up to {requiredCount} Evaluator(s)
                          </p>
                          {availableEvaluators.map((ev) => {
                            const isSelected = currentList.some((x) => x.id === ev.id);
                            return (
                              <button
                                key={ev.id}
                                type="button"
                                onClick={() =>
                                  toggleEvaluatorSelection(
                                    i.id,
                                    { id: ev.id, name: ev.name },
                                    requiredCount,
                                    currentList
                                  )
                                }
                                className={`w-full px-3 py-2 text-left text-[13px] hover:bg-[#fdebdd]/60 flex items-center justify-between gap-2 cursor-pointer ${
                                  isSelected ? 'bg-[#fdebdd]/40 font-semibold' : ''
                                }`}
                              >
                                <div className="flex flex-col">
                                  <span>{ev.name}</span>
                                  <span className="text-[11px] text-[#8a8a8a] font-normal">
                                    {ev.title} · {ev.department}
                                  </span>
                                </div>
                                {isSelected && <Check className="w-4 h-4 text-[#a9b77e] shrink-0" />}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    <a
                      href={buildGoogleCalendarEventUrl({
                        ...i,
                        date: newDateMap[i.id] ?? i.date,
                        time: newTimeMap[i.id] ?? i.time,
                        evaluatorId: currentList[0]?.id ?? '',
                        evaluatorName: currentList.map((e) => e.name).join(', '),
                      })}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 h-[34px] px-3 rounded-[10px] border border-[#eeeeee] bg-white text-[12px] font-semibold text-[#1a73e8] hover:bg-[#e8f0fe]/50"
                    >
                      Sync to Google Agenda <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </div>
              </div>
            </DoxaCard>
          );
        })
        )}
      </div>
    </div>
  );
};
