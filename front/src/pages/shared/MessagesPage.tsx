import React, { useState } from 'react';
import { Send } from 'lucide-react';
import { useDoxa } from '../../context/DoxaContext';
import { DoxaButton, DoxaCard, PageHeader } from '../../components/ui';

export const MessagesPage: React.FC = () => {
  const { messages, sendMessage } = useDoxa();
  const [msgInput, setMsgInput] = useState('');

  return (
    <div>
      <PageHeader
        eyebrow="SHARED / COLLABORATION"
        title="Messages & Comments"
        subtitle="Centralized cross-role communication."
      />
      <DoxaCard className="max-w-3xl space-y-4">
        <div className="space-y-3 max-h-[420px] overflow-y-auto">
          {messages.map((m) => (
            <div key={m.id} className="p-3.5 rounded-[12px] bg-[#fafafa] border border-[#eeeeee]">
              <div className="flex justify-between items-center text-[12px] mb-1">
                <span className="font-bold">{m.senderName}</span>
                <span className="text-[#8a8a8a]">{m.timestamp}</span>
              </div>
              <div className="text-[11px] text-[#8a8a8a] mb-1">{m.threadTitle}</div>
              <p className="text-[13px]">{m.content}</p>
            </div>
          ))}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!msgInput.trim()) return;
            sendMessage('req-001', 'Workspace Collaboration Thread', msgInput.trim());
            setMsgInput('');
          }}
          className="flex gap-2"
        >
          <input
            value={msgInput}
            onChange={(e) => setMsgInput(e.target.value)}
            placeholder="Write a message to the hiring team..."
            className="flex-1 h-[42px] px-3 rounded-[12px] border border-[#eeeeee] text-[13px]"
          />
          <DoxaButton type="submit">
            <Send className="w-4 h-4" /> Send
          </DoxaButton>
        </form>
      </DoxaCard>
    </div>
  );
};
