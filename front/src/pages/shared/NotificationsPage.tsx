import React, { useState } from 'react';
import { Bell, CheckCheck } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader, StatusBadge } from '../../components/ui';

export const NotificationsPage: React.FC = () => {
  const {
    currentUser,
    notifications,
    markNotificationRead,
    markAllNotificationsRead,
    setActiveView,
  } = useDoxa();
  const [filter, setFilter] = useState<'all' | 'unread' | 'read'>('all');

  const myNotifs = notifications.filter((n) => n.targetRoles.includes(currentUser.role));
  const unreadCount = myNotifs.filter((n) => !n.read).length;
  const readCount = myNotifs.filter((n) => n.read).length;

  const filteredNotifs = myNotifs.filter((n) => {
    if (filter === 'unread') return !n.read;
    if (filter === 'read') return n.read;
    return true;
  });

  return (
    <div>
      <PageHeader
        eyebrow="SHARED / NOTIFICATIONS CENTER"
        title="Global Notifications Center"
        subtitle="Real-time alerts synced across Manager, DRH, Recruiter, Evaluators, and Candidate."
        actions={
          <DoxaButton size="sm" variant="outline" onClick={markAllNotificationsRead}>
            <CheckCheck className="w-4 h-4" /> Mark all as read
          </DoxaButton>
        }
      />

      <div className="flex flex-wrap gap-2 mb-5">
        {[
          { id: 'all', label: `All (${myNotifs.length})` },
          { id: 'unread', label: `Unread (${unreadCount})` },
          { id: 'read', label: `Read (${readCount})` },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setFilter(f.id as typeof filter)}
            className={`px-3.5 py-1.5 rounded-[10px] text-[13px] font-semibold border cursor-pointer transition-colors ${
              filter === f.id
                ? 'bg-[#f5a25d] border-[#f5a25d] text-[#2b2b2b]'
                : 'bg-white border-[#eeeeee] text-[#8a8a8a] hover:text-[#2b2b2b]'
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="space-y-3">
        {filteredNotifs.length === 0 ? (
          <DoxaCard className="text-center py-10 text-[#8a8a8a]">
            No {filter === 'all' ? '' : filter} notifications for {currentUser.roleLabel}.
          </DoxaCard>
        ) : (
          filteredNotifs.map((n) => (
            <DoxaCard
              key={n.id}
              onClick={() => {
                markNotificationRead(n.id);
                if (n.linkView) setActiveView(n.linkView);
              }}
              className={
                !n.read
                  ? 'border-[#f5a25d] bg-[#fdebdd]/55'
                  : 'border-[#eeeeee] bg-[#f6f6f6] opacity-85'
              }
            >
              <div className="flex justify-between items-start gap-3">
                <div className="flex items-start gap-2.5">
                  <div className="mt-1 shrink-0 relative">
                    <Bell
                      className={`w-4 h-4 ${
                        !n.read ? 'text-[#f5a25d]' : 'text-[#8a8a8a]'
                      }`}
                    />
                    {!n.read && (
                      <span className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-[#f5a25d]" />
                    )}
                  </div>
                  <div>
                    <div
                      className={`text-[14px] ${
                        !n.read ? 'font-bold text-[#2b2b2b]' : 'font-semibold text-[#6b6b6b]'
                      }`}
                    >
                      {n.title}
                    </div>
                    <p
                      className={`text-[13px] mt-0.5 ${
                        !n.read ? 'text-[#2b2b2b]' : 'text-[#8a8a8a]'
                      }`}
                    >
                      {n.message}
                    </p>
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <StatusBadge
                    status={!n.read ? 'pending' : 'neutral'}
                    label={!n.read ? 'Unread' : 'Read'}
                  />
                  <div className="text-[11px] text-[#8a8a8a] mt-1">{n.createdAt}</div>
                </div>
              </div>
            </DoxaCard>
          ))
        )}
      </div>
    </div>
  );
};
