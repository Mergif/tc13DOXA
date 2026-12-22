import React from 'react';
import { motion } from 'framer-motion';

export const DOXA_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];

export const DOXA_SPRING = {
  type: 'spring' as const,
  stiffness: 460,
  damping: 34,
  mass: 0.75,
};

export const PageTransition: React.FC<{
  routeKey: string;
  children: React.ReactNode;
}> = ({ routeKey, children }) => (
  <motion.div
    key={routeKey}
    initial={{ opacity: 0, y: 4 }}
    animate={{ opacity: 1, y: 0 }}
    exit={{ opacity: 0 }}
    transition={{ duration: 0.16, ease: DOXA_EASE }}
  >
    {children}
  </motion.div>
);
