import React from 'react';
import { DoxaCard, PageHeader } from '../../components/ui';
import { RequestAssistantChat } from './RequestAssistantChat';

export const ManagerAiAssistantPage: React.FC = () => (
  <div className="flex flex-col h-[calc(100vh-130px)]">
    <PageHeader
      eyebrow="HIRING MANAGER / AI REQUEST ASSISTANT"
      title="Write a recruitment request with AI"
      subtitle="Chat with the assistant: it asks what is missing and separates essential skills from trainable ones. Submit to HR when it is complete."
    />
    <DoxaCard peach className="w-full flex-1 flex flex-col min-h-0">
      <RequestAssistantChat />
    </DoxaCard>
  </div>
);
