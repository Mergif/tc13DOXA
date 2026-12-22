import React from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { NotificationsPage } from './NotificationsPage';
import { MessagesPage } from './MessagesPage';
import { SettingsPage } from './SettingsPage';
import { AuditLogsPage } from './AuditLogsPage';
import { SearchResultsPage } from './SearchResultsPage';

export const SharedRouter: React.FC = () => {
  const { activeView } = useDoxa();

  switch (activeView) {
    case 'shared-messages':
      return <MessagesPage />;
    case 'shared-settings':
      return <SettingsPage />;
    case 'shared-logs':
      return <AuditLogsPage />;
    case 'shared-search':
      return <SearchResultsPage />;
    case 'shared-notifications':
    default:
      return <NotificationsPage />;
  }
};
