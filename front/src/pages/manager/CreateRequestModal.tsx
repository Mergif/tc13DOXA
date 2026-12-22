import React, { useState } from 'react';
import { Trash2 } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, ModalDialog } from '../../components/ui';
import { SkillRequirement } from '../../types/doxa';

interface Props {
  open: boolean;
  onClose: () => void;
}

export const CreateRequestModal: React.FC<Props> = ({ open, onClose }) => {
  const { createRequest } = useDoxa();
  const [title, setTitle] = useState('');
  const [department, setDepartment] = useState('Sales Department');
  const [locations, setLocations] = useState('Oran, Tlemcen');
  const [headcount, setHeadcount] = useState(1);
  const [urgency, setUrgency] = useState<'Normal' | 'High' | 'Urgent'>('High');
  const [targetStartDate, setTargetStartDate] = useState('2027-02-01');
  const [reason, setReason] = useState('');
  const [evaluationConditions, setEvaluationConditions] = useState('');
  const [minExp, setMinExp] = useState(1);
  const [skills, setSkills] = useState<SkillRequirement[]>([]);
  const [responsibilities, setResponsibilities] = useState('');
  const duties = responsibilities.split('\n').map((s) => s.replace(/^[-•*]\s*/, '').trim()).filter(Boolean);
  const [newSkillName, setNewSkillName] = useState('');
  const [newSkillCat, setNewSkillCat] = useState<'essential' | 'trainable'>('essential');
  const [submitting, setSubmitting] = useState(false);

  // A skill typed but not added yet still counts.
  const typedSkill = (): SkillRequirement[] =>
    newSkillName.trim()
      ? [
          {
            id: `sk-${Date.now()}`,
            name: newSkillName.trim(),
            category: newSkillCat,
            level: newSkillCat === 'essential' ? 'Advanced' : 'Beginner',
            weight: newSkillCat === 'essential' ? 5 : 2,
          },
        ]
      : [];
  const allSkills = [...skills, ...typedSkill()];
  const missing = [
    !duties.length && 'at least one responsibility',
    !allSkills.some((s) => s.category === 'essential') && 'at least one essential skill',
  ].filter(Boolean);

  const addSkill = () => {
    if (!newSkillName.trim()) return;
    setSkills(allSkills);
    setNewSkillName('');
  };

  const toggleCategory = (id: string) => {
    setSkills((prev) =>
      prev.map((s) =>
        s.id === id ? { ...s, category: s.category === 'essential' ? 'trainable' : 'essential' } : s
      )
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (missing.length || submitting) return;
    const payload = {
      title,
      department,
      locations: locations.split(',').map((s) => s.trim()).filter(Boolean),
      headcount,
      urgency,
      targetStartDate,
      reason,
      responsibilities: duties,
      minExperienceYears: minExp,
      languages: [],
      skills: allSkills,
      evaluationConditions: evaluationConditions.trim() || undefined,
    };
    setSubmitting(true);
    const saved = await createRequest(payload);
    setSubmitting(false);
    if (!saved) return; // keep the form open: nothing typed is lost
    // The next request must not inherit this one's content (above all the evaluators' conditions).
    setTitle('');
    setReason('');
    setResponsibilities('');
    setEvaluationConditions('');
    setSkills([]);
    setNewSkillName('');
    onClose();
  };

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title="Create Recruitment Request"
      subtitle="Requests are locked after submission to RH. Distinguish essential day-1 skills from trainable skills."
      maxWidth="max-w-2xl"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[13px] font-semibold mb-1">Job Title *</label>
            <input
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Account Manager"
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>
          <div>
            <label className="block text-[13px] font-semibold mb-1">Department</label>
            <input
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>
          <div>
            <label className="block text-[13px] font-semibold mb-1">Locations</label>
            <input
              value={locations}
              onChange={(e) => setLocations(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[13px] font-semibold mb-1">Headcount</label>
              <input
                type="number"
                min={1}
                value={headcount}
                onChange={(e) => setHeadcount(Number(e.target.value))}
                className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              />
            </div>
            <div>
              <label className="block text-[13px] font-semibold mb-1">Min Exp (yrs)</label>
              <input
                type="number"
                min={0}
                value={minExp}
                onChange={(e) => setMinExp(Number(e.target.value))}
                className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
              />
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-[13px] font-semibold mb-1">Urgency</label>
            <select
              value={urgency}
              onChange={(e) => setUrgency(e.target.value as 'Normal' | 'High' | 'Urgent')}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            >
              <option value="Normal">Normal</option>
              <option value="High">High</option>
              <option value="Urgent">Urgent</option>
            </select>
          </div>
          <div>
            <label className="block text-[13px] font-semibold mb-1">Target Start Date</label>
            <input
              type="date"
              value={targetStartDate}
              onChange={(e) => setTargetStartDate(e.target.value)}
              className="w-full h-[40px] px-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
            />
          </div>
        </div>

        <div>
          <label className="block text-[13px] font-semibold mb-1">Business Justification *</label>
          <textarea
            required
            rows={2}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Why is this hire needed now?"
            className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
          />
        </div>

        <div>
          <label className="block text-[13px] font-semibold mb-1">Responsibilities * (one per line)</label>
          <textarea
            required
            rows={3}
            value={responsibilities}
            onChange={(e) => setResponsibilities(e.target.value)}
            placeholder={'Build the monthly sales dashboards\nCheck data quality with the finance team'}
            className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
          />
        </div>

        <div>
          <label className="block text-[13px] font-semibold mb-1">
            Evaluation conditions{' '}
            <span className="text-[11px] font-normal text-[#8a8a8a]">
              (Sent only to Evaluators — hidden from Recruiter)
            </span>
          </label>
          <textarea
            rows={2}
            value={evaluationConditions}
            onChange={(e) => setEvaluationConditions(e.target.value)}
            placeholder="Specify evaluation conditions or focus areas for evaluators..."
            className="w-full p-3 rounded-[10px] border border-[#eeeeee] text-[13px]"
          />
        </div>

        <div className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee]">
          <label className="block text-[13px] font-bold mb-2">
            Required Skills * (at least one essential; click a badge to toggle)
          </label>
          <div className="flex flex-wrap gap-2 mb-3">
            {skills.map((s) => (
              <div
                key={s.id}
                className="flex items-center gap-1.5 bg-white border border-[#eeeeee] rounded-[10px] px-2.5 py-1 text-[12px]"
              >
                <span className="font-semibold">{s.name}</span>
                <button
                  type="button"
                  onClick={() => toggleCategory(s.id)}
                  className={`px-2 py-0.5 rounded-[6px] text-[11px] font-bold cursor-pointer ${
                    s.category === 'essential'
                      ? 'bg-[#f5a25d] text-[#2b2b2b]'
                      : 'bg-[#a9b77e] text-[#2b2b2b]'
                  }`}
                >
                  {s.category === 'essential' ? 'Essential' : 'Trainable'}
                </button>
                <button
                  type="button"
                  onClick={() => setSkills((prev) => prev.filter((x) => x.id !== s.id))}
                  className="text-[#8a8a8a] hover:text-[#a82414] cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
          <div className="flex gap-2">
            <input
              value={newSkillName}
              onChange={(e) => setNewSkillName(e.target.value)}
              placeholder="Add skill..."
              className="flex-1 h-[36px] px-3 rounded-[10px] border border-[#eeeeee] bg-white text-[13px]"
            />
            <select
              value={newSkillCat}
              onChange={(e) => setNewSkillCat(e.target.value as 'essential' | 'trainable')}
              className="h-[36px] px-2.5 rounded-[10px] border border-[#eeeeee] bg-white text-[13px]"
            >
              <option value="essential">Essential</option>
              <option value="trainable">Trainable</option>
            </select>
            <DoxaButton type="button" size="sm" onClick={addSkill}>
              Add
            </DoxaButton>
          </div>
        </div>

        {missing.length > 0 && (
          <p className="text-[12px] text-[#9b5a12] text-right">To submit, add {missing.join(' and ')}.</p>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <DoxaButton type="button" variant="outline" onClick={onClose}>
            Cancel
          </DoxaButton>
          <DoxaButton type="submit" disabled={missing.length > 0 || submitting}>
            {submitting ? 'Submitting…' : 'Submit to RH'}
          </DoxaButton>
        </div>
      </form>
    </ModalDialog>
  );
};
