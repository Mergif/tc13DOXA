import React from 'react';
import { LogOut } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader } from '../../components/ui';

// Account details come from the server (GET /auth/me). Editing them, 2FA and password
// changes are not available yet, so this page only shows them.
export const SettingsPage: React.FC = () => {
  const { currentUser, logout } = useDoxa();
  const rows: [string, string][] = [
    ['Name', currentUser.name],
    ['Email', currentUser.email],
    ['Role', currentUser.roleLabel],
    ['Department', currentUser.department || '—'],
  ];

  return (
    <div>
      <PageHeader eyebrow="SHARED / ACCOUNT" title="Account" subtitle="Your account, as registered by the company." />
      <DoxaCard className="space-y-3 max-w-xl">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4 text-[14px] border-b border-[#f3f1ed] pb-2">
            <span className="text-[#8a8a8a]">{k}</span>
            <span className="font-semibold">{v}</span>
          </div>
        ))}
        <p className="text-[12.5px] text-[#8a8a8a]">To change these details, contact your HR administrator.</p>
        <DoxaButton variant="outline" onClick={logout}>
          <LogOut className="w-4 h-4" /> Sign out
        </DoxaButton>
      </DoxaCard>
    </div>
  );
};
