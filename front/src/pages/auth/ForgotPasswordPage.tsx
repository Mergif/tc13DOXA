import React, { useState } from 'react';
import { ArrowLeft, Mail } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';
import { authService } from '../../services/authService';

export const ForgotPasswordPage: React.FC = () => {
  const { setAuthScreen, showToast } = useDoxa();
  const [email, setEmail] = useState('nassim.belkacem@doxa-talent.dz');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await authService.requestPasswordReset(email);
    showToast('Recovery link sent', `Verification code sent to ${email}`);
    setAuthScreen('reset');
  };

  return (
    <div className="max-w-[440px]">
      <h2 className="text-[28px] font-bold tracking-[-0.025em]">Forgot Password</h2>
      <p className="text-[14px] text-[#6e6c67] mt-1.5 mb-6">
        Enter your workspace email to receive a 6-digit recovery code.
      </p>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-[14px] font-semibold mb-1.5">Email address *</label>
          <div className="relative">
            <Mail className="w-4 h-4 text-[#8a8a8a] absolute left-3 top-3.5" />
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full h-[44px] pl-9 pr-3 rounded-[12px] border border-[#eeeeee] text-[14px]"
            />
          </div>
        </div>
        <div className="flex items-center gap-3">
          <DoxaButton type="submit">Send reset link</DoxaButton>
          <DoxaButton type="button" variant="outline" onClick={() => setAuthScreen('login')}>
            <ArrowLeft className="w-4 h-4" /> Back to Login
          </DoxaButton>
        </div>
      </form>
    </div>
  );
};
