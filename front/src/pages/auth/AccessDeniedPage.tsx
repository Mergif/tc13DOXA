import React from 'react';
import { ShieldAlert } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';

export const AccessDeniedPage: React.FC = () => {
  const { setAuthScreen } = useDoxa();

  return (
    <div className="max-w-[460px] p-6 rounded-[16px] border border-[#eeeeee] bg-[#fdebdd]/40">
      <ShieldAlert className="w-8 h-8 text-[#a82414] mb-3" />
      <h2 className="text-[24px] font-bold">Access Restricted (403)</h2>
      <p className="text-[14px] text-[#8a8a8a] mt-2 mb-5">
        Doxa Talent enforces strict role-based data scoping. Evaluators can only view active
        candidates assigned to them, and historical drives are automatically locked.
      </p>
      <DoxaButton onClick={() => setAuthScreen('login')}>Return to Login</DoxaButton>
    </div>
  );
};
