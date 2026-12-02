import { BellRing, AlertTriangle, X, LineChart } from 'lucide-react';
import type { SpikeEvent } from '../utils/spikeDetector';

interface LiveSpikeAlertBannerProps {
  activeAlert: SpikeEvent | null;
  recentAlertCount: number;
  onInspect: (event: SpikeEvent) => void;
  onDismiss: () => void;
}

export function LiveSpikeAlertBanner({
  activeAlert,
  recentAlertCount,
  onInspect,
  onDismiss,
}: LiveSpikeAlertBannerProps) {
  if (!activeAlert) return null;

  const isCritical = activeAlert.severity === 'critical';

  return (
    <div
      className={`rounded-2xl border p-4 sm:p-5 mb-6 shadow-md transition-all ${
        isCritical
          ? 'bg-red-50/95 border-red-300 text-red-950'
          : 'bg-amber-50/95 border-amber-300 text-amber-950'
      }`}
    >
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div className="flex items-start gap-3">
          <div
            className={`w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 ${
              isCritical ? 'bg-red-100 text-red-600' : 'bg-amber-100 text-amber-700'
            }`}
          >
            {isCritical ? (
              <AlertTriangle className="w-5 h-5 animate-pulse" />
            ) : (
              <BellRing className="w-5 h-5 animate-bounce" />
            )}
          </div>

          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`text-[11px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full ${
                  isCritical ? 'bg-red-600 text-white' : 'bg-amber-600 text-white'
                }`}
              >
                Live Spike Alert
              </span>
              <span className="text-xs font-semibold opacity-80">{activeAlert.category}</span>
              {activeAlert.predicted_condition &&
                activeAlert.predicted_condition !== 'healthy_normal' &&
                activeAlert.predicted_condition !== 'normal' && (
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-200">
                    ML Cause: {activeAlert.predicted_condition.replace(/_/g, ' ')}
                    {activeAlert.condition_confidence
                      ? ` (${Math.round(activeAlert.condition_confidence * 100)}%)`
                      : ''}
                  </span>
                )}
              {recentAlertCount > 1 && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-white/70 border border-current/20">
                  {recentAlertCount} alerts in session
                </span>
              )}
            </div>

            <h3 className="text-sm sm:text-base font-bold">{activeAlert.headline}</h3>
            <p className="text-xs sm:text-sm opacity-90 leading-relaxed">{activeAlert.reason}</p>
            {activeAlert.environmental_context?.summary && (
              <p className="text-[11px] font-medium opacity-80 bg-white/60 rounded-lg px-2.5 py-1 inline-block">
                Cross-Parameter Context: {activeAlert.environmental_context.summary}
              </p>
            )}

            {activeAlert.affected_sensors.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {activeAlert.affected_sensors.map((s) => (
                  <span
                    key={String(s.sensorKey)}
                    className="inline-flex items-center gap-1 text-[11px] font-medium bg-white/85 px-2.5 py-0.5 rounded-full border border-black/10 text-gray-800 tabular-nums"
                  >
                    <strong>{s.label}:</strong> {s.baseline_fmt} → {s.peak_fmt}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 self-end sm:self-start flex-shrink-0">
          <button
            type="button"
            onClick={() => onInspect(activeAlert)}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold text-white shadow-sm transition-colors ${
              isCritical ? 'bg-red-600 hover:bg-red-700' : 'bg-amber-600 hover:bg-amber-700'
            }`}
          >
            <LineChart className="w-3.5 h-3.5" />
            See on Chart
          </button>
          <button
            type="button"
            onClick={onDismiss}
            title="Dismiss alert"
            className="p-1.5 rounded-lg hover:bg-black/5 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
