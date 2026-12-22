import React, { useState } from 'react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton } from '../../components/ui';
import { errorMessage } from '../../api/client';

// Self sign-up is for candidates only: staff accounts are created by the company.
export const RegisterPage: React.FC = () => {
  const { setAuthScreen, register } = useDoxa();
  const [form, setForm] = useState({ first_name: '', last_name: '', email: '', phone: '', password: '' });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!/[A-Za-z]/.test(form.password) || !/\d/.test(form.password)) {
      setError('The password needs at least one letter and one digit.');
      return;
    }
    setLoading(true);
    try {
      await register({ ...form, phone: form.phone || undefined });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const field = (k: keyof typeof form, label: string, type = 'text', required = true) => (
    <div>
      <label className="block text-[14px] font-semibold mb-1.5">
        {label}
        {required ? ' *' : ''}
      </label>
      <input
        type={type}
        required={required}
        minLength={k === 'password' ? 8 : undefined}
        value={form[k]}
        onChange={set(k)}
        className="w-full h-[42px] px-3 rounded-[8px] border border-[#e7e5e0] text-[14px]"
      />
    </div>
  );

  return (
    <div className="max-w-[440px]">
      <h2 className="text-[30px] font-bold tracking-[-0.025em] leading-[38px]">Create your candidate account</h2>
      <p className="text-[14.5px] text-[#6e6c67] mt-1.5 mb-6">Apply to open positions and follow your applications.</p>
      {error && (
        <div className="mb-4 p-3 rounded-[8px] bg-[#fdf1f0] border border-[#f0c0bc] text-[13px] text-[#9b2012]">{error}</div>
      )}
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          {field('first_name', 'First name')}
          {field('last_name', 'Last name')}
        </div>
        {field('email', 'Email address', 'email')}
        {field('phone', 'Phone', 'tel', false)}
        {field('password', 'Password (8+ characters, a letter and a digit)', 'password')}
        <div className="pt-1">
          <DoxaButton type="submit" variant="secondary" disabled={loading}>
            {loading ? 'Creating…' : 'Create account'}
          </DoxaButton>
        </div>
      </form>
      <div className="mt-4 text-[14px] font-medium text-[#6e6c67]">
        Already have an account?{' '}
        <button type="button" onClick={() => setAuthScreen('login')} className="text-[#232220] underline cursor-pointer">
          Sign in
        </button>
      </div>
    </div>
  );
};
