import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { ManagerDashboardPage } from './ManagerDashboardPage';
import { ManagerRequestsPage } from './ManagerRequestsPage';
import { ManagerShortlistPage } from './ManagerShortlistPage';
import { ManagerCommunicationRhPage } from './ManagerCommunicationRhPage';
import { ManagerAiAssistantPage } from './ManagerAiAssistantPage';

export const ManagerRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'manager-requests':
      return <ManagerRequestsPage />;
    case 'manager-shortlist':
      return <ManagerShortlistPage />;
    case 'manager-decisions':
      return <ManagerCommunicationRhPage />;
    case 'manager-ai':
      return <ManagerAiAssistantPage />;
    case 'manager-dashboard':
    default:
      return <ManagerDashboardPage />;
  }
};
