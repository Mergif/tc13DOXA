import React from 'react';

export const DoxaLogoIcon: React.FC<{ className?: string }> = ({ className = 'w-[18px] h-[18px]' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <path
      d="M4 19V5L12 13L20 5V19"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

export const DoxaBrandLockup: React.FC<{ variant?: 'sidebar' | 'auth' }> = ({ variant = 'sidebar' }) => {
  if (variant === 'auth') {
    return (
      <div className="flex items-center gap-3">
        <DoxaLogoIcon className="w-[20px] h-[20px] text-[#2b2b2b]" />
        <span className="font-bold text-[23px] leading-[33px] tracking-tight text-[#2b2b2b]">
          DOXA TALENT
        </span>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-2.5 h-12">
      <div className="w-[34px] h-[34px] rounded-[12px] bg-[#f5a25d] flex items-center justify-center shrink-0">
        <DoxaLogoIcon className="w-[18px] h-[18px] text-[#2b2b2b]" />
      </div>
      <span className="font-bold text-[21px] leading-[30px] tracking-tight text-[#2b2b2b] whitespace-nowrap">
        DOXA TALENT
      </span>
    </div>
  );
};
