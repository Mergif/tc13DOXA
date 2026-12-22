import React from 'react';

/** The logo (public/logo.png) already contains the name: no text next to it. */
export const DoxaBrandLockup: React.FC<{ variant?: 'sidebar' | 'auth' }> = ({ variant = 'sidebar' }) => (
  <img
    src="/logo.png"
    alt="DOXA TALENT"
    width={800}
    height={278}
    className={`${variant === 'auth' ? 'h-[60px]' : 'h-[44px]'} w-auto self-start object-contain`}
  />
);
