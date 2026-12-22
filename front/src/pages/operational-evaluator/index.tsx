import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { OpEvalDashboardPage } from './OpEvalDashboardPage';
import { OpEvalRubricPage } from './OpEvalRubricPage';

export const OperationalEvaluatorRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'op-eval-rubric':
      return <OpEvalRubricPage />;
    case 'op-eval-interviews':
    default:
      return <OpEvalDashboardPage />;
  }
};
