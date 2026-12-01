import { useState, useMemo, useEffect } from 'react';
import {
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ResponsiveContainer,
} from 'recharts';
import { X, Layers } from 'lucide-react';
import type { SpikeEvent } from '../utils/spikeDetector';
import {
  ALL_SENSOR_KEYS,
  SENSOR_CONFIG_MAP,
  formatSensorValue,
  getPresentSensorKeys,
  getReadingTime,
  type SensorKey,
  type SensorReading,
  type TimeRangeKey,
} from '../types';
import {
  TIME_RANGE_LIST,
  TIME_RANGE_CONFIGS,
  calculateSensorDomain,
  downsampleReadingsMinMax,
  formatReadingTimePoint,
  formatAxisTime,
  formatYAxisTick,
} from '../utils/chartScaling';
import { SensorMultiSelect } from './SensorMultiSelect';

interface HistoryChartProps {
  history: SensorReading[];
  selectedSensors?: SensorKey[];
  onSelectedSensorsChange?: (keys: SensorKey[]) => void;
  spikeEvents?: SpikeEvent[];
  highlightedSpikeId?: string | null;
}

type OverlayScaleMode = 'autofit' | 'normalized';

interface AxisGroupInfo {
  axisId: string;
  representativeKey: SensorKey;
  sensorKeys: SensorKey[];
  domain: [number, number];
  color: string;
}

export function HistoryChart({
  history,
  selectedSensors: controlledSensors,
  onSelectedSensorsChange,
  spikeEvents = [],
  highlightedSpikeId = null,
}: HistoryChartProps) {
  const [internalSensors, setInternalSensors] = useState<SensorKey[]>([
    'bmeTemp',
    'bmeHumidity',
    'soilMoisture',
  ]);
  const [timeRange, setTimeRange] = useState<TimeRangeKey>('3H');
  const [scaleMode, setScaleMode] = useState<OverlayScaleMode>('autofit');

  const selectedSensors = controlledSensors ?? internalSensors;
  const setSelectedSensors = onSelectedSensorsChange ?? setInternalSensors;

  const presentSensors = useMemo(() => getPresentSensorKeys(history), [history]);

  // Ensure selected sensors fall back gracefully if a dataset only has legacy or subset columns
  useEffect(() => {
    if (presentSensors.size === 0) return;
    const anyPresent = selectedSensors.some((k) => presentSensors.has(k));
    if (!anyPresent) {
      const preferredDefaults: SensorKey[] = [
        'bmeTemp',
        'bmeHumidity',
        'soilMoisture',
        'scd30Co2',
        'temperature',
        'humidity',
      ];
      const fallback = preferredDefaults.filter((k) => presentSensors.has(k)).slice(0, 3);
      if (fallback.length > 0) {
        setSelectedSensors(fallback);
      } else {
        const firstAvailable = ALL_SENSOR_KEYS.find((k) => presentSensors.has(k));
        if (firstAvailable) setSelectedSensors([firstAvailable]);
      }
    }
  }, [presentSensors, selectedSensors, setSelectedSensors]);

  const sourceSummary = useMemo(() => {
    const sources = new Set<string>();
    for (const r of history) {
      if (r.source === 'thingspeak') sources.add('ThingSpeak');
      else if (r.source === 'demo') sources.add('Demo Stream');
      else if (r.source === 'csv') sources.add('CSV Import');
      else if (r.source === 'bundled') sources.add('Bundled Baseline');
      else sources.add('Local');
    }
    return sources.size > 0 ? [...sources].join(' + ') : 'No data';
  }, [history]);

  // 1. Time-range filtering
  const { filteredReadings, rangeLabel, fromStr, toStr } = useMemo(() => {
    if (history.length === 0) {
      return {
        filteredReadings: [] as SensorReading[],
        rangeLabel: TIME_RANGE_CONFIGS[timeRange].fullLabel,
        fromStr: '',
        toStr: '',
      };
    }

    const durationMs = TIME_RANGE_CONFIGS[timeRange].durationMs;
    if (durationMs === null) {
      const first = history[0];
      const last = history[history.length - 1];
      return {
        filteredReadings: history,
        rangeLabel: 'All Data',
        fromStr: formatReadingTimePoint(first),
        toStr: formatReadingTimePoint(last),
      };
    }

    let latestTime = getReadingTime(history[history.length - 1]);
    for (let i = history.length - 2; i >= 0; i--) {
      const t = getReadingTime(history[i]);
      if (t > latestTime) latestTime = t;
    }

    const startTime = latestTime - durationMs;
    const filtered = history.filter((r) => getReadingTime(r) >= startTime);
    const finalReadings = filtered.length > 0 ? filtered : history;
    const isShowingAll = finalReadings.length === history.length && timeRange !== 'ALL';

    return {
      filteredReadings: finalReadings,
      rangeLabel: isShowingAll
        ? `${TIME_RANGE_CONFIGS[timeRange].fullLabel} (All available)`
        : TIME_RANGE_CONFIGS[timeRange].fullLabel,
      fromStr: formatReadingTimePoint(finalReadings[0]),
      toStr: formatReadingTimePoint(finalReadings[finalReadings.length - 1]),
    };
  }, [history, timeRange]);

  // 2. Per-sensor statistics & scaleGroup axis domains
  const { sensorStats, axisGroups, sensorToAxisId } = useMemo(() => {
    const statsMap = new Map<
      SensorKey,
      {
        min: number | null;
        max: number | null;
        avg: number | null;
        current: number | null;
        domain: [number, number];
      }
    >();

    const groupValues = new Map<string, { keys: SensorKey[]; vals: number[] }>();

    for (const key of selectedSensors) {
      const validValues: number[] = [];
      for (let i = 0; i < filteredReadings.length; i++) {
        const v = filteredReadings[i][key];
        if (v !== null && v !== undefined && Number.isFinite(v)) {
          validValues.push(v);
        }
      }

      if (validValues.length === 0) {
        const emptyDom = calculateSensorDomain(key, []);
        statsMap.set(key, {
          min: null,
          max: null,
          avg: null,
          current: null,
          domain: emptyDom,
        });
      } else {
        let min = validValues[0];
        let max = validValues[0];
        let sum = 0;
        for (let i = 0; i < validValues.length; i++) {
          const v = validValues[i];
          if (v < min) min = v;
          if (v > max) max = v;
          sum += v;
        }
        const dom = calculateSensorDomain(key, validValues);
        statsMap.set(key, {
          min,
          max,
          avg: sum / validValues.length,
          current: validValues[validValues.length - 1],
          domain: dom,
        });
      }

      const scaleGrp = SENSOR_CONFIG_MAP[key].scaleGroup;
      if (!groupValues.has(scaleGrp)) {
        groupValues.set(scaleGrp, { keys: [], vals: [] });
      }
      const g = groupValues.get(scaleGrp)!;
      g.keys.push(key);
      for (const v of validValues) g.vals.push(v);
    }

    const groups: AxisGroupInfo[] = [];
    const sToAxis = new Map<SensorKey, string>();

    for (const [scaleGrp, info] of groupValues.entries()) {
      const repKey = info.keys[0];
      const domain = calculateSensorDomain(repKey, info.vals);
      groups.push({
        axisId: scaleGrp,
        representativeKey: repKey,
        sensorKeys: info.keys,
        domain,
        color: SENSOR_CONFIG_MAP[repKey].chartColor,
      });
      for (const k of info.keys) {
        sToAxis.set(k, scaleGrp);
      }
    }

    return {
      sensorStats: statsMap,
      axisGroups: groups,
      sensorToAxisId: sToAxis,
    };
  }, [filteredReadings, selectedSensors]);

  // 3. Spike-preserving min-max downsampling & optional 0–100% normalization
  const chartData = useMemo(() => {
    const sampled = downsampleReadingsMinMax(filteredReadings, selectedSensors, 1200);
    const isNorm = selectedSensors.length > 1 && scaleMode === 'normalized';

    return sampled.map((r, idx) => {
      const row: Record<string, unknown> = {
        idx,
        time: formatAxisTime(r, timeRange),
        __raw: r,
      };
      for (const key of selectedSensors) {
        const rawVal = r[key];
        if (rawVal === null || rawVal === undefined || !Number.isFinite(rawVal)) {
          row[key] = null;
          continue;
        }
        if (!isNorm) {
          row[key] = rawVal;
        } else {
          const st = sensorStats.get(key);
          const dMin = st?.min ?? 0;
          const dMax = st?.max ?? 100;
          const span = dMax - dMin;
          row[key] = span <= 1e-9 ? 50 : Number((((rawVal - dMin) / span) * 100).toFixed(2));
        }
      }
      return row;
    });
  }, [filteredReadings, selectedSensors, timeRange, scaleMode, sensorStats]);

  // Ensure highlighted spike is visible by expanding to ALL if outside current range
  useEffect(() => {
    if (!highlightedSpikeId || history.length === 0) return;
    const target = spikeEvents.find((e) => e.id === highlightedSpikeId);
    if (!target) return;
    const latestMs = getReadingTime(history[history.length - 1]);
    const dur = TIME_RANGE_CONFIGS[timeRange].durationMs;
    if (dur !== null && target.peak_time_ms < latestMs - dur) {
      setTimeRange('ALL');
    }
  }, [highlightedSpikeId, spikeEvents, history, timeRange]);

  // Map spike events onto rendered chartData x-labels
  const spikeMarkers = useMemo(() => {
    if (chartData.length === 0 || spikeEvents.length === 0) return [];
    const firstRaw = chartData[0].__raw as SensorReading;
    const lastRaw = chartData[chartData.length - 1].__raw as SensorReading;
    const minMs = getReadingTime(firstRaw);
    const maxMs = getReadingTime(lastRaw);

    return spikeEvents
      .filter(
        (ev) =>
          ev.category !== 'Hardware Read Artifact' &&
          ev.peak_time_ms >= minMs &&
          ev.peak_time_ms <= maxMs,
      )
      .slice(0, 20)
      .map((ev) => {
        let bestLabel = String(chartData[0].time);
        let bestDiff = Infinity;
        for (const pt of chartData) {
          const r = pt.__raw as SensorReading;
          const diff = Math.abs(getReadingTime(r) - ev.peak_time_ms);
          if (diff < bestDiff) {
            bestDiff = diff;
            bestLabel = String(pt.time);
          }
        }
        return {
          id: ev.id,
          xLabel: bestLabel,
          severity: ev.severity,
          category: ev.category,
          isHighlighted: ev.id === highlightedSpikeId,
        };
      });
  }, [chartData, spikeEvents, highlightedSpikeId]);

  const isMulti = selectedSensors.length > 1;
  const isNormalized = isMulti && scaleMode === 'normalized';

  const removeChip = (key: SensorKey) => {
    if (selectedSensors.length <= 1) return;
    setSelectedSensors(selectedSensors.filter((k) => k !== key));
  };

  return (
    <section className="bg-white rounded-2xl border border-sage-200/40 shadow-soft p-5 sm:p-6 mb-8">
      {/* ── Header row: Title + Scale Mode + Multi-Select Dropdown ── */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="font-display text-xl font-semibold text-gray-800">
              Multi-Sensor Telemetry Overlay
            </h2>
            {isMulti && (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-sage-100 text-sage-800">
                <Layers className="w-3 h-3" /> {selectedSensors.length} active
              </span>
            )}
          </div>
          <p className="text-xs text-gray-400 font-light mt-0.5">
            {sourceSummary} · {history.length.toLocaleString()} total records · Min-max spike-preserving render
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {isMulti && (
            <div className="inline-flex p-0.5 bg-sage-50 border border-sage-200/60 rounded-xl text-xs">
              <button
                type="button"
                onClick={() => setScaleMode('autofit')}
                className={`px-2.5 py-1 rounded-lg font-medium transition-all ${
                  scaleMode === 'autofit'
                    ? 'bg-white text-sage-800 shadow-sm'
                    : 'text-gray-500 hover:text-gray-700'
                }`}
                title="Give each physical unit its own auto-scaled Y-axis"
              >
                Auto-Fit Axes
              </button>
              <button
                type="button"
                onClick={() => setScaleMode('normalized')}
                className={`px-2.5 py-1 rounded-lg font-medium transition-all ${
                  scaleMode === 'normalized'
                    ? 'bg-white text-sage-800 shadow-sm'
                    : 'text-gray-500 hover:text-gray-700'
                }`}
                title="Normalize all selected curves to 0–100% to compare shapes directly"
              >
                Normalized %
              </button>
            </div>
          )}

          <SensorMultiSelect
            selectedSensors={selectedSensors}
            onChange={setSelectedSensors}
            presentSensors={presentSensors}
          />
        </div>
      </div>

      {/* ── Selected Sensor Chips ─────────────────────────────── */}
      <div className="flex flex-wrap items-center gap-1.5 mb-4">
        {selectedSensors.map((key) => {
          const cfg = SENSOR_CONFIG_MAP[key];
          return (
            <span
              key={key}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border bg-white shadow-sm"
              style={{ borderColor: cfg.borderColor }}
            >
              <span
                className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                style={{ backgroundColor: cfg.chartColor }}
              />
              <span className="text-gray-700">{cfg.displayName}</span>
              <span className="text-[10px] text-gray-400">({cfg.unit})</span>
              {selectedSensors.length > 1 && (
                <button
                  type="button"
                  onClick={() => removeChip(key)}
                  className="ml-0.5 text-gray-400 hover:text-gray-700 transition-colors"
                  title={`Remove ${cfg.displayName}`}
                >
                  <X className="w-3 h-3" />
                </button>
              )}
            </span>
          );
        })}
      </div>

      {/* ── Time-Range Selector & Range Info ──────────────────── */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 mb-5 pb-4 border-b border-sage-100/60">
        <div className="inline-flex p-1 bg-sage-50/80 border border-sage-200/40 rounded-xl gap-1 overflow-x-auto">
          {TIME_RANGE_LIST.map((opt) => {
            const isActive = timeRange === opt.key;
            return (
              <button
                key={opt.key}
                onClick={() => setTimeRange(opt.key)}
                className={`px-3 py-1.5 text-xs rounded-lg transition-all duration-150 whitespace-nowrap active:scale-95 ${
                  isActive
                    ? 'bg-white text-sage-700 shadow-sm border border-sage-200/60 font-semibold'
                    : 'text-gray-500 hover:text-gray-800 hover:bg-white/50 font-medium'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-gray-500 font-light">
          <span>
            Showing: <strong className="font-medium text-gray-700">{rangeLabel}</strong>
          </span>
          <span className="text-gray-300">·</span>
          <span>
            Readings:{' '}
            <strong className="font-medium text-gray-700 tabular-nums">
              {filteredReadings.length.toLocaleString()}
            </strong>
          </span>
          {fromStr && toStr && (
            <>
              <span className="text-gray-300">·</span>
              <span>
                From: <strong className="font-medium text-gray-700 tabular-nums">{fromStr}</strong>
              </span>
              <span className="text-gray-300">→</span>
              <span>
                To: <strong className="font-medium text-gray-700 tabular-nums">{toStr}</strong>
              </span>
            </>
          )}
        </div>
      </div>

      {/* ── Single-Canvas ComposedChart ───────────────────────── */}
      <div className="h-80 sm:h-96">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
            <defs>
              {selectedSensors.map((k) => {
                const c = SENSOR_CONFIG_MAP[k];
                return (
                  <linearGradient key={k} id={`grad-${k}`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={c.chartColor} stopOpacity={0.22} />
                    <stop offset="95%" stopColor={c.chartColor} stopOpacity={0.02} />
                  </linearGradient>
                );
              })}
            </defs>

            <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
            {spikeMarkers.map((mk) => (
              <ReferenceLine
                key={mk.id}
                yAxisId={isNormalized ? 'norm' : axisGroups[0]?.axisId}
                x={mk.xLabel}
                stroke={
                  mk.severity === 'critical'
                    ? '#dc2626'
                    : mk.severity === 'warning'
                      ? '#d97706'
                      : '#0284c7'
                }
                strokeWidth={mk.isHighlighted ? 2.5 : 1.3}
                strokeDasharray={mk.isHighlighted ? undefined : '4 4'}
              />
            ))}
            <XAxis
              dataKey="time"
              tick={{ fontSize: 11, fill: '#999' }}
              tickLine={false}
              axisLine={{ stroke: '#eee' }}
              interval="preserveStartEnd"
            />

            {isNormalized ? (
              <YAxis
                yAxisId="norm"
                domain={[0, 100]}
                tick={{ fontSize: 11, fill: '#7A8F5C' }}
                tickLine={false}
                axisLine={{ stroke: '#eee' }}
                width={52}
                tickFormatter={(v: number) => `${Math.round(v)}%`}
              />
            ) : (
              axisGroups.map((grp, idx) => (
                <YAxis
                  key={grp.axisId}
                  yAxisId={grp.axisId}
                  orientation={idx === 1 ? 'right' : 'left'}
                  hide={idx > 1}
                  domain={grp.domain}
                  tick={{ fontSize: 11, fill: axisGroups.length > 1 ? grp.color : '#888' }}
                  tickLine={false}
                  axisLine={{ stroke: '#eee' }}
                  width={64}
                  tickFormatter={(v: number) => formatYAxisTick(grp.representativeKey, v)}
                />
              ))
            )}

            <Tooltip
              content={({ active, payload, label }) => {
                if (!active || !payload || payload.length === 0) return null;
                const rawReading = payload[0]?.payload?.__raw as SensorReading | undefined;
                return (
                  <div className="bg-white/95 backdrop-blur-sm border border-sage-200 rounded-xl shadow-lg px-3.5 py-2.5 text-xs space-y-1.5 min-w-[200px]">
                    <div className="font-semibold text-gray-700 border-b border-gray-100 pb-1">
                      Time: {label}
                    </div>
                    {selectedSensors.map((k) => {
                      const cfg = SENSOR_CONFIG_MAP[k];
                      const actualVal = rawReading ? rawReading[k] : null;
                      const formatted = formatSensorValue(k, actualVal, { includeUnit: true });
                      return (
                        <div key={k} className="flex items-center justify-between gap-4">
                          <span className="inline-flex items-center gap-1.5 text-gray-600">
                            <span
                              className="w-2.5 h-2.5 rounded-full"
                              style={{ backgroundColor: cfg.chartColor }}
                            />
                            {cfg.shortName}:
                          </span>
                          <span className="font-semibold text-gray-900 tabular-nums">
                            {formatted.text}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                );
              }}
            />

            {!isMulti ? (
              <Area
                type="monotone"
                yAxisId={sensorToAxisId.get(selectedSensors[0]) || axisGroups[0]?.axisId}
                dataKey={selectedSensors[0]}
                stroke={SENSOR_CONFIG_MAP[selectedSensors[0]].chartColor}
                strokeWidth={2.4}
                fill={`url(#grad-${selectedSensors[0]})`}
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
                activeDot={{
                  r: 5,
                  strokeWidth: 2,
                  stroke: '#fff',
                  fill: SENSOR_CONFIG_MAP[selectedSensors[0]].chartColor,
                }}
              />
            ) : (
              selectedSensors.map((k) => {
                const cfg = SENSOR_CONFIG_MAP[k];
                const axisId = isNormalized ? 'norm' : sensorToAxisId.get(k) || axisGroups[0]?.axisId;
                return (
                  <Line
                    key={k}
                    type="monotone"
                    yAxisId={axisId}
                    dataKey={k}
                    stroke={cfg.chartColor}
                    strokeWidth={2.2}
                    dot={false}
                    connectNulls={false}
                    isAnimationActive={false}
                    activeDot={{ r: 4.5, strokeWidth: 2, stroke: '#fff', fill: cfg.chartColor }}
                  />
                );
              })
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* ── Per-Sensor Summary Stats & Y-Axis Scales ──────────── */}
      <div className="mt-4 pt-3 border-t border-sage-100/60 space-y-2">
        {selectedSensors.map((key) => {
          const cfg = SENSOR_CONFIG_MAP[key];
          const st = sensorStats.get(key);
          if (!st || st.current === null) return null;

          const curStr = formatSensorValue(key, st.current, { includeUnit: true }).text;
          const minStr = formatSensorValue(key, st.min, { includeUnit: true }).text;
          const avgStr = formatSensorValue(key, st.avg, { includeUnit: true }).text;
          const maxStr = formatSensorValue(key, st.max, { includeUnit: true }).text;
          const domMinStr = formatSensorValue(key, st.domain[0], { includeUnit: false }).text;
          const domMaxStr = formatSensorValue(key, st.domain[1], { includeUnit: true }).text;

          return (
            <div
              key={key}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs bg-sage-50/40 rounded-xl px-3 py-2 border border-sage-100/60"
            >
              <div className="flex items-center gap-2 min-w-[155px]">
                <span
                  className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                  style={{ backgroundColor: cfg.chartColor }}
                />
                <span className="font-semibold text-gray-800">{cfg.displayName}</span>
              </div>

              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span>
                  <span className="text-gray-400">Current: </span>
                  <strong className="text-gray-800 tabular-nums">{curStr}</strong>
                </span>
                <span className="text-gray-300">|</span>
                <span>
                  <span className="text-gray-400">Min: </span>
                  <span className="font-medium text-gray-600 tabular-nums">{minStr}</span>
                </span>
                <span className="text-gray-300">|</span>
                <span>
                  <span className="text-gray-400">Avg: </span>
                  <span className="font-medium text-gray-600 tabular-nums">{avgStr}</span>
                </span>
                <span className="text-gray-300">|</span>
                <span>
                  <span className="text-gray-400">Max: </span>
                  <span className="font-medium text-gray-600 tabular-nums">{maxStr}</span>
                </span>
                <span className="text-gray-300">|</span>
                <span className="font-mono text-[11px] text-sage-700 bg-white px-2 py-0.5 rounded border border-sage-200/60 tabular-nums">
                  {isNormalized ? '0 – 100% (norm)' : `${domMinStr} – ${domMaxStr}`}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
