import React, { useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';
import { authService } from '../../services/authService';

export const VerifyAccountPage: React.FC = () => {
  const { setAuthScreen, loginWithEmail, showToast } = useDoxa();
  const [code, setCode] = useState('482910');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await authService.verifyAccount('nassim.belkacem@doxa-talent.dz', code);
    showToast('Account verified', 'Your email is verified.');
    loginWithEmail('nassim.belkacem@doxa-talent.dz');
  };

  return (
    <div className="max-w-[440px]">
      <h2 className="text-[28px] font-bold tracking-[-0.025em]">Account Verification</h2>
      <p className="text-[14px] text-[#6e6c67] mt-1.5 mb-6">
        Enter the 6-digit verification code sent to your email.
      </p>
      <form onSubmit={handleSubmit} className="space-y-4">
        <input
          type="text"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          className="w-full h-[48px] px-4 rounded-[12px] border border-[#eeeeee] text-[18px] tracking-[0.35em] font-bold text-center"
        />
        <div className="flex items-center gap-3">
          <DoxaButton type="submit">
            <CheckCircle2 className="w-4 h-4" /> Verify & Continue
          </DoxaButton>
          <DoxaButton type="button" variant="outline" onClick={() => setAuthScreen('login')}>
            Back
          </DoxaButton>
        </div>
      </form>
    </div>
  );
};
