import {
  SENSOR_CONFIG_MAP,
  type SensorKey,
  type SensorReading,
  type TimeRangeKey,
} from '../types';

export type { TimeRangeKey };

export interface TimeRangeConfig {
  key: TimeRangeKey;
  label: string;
  fullLabel: string;
  durationMs: number | null;
}

export const TIME_RANGE_CONFIGS: Record<TimeRangeKey, TimeRangeConfig> = {
  '1H': { key: '1H', label: '1H', fullLabel: 'Last 1 Hour', durationMs: 1 * 60 * 60 * 1000 },
  '3H': { key: '3H', label: '3H', fullLabel: 'Last 3 Hours', durationMs: 3 * 60 * 60 * 1000 },
  '6H': { key: '6H', label: '6H', fullLabel: 'Last 6 Hours', durationMs: 6 * 60 * 60 * 1000 },
  '12H': { key: '12H', label: '12H', fullLabel: 'Last 12 Hours', durationMs: 12 * 60 * 60 * 1000 },
  '24H': { key: '24H', label: '24H', fullLabel: 'Last 24 Hours', durationMs: 24 * 60 * 60 * 1000 },
  '3D': { key: '3D', label: '3D', fullLabel: 'Last 3 Days', durationMs: 3 * 24 * 60 * 60 * 1000 },
  'ALL': { key: 'ALL', label: 'ALL', fullLabel: 'All Data', durationMs: null },
};

export const TIME_RANGE_LIST: TimeRangeConfig[] = Object.values(TIME_RANGE_CONFIGS);

function roundBound(val: number, sensorKey: SensorKey, direction: 'floor' | 'ceil'): number {
  const cfg = SENSOR_CONFIG_MAP[sensorKey];
  if (cfg.format === 'flag') {
    return direction === 'floor' ? 0 : 1;
  }
  if (cfg.decimals >= 3) {
    const mult = 1000;
    const r = direction === 'floor' ? Math.floor(val * mult) : Math.ceil(val * mult);
    return Number((r / mult).toFixed(3));
  }
  if (Math.abs(val) >= 1000) {
    return direction === 'floor' ? Math.floor(val) : Math.ceil(val);
  }
  if (Math.abs(val) >= 100 && cfg.decimals === 0) {
    return direction === 'floor' ? Math.floor(val) : Math.ceil(val);
  }
  const mult = cfg.decimals === 2 ? 100 : 10;
  const r = direction === 'floor' ? Math.floor(val * mult) : Math.ceil(val * mult);
  return Number((r / mult).toFixed(cfg.decimals === 2 ? 2 : 1));
}

/**
 * Dynamically calculate the Y-axis domain for one sensor or a shared scaleGroup.
 */
export function calculateSensorDomain(
  sensorKey: SensorKey,
  values: number[],
): [number, number] {
  const cfg = SENSOR_CONFIG_MAP[sensorKey];

  if (cfg.format === 'flag') {
    return [-0.1, 1.1];
  }

  if (values.length === 0) {
    if (cfg.isPercentage) return [0, 100];
    if (sensorKey === 'mq2Voltage') return [0, 1];
    return [0, 100];
  }

  let min = values[0];
  let max = values[0];
  for (let i = 1; i < values.length; i++) {
    const v = values[i];
    if (v < min) min = v;
    if (v > max) max = v;
  }

  const isPercentage = Boolean(cfg.isPercentage);
  const isNonNegative = Boolean(cfg.isNonNegative || cfg.isPercentage);

  let yMin: number;
  let yMax: number;
  const range = max - min;

  if (range <= 1e-9) {
    if (Math.abs(min) < 1e-6) {
      if (sensorKey === 'mq2Voltage') {
        yMin = 0;
        yMax = 0.1;
      } else if (isPercentage) {
        yMin = 0;
        yMax = 10;
      } else {
        yMin = isNonNegative ? 0 : -1;
        yMax = 1;
      }
    } else {
      const pad = Math.max(Math.abs(min) * 0.08, cfg.decimals >= 3 ? 0.02 : 0.5);
      yMin = min - pad;
      yMax = max + pad;
    }
  } else {
    const padding = range * 0.08;
    yMin = min - padding;
    yMax = max + padding;
  }

  if (isPercentage) {
    if (min >= 0) yMin = Math.max(0, yMin);
    if (max <= 100) yMax = Math.min(100, yMax);
    if (yMin >= yMax) {
      if (yMax >= 100) yMin = Math.max(0, yMax - 10);
      else yMax = Math.min(100, yMin + 10);
    }
  } else if (isNonNegative && min >= 0) {
    if (yMin < 0) yMin = 0;
  }

  const cleanYMin = roundBound(yMin, sensorKey, 'floor');
  let cleanYMax = roundBound(yMax, sensorKey, 'ceil');

  if (cleanYMax <= cleanYMin) {
    cleanYMax = cleanYMin + (cfg.decimals >= 3 ? 0.01 : 1);
  }

  return [cleanYMin, cleanYMax];
}

/** Compact Y-axis tick formatter supporting MΩ / kΩ for BME688 gas channels. */
export function formatYAxisTick(sensorKey: SensorKey, v: number): string {
  if (v == null || !Number.isFinite(v)) return '';
  const cfg = SENSOR_CONFIG_MAP[sensorKey];
  if (cfg.format === 'flag') {
    if (v === 0 || v === 1) return String(v);
    return '';
  }
  if (cfg.format === 'resistance') {
    const abs = Math.abs(v);
    if (abs >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
    if (abs >= 1_000) return `${(v / 1_000).toFixed(0)}k`;
    return String(Math.round(v));
  }
  if (cfg.decimals >= 3) return v.toFixed(3);
  if (Math.abs(v) < 10) return v.toFixed(1);
  if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString();
  return Number(v.toFixed(1)).toString();
}

/**
 * Min-max envelope-preserving downsampling across all active sensors.
 * Guarantees sharp transient peaks/dips are preserved on 20,000+ row datasets.
 */
export function downsampleReadingsMinMax(
  readings: SensorReading[],
  sensorKeys: SensorKey[],
  maxPoints = 1200,
): SensorReading[] {
  const n = readings.length;
  if (n <= maxPoints) return readings;

  // Each bucket contributes roughly 2–3 indices, so size buckets accordingly
  const bucketCount = Math.max(2, Math.floor(maxPoints / Math.max(2, Math.min(4, sensorKeys.length + 1))));
  const bucketSize = n / bucketCount;
  const selectedIndices = new Set<number>([0, n - 1]);

  for (let b = 0; b < bucketCount; b++) {
    const start = Math.floor(b * bucketSize);
    const end = Math.min(n, Math.floor((b + 1) * bucketSize));
    if (start >= end) continue;

    selectedIndices.add(start);

    for (const key of sensorKeys) {
      let minIdx = -1;
      let maxIdx = -1;
      let minVal = Infinity;
      let maxVal = -Infinity;

      for (let i = start; i < end; i++) {
        const val = readings[i][key];
        if (val !== null && val !== undefined && Number.isFinite(val)) {
          if (val < minVal) {
            minVal = val;
            minIdx = i;
          }
          if (val > maxVal) {
            maxVal = val;
            maxIdx = i;
          }
        }
      }
      if (minIdx !== -1) selectedIndices.add(minIdx);
      if (maxIdx !== -1) selectedIndices.add(maxIdx);
    }
  }

  return [...selectedIndices].sort((a, b) => a - b).map((idx) => readings[idx]);
}

export function formatElapsed(ms: number | null | undefined): string {
  if (ms == null) return '';
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const days = Math.floor(totalSeconds / 86400);
  const hours = Math.floor((totalSeconds % 86400) / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (days) return `${days}d ${hours}h ${minutes}m`;
  if (hours) return `${hours}h ${minutes}m`;
  return `${minutes}m ${String(seconds).padStart(2, '0')}s`;
}

export function formatReadingTimePoint(r: SensorReading): string {
  const d = new Date(r.timestamp);
  const isRealDate = !Number.isNaN(d.getTime()) && d.getFullYear() > 2000;
  if (isRealDate) {
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
  return formatElapsed(r.monotonicMs ?? r.timeMs);
}

export function formatAxisTime(r: SensorReading, timeRange: TimeRangeKey): string {
  const d = new Date(r.timestamp);
  const isRealDate = !Number.isNaN(d.getTime()) && d.getFullYear() > 2000;

  if (isRealDate) {
    if (timeRange === '1H') {
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    }
    if (timeRange === '3H' || timeRange === '6H' || timeRange === '12H' || timeRange === '24H') {
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }
    return `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
  }

  const ms = r.monotonicMs ?? r.timeMs ?? 0;
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const days = Math.floor(totalSeconds / 86400);
  const hours = Math.floor((totalSeconds % 86400) / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;

  if (timeRange === '1H') {
    if (days) return `${days}d ${hours}h ${minutes}m`;
    if (hours) return `${hours}h ${minutes}m ${seconds}s`;
    return `${minutes}m ${String(seconds).padStart(2, '0')}s`;
  }
  if (timeRange === '3H' || timeRange === '6H' || timeRange === '12H') {
    if (days) return `${days}d ${hours}h ${minutes}m`;
    if (hours) return `${hours}h ${minutes}m`;
    return `${minutes}m ${String(seconds).padStart(2, '0')}s`;
  }
  if (days) return `${days}d ${hours}h`;
  if (hours) return `${hours}h ${minutes}m`;
  return `${minutes}m ${String(seconds).padStart(2, '0')}s`;
}
