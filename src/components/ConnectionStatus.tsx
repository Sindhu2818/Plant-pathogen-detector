import { AlertCircle, CheckCircle, WifiOff, Radio } from 'lucide-react';
import type { ConnectionState, ThingSpeakStatusSummary } from '../types';

interface ConnectionStatusProps {
  error: string | null;
  connectionState: ConnectionState;
  thingSpeakStatus: ThingSpeakStatusSummary;
  isDemo: boolean;
  onOpenThingSpeakConfig: () => void;
}

export function ConnectionStatus({
  error,
  connectionState,
  thingSpeakStatus,
  isDemo,
  onOpenThingSpeakConfig,
}: ConnectionStatusProps) {
  if (error) {
    return (
      <div className="bg-red-50/80 border border-red-200/60 rounded-xl px-5 py-3.5 mb-6 flex items-center gap-3">
        <AlertCircle className="w-5 h-5 text-red-500 flex-shrink-0" strokeWidth={1.8} />
        <p className="text-sm text-red-700 font-medium">{error}</p>
      </div>
    );
  }

  if (isDemo) return null;

  const link = (label: string) => (
    <button
      onClick={onOpenThingSpeakConfig}
      className="text-xs font-semibold underline whitespace-nowrap opacity-80 hover:opacity-100"
    >
      {label}
    </button>
  );

  if (connectionState === 'live') {
    return (
      <div className="bg-green-50/70 border border-green-200/50 rounded-xl px-5 py-3 mb-6 flex items-center gap-3">
        <CheckCircle className="w-5 h-5 text-green-600 flex-shrink-0" strokeWidth={1.8} />
        <p className="text-xs sm:text-sm text-green-800 font-medium">
          ThingSpeak connected — merging live feeds from {thingSpeakStatus.onlineCount} channel
          {thingSpeakStatus.onlineCount !== 1 ? 's' : ''}.
        </p>
      </div>
    );
  }

  if (connectionState === 'partial') {
    const failed = thingSpeakStatus.channels
      .filter((c) => c.channelId && !c.online)
      .map((c) => c.label)
      .join(', ');
    return (
      <div className="bg-amber-50/80 border border-amber-200/60 rounded-xl px-5 py-3 mb-6 flex flex-wrap items-center justify-between gap-3 text-amber-800">
        <div className="flex items-center gap-3">
          <Radio className="w-5 h-5 text-amber-600 flex-shrink-0" strokeWidth={1.8} />
          <p className="text-xs sm:text-sm font-medium">
            Partial stream ({thingSpeakStatus.onlineCount}/{thingSpeakStatus.configuredCount} channels).
            {failed ? ` Unreachable: ${failed}.` : ''}
          </p>
        </div>
        {link('Check channel IDs')}
      </div>
    );
  }

  if (connectionState === 'offline') {
    return (
      <div className="bg-sage-50/80 border border-sage-200/60 rounded-xl px-5 py-3 mb-6 flex flex-wrap items-center justify-between gap-3 text-sage-800">
        <div className="flex items-center gap-3">
          <WifiOff className="w-4 h-4 text-sage-600 flex-shrink-0" strokeWidth={1.8} />
          <p className="text-xs sm:text-sm text-gray-700">
            {thingSpeakStatus.configuredCount === 0
              ? 'No ThingSpeak channels configured — showing locally stored data.'
              : 'ThingSpeak channels unreachable — showing locally stored data.'}
          </p>
        </div>
        {link('Configure ThingSpeak')}
      </div>
    );
  }

  return null;
}
