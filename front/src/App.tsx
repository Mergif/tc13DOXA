import React from 'react';
import { AnimatePresence, MotionConfig } from 'framer-motion';
import { DoxaProvider, useDoxa } from './context/DoxaContext';
import { AppShell } from './components/layout/AppShell';
import { PageTransition } from './components/ui';
import { AuthRouter } from './pages/auth';
import { ManagerRouter } from './pages/manager';
import { DrhRouter } from './pages/drh';
import { RecruiterRouter } from './pages/recruiter';
import { InternalEvaluatorRouter } from './pages/internal-evaluator';
import { OperationalEvaluatorRouter } from './pages/operational-evaluator';
import { CandidateRouter } from './pages/candidate';
import { SharedRouter } from './pages/shared';

const WorkspaceRouter: React.FC = () => {
  const { isAuthenticated, loading, serverDown, activeView, currentUser, authScreen } = useDoxa();

  // A saved session is being restored: not the login form.
  if (!isAuthenticated && loading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-[14px] text-[#8a8a8a]" role="status">
        {serverDown
          ? 'Cannot reach the server. You stay signed in: trying again every few seconds…'
          : 'Loading your workspace…'}
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <AnimatePresence mode="wait">
        <PageTransition routeKey={`auth-${authScreen}`}>
          <AuthRouter />
        </PageTransition>
      </AnimatePresence>
    );
  }

  const renderContent = () => {
    if (activeView.startsWith('shared-')) return <SharedRouter />;

    switch (currentUser.role) {
      case 'manager':
        return <ManagerRouter />;
      case 'drh':
        return <DrhRouter />;
      case 'recruiter':
        return <RecruiterRouter />;
      case 'internal_evaluator':
        return <InternalEvaluatorRouter />;
      case 'operational_evaluator':
        return <OperationalEvaluatorRouter />;
      case 'candidate':
        return <CandidateRouter />;
    }
  };

  return (
    <AppShell>
      <AnimatePresence mode="wait">
        <PageTransition routeKey={`${currentUser.role}-${activeView}`}>
          {renderContent()}
        </PageTransition>
      </AnimatePresence>
    </AppShell>
  );
};

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <DoxaProvider>
        <WorkspaceRouter />
      </DoxaProvider>
    </MotionConfig>
  );
}

export default App;
