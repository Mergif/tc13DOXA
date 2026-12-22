import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { GoogleAgendaView, KpiCard, PageHeader } from '../../components/ui';

export const InternalEvalDashboardPage: React.FC = () => {
  const { setActiveView, interviews } = useDoxa();
  const rescheduleQueue = interviews.filter(
    (i) => i.status === 'reschedule_requested' || i.conflictDetected
  );

  return (
    <div>
      <PageHeader
        eyebrow="INTERNAL EVALUATOR WORKSPACE / GOOGLE AGENDA"
        title="Interview Calendar (Google Agenda)"
        subtitle="All scheduled interviews synced with Google Agenda."
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <KpiCard label="Total Interviews" value={interviews.length} />
        <KpiCard
          label="Confirmed"
          value={interviews.filter((i) => i.status === 'confirmed').length}
        />
        <KpiCard
          label="Conflicts / Reschedules"
          value={rescheduleQueue.length}
          onClick={() => setActiveView('internal-eval-reschedule')}
        />
        <KpiCard label="Active Evaluators" value={2} />
      </div>

      <GoogleAgendaView title="Google Agenda — All Interviews" interviews={interviews} />
    </div>
  );
};
