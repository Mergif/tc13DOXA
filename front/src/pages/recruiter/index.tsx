import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { RecruiterDashboardPage } from './RecruiterDashboardPage';
import { RecruiterCampaignsPage } from './RecruiterCampaignsPage';
import { RecruiterScreeningPage } from './RecruiterScreeningPage';
import { RecruiterResultsPage } from './RecruiterResultsPage';

export const RecruiterRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'recruiter-campaigns':
      return <RecruiterCampaignsPage />;
    case 'recruiter-screening':
      return <RecruiterScreeningPage />;
    case 'recruiter-results':
      return <RecruiterResultsPage />;
    case 'recruiter-dashboard':
    default:
      return <RecruiterDashboardPage />;
  }
};
