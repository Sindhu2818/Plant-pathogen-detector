import { useState, useRef, useEffect } from 'react';
import { MessageSquare, X, Send, Sparkles, Loader2 } from 'lucide-react';
import { formatSensorValue, SENSOR_CONFIGS, type DatasetInfo, type SensorReading } from '../types';
import { sendChatMessage, type ChatTurn } from '../services/mlApi';

interface ChatbotWidgetProps {
  latestReading: SensorReading | null;
  activeDataset: DatasetInfo | null;
  mlContextSummary: string;
}

const STARTER_PROMPTS = [
  'How do the BME688 E-Nose steps & microclimate look right now?',
  'Explain the current Isolation Forest anomaly score.',
  'How does SCD30 CO₂ interact with light & VPD?',
];

function buildLiveContext(
  reading: SensorReading | null,
  activeDataset: DatasetInfo | null,
  mlSummary: string,
): string {
  const lines: string[] = [];
  if (activeDataset) {
    lines.push(
      `Viewing dataset: "${activeDataset.name}" (${activeDataset.readingCount.toLocaleString()} records, ${activeDataset.startTime} -> ${activeDataset.endTime}).`,
    );
  } else {
    lines.push('Mode: Live / Demo stream.');
  }

  if (reading) {
    const snapParts: string[] = [];
    for (const cfg of SENSOR_CONFIGS) {
      const v = reading[cfg.key];
      if (v !== null && v !== undefined && Number.isFinite(v)) {
        snapParts.push(`${cfg.shortName}=${formatSensorValue(cfg.key, v, { includeUnit: true }).text}`);
      }
    }
    if (snapParts.length > 0) {
      lines.push(`Latest sensor snapshot: ${snapParts.join(', ')}`);
    }
  }

  if (mlSummary) {
    lines.push(`ML status: ${mlSummary}`);
  }
  return lines.join('\n');
}

export function ChatbotWidget({
  latestReading,
  activeDataset,
  mlContextSummary,
}: ChatbotWidgetProps) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatTurn[]>([
    {
      role: 'assistant',
      content:
        'Hi! I am PlantSense Assistant. Ask me about your BME688 10-step E-Nose scan, SCD30 CO₂/VPD, soil moisture shifts, or Isolation Forest anomaly scores.',
    },
  ]);
  const [input, setInput] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [geminiActive, setGeminiActive] = useState<boolean | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, open]);

  const handleSend = async (customPrompt?: string) => {
    const text = (customPrompt ?? input).trim();
    if (!text || isSending) return;

    const nextHistory: ChatTurn[] = [...messages, { role: 'user', content: text }];
    setMessages(nextHistory);
    if (!customPrompt) setInput('');
    setIsSending(true);

    try {
      const context = buildLiveContext(latestReading, activeDataset, mlContextSummary);
      const res = await sendChatMessage(nextHistory, context);
      setGeminiActive(res.geminiConfigured);
      setMessages((prev) => [...prev, { role: 'assistant', content: res.reply }]);
    } finally {
      setIsSending(false);
    }
  };

  return (
    <>
      {/* Floating Trigger Button */}
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 px-4 py-3 rounded-full bg-sage-700 hover:bg-sage-600 text-white font-medium text-sm shadow-lg hover:shadow-xl active:scale-95 transition-all"
        >
          <MessageSquare className="w-4 h-4" />
          <span>PlantSense AI</span>
        </button>
      )}

      {/* Chat Drawer */}
      {open && (
        <div className="fixed bottom-4 right-4 z-50 w-[calc(100vw-2rem)] sm:w-96 h-[520px] max-h-[82vh] bg-white rounded-2xl border border-sage-200 shadow-2xl flex flex-col overflow-hidden">
          {/* Header */}
          <div className="px-4 py-3 bg-sage-700 text-white flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-sage-200" />
              <div>
                <h3 className="text-sm font-semibold leading-tight">PlantSense Assistant</h3>
                <p className="text-[11px] text-sage-200">
                  {geminiActive === true
                    ? 'Gemini Live · Grounded in live sensors'
                    : geminiActive === false
                      ? 'Offline Copilot · Set GEMINI_API_KEY for LLM'
                      : 'BME688 + SCD30 + ML Copilot'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="p-1 rounded-lg hover:bg-sage-600 text-sage-100 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Messages */}
          <div ref={scrollRef} className="flex-1 overflow-y-auto p-3.5 space-y-3 bg-cream-50/40">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap ${
                    m.role === 'user'
                      ? 'bg-sage-600 text-white rounded-br-sm'
                      : 'bg-white border border-sage-200/70 text-gray-800 rounded-bl-sm shadow-sm'
                  }`}
                >
                  {m.content}
                </div>
              </div>
            ))}
            {isSending && (
              <div className="flex justify-start">
                <div className="bg-white border border-sage-200/70 rounded-2xl px-3.5 py-2 text-xs text-gray-500 inline-flex items-center gap-1.5">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-sage-600" />
                  Analyzing telemetry…
                </div>
              </div>
            )}
          </div>

          {/* Starter chips */}
          {messages.length <= 2 && (
            <div className="px-3 py-2 bg-white border-t border-gray-100 flex gap-1.5 overflow-x-auto">
              {STARTER_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => void handleSend(p)}
                  disabled={isSending}
                  className="px-2.5 py-1 rounded-full text-[11px] bg-sage-50 hover:bg-sage-100 text-sage-800 border border-sage-200/60 whitespace-nowrap transition-colors"
                >
                  {p}
                </button>
              ))}
            </div>
          )}

          {/* Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSend();
            }}
            className="p-2.5 bg-white border-t border-sage-100 flex items-center gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about sensors, VPD, VOCs, or scores…"
              disabled={isSending}
              className="flex-1 px-3 py-2 text-xs border border-sage-200/80 rounded-xl bg-sage-50/30 focus:outline-none focus:ring-2 focus:ring-sage-300"
            />
            <button
              type="submit"
              disabled={!input.trim() || isSending}
              className="p-2 rounded-xl bg-sage-600 text-white hover:bg-sage-700 disabled:opacity-40 transition-colors"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      )}
    </>
  );
}
