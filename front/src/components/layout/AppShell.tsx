import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Bell,
  Briefcase,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Clock,
  FileSearch,
  Home,
  LayoutGrid,
  LogOut,
  Menu,
  Settings,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { RoleId } from '../../types/doxa';
import { DoxaBrandLockup } from '../ui/DoxaBrand';
import { DOXA_SPRING } from '../ui/MotionPrimitives';
import { ManagerFloatingAi } from '../../pages/manager/ManagerFloatingAi';

interface NavItem {
  id: string;
  label: string;
  icon: React.ReactNode;
}

const NAV_BY_ROLE: Record<RoleId, NavItem[]> = {
  manager: [
    { id: 'manager-dashboard', label: 'Overview', icon: <Home className="w-[17px] h-[17px]" /> },
    { id: 'manager-requests', label: 'My Requests', icon: <ClipboardList className="w-[17px] h-[17px]" /> },
    { id: 'manager-shortlist', label: 'My Shortlists', icon: <Users className="w-[17px] h-[17px]" /> },
    { id: 'manager-ai', label: 'AI Assistant', icon: <Sparkles className="w-[17px] h-[17px]" /> },
    { id: 'shared-notifications', label: 'Notifications', icon: <Bell className="w-[17px] h-[17px]" /> },
    { id: 'shared-settings', label: 'Settings', icon: <Settings className="w-[17px] h-[17px]" /> },
  ],
  drh: [
    { id: 'drh-dashboard', label: 'Executive Dashboard', icon: <Home className="w-[17px] h-[17px]" /> },
    { id: 'drh-requests', label: 'Requests & Review', icon: <ClipboardList className="w-[17px] h-[17px]" /> },
    { id: 'drh-decisions', label: 'Final Decisions', icon: <CheckCircle2 className="w-[17px] h-[17px]" /> },
    { id: 'shared-notifications', label: 'Notifications', icon: <Bell className="w-[17px] h-[17px]" /> },
    { id: 'shared-settings', label: 'Settings', icon: <Settings className="w-[17px] h-[17px]" /> },
  ],
  recruiter: [
    { id: 'recruiter-dashboard', label: 'Recruiter Overview', icon: <Home className="w-[17px] h-[17px]" /> },
    { id: 'recruiter-campaigns', label: 'Campaigns & Offers', icon: <Briefcase className="w-[17px] h-[17px]" /> },
    { id: 'recruiter-screening', label: 'CV Screening & AI', icon: <FileSearch className="w-[17px] h-[17px]" /> },
    { id: 'recruiter-results', label: 'Shortlist', icon: <Users className="w-[17px] h-[17px]" /> },
    { id: 'shared-notifications', label: 'Notifications', icon: <Bell className="w-[17px] h-[17px]" /> },
    { id: 'shared-settings', label: 'Settings', icon: <Settings className="w-[17px] h-[17px]" /> },
  ],
  internal_evaluator: [
    { id: 'internal-eval-calendar', label: 'Interview Calendar', icon: <Calendar className="w-[17px] h-[17px]" /> },
    { id: 'internal-eval-reschedule', label: 'Schedule Interviews', icon: <Clock className="w-[17px] h-[17px]" /> },
    { id: 'shared-notifications', label: 'Notifications', icon: <Bell className="w-[17px] h-[17px]" /> },
    { id: 'shared-settings', label: 'Settings', icon: <Settings className="w-[17px] h-[17px]" /> },
  ],
  operational_evaluator: [
    { id: 'op-eval-interviews', label: 'My Interviews', icon: <Calendar className="w-[17px] h-[17px]" /> },
    { id: 'op-eval-rubric', label: 'Rubric & Scoring', icon: <ClipboardList className="w-[17px] h-[17px]" /> },
    { id: 'shared-notifications', label: 'Notifications', icon: <Bell className="w-[17px] h-[17px]" /> },
    { id: 'shared-settings', label: 'Settings', icon: <Settings className="w-[17px] h-[17px]" /> },
  ],
  candidate: [
    { id: 'candidate-dashboard', label: 'Welcome & Jobs', icon: <Home className="w-[17px] h-[17px]" /> },
    { id: 'candidate-applications', label: 'My Applications', icon: <ClipboardList className="w-[17px] h-[17px]" /> },
    { id: 'candidate-interviews', label: 'My Interviews', icon: <Calendar className="w-[17px] h-[17px]" /> },
    { id: 'candidate-profile', label: 'Profile & CV', icon: <Users className="w-[17px] h-[17px]" /> },
    { id: 'shared-notifications', label: 'Notifications', icon: <Bell className="w-[17px] h-[17px]" /> },
  ],
};

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const {
    currentUser,
    activeView,
    setActiveView,
    logout,
    notifications,
    toasts,
    dismissToast,
  } = useDoxa();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileNavOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const navItems = NAV_BY_ROLE[currentUser.role] ?? [];
  const unreadCount = notifications.filter(
    (n) => !n.read && n.targetRoles.includes(currentUser.role)
  ).length;

  const currentNavLabel = navItems.find((i) => i.id === activeView)?.label ?? 'Overview';

  const SidebarInner = ({ isMobile = false }: { isMobile?: boolean }) => (
    <>
      <div className="flex items-center justify-between px-1">
        <DoxaBrandLockup variant="sidebar" />
        {isMobile && (
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            className="p-1.5 rounded-[6px] text-[#6e6c67] hover:text-[#232220] hover:bg-[#e7e5e0]/60 cursor-pointer"
            aria-label="Close navigation"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      <div className="h-px bg-[#e7e5e0] my-3" />

      {/* Authenticated Role Badge */}
      <div className="mb-4 h-[40px] px-3 rounded-[8px] border border-[#e7e5e0] bg-white flex items-center gap-2">
        <LayoutGrid className="w-4 h-4 text-[#f5a25d] shrink-0" />
        <span className="text-[13px] font-semibold truncate">{currentUser.roleLabel}</span>
      </div>

      <p className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[#6e6c67] px-2.5 mb-2">
        Workspace
      </p>

      <nav className="flex-1 space-y-0.5 overflow-y-auto" aria-label="Primary navigation">
        {navItems.map((item) => {
          const active = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setActiveView(item.id);
                setMobileNavOpen(false);
              }}
              className={`relative w-full h-[38px] px-3 rounded-[8px] flex items-center gap-2.5 text-[13.5px] transition-colors cursor-pointer ${
                active
                  ? 'font-semibold text-[#232220]'
                  : 'font-medium text-[#52504b] hover:text-[#232220] hover:bg-[#e7e5e0]/45'
              }`}
            >
              {active && !isMobile && (
                <motion.span
                  layoutId="sidebar-active-pill"
                  transition={DOXA_SPRING}
                  className="absolute inset-0 rounded-[8px] bg-[#f5a25d]"
                />
              )}
              {active && isMobile && (
                <span className="absolute inset-0 rounded-[8px] bg-[#f5a25d]" />
              )}
              <span className="relative z-10 flex items-center gap-2.5 w-full">
                {item.icon}
                <span className="truncate">{item.label}</span>
                {item.id === 'shared-notifications' && unreadCount > 0 && (
                  <span className="ml-auto bg-[#232220] text-white text-[10.5px] font-bold px-1.5 py-0.5 rounded-[5px] leading-none tabular-nums">
                    {unreadCount}
                  </span>
                )}
              </span>
            </button>
          );
        })}
      </nav>

      <div className="h-px bg-[#e7e5e0] my-3" />

      {/* Account footer */}
      <div className="flex items-center justify-between gap-2 p-1">
        <button
          type="button"
          onClick={() => {
            setActiveView('shared-settings');
            setMobileNavOpen(false);
          }}
          className="flex items-center gap-2.5 min-w-0 text-left hover:opacity-80 transition-opacity cursor-pointer"
        >
          <div className="w-8 h-8 rounded-[8px] bg-[#fdebdd] border border-[#e7e5e0] flex items-center justify-center text-[11.5px] font-bold shrink-0">
            {currentUser.initials}
          </div>
          <div className="min-w-0">
            <div className="text-[13px] font-semibold truncate">{currentUser.name}</div>
            <div className="text-[11px] text-[#6e6c67] truncate">Account settings</div>
          </div>
        </button>
        <button
          type="button"
          onClick={logout}
          title="Sign out"
          aria-label="Sign out"
          className="p-2 rounded-[6px] text-[#6e6c67] hover:text-[#232220] hover:bg-[#e7e5e0]/50 transition-colors cursor-pointer"
        >
          <LogOut className="w-4 h-4" />
        </button>
      </div>
    </>
  );

  return (
    <div className="min-h-screen flex bg-white text-[#232220]">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex w-[248px] shrink-0 border-r border-[#e7e5e0] bg-[#faf9f7] flex-col p-4 sticky top-0 h-screen">
        <SidebarInner />
      </aside>

      {/* Mobile / Tablet Drawer */}
      <AnimatePresence>
        {mobileNavOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            onClick={(e) => {
              if (e.target === e.currentTarget) setMobileNavOpen(false);
            }}
            className="fixed inset-0 z-50 bg-[#232220]/40 lg:hidden"
          >
            <motion.aside
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
              className="w-[272px] max-w-[85vw] h-full bg-[#faf9f7] border-r border-[#e7e5e0] flex flex-col p-4"
            >
              <SidebarInner isMobile />
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0 bg-white">
        <header className="h-[56px] border-b border-[#e7e5e0] bg-white px-4 sm:px-8 flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="lg:hidden h-[36px] w-[36px] rounded-[8px] border border-[#e7e5e0] flex items-center justify-center hover:bg-[#faf9f7] cursor-pointer shrink-0"
              aria-label="Open navigation menu"
            >
              <Menu className="w-4 h-4 text-[#232220]" />
            </button>
            <div className="text-[13px] font-medium text-[#6e6c67] flex items-center gap-2 truncate">
              <span className="hidden sm:inline">{currentUser.roleLabel}</span>
              <span className="hidden sm:inline text-[#c8c4bc]">/</span>
              <span className="text-[#232220] font-semibold truncate">{currentNavLabel}</span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveView('shared-notifications')}
              className="relative h-[36px] w-[36px] rounded-[8px] border border-[#e7e5e0] flex items-center justify-center hover:bg-[#faf9f7] transition-colors cursor-pointer"
              title="Notifications"
              aria-label="Notifications"
            >
              <Bell className="w-4 h-4 text-[#232220]" />
              {unreadCount > 0 && (
                <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-[#f5a25d] text-[10px] font-bold flex items-center justify-center tabular-nums">
                  {unreadCount}
                </span>
              )}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1220px] w-full mx-auto">
          {children}
        </main>
      </div>

      <ManagerFloatingAi />

      {/* Toast Container */}
      <div className="fixed bottom-4 right-4 left-4 sm:left-auto z-50 flex flex-col gap-2 sm:max-w-sm w-auto sm:w-full pointer-events-none">
        <AnimatePresence mode="popLayout">
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              layout
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 6 }}
              transition={DOXA_SPRING}
              className="pointer-events-auto bg-white border border-[#e7e5e0] rounded-[10px] shadow-[0_10px_24px_-8px_rgba(35,34,32,0.16)] p-3.5 flex items-start gap-3"
            >
              <div
                className={`w-2 h-2 rounded-full mt-1.5 shrink-0 ${
                  t.type === 'success'
                    ? 'bg-[#a9b77e]'
                    : t.type === 'warning'
                    ? 'bg-[#f6c957]'
                    : t.type === 'error'
                    ? 'bg-[#a82414]'
                    : 'bg-[#f5a25d]'
                }`}
              />
              <div className="flex-1 min-w-0">
                <div className="text-[13px] font-bold text-[#232220]">{t.title}</div>
                {t.message && <div className="text-[12px] text-[#6e6c67] mt-0.5">{t.message}</div>}
              </div>
              <button
                type="button"
                onClick={() => dismissToast(t.id)}
                className="text-[#6e6c67] hover:text-[#232220] cursor-pointer"
                aria-label="Dismiss notification"
              >
                <X className="w-4 h-4" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  );
};
