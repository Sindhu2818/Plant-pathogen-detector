import { useState, useMemo } from 'react';
import {
  Zap,
  AlertTriangle,
  Info,
  CheckCircle2,
  LineChart,
  Clock,
  Loader2,
} from 'lucide-react';
import type { DatasetSpikeAnalysis, SpikeEvent } from '../utils/spikeDetector';

interface SpikeEventsPanelProps {
  analysis: DatasetSpikeAnalysis | null;
  isAnalyzing: boolean;
  datasetTitle: string;
  selectedSpikeId: string | null;
  onSelectSpike: (event: SpikeEvent) => void;
}

type SeverityFilter = 'all' | 'critical' | 'warning' | 'info';

function formatEventTime(ms: number): string {
  if (ms > 946_684_800_000) {
    // Real calendar timestamp (> year 2000)
    const d = new Date(ms);
    return `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${d.toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })}`;
  }
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const days = Math.floor(totalSec / 86400);
  const hours = Math.floor((totalSec % 86400) / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  return `${days ? `${days}d ` : ''}${String(hours).padStart(2, '0')}:${String(mins).padStart(
    2,
    '0',
  )}:${String(secs).padStart(2, '0')}`;
}

function formatDuration(sec: number): string {
  if (sec <= 15) return 'Single reading';
  if (sec < 60) return `${sec}s`;
  const mins = Math.round(sec / 60);
  if (mins < 60) return `${mins} min`;
  const h = Math.floor(mins / 60);
  const rem = mins % 60;
  return rem > 0 ? `${h}h ${rem}m` : `${h}h`;
}

function severityBadge(sev: SpikeEvent['severity']) {
  if (sev === 'critical') {
    return {
      pill: 'bg-red-50 text-red-700 border-red-200',
      border: 'border-red-200/80 hover:border-red-300',
      icon: AlertTriangle,
      iconColor: 'text-red-500',
      label: 'High Spike',
    };
  }
  if (sev === 'warning') {
    return {
      pill: 'bg-amber-50 text-amber-700 border-amber-200',
      border: 'border-amber-200/80 hover:border-amber-300',
      icon: Zap,
      iconColor: 'text-amber-600',
      label: 'Anomaly / Spike',
    };
  }
  return {
    pill: 'bg-sky-50 text-sky-700 border-sky-200',
    border: 'border-sage-200/70 hover:border-sage-300',
    icon: Info,
    iconColor: 'text-sky-600',
    label: 'Step Transition',
  };
}

export function SpikeEventsPanel({
  analysis,
  isAnalyzing,
  datasetTitle,
  selectedSpikeId,
  onSelectSpike,
}: SpikeEventsPanelProps) {
  const [filter, setFilter] = useState<SeverityFilter>('all');

  const events = analysis?.events ?? [];
  const assessment = analysis?.dataset_assessment;
  const filteredEvents = useMemo(() => {
    if (filter === 'all') return events;
    return events.filter((e) => e.severity === filter);
  }, [events, filter]);

  return (
    <section className="bg-white rounded-2xl border border-sage-200/40 shadow-soft p-5 sm:p-6 mb-8">
      {/* Holistic ML Plant Health & Multi-Parameter Assessment (when ML backend analyzed the dataset) */}
      {!isAnalyzing && assessment && (
        <div
          className={`rounded-2xl border p-4 sm:p-5 mb-5 ${
            assessment.overall_status === 'critical'
              ? 'bg-red-50/70 border-red-200/90'
              : assessment.overall_status === 'warning'
                ? 'bg-amber-50/70 border-amber-200/90'
                : 'bg-emerald-50/70 border-emerald-200/90'
          }`}
        >
          <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-3 pb-3 border-b border-black/5">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full ${
                    assessment.overall_status === 'critical'
                      ? 'bg-red-600 text-white'
                      : assessment.overall_status === 'warning'
                        ? 'bg-amber-600 text-white'
                        : 'bg-emerald-600 text-white'
                  }`}
                >
                  {assessment.overall_status === 'critical'
                    ? 'Plant Stress / Deterioration'
                    : assessment.overall_status === 'warning'
                      ? 'Early Advisory'
                      : 'Healthy Plant'}
                </span>
                <span className="text-xs font-medium text-gray-600">
                  ML Confidence: <strong>{Math.round(assessment.confidence * 100)}%</strong>
                </span>
                {assessment.onset_time_ms !== null && (
                  <span className="inline-flex items-center gap-1 text-xs font-semibold text-red-700 bg-white/80 px-2.5 py-0.5 rounded-full border border-red-200/80 tabular-nums">
                    <Clock className="w-3 h-3" />
                    First Problem Onset: {formatEventTime(assessment.onset_time_ms)}
                  </span>
                )}
              </div>
              <h3 className="text-base sm:text-lg font-bold text-gray-900">
                {assessment.primary_diagnosis}
              </h3>
            </div>
          </div>

          {/* Condition Progression Timeline (What happened & at which exact time) */}
          {assessment.condition_timeline.length > 0 && (
            <div className="mt-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 mb-2">
                Detected Condition Timeline (Problem Progression Over Time)
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {assessment.condition_timeline.map((phase) => {
                  const pStyle =
                    phase.severity === 'critical'
                      ? 'border-red-200 bg-white/90'
                      : phase.severity === 'warning'
                        ? 'border-amber-200 bg-white/90'
                        : 'border-emerald-200/80 bg-white/85';
                  const pDot =
                    phase.severity === 'critical'
                      ? 'bg-red-500'
                      : phase.severity === 'warning'
                        ? 'bg-amber-500'
                        : 'bg-emerald-500';
                  return (
                    <div key={phase.id} className={`rounded-xl border p-3 ${pStyle}`}>
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className={`w-2 h-2 rounded-full flex-shrink-0 ${pDot}`} />
                          <span className="text-xs font-bold text-gray-900 truncate">
                            {phase.label}
                          </span>
                        </div>
                        <span className="text-[11px] font-semibold text-gray-500 tabular-nums flex-shrink-0">
                          {Math.round(phase.confidence * 100)}%
                        </span>
                      </div>
                      <p className="text-[11px] text-gray-500 tabular-nums mb-1">
                        {formatEventTime(phase.start_time_ms)} → {formatEventTime(phase.end_time_ms)} (
                        {formatDuration(phase.duration_s)})
                      </p>
                      <p className="text-[11px] text-gray-700 leading-snug">{phase.summary}</p>
                      {phase.metrics_snapshot && (
                        <p className="text-[10px] text-gray-500 mt-1.5 font-mono">
                          {phase.metrics_snapshot}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Cross-Parameter Environmental Assessment (Temp, Humidity/VPD, CO2, Soil, E-Nose) */}
          {assessment.environmental_factors.length > 0 && (
            <div className="mt-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-gray-500 mb-2">
                Multi-Parameter Environmental Assessment
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                {assessment.environmental_factors.map((f) => (
                  <div
                    key={f.parameter}
                    className="rounded-xl bg-white/85 border border-black/5 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-1.5 mb-0.5">
                      <span className="font-semibold text-gray-800">{f.parameter}</span>
                      <span
                        className={`text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-full ${
                          f.status === 'critical'
                            ? 'bg-red-100 text-red-700'
                            : f.status === 'warning'
                              ? 'bg-amber-100 text-amber-700'
                              : 'bg-emerald-100 text-emerald-700'
                        }`}
                      >
                        {f.status}
                      </span>
                    </div>
                    <p className="text-[11px] font-mono text-gray-500 mb-0.5">{f.value_range}</p>
                    <p className="text-[11px] text-gray-600 leading-snug">{f.assessment}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-sage-100/70">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 bg-amber-50 border border-amber-200/60 rounded-xl flex items-center justify-center">
            <Zap className="w-5 h-5 text-amber-600" strokeWidth={1.9} />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-display text-xl font-semibold text-gray-800">
                Spike &amp; Anomaly Root-Cause Log
              </h2>
              {!isAnalyzing && analysis && (
                <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-sage-100 text-sage-800">
                  {events.length} event{events.length !== 1 ? 's' : ''}
                </span>
              )}
              {analysis?.condition_model_active && (
                <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                  Multi-Condition Classifier Active
                </span>
              )}
            </div>
            <p className="text-xs text-gray-400 font-light mt-0.5">
              {datasetTitle} · Explains why sudden spikes or shifts happened across sensors
            </p>
          </div>
        </div>

        {/* Severity Filter Pills */}
        {events.length > 0 && (
          <div className="inline-flex p-1 bg-sage-50/80 border border-sage-200/50 rounded-xl gap-1 self-start sm:self-center">
            {(['all', 'critical', 'warning', 'info'] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={`px-2.5 py-1 rounded-lg text-xs font-medium capitalize transition-all ${
                  filter === key
                    ? 'bg-white text-sage-800 shadow-sm font-semibold'
                    : 'text-gray-500 hover:text-gray-800'
                }`}
              >
                {key === 'all' ? `All (${events.length})` : key}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Body */}
      <div className="mt-4">
        {isAnalyzing ? (
          <div className="py-8 flex items-center justify-center gap-2.5 text-sm text-gray-500">
            <Loader2 className="w-4 h-4 animate-spin text-sage-600" />
            Scanning telemetry for sudden spikes and attributing causes…
          </div>
        ) : filteredEvents.length === 0 ? (
          <div className="py-7 px-4 rounded-xl bg-green-50/50 border border-green-200/50 flex items-center justify-center gap-2.5 text-xs sm:text-sm text-green-800 font-medium">
            <CheckCircle2 className="w-5 h-5 text-green-600 flex-shrink-0" />
            <span>
              {events.length === 0
                ? 'No abnormal sudden spikes detected — sensor readings remained smooth within baseline bounds.'
                : `No ${filter} events in this dataset.`}
            </span>
          </div>
        ) : (
          <div className="space-y-3 max-h-[440px] overflow-y-auto pr-1">
            {filteredEvents.map((ev) => {
              const ui = severityBadge(ev.severity);
              const Icon = ui.icon;
              const isSelected = selectedSpikeId === ev.id;

              return (
                <div
                  key={ev.id}
                  className={`rounded-xl border p-4 transition-all ${ui.border} ${
                    isSelected ? 'ring-2 ring-sage-500 bg-sage-50/40' : 'bg-white'
                  }`}
                >
                  <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-3">
                    <div className="space-y-1.5 flex-1 min-w-0">
                      {/* Top meta row */}
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${ui.pill}`}
                        >
                          <Icon className={`w-3 h-3 ${ui.iconColor}`} />
                          {ev.category}
                        </span>

                        {ev.predicted_condition &&
                          ev.predicted_condition !== 'normal' &&
                          ev.predicted_condition !== 'sensor_bus_glitch' && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-purple-50 text-purple-700 border border-purple-200">
                              Condition: {ev.predicted_condition.replace(/_/g, ' ')}
                              {ev.condition_confidence
                                ? ` (${Math.round(ev.condition_confidence * 100)}%)`
                                : ''}
                            </span>
                          )}

                        <span className="inline-flex items-center gap-1 text-gray-500 tabular-nums">
                          <Clock className="w-3 h-3 text-gray-400" />
                          {formatEventTime(ev.peak_time_ms)} · {formatDuration(ev.duration_s)}
                        </span>
                      </div>

                      {/* Headline & ML Reason */}
                      <h3 className="text-sm font-semibold text-gray-900">{ev.headline}</h3>
                      <p className="text-xs text-gray-600 leading-relaxed">{ev.reason}</p>

                      {ev.recommended_action && (
                        <p className="text-[11px] text-sage-700 font-medium">
                          Check: <span className="font-normal text-gray-600">{ev.recommended_action}</span>
                        </p>
                      )}

                      {/* Sensor pills */}
                      {ev.affected_sensors.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {ev.affected_sensors.map((s) => (
                            <span
                              key={`${ev.id}-${String(s.sensorKey)}`}
                              className="inline-flex items-center gap-1 text-[11px] bg-cream-100/70 text-gray-700 px-2.5 py-0.5 rounded-full border border-sage-200/60 tabular-nums"
                            >
                              <strong className="font-semibold text-gray-800">{s.label}:</strong>{' '}
                              {s.baseline_fmt} → <strong>{s.peak_fmt}</strong>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Focus on Chart Button */}
                    {ev.affected_sensors.length > 0 && (
                      <button
                        type="button"
                        onClick={() => onSelectSpike(ev)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-sage-50 hover:bg-sage-100 text-sage-800 border border-sage-200/70 transition-colors self-start flex-shrink-0"
                      >
                        <LineChart className="w-3.5 h-3.5" />
                        Show on Chart
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
