import React, { useState } from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';
import { errorMessage } from '../../api/client';

export const LoginPage: React.FC = () => {
  const { setAuthScreen, login } = useDoxa();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await login(email, password);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-[440px]">
      <h2 className="text-[30px] font-bold tracking-[-0.025em] leading-[38px]">Login</h2>
      <p className="text-[14.5px] text-[#6e6c67] mt-1.5 mb-6">
        Sign in with your DOXA TALENT account. Your workspace is assigned automatically by your role.
      </p>

      {error && (
        <div className="mb-4 p-3 rounded-[8px] bg-[#fdf1f0] border border-[#f0c0bc] text-[13px] text-[#9b2012]">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-[14px] font-semibold mb-1.5">Email address *</label>
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@doxa-talent.dz"
            className="w-full h-[42px] px-3 rounded-[8px] border border-[#e7e5e0] text-[14px]"
          />
        </div>

        <div>
          <label className="block text-[14px] font-semibold mb-1.5">Password *</label>
          <input
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••••••"
            className="w-full h-[42px] px-3 rounded-[8px] border border-[#e7e5e0] text-[14px]"
          />
        </div>

        <div className="pt-1">
          <DoxaButton type="submit" variant="secondary" disabled={loading}>
            {loading ? 'Signing in...' : 'Sign in'}
          </DoxaButton>
        </div>
      </form>

      <div className="mt-4 text-[14px] font-medium text-[#6e6c67]">
        Looking for a job?{' '}
        <button
          type="button"
          onClick={() => setAuthScreen('register')}
          className="text-[#232220] underline cursor-pointer"
        >
          Create a candidate account
        </button>
      </div>
    </div>
  );
};
