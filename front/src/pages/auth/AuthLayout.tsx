import React from 'react';
import { DoxaBrandLockup } from '../../components/ui';

export const AuthLayout: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="min-h-screen flex bg-white text-[#2b2b2b]">
    <div className="hidden lg:flex flex-col justify-between w-[548px] shrink-0 bg-[#fdebdd] p-16">
      <DoxaBrandLockup variant="auth" />
      <div className="my-auto">
        <h1 className="font-display text-[44px] leading-[60px] text-[#232220] mb-6">
          Make every hire count.
        </h1>
        <p className="font-serif-sub font-bold text-[16px] leading-[24px] text-[#6e6c67] max-w-[340px]">
          One workspace for thoughtful, accountable hiring.
        </p>
      </div>
      <div className="text-[12px] text-[#8a8a8a]">DOXA TALENT · Recruitment Platform</div>
    </div>

    <div className="flex-1 flex flex-col justify-center px-6 sm:px-16 lg:px-24 py-12 max-w-[892px]">
      {/* The left panel is hidden on small screens */}
      <div className="lg:hidden flex mb-8">
        <DoxaBrandLockup variant="auth" />
      </div>
      {children}
    </div>
  </div>
);
