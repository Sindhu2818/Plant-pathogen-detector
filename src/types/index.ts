import {
  ALL_SENSOR_KEYS,
  SENSOR_CONFIGS,
  SENSOR_CONFIG_MAP,
  SENSOR_GROUPS,
  CHART_SENSOR_PRESETS,
  formatSensorValue,
  type SensorConfig,
  type SensorGroupInfo,
  type SensorGroupKey,
  type SensorKey,
  type ChartSensorPreset,
} from './sensors';

export {
  ALL_SENSOR_KEYS,
  SENSOR_CONFIGS,
  SENSOR_CONFIG_MAP,
  SENSOR_GROUPS,
  CHART_SENSOR_PRESETS,
  formatSensorValue,
  type SensorConfig,
  type SensorGroupInfo,
  type SensorGroupKey,
  type SensorKey,
  type ChartSensorPreset,
};

export type DataSourceType = 'thingspeak' | 'thingsboard' | 'csv' | 'bundled' | 'demo';

export interface SensorReading extends Record<SensorKey, number | null> {
  timestamp: string;
  timeMs: number | null;
  /** Monotonic timeline ms adjusted across ESP32 reboots for gap-free sorting/charting. */
  monotonicMs?: number | null;
  /** Episode counter incremented when ESP32 millis()/Elapsed_s resets or jumps. */
  episodeId?: number;
  source?: DataSourceType;
  datasetId?: string;
}

/** Create an empty reading initialized with nulls for all 27 sensor keys. */
export function createEmptyReading(
  timestamp: string,
  timeMs: number | null,
  source?: DataSourceType,
  datasetId?: string,
): SensorReading {
  const base: Partial<SensorReading> = {
    timestamp,
    timeMs,
    monotonicMs: timeMs,
    source,
    datasetId,
  };
  for (const key of ALL_SENSOR_KEYS) {
    base[key] = null;
  }
  return base as SensorReading;
}

/** Metadata for one imported / stored dataset. */
export interface DatasetInfo {
  id: string;
  name: string;
  source: DataSourceType;
  readingCount: number;
  firstTimeMs: number | null;
  lastTimeMs: number | null;
  startTime: string;
  endTime: string;
  createdAt: string;
  importedAt: string;
  experimentStartTime?: string;
  presentSensors?: SensorKey[];
}

/** Dashboard connection state with ThingSpeak channels. */
export type ConnectionState = 'live' | 'partial' | 'offline' | 'no-data';

export interface ThingSpeakChannelConfig {
  id: string;
  label: string;
  channelId: string;
  readApiKey?: string;
  enabled: boolean;
  fields: Partial<Record<1 | 2 | 3 | 4 | 5 | 6 | 7 | 8, SensorKey>>;
}

export interface ThingSpeakStatusSummary {
  configuredCount: number;
  onlineCount: number;
  channels: Array<{
    id: string;
    label: string;
    channelId: string;
    online: boolean;
    lastEntryAt: string | null;
    error: string | null;
  }>;
}

/** Progress information during CSV import. */
export interface ImportProgress {
  phase: 'reading' | 'parsing' | 'checking' | 'importing' | 'ml-ingest' | 'complete' | 'error';
  current: number;
  total: number;
  message: string;
}

/** Options for CSV import. */
export interface ImportOptions {
  experimentStartTime?: Date;
  datasetName?: string;
  forceImport?: boolean;
  /** When true, also send CSV to the Python ML pipeline (/api/ml/ingest) and retrain. */
  ingestToMl?: boolean;
}

export type TimeRangeKey = '1H' | '3H' | '6H' | '12H' | '24H' | '3D' | 'ALL';

/** Extract numeric ordering time in ms from reading (using calendar timestamp or monotonicMs/timeMs). */
export function getReadingTime(r: SensorReading): number {
  if (r.timestamp) {
    const d = new Date(r.timestamp);
    const t = d.getTime();
    if (!Number.isNaN(t) && d.getFullYear() > 2000) return t;
  }
  return r.monotonicMs ?? r.timeMs ?? 0;
}

/** Determine which SensorKeys have at least one finite non-null reading in a list. */
export function getPresentSensorKeys(readings: SensorReading[]): Set<SensorKey> {
  const present = new Set<SensorKey>();
  for (const r of readings) {
    for (const key of ALL_SENSOR_KEYS) {
      const v = r[key];
      if (v !== null && v !== undefined && Number.isFinite(v)) {
        present.add(key);
      }
    }
    if (present.size === ALL_SENSOR_KEYS.length) break;
  }
  return present;
}
