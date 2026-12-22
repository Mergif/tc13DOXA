import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { CandidateDashboardPage } from './CandidateDashboardPage';
import { CandidateApplicationsPage } from './CandidateApplicationsPage';
import { CandidateInterviewsPage } from './CandidateInterviewsPage';
import { CandidateProfilePage } from './CandidateProfilePage';

export const CandidateRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'candidate-applications':
      return <CandidateApplicationsPage />;
    case 'candidate-interviews':
      return <CandidateInterviewsPage />;
    case 'candidate-profile':
      return <CandidateProfilePage />;
    case 'candidate-dashboard':
    default:
      return <CandidateDashboardPage />;
  }
};
