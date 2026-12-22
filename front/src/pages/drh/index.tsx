import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DrhDashboardPage } from './DrhDashboardPage';
import { DrhRequestsPage } from './DrhRequestsPage';
import { DrhFinalDecisionsPage } from './DrhFinalDecisionsPage';

export const DrhRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'drh-requests':
      return <DrhRequestsPage />;
    case 'drh-decisions':
      return <DrhFinalDecisionsPage />;
    case 'drh-dashboard':
    default:
      return <DrhDashboardPage />;
  }
};
