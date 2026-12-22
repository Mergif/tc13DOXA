import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { InternalEvalDashboardPage } from './InternalEvalDashboardPage';
import { InternalEvalReschedulePage } from './InternalEvalReschedulePage';

export const InternalEvaluatorRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'internal-eval-reschedule':
      return <InternalEvalReschedulePage />;
    case 'internal-eval-calendar':
    default:
      return <InternalEvalDashboardPage />;
  }
};
