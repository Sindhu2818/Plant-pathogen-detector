import {
  SENSOR_CONFIG_MAP,
  formatSensorValue,
  getReadingTime,
  type SensorKey,
  type SensorReading,
} from '../types';

export interface SpikeAffectedSensor {
  col?: string;
  sensorKey: SensorKey | string;
  label: string;
  unit: string;
  baseline: number;
  peak: number;
  baseline_fmt: string;
  peak_fmt: string;
  z_score: number;
}

export interface SpikeEnvironmentalContext {
  temp_c: number | null;
  humidity_pct: number | null;
  vpd_kpa: number | null;
  co2_ppm: number | null;
  lux: number | null;
  soil_pct: number | null;
  summary: string;
}

export interface ConditionTimelinePhase {
  id: string;
  condition: string;
  label: string;
  severity: 'healthy' | 'info' | 'warning' | 'critical';
  start_index: number;
  end_index: number;
  start_time_ms: number;
  end_time_ms: number;
  duration_s: number;
  confidence: number;
  summary: string;
  metrics_snapshot: string;
}

export interface EnvironmentalFactorAssessment {
  parameter: string;
  status: 'normal' | 'warning' | 'critical';
  value_range: string;
  assessment: string;
}

export interface DatasetAssessment {
  overall_status: 'healthy' | 'warning' | 'critical';
  primary_diagnosis: string;
  confidence: number;
  onset_time_ms: number | null;
  onset_condition: string | null;
  condition_timeline: ConditionTimelinePhase[];
  environmental_factors: EnvironmentalFactorAssessment[];
  if_anomaly_pct: number;
}

export interface SpikeEvent {
  id: string;
  start_index: number;
  peak_index: number;
  end_index: number;
  start_time_ms: number;
  peak_time_ms: number;
  end_time_ms: number;
  duration_s: number;
  if_score?: number;
  severity: 'critical' | 'warning' | 'info';
  category: string;
  predicted_condition?: string | null;
  condition_confidence?: number;
  headline: string;
  reason: string;
  recommended_action?: string;
  environmental_context?: SpikeEnvironmentalContext;
  affected_sensors: SpikeAffectedSensor[];
}

export interface DatasetSpikeAnalysis {
  status: string;
  total_rows: number;
  glitch_rows_masked?: number;
  condition_model_active?: boolean;
  condition_classes?: string[];
  dataset_assessment?: DatasetAssessment;
  events: SpikeEvent[];
  sourceEngine?: 'ml-backend' | 'browser-fallback';
}

const CLIENT_WATCH_KEYS: Array<{ key: SensorKey; minJump: number }> = [
  { key: 'scd30Co2', minJump: 80 },
  { key: 'scd30Temperature', minJump: 1.2 },
  { key: 'scd30Humidity', minJump: 5.0 },
  { key: 'bmeTemp', minJump: 1.5 },
  { key: 'bmeHumidity', minJump: 4.5 },
  { key: 'pressure', minJump: 1.8 },
  { key: 'soilMoisture', minJump: 6.0 },
  { key: 'ds18b20Temperature', minJump: 0.8 },
  { key: 'ambientLight', minJump: 120 },
  { key: 'mq2Gas', minJump: 35 },
  { key: 'r0_320c', minJump: 55_000 },
  { key: 'r1_100c', minJump: 9_000_000 },
  { key: 'r4_200c', minJump: 450_000 },
  { key: 'temperature', minJump: 1.2 },
  { key: 'humidity', minJump: 5.0 },
  { key: 'tvoc', minJump: 90 },
];

function medianOf(arr: number[]): number {
  if (arr.length === 0) return 0;
  const sorted = [...arr].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
}

/**
 * Lightweight browser fallback spike detector used only when the Python FastAPI
 * ML server is offline, ensuring live alerts & uploaded CSV spike logs always work.
 */
export function detectSpikesClientSide(readings: SensorReading[]): DatasetSpikeAnalysis {
  const n = readings.length;
  if (n < 5) {
    return { status: 'ok', total_rows: n, events: [], sourceEngine: 'browser-fallback' };
  }

  const rowTriggers: Array<SpikeAffectedSensor[]> = Array.from({ length: n }, () => []);
  let glitchCount = 0;

  for (let i = 0; i < n; i++) {
    const r = readings[i];
    if (
      (r.r0_320c !== null && r.r0_320c <= 2000) ||
      (r.r1_100c !== null && r.r1_100c <= 2000) ||
      (r.bmeTemp !== null && r.bmeTemp > 55) ||
      (r.pressure !== null && (r.pressure < 880 || r.pressure > 1080))
    ) {
      glitchCount += 1;
    }
  }

  for (const { key, minJump } of CLIENT_WATCH_KEYS) {
    const cfg = SENSOR_CONFIG_MAP[key];
    const cleanVals: Array<number | null> = readings.map((r) => {
      const v = r[key];
      if (v === null || v === undefined || !Number.isFinite(v)) return null;
      if (key.startsWith('r') && v <= 2000) return null;
      if (key === 'bmeTemp' && v > 55) return null;
      if (key === 'pressure' && (v < 880 || v > 1080)) return null;
      return v;
    });

    const validAll = cleanVals.filter((v): v is number => v !== null);
    if (validAll.length < 6) continue;

    const sortedAll = [...validAll].sort((a, b) => a - b);
    const q25 = sortedAll[Math.floor(sortedAll.length * 0.25)];
    const q75 = sortedAll[Math.floor(sortedAll.length * 0.75)];
    const iqrSigma = Math.max((q75 - q25) / 1.349, 1e-4);

    const win: number[] = [];
    for (let i = 0; i < n; i++) {
      const v = cleanVals[i];
      if (v === null) continue;
      if (win.length >= 5) {
        const bl = medianOf(win);
        const diffs = win.map((x) => Math.abs(x - bl));
        const madSigma = Math.max(medianOf(diffs) * 1.4826, iqrSigma * 0.25, 1e-4);
        const delta = v - bl;
        if (Math.abs(delta) >= minJump) {
          const z = delta / madSigma;
          if (Math.abs(z) >= 3.5) {
            rowTriggers[i].push({
              sensorKey: key,
              label: cfg.shortName,
              unit: cfg.unit,
              baseline: bl,
              peak: v,
              baseline_fmt: formatSensorValue(key, bl, { includeUnit: true }).text,
              peak_fmt: formatSensorValue(key, v, { includeUnit: true }).text,
              z_score: Number(z.toFixed(1)),
            });
          }
        }
      }
      win.push(v);
      if (win.length > 30) win.shift();
    }
  }

  // Merge flagged indices within 6 samples into discrete events
  const flagged = rowTriggers
    .map((list, idx) => (list.length > 0 ? idx : -1))
    .filter((idx) => idx >= 0);

  const events: SpikeEvent[] = [];
  if (flagged.length > 0) {
    const segs: Array<[number, number]> = [];
    let s = flagged[0];
    let e = flagged[0];
    for (let k = 1; k < flagged.length; k++) {
      if (flagged[k] - e <= 6) {
        e = flagged[k];
      } else {
        segs.push([s, e]);
        s = flagged[k];
        e = flagged[k];
      }
    }
    segs.push([s, e]);

    segs.forEach(([sIdx, eIdx], segNum) => {
      const bestByKey = new Map<string, SpikeAffectedSensor>();
      let peakIdx = sIdx;
      let bestZ = 0;

      for (let i = sIdx; i <= eIdx; i++) {
        for (const item of rowTriggers[i]) {
          const prev = bestByKey.get(String(item.sensorKey));
          if (!prev || Math.abs(item.z_score) > Math.abs(prev.z_score)) {
            bestByKey.set(String(item.sensorKey), item);
          }
          if (Math.abs(item.z_score) > bestZ) {
            bestZ = Math.abs(item.z_score);
            peakIdx = i;
          }
        }
      }

      const affected = [...bestByKey.values()].sort(
        (a, b) => Math.abs(b.z_score) - Math.abs(a.z_score),
      );
      if (affected.length === 0) return;

      const top = affected[0];
      const startMs = getReadingTime(readings[sIdx]);
      const peakMs = getReadingTime(readings[peakIdx]);
      const endMs = getReadingTime(readings[eIdx]);

      let category = 'Telemetry Spike';
      let severity: SpikeEvent['severity'] = bestZ > 6 ? 'critical' : 'warning';
      let headline = `${top.label} Spike (${top.baseline_fmt} → ${top.peak_fmt})`;
      let reason = `Sudden ${top.z_score > 0 ? 'increase' : 'drop'} on ${top.label} (${top.z_score > 0 ? '+' : ''}${top.z_score}σ vs rolling baseline).`;

      if (top.sensorKey === 'soilMoisture') {
        const up = top.peak > top.baseline;
        category = up ? 'Watering / Soil Shift' : 'Soil Drop';
        severity = up ? 'info' : 'warning';
        headline = `Soil Moisture ${up ? 'Jump' : 'Drop'} (${top.baseline_fmt} → ${top.peak_fmt})`;
        reason = up
          ? 'Rapid soil moisture rise consistent with watering/irrigation or ionic conductivity change.'
          : 'Sudden drop in soil moisture — check probe contact with soil.';
      } else if (String(top.sensorKey).startsWith('r')) {
        const dropped = top.peak < top.baseline;
        category = 'BME688 E-Nose VOC Event';
        headline = dropped
          ? `VOC Surge — ${top.label} Dropped (${top.baseline_fmt} → ${top.peak_fmt})`
          : `E-Nose Shift — ${top.label} (${top.baseline_fmt} → ${top.peak_fmt})`;
        reason = dropped
          ? 'BME688 MOX resistance dropped sharply due to volatile organic compounds (VOCs) oxidizing on the heated sensor.'
          : 'Upward MOX resistance shift from fresh air ventilation or local humidity drop.';
      } else if (top.sensorKey === 'mq2Gas') {
        category = 'Gas / Vapour Spike';
        reason = 'MQ-2 gas ADC surged — check for external vapours (alcohol/sanitiser), smoke, or enclosure gas.';
      } else if (top.sensorKey === 'ambientLight') {
        category = 'Lighting Transition';
        severity = 'info';
        reason = 'Sharp ambient light transition from room/grow lighting or direct sunlight.';
      }

      events.push({
        id: `local_spk_${segNum}_${peakMs}`,
        start_index: sIdx,
        peak_index: peakIdx,
        end_index: eIdx,
        start_time_ms: startMs,
        peak_time_ms: peakMs,
        end_time_ms: endMs,
        duration_s: Math.max(0, Math.round((endMs - startMs) / 1000)),
        severity,
        category,
        headline,
        reason,
        affected_sensors: affected.slice(0, 4),
      });
    });
  }

  if (glitchCount > 0) {
    events.unshift({
      id: `local_glitch_${n}`,
      start_index: 0,
      peak_index: 0,
      end_index: n - 1,
      start_time_ms: getReadingTime(readings[0]),
      peak_time_ms: getReadingTime(readings[0]),
      end_time_ms: getReadingTime(readings[n - 1]),
      duration_s: 0,
      severity: 'warning',
      category: 'Hardware Read Artifact',
      headline: `BME688 Read-Out Glitches Masked (${glitchCount} of ${n} rows)`,
      reason: `${glitchCount} rows contained the ~1,421 Ω heater underflow sentinel or out-of-bounds die temp/pressure — hardware bus timing noise, not plant stress.`,
      affected_sensors: [],
    });
  }

  return {
    status: 'ok',
    total_rows: n,
    glitch_rows_masked: glitchCount,
    events: events.slice(0, 40),
    sourceEngine: 'browser-fallback',
  };
}
