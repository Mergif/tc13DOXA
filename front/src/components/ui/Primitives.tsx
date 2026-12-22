import React, { useEffect } from 'react';
import { AnimatePresence, motion, type HTMLMotionProps } from 'framer-motion';
import { ArrowUpRight, X } from 'lucide-react';
import { DOXA_SPRING } from './MotionPrimitives';

export const StatusBadge: React.FC<{
  status:
    | 'pending'
    | 'approved'
    | 'rejected'
    | 'clarification'
    | 'info'
    | 'neutral'
    | 'warning'
    | 'urgent';
  label: string;
  subtitle?: string;
}> = ({ status, label, subtitle }) => {
  const styles: Record<string, string> = {
    pending: 'bg-[#fef7df] text-[#6e4f00] border-[#f6c957]/70',
    warning: 'bg-[#fef7df] text-[#6e4f00] border-[#f6c957]/70',
    approved: 'bg-[#eef4e3] text-[#35441d] border-[#a9b77e]/70',
    rejected: 'bg-[#fdf1f0] text-[#9b2012] border-[#f0c0bc]',
    clarification: 'bg-[#edf4fd] text-[#12529c] border-[#bdd8f8]',
    info: 'bg-[#fdebdd] text-[#733709] border-[#f5a25d]/50',
    neutral: 'bg-[#f5f4f1] text-[#4f4d48] border-[#e7e5e0]',
    urgent: 'bg-[#a82414] text-white border-[#911d0f]',
  };

  if (subtitle) {
    return (
      <div className={`rounded-[8px] border px-3.5 py-2.5 ${styles[status]}`}>
        <div className="text-[11px] font-bold uppercase tracking-[0.06em]">{label}</div>
        <div className="text-[12px] opacity-90 mt-0.5">{subtitle}</div>
      </div>
    );
  }

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[6px] border text-[11.5px] font-semibold tracking-[0.01em] leading-[18px] ${styles[status]}`}
    >
      {label}
    </span>
  );
};

export const DoxaButton: React.FC<
  Omit<HTMLMotionProps<'button'>, 'children'> & {
    variant?: 'primary' | 'secondary' | 'outline' | 'danger' | 'ghost';
    size?: 'sm' | 'md' | 'lg';
    children?: React.ReactNode;
  }
> = ({ variant = 'secondary', size = 'md', className = '', children, ...props }) => {
  const variants: Record<string, string> = {
    primary: 'bg-[#f5a25d] text-[#232220] border border-[#e38d46] hover:bg-[#ee954c]',
    secondary: 'bg-[#a9b77e] text-[#232220] border border-[#96a667] hover:bg-[#9aa96d]',
    outline: 'bg-white text-[#232220] border border-[#e7e5e0] hover:bg-[#faf9f7] hover:border-[#d6d3cc]',
    danger: 'bg-[#a82414] text-white border border-[#8e1d10] hover:bg-[#8e1d10]',
    ghost: 'bg-transparent text-[#232220] border border-transparent hover:bg-[#f5f4f1]',
  };

  const sizes: Record<string, string> = {
    sm: 'h-[32px] px-3 text-[12.5px] rounded-[7px]',
    md: 'h-[38px] px-4 text-[13.5px] rounded-[8px]',
    lg: 'h-[44px] px-5 text-[14px] rounded-[9px]',
  };

  return (
    <motion.button
      whileTap={props.disabled ? undefined : { scale: 0.985 }}
      transition={{ duration: 0.1 }}
      {...props}
      className={`inline-flex items-center justify-center gap-2 font-semibold transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${variants[variant]} ${sizes[size]} ${className}`}
    >
      {children}
    </motion.button>
  );
};

export const DoxaCard: React.FC<{
  children: React.ReactNode;
  className?: string;
  peach?: boolean;
  onClick?: () => void;
}> = ({ children, className = '', peach = false, onClick }) => (
  <div
    onClick={onClick}
    className={`rounded-[10px] border p-5 ${
      peach ? 'bg-[#fdebdd]/65 border-[#f5a25d]/30' : 'bg-white border-[#e7e5e0]'
    } ${
      onClick
        ? 'cursor-pointer hover:border-[#cfcbb9] hover:bg-[#faf9f7]/50 transition-colors'
        : ''
    } ${className}`}
  >
    {children}
  </div>
);

export const KpiCard: React.FC<{
  label: string;
  value: string | number;
  hint?: string;
  onClick?: () => void;
}> = ({ label, value, hint, onClick }) => (
  <div
    onClick={onClick}
    role={onClick ? 'button' : undefined}
    tabIndex={onClick ? 0 : undefined}
    onKeyDown={
      onClick
        ? (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              onClick();
            }
          }
        : undefined
    }
    className={`bg-white border border-[#e7e5e0] rounded-[10px] p-4 sm:p-5 flex flex-col justify-between min-h-[104px] ${
      onClick ? 'cursor-pointer hover:border-[#f5a25d] transition-colors' : ''
    }`}
  >
    <div className="flex items-center justify-between gap-2">
      <span className="text-[12.5px] font-medium text-[#6e6c67]">{label}</span>
      {onClick && <ArrowUpRight className="w-3.5 h-3.5 text-[#9c9992]" />}
    </div>
    <div className="flex items-baseline justify-between mt-3">
      <span className="text-[28px] font-bold tracking-[-0.03em] text-[#232220] leading-none tabular-nums">
        {typeof value === 'number' && value < 10 ? `0${value}` : value}
      </span>
      {hint && <span className="text-[12px] text-[#6e6c67]">{hint}</span>}
    </div>
  </div>
);

export const PageHeader: React.FC<{
  eyebrow?: string;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => (
  <div className="flex flex-wrap items-start justify-between gap-4 mb-6 pb-4 border-b border-[#e7e5e0]">
    <div>
      <h1 className="text-[24px] sm:text-[26px] font-bold tracking-[-0.025em] text-[#232220] leading-[32px]">
        {title}
      </h1>
      {subtitle && (
        <p className="text-[14px] text-[#6e6c67] mt-1 max-w-[68ch] leading-[21px]">{subtitle}</p>
      )}
    </div>
    {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
  </div>
);

export const ModalDialog: React.FC<{
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  maxWidth?: string;
}> = ({ open, onClose, title, subtitle, children, maxWidth = 'max-w-lg' }) => {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.15 }}
          onClick={(e) => {
            if (e.target === e.currentTarget) onClose();
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#232220]/40 p-4"
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            initial={{ opacity: 0, scale: 0.97, y: 6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: 4 }}
            transition={DOXA_SPRING}
            className={`bg-white border border-[#e7e5e0] rounded-[12px] w-full ${maxWidth} shadow-[0_16px_40px_-12px_rgba(35,34,32,0.22)] overflow-hidden`}
          >
            <div className="px-5 py-4 border-b border-[#e7e5e0] flex items-start justify-between gap-4 bg-[#faf9f7]">
              <div>
                <h3 className="text-[16px] font-bold tracking-[-0.01em] text-[#232220]">
                  {title}
                </h3>
                {subtitle && <p className="text-[13px] text-[#6e6c67] mt-0.5">{subtitle}</p>}
              </div>
              <button
                type="button"
                onClick={onClose}
                className="text-[#6e6c67] hover:text-[#232220] p-1.5 rounded-[6px] hover:bg-[#e7e5e0]/60 transition-colors cursor-pointer"
                aria-label="Close modal"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 max-h-[80vh] overflow-y-auto">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
