import React, { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Sparkles, X } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DOXA_SPRING } from '../../components/ui';
import { RequestAssistantChat } from './RequestAssistantChat';

export const ManagerFloatingAi: React.FC = () => {
  const { currentUser, activeView, setActiveView } = useDoxa();
  const [open, setOpen] = useState(false);
  if (currentUser.role !== 'manager' || activeView === 'manager-ai') {
    return null;
  }

  return (
    <div className="fixed bottom-6 right-6 z-40 flex flex-col items-end gap-3">
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, scale: 0.94, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.94, y: 8 }}
            transition={DOXA_SPRING}
            style={{ transformOrigin: 'bottom right' }}
            className="w-[calc(100vw-2rem)] sm:w-[400px] h-[560px] max-h-[80vh] bg-white border border-[#e7e5e0] rounded-[12px] shadow-[0_18px_42px_-12px_rgba(35,34,32,0.2)] flex flex-col overflow-hidden"
          >
            <div className="px-4 py-3 bg-[#fdebdd] border-b border-[#eae8e4] flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-[#f5a25d]" />
                <span className="text-[14px] font-bold text-[#2b2b2b]">
                  AI Request Assistant
                </span>
              </div>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    setActiveView('manager-ai');
                  }}
                  className="text-[11.5px] font-semibold text-[#2b2b2b] hover:underline cursor-pointer"
                >
                  Expand
                </button>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="text-[#767470] hover:text-[#2b2b2b] cursor-pointer"
                  aria-label="Close AI Assistant"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 p-3 min-h-0 bg-[#faf9f7]/60">
              <RequestAssistantChat compact />
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <motion.button
        type="button"
        whileTap={{ scale: 0.95 }}
        transition={DOXA_SPRING}
        onClick={() => setOpen((o) => !o)}
        title="AI Skills Assistant"
        aria-label="Toggle AI Assistant"
        className="w-12 h-12 rounded-[12px] bg-[#f5a25d] hover:bg-[#ee954c] text-[#232220] shadow-[0_8px_20px_-6px_rgba(35,34,32,0.25)] border border-[#e38d46] flex items-center justify-center cursor-pointer"
      >
        {open ? <X className="w-5 h-5" /> : <Sparkles className="w-5 h-5" />}
      </motion.button>
    </div>
  );
};
