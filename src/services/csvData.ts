import {
  ALL_SENSOR_KEYS,
  SENSOR_CONFIGS,
  SENSOR_CONFIG_MAP,
  createEmptyReading,
  getPresentSensorKeys,
  type DataSourceType,
  type SensorKey,
  type SensorReading,
} from '../types';

export const BUNDLED_CSV_URL = '/session_006.csv';
export const BUNDLED_DATASET_ID = 'bundled-session-006';

const EPISODE_GAP_MS = 120_000; // >2 min gap marks a new episode

function normCol(name: string): string {
  return name.trim().toLowerCase().replace(/[^a-z0-9]/g, '');
}

/** Lookup table mapping normalized CSV column names -> SensorKey */
const ALIAS_TO_SENSOR_KEY: Map<string, SensorKey> = (() => {
  const map = new Map<string, SensorKey>();
  for (const cfg of SENSOR_CONFIGS) {
    map.set(normCol(cfg.csvColumn), cfg.key);
    map.set(normCol(cfg.key), cfg.key);
    for (const alias of cfg.csvAliases) {
      map.set(normCol(alias), cfg.key);
    }
  }
  return map;
})();

function parseCsvLine(line: string): string[] {
  const values: string[] = [];
  let current = '';
  let inQuotes = false;

  for (let i = 0; i < line.length; i += 1) {
    const char = line[i];
    if (char === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (char === ',' && !inQuotes) {
      values.push(current.trim());
      current = '';
    } else {
      current += char;
    }
  }
  values.push(current.trim());
  return values;
}

function numberOrNull(value: string | undefined): number | null {
  if (!value) return null;
  const upper = value.toUpperCase();
  if (upper === 'NA' || upper === 'NAN' || upper === 'NULL' || value === '—') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

interface HeaderMapping {
  sensorColumns: Array<{ colIndex: number; sensorKey: SensorKey }>;
  timeMsIndex: number | null;
  elapsedSecIndex: number | null;
  timestampIndex: number | null;
}

function mapCsvHeader(headerLine: string): { mapping: HeaderMapping } | { error: string } {
  const cells = parseCsvLine(headerLine);
  const sensorColumns: Array<{ colIndex: number; sensorKey: SensorKey }> = [];
  let timeMsIndex: number | null = null;
  let elapsedSecIndex: number | null = null;
  let timestampIndex: number | null = null;

  const usedKeys = new Set<SensorKey>();

  cells.forEach((rawName, idx) => {
    const norm = normCol(rawName);
    if (!norm) return;

    if (norm === 'timems' || norm === 'millis' || norm === 'elapsedms') {
      timeMsIndex = idx;
      return;
    }
    if (norm === 'elapseds' || norm === 'elapsedsec' || norm === 'times' || norm === 'timesec' || norm === 'seconds') {
      elapsedSecIndex = idx;
      return;
    }
    if (norm === 'timestamp' || norm === 'createdat' || norm === 'datetime' || norm === 'isotime') {
      timestampIndex = idx;
      return;
    }

    const mappedKey = ALIAS_TO_SENSOR_KEY.get(norm);
    if (mappedKey && !usedKeys.has(mappedKey)) {
      usedKeys.add(mappedKey);
      sensorColumns.push({ colIndex: idx, sensorKey: mappedKey });
    }
  });

  if (sensorColumns.length === 0) {
    return {
      error:
        'No recognized sensor columns found in CSV header. Expected BME688, SCD30, Soil, DS18B20, BH1750, MQ-2, or DHT22/SGP30 columns.',
    };
  }

  return {
    mapping: {
      sensorColumns,
      timeMsIndex,
      elapsedSecIndex,
      timestampIndex,
    },
  };
}

/**
 * Parse lines of CSV into reboot-safe, chronologically monotonic SensorReading rows.
 */
function parseMappedLines(
  dataLines: string[],
  mapping: HeaderMapping,
  options?: {
    experimentStartTime?: Date;
    source?: DataSourceType;
    datasetId?: string;
  },
): { readings: SensorReading[]; errors: string[] } {
  const errors: string[] = [];
  const readings: SensorReading[] = [];
  const source = options?.source ?? 'csv';
  const datasetId = options?.datasetId;
  const startOriginMs = options?.experimentStartTime?.getTime();

  let cumulativeRebootOffsetMs = 0;
  let prevRawTimeMs: number | null = null;
  let episodeId = 0;

  for (let i = 0; i < dataLines.length; i += 1) {
    try {
      const cells = parseCsvLine(dataLines[i]);

      let rawTimeMs: number | null = null;
      if (mapping.timeMsIndex !== null) {
        rawTimeMs = numberOrNull(cells[mapping.timeMsIndex]);
      } else if (mapping.elapsedSecIndex !== null) {
        const sec = numberOrNull(cells[mapping.elapsedSecIndex]);
        rawTimeMs = sec !== null ? Math.round(sec * 1000) : null;
      }

      let explicitIso: string | null = null;
      if (mapping.timestampIndex !== null) {
        const rawTs = cells[mapping.timestampIndex];
        if (rawTs) {
          const parsedDate = new Date(rawTs);
          if (!Number.isNaN(parsedDate.getTime()) && parsedDate.getFullYear() > 2000) {
            explicitIso = parsedDate.toISOString();
            if (rawTimeMs === null) {
              rawTimeMs = parsedDate.getTime();
            }
          }
        }
      }

      if (rawTimeMs === null) {
        rawTimeMs = i * 10_000;
      }

      // Detect ESP32 reboot counter rollback or >2 min capture break
      if (prevRawTimeMs !== null) {
        if (rawTimeMs < prevRawTimeMs) {
          cumulativeRebootOffsetMs += prevRawTimeMs + 10_000;
          episodeId += 1;
        } else if (rawTimeMs - prevRawTimeMs > EPISODE_GAP_MS) {
          episodeId += 1;
        }
      }
      prevRawTimeMs = rawTimeMs;

      const monotonicMs = rawTimeMs + cumulativeRebootOffsetMs;

      let timestamp: string;
      if (explicitIso) {
        timestamp = explicitIso;
      } else if (startOriginMs !== undefined && !Number.isNaN(startOriginMs)) {
        timestamp = new Date(startOriginMs + monotonicMs).toISOString();
      } else {
        // Epoch + monotonicMs preserves monotonic ordering across ESP32 reboots
        timestamp = new Date(monotonicMs).toISOString();
      }

      const reading = createEmptyReading(timestamp, rawTimeMs, source, datasetId);
      reading.monotonicMs = monotonicMs;
      reading.episodeId = episodeId;

      let hasAnyValue = false;
      for (const { colIndex, sensorKey } of mapping.sensorColumns) {
        const val = numberOrNull(cells[colIndex]);
        if (val !== null) {
          reading[sensorKey] = val;
          hasAnyValue = true;
        }
      }

      if (hasAnyValue) {
        readings.push(reading);
      }
    } catch {
      errors.push(`Row ${i + 2}: failed to parse — skipped.`);
    }
  }

  return { readings, errors };
}

/** Fetch the bundled historical CSV (session_006.csv) from public/. */
export async function fetchCsvHistory(): Promise<SensorReading[]> {
  const response = await fetch(BUNDLED_CSV_URL, { cache: 'no-store' });
  if (!response.ok) {
    throw new Error(`Could not load bundled baseline CSV (${response.status}).`);
  }

  const text = await response.text();
  const lines = text.split(/\r?\n/).filter((line) => line.trim().length > 0);
  if (lines.length < 2) {
    throw new Error('The bundled CSV contains no sensor readings.');
  }

  const mapped = mapCsvHeader(lines[0]);
  if ('error' in mapped) {
    throw new Error(mapped.error);
  }

  const { readings } = parseMappedLines(lines.slice(1), mapped.mapping, {
    source: 'bundled',
    datasetId: BUNDLED_DATASET_ID,
  });
  return readings;
}

/** Parse CSV text from a user-uploaded file. */
export function parseCsvText(
  text: string,
  options?: { experimentStartTime?: Date; datasetId?: string },
): { readings: SensorReading[]; errors: string[] } {
  const lines = text.split(/\r?\n/).filter((line) => line.trim().length > 0);
  if (lines.length < 2) {
    return { readings: [], errors: ['CSV file is empty or contains only a header row.'] };
  }

  const mapped = mapCsvHeader(lines[0]);
  if ('error' in mapped) {
    return { readings: [], errors: [mapped.error] };
  }

  return parseMappedLines(lines.slice(1), mapped.mapping, {
    experimentStartTime: options?.experimentStartTime,
    source: 'csv',
    datasetId: options?.datasetId,
  });
}

export function validateCsvHeader(headerLine: string): string | null {
  const mapped = mapCsvHeader(headerLine);
  return 'error' in mapped ? mapped.error : null;
}

/** Reconstruct clean CSV string for any reading array (preserving all active sensor columns). */
export function readingsToCsvString(readings: SensorReading[]): string {
  const present = getPresentSensorKeys(readings);
  const exportKeys: SensorKey[] =
    present.size > 0 ? ALL_SENSOR_KEYS.filter((k) => present.has(k)) : ALL_SENSOR_KEYS.slice(0, 10);

  const header = [
    'Elapsed_s',
    'Time_ms',
    'Timestamp',
    ...exportKeys.map((k) => SENSOR_CONFIG_MAP[k].csvColumn),
  ].join(',');

  const rows = readings.map((r) => {
    const ms = r.monotonicMs ?? r.timeMs ?? 0;
    const elapsedS = Math.round(ms / 1000);
    const vals = exportKeys.map((k) => {
      const v = r[k];
      return v !== null && v !== undefined && Number.isFinite(v) ? String(v) : '';
    });
    return [elapsedS, r.timeMs ?? ms, r.timestamp || '', ...vals].join(',');
  });

  return [header, ...rows].join('\n');
}

export function downloadReadingsCsv(readings: SensorReading[], filenamePrefix = 'plantsense_export'): void {
  const csvContent = readingsToCsvString(readings);
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  const safePrefix = filenamePrefix.replace(/[^a-zA-Z0-9_-]/g, '_');
  link.download = `${safePrefix}_${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
