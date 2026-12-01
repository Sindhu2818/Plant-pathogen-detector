import {
  createEmptyReading,
  type SensorKey,
  type SensorReading,
  type ThingSpeakChannelConfig,
  type ThingSpeakStatusSummary,
} from '../types';

const TS_BASE_URL = (import.meta.env.VITE_THINGSPEAK_BASE_URL || 'https://api.thingspeak.com').replace(/\/$/, '');
const DEFAULT_RESULTS = Number(import.meta.env.VITE_THINGSPEAK_RESULTS || 250);
const MERGE_WINDOW_MS = Number(import.meta.env.VITE_THINGSPEAK_MERGE_WINDOW_MS || 8_000);
const STORAGE_KEY = 'plantsense_thingspeak_channels_v1';

interface RawThingSpeakFeed {
  created_at: string;
  entry_id: number;
  field1?: string | null;
  field2?: string | null;
  field3?: string | null;
  field4?: string | null;
  field5?: string | null;
  field6?: string | null;
  field7?: string | null;
  field8?: string | null;
}

interface RawThingSpeakResponse {
  channel?: {
    id: number;
    name?: string;
    updated_at?: string;
  };
  feeds?: RawThingSpeakFeed[];
}

export function getDefaultChannelConfigs(): ThingSpeakChannelConfig[] {
  return [
    {
      id: 'ch1',
      label: 'Channel 1 · Climate, SCD30 & Light',
      channelId: String(import.meta.env.VITE_THINGSPEAK_CH1_ID || '').trim(),
      readApiKey: String(import.meta.env.VITE_THINGSPEAK_CH1_READ_KEY || '').trim(),
      enabled: true,
      fields: {
        1: 'scd30Co2',
        2: 'scd30Temperature',
        3: 'scd30Humidity',
        4: 'bmeTemp',
        5: 'bmeHumidity',
        6: 'pressure',
        7: 'ds18b20Temperature',
        8: 'ambientLight',
      },
    },
    {
      id: 'ch2',
      label: 'Channel 2 · BME688 Heater R0–R7',
      channelId: String(import.meta.env.VITE_THINGSPEAK_CH2_ID || '').trim(),
      readApiKey: String(import.meta.env.VITE_THINGSPEAK_CH2_READ_KEY || '').trim(),
      enabled: true,
      fields: {
        1: 'r0_320c',
        2: 'r1_100c',
        3: 'r2_100c',
        4: 'r3_100c',
        5: 'r4_200c',
        6: 'r5_200c',
        7: 'r6_200c',
        8: 'r7_320c',
      },
    },
    {
      id: 'ch3',
      label: 'Channel 3 · BME688 R8–R9, Soil & MQ-2',
      channelId: String(import.meta.env.VITE_THINGSPEAK_CH3_ID || '').trim(),
      readApiKey: String(import.meta.env.VITE_THINGSPEAK_CH3_READ_KEY || '').trim(),
      enabled: true,
      fields: {
        1: 'r8_320c',
        2: 'r9_320c',
        3: 'soilMoisture',
        4: 'soilRaw',
        5: 'mq2Gas',
        6: 'mq2Voltage',
        7: 'mq2Warm',
      },
    },
    {
      id: 'ch4',
      label: 'Channel 4 · Extra / Datasheet Sensors (Optional)',
      channelId: String(import.meta.env.VITE_THINGSPEAK_CH4_ID || '').trim(),
      readApiKey: String(import.meta.env.VITE_THINGSPEAK_CH4_READ_KEY || '').trim(),
      enabled: true,
      fields: {
        1: 'temperature',
        2: 'humidity',
        3: 'tvoc',
        4: 'co2',
      },
    },
  ];
}

export function loadThingSpeakConfigs(): ThingSpeakChannelConfig[] {
  const defaults = getDefaultChannelConfigs();
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return defaults;
    const saved = JSON.parse(raw) as ThingSpeakChannelConfig[];
    if (!Array.isArray(saved) || saved.length === 0) return defaults;
    return saved;
  } catch {
    return defaults;
  }
}

export function saveThingSpeakConfigs(configs: ThingSpeakChannelConfig[]): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(configs));
  } catch (err) {
    console.error('Could not save ThingSpeak channel settings:', err);
  }
}

export function resetThingSpeakConfigs(): ThingSpeakChannelConfig[] {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
  return getDefaultChannelConfigs();
}

function parseNum(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null;
  const trimmed = String(value).trim();
  if (!trimmed || trimmed.toUpperCase() === 'NA' || trimmed.toUpperCase() === 'NAN') return null;
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : null;
}

interface ParsedChannelFeed {
  channelKey: string;
  tsMs: number;
  isoTimestamp: string;
  values: Partial<Record<SensorKey, number | null>>;
}

async function fetchSingleChannel(
  cfg: ThingSpeakChannelConfig,
  results: number,
): Promise<{
  id: string;
  label: string;
  channelId: string;
  online: boolean;
  lastEntryAt: string | null;
  error: string | null;
  entries: ParsedChannelFeed[];
}> {
  const cleanChannelId = cfg.channelId.trim();
  if (!cfg.enabled || !cleanChannelId) {
    return {
      id: cfg.id,
      label: cfg.label,
      channelId: cleanChannelId,
      online: false,
      lastEntryAt: null,
      error: null,
      entries: [],
    };
  }

  const url = new URL(`${TS_BASE_URL}/channels/${encodeURIComponent(cleanChannelId)}/feeds.json`);
  url.searchParams.set('results', String(results));
  if (cfg.readApiKey && cfg.readApiKey.trim().length > 0) {
    url.searchParams.set('api_key', cfg.readApiKey.trim());
  }

  try {
    const response = await fetch(url.toString(), {
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) {
      return {
        id: cfg.id,
        label: cfg.label,
        channelId: cleanChannelId,
        online: false,
        lastEntryAt: null,
        error: `ThingSpeak HTTP ${response.status} on channel ${cleanChannelId}`,
        entries: [],
      };
    }

    const body = (await response.json()) as RawThingSpeakResponse;
    const feeds = body.feeds ?? [];
    const entries: ParsedChannelFeed[] = [];

    for (const feed of feeds) {
      const tsMs = new Date(feed.created_at).getTime();
      if (Number.isNaN(tsMs)) continue;

      const values: Partial<Record<SensorKey, number | null>> = {};
      let hasAnyValue = false;

      ([1, 2, 3, 4, 5, 6, 7, 8] as const).forEach((fieldNum) => {
        const sensorKey = cfg.fields[fieldNum];
        if (!sensorKey) return;
        const rawVal = feed[`field${fieldNum}`];
        const parsed = parseNum(rawVal);
        if (parsed !== null) {
          values[sensorKey] = parsed;
          hasAnyValue = true;
        }
      });

      if (hasAnyValue) {
        entries.push({
          channelKey: cfg.id,
          tsMs,
          isoTimestamp: new Date(tsMs).toISOString(),
          values,
        });
      }
    }

    const lastEntryAt = entries.length > 0 ? entries[entries.length - 1].isoTimestamp : null;
    return {
      id: cfg.id,
      label: cfg.label,
      channelId: cleanChannelId,
      online: true,
      lastEntryAt,
      error: null,
      entries,
    };
  } catch (err) {
    return {
      id: cfg.id,
      label: cfg.label,
      channelId: cleanChannelId,
      online: false,
      lastEntryAt: null,
      error: err instanceof Error ? err.message : `Channel ${cleanChannelId} unreachable`,
      entries: [],
    };
  }
}

/**
 * Merge feeds from multiple ThingSpeak channels into unified chronological readings.
 * Entries from different channels within `MERGE_WINDOW_MS` are combined into one row.
 */
function mergeChannelEntries(allEntries: ParsedChannelFeed[]): SensorReading[] {
  if (allEntries.length === 0) return [];

  const sorted = [...allEntries].sort((a, b) => a.tsMs - b.tsMs);
  const merged: Array<{
    anchorMs: number;
    usedChannels: Set<string>;
    reading: SensorReading;
  }> = [];

  for (const item of sorted) {
    // Look backwards for a recent bucket that hasn't already consumed this channel
    let targetBucket: (typeof merged)[number] | null = null;
    for (let i = merged.length - 1; i >= 0; i--) {
      const bucket = merged[i];
      if (item.tsMs - bucket.anchorMs > MERGE_WINDOW_MS) {
        break;
      }
      if (!bucket.usedChannels.has(item.channelKey)) {
        targetBucket = bucket;
        break;
      }
    }

    if (!targetBucket) {
      const reading = createEmptyReading(item.isoTimestamp, item.tsMs, 'thingspeak');
      Object.assign(reading, item.values);
      merged.push({
        anchorMs: item.tsMs,
        usedChannels: new Set([item.channelKey]),
        reading,
      });
    } else {
      targetBucket.usedChannels.add(item.channelKey);
      for (const [k, v] of Object.entries(item.values)) {
        if (v !== null && v !== undefined) {
          targetBucket.reading[k as SensorKey] = v;
        }
      }
    }
  }

  // Normalize elapsed timeMs relative to first sample while keeping monotonicMs/timestamp exact
  const originMs = merged[0].anchorMs;
  return merged.map((b) => ({
    ...b.reading,
    timeMs: Math.max(0, b.anchorMs - originMs),
    monotonicMs: b.anchorMs,
  }));
}

export interface MultiThingSpeakFetchResult {
  latest: SensorReading | null;
  history: SensorReading[];
  status: ThingSpeakStatusSummary;
}

export async function fetchThingSpeakMultiChannel(
  results = DEFAULT_RESULTS,
): Promise<MultiThingSpeakFetchResult> {
  const configs = loadThingSpeakConfigs();
  const activeConfigs = configs.filter((c) => c.enabled && c.channelId.trim().length > 0);

  if (activeConfigs.length === 0) {
    return {
      latest: null,
      history: [],
      status: {
        configuredCount: 0,
        onlineCount: 0,
        channels: configs.map((c) => ({
          id: c.id,
          label: c.label,
          channelId: c.channelId,
          online: false,
          lastEntryAt: null,
          error: null,
        })),
      },
    };
  }

  const fetched = await Promise.all(configs.map((c) => fetchSingleChannel(c, results)));
  const allEntries = fetched.flatMap((f) => f.entries);
  const history = mergeChannelEntries(allEntries);
  const latest = history.length > 0 ? history[history.length - 1] : null;
  const onlineCount = fetched.filter((f) => f.channelId && f.online).length;

  return {
    latest,
    history,
    status: {
      configuredCount: activeConfigs.length,
      onlineCount,
      channels: fetched.map((f) => ({
        id: f.id,
        label: f.label,
        channelId: f.channelId,
        online: f.online,
        lastEntryAt: f.lastEntryAt,
        error: f.error,
      })),
    },
  };
}
