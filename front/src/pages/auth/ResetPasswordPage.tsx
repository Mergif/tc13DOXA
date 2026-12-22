import React, { useState } from 'react';
import { Lock } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';
import { authService } from '../../services/authService';

export const ResetPasswordPage: React.FC = () => {
  const { setAuthScreen, showToast } = useDoxa();
  const [newPassword, setNewPassword] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await authService.resetPassword('', newPassword);
    showToast('Password updated', 'You can now sign in with your new password.');
    setAuthScreen('login');
  };

  return (
    <div className="max-w-[440px]">
      <h2 className="text-[28px] font-bold tracking-[-0.025em]">Reset Password</h2>
      <p className="text-[14px] text-[#6e6c67] mt-1.5 mb-6">
        Choose a strong new password for your account.
      </p>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-[14px] font-semibold mb-1.5">New Password *</label>
          <div className="relative">
            <Lock className="w-4 h-4 text-[#8a8a8a] absolute left-3 top-3.5" />
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              className="w-full h-[44px] pl-9 pr-3 rounded-[12px] border border-[#eeeeee] text-[14px]"
            />
          </div>
        </div>
        <div className="flex items-center gap-3">
          <DoxaButton type="submit">Update password</DoxaButton>
          <DoxaButton type="button" variant="outline" onClick={() => setAuthScreen('login')}>
            Cancel
          </DoxaButton>
        </div>
      </form>
    </div>
  );
};
