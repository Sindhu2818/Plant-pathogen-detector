import type { SensorReading } from '../types';
import {
  detectSpikesClientSide,
  type DatasetSpikeAnalysis,
  type SpikeEvent,
} from '../utils/spikeDetector';

const ML_BASE = (import.meta.env.VITE_ML_API_URL || '').replace(/\/$/, '');

function apiUrl(path: string): string {
  return `${ML_BASE}${path}`;
}

/**
 * Analyze all spikes & root causes in an uploaded or stored dataset using the
 * FastAPI Isolation Forest + Multi-Condition ML engine, with seamless browser fallback.
 */
export async function analyzeDatasetSpikesMl(
  readings: SensorReading[],
  maxEvents = 40,
): Promise<DatasetSpikeAnalysis> {
  if (readings.length === 0) {
    return { status: 'ok', total_rows: 0, events: [], sourceEngine: 'browser-fallback' };
  }

  try {
    // Send up to 6,000 rows directly; for larger datasets, preserve every spike via light stride
    const maxSend = 6000;
    const step = Math.max(1, Math.ceil(readings.length / maxSend));
    const payloadRows =
      step === 1
        ? readings
        : readings.filter((_, i) => i % step === 0 || i === readings.length - 1);

    const res = await fetch(apiUrl('/api/ml/analyze-spikes'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rows: payloadRows, max_events: maxEvents }),
    });

    if (!res.ok) {
      return detectSpikesClientSide(readings);
    }

    const data = (await res.json()) as DatasetSpikeAnalysis;
    return { ...data, sourceEngine: 'ml-backend' };
  } catch {
    return detectSpikesClientSide(readings);
  }
}

/**
 * Check recent live readings (last ~60–120 points) for an immediate sudden spike alert.
 */
export async function checkLiveSpikeAlertMl(
  recentReadings: SensorReading[],
): Promise<SpikeEvent | null> {
  if (recentReadings.length < 5) return null;
  const windowRows = recentReadings.slice(-100);

  try {
    const res = await fetch(apiUrl('/api/ml/live-check'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rows: windowRows }),
    });

    if (res.ok) {
      const data = (await res.json()) as { has_alert: boolean; alert?: SpikeEvent };
      return data.has_alert && data.alert ? data.alert : null;
    }
  } catch {
    // Fall back to client-side live window check when FastAPI isn't running
  }

  const local = detectSpikesClientSide(windowRows);
  const newest = local.events.find(
    (e) => e.end_index >= windowRows.length - 2 && e.category !== 'Hardware Read Artifact',
  );
  return newest ?? null;
}

export async function ingestCsvToMl(
  file: File,
  name: string,
  retrain = true,
): Promise<{ ok: boolean; message?: string }> {
  try {
    const form = new FormData();
    form.append('file', file);
    form.append('name', name);
    form.append('retrain', String(retrain));
    const res = await fetch(apiUrl('/api/ml/ingest'), { method: 'POST', body: form });
    return res.ok ? { ok: true } : { ok: false, message: `HTTP ${res.status}` };
  } catch (err) {
    return { ok: false, message: err instanceof Error ? err.message : 'ML server offline' };
  }
}

export async function ingestRowsToMl(
  name: string,
  rows: SensorReading[],
  retrain = true,
): Promise<{ ok: boolean; message?: string }> {
  try {
    const res = await fetch(apiUrl('/api/ml/ingest-rows'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, rows, retrain }),
    });
    return res.ok ? { ok: true } : { ok: false, message: `HTTP ${res.status}` };
  } catch (err) {
    return { ok: false, message: err instanceof Error ? err.message : 'ML server offline' };
  }
}

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export async function sendChatMessage(
  messages: ChatTurn[],
  context?: string,
): Promise<{ reply: string; geminiConfigured: boolean; offlineServer?: boolean }> {
  try {
    const res = await fetch(apiUrl('/api/chat'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages, context }),
    });
    if (!res.ok) {
      return {
        reply: `ML server returned HTTP ${res.status}. Start \`uvicorn server:app --reload --port 8000\` in \`ml/ml_pipeline\`.`,
        geminiConfigured: false,
        offlineServer: true,
      };
    }
    const data = (await res.json()) as { reply: string; gemini_configured: boolean };
    return { reply: data.reply, geminiConfigured: data.gemini_configured };
  } catch {
    return {
      reply:
        'Could not reach the FastAPI server on port 8000. Run:\n`cd ml/ml_pipeline && uvicorn server:app --reload --port 8000`',
      geminiConfigured: false,
      offlineServer: true,
    };
  }
}
