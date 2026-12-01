import { openDB, type IDBPDatabase } from 'idb';
import {
  getPresentSensorKeys,
  type DataSourceType,
  type DatasetInfo,
  type SensorReading,
} from '../types';

const DB_NAME = 'plantsense_v2';
const DB_VERSION = 1;
const READINGS_STORE = 'readings';
const DATASETS_STORE = 'datasets';
const CHUNK_SIZE = 750;

let dbPromise: Promise<IDBPDatabase> | null = null;

function getDb(): Promise<IDBPDatabase> {
  if (!dbPromise) {
    const p = openDB(DB_NAME, DB_VERSION, {
      upgrade(db) {
        if (!db.objectStoreNames.contains(READINGS_STORE)) {
          const store = db.createObjectStore(READINGS_STORE, { autoIncrement: true });
          store.createIndex('datasetId', 'datasetId', { unique: false });
        }
        if (!db.objectStoreNames.contains(DATASETS_STORE)) {
          const dsStore = db.createObjectStore(DATASETS_STORE, { keyPath: 'id' });
          dsStore.createIndex('createdAt', 'createdAt', { unique: false });
        }
      },
    }).catch((err) => {
      dbPromise = null;
      throw err;
    });
    dbPromise = p;
    return p;
  }
  return dbPromise;
}

function formatPointLabel(timestamp: string, timeMs: number | null): string {
  const d = new Date(timestamp);
  if (!Number.isNaN(d.getTime()) && d.getFullYear() > 2000) {
    const dateStr = d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
    const timeStr = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    return `${dateStr} ${timeStr}`;
  }
  const totalSec = Math.max(0, Math.floor((timeMs ?? 0) / 1000));
  const days = Math.floor(totalSec / 86400);
  const hours = Math.floor((totalSec % 86400) / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  return `${days ? `${days}d ` : ''}${String(hours).padStart(2, '0')}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function buildDatasetInfo(
  id: string,
  name: string,
  source: DataSourceType,
  readings: SensorReading[],
  experimentStartTime?: Date,
): DatasetInfo {
  const nowIso = new Date().toISOString();
  const first = readings[0];
  const last = readings[readings.length - 1];
  const firstTimeMs = first ? (first.monotonicMs ?? first.timeMs) : null;
  const lastTimeMs = last ? (last.monotonicMs ?? last.timeMs) : null;

  return {
    id,
    name: name.trim() || `Session ${new Date().toLocaleDateString()}`,
    source,
    readingCount: readings.length,
    firstTimeMs,
    lastTimeMs,
    startTime: first ? formatPointLabel(first.timestamp, firstTimeMs) : '—',
    endTime: last ? formatPointLabel(last.timestamp, lastTimeMs) : '—',
    createdAt: nowIso,
    importedAt: nowIso,
    experimentStartTime: experimentStartTime?.toISOString(),
    presentSensors: [...getPresentSensorKeys(readings)],
  };
}

export async function saveDatasetMeta(info: DatasetInfo): Promise<void> {
  const db = await getDb();
  await db.put(DATASETS_STORE, info);
}

/** Fast metadata-only listing sorted newest first. */
export async function listDatasets(): Promise<DatasetInfo[]> {
  const db = await getDb();
  const all = (await db.getAll(DATASETS_STORE)) as DatasetInfo[];
  return all.sort((a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime());
}

export async function getDatasetMeta(id: string): Promise<DatasetInfo | undefined> {
  const db = await getDb();
  return db.get(DATASETS_STORE, id);
}

export async function saveReadingsChunked(
  readings: SensorReading[],
  datasetId: string,
  onProgress?: (saved: number, total: number) => void,
): Promise<void> {
  const db = await getDb();
  const total = readings.length;

  for (let i = 0; i < total; i += CHUNK_SIZE) {
    const chunk = readings.slice(i, i + CHUNK_SIZE);
    const tx = db.transaction(READINGS_STORE, 'readwrite');
    for (const reading of chunk) {
      tx.store.add({ ...reading, datasetId });
    }
    await tx.done;

    if (onProgress) {
      onProgress(Math.min(i + CHUNK_SIZE, total), total);
    }
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

export async function saveCompleteDataset(
  info: DatasetInfo,
  readings: SensorReading[],
  onProgress?: (saved: number, total: number) => void,
): Promise<void> {
  // Replace any prior rows with this datasetId first
  await deleteDataset(info.id);
  await saveReadingsChunked(readings, info.id, onProgress);
  await saveDatasetMeta(info);
}

export async function loadReadingsByDataset(datasetId: string): Promise<SensorReading[]> {
  const db = await getDb();
  const rows = (await db.getAllFromIndex(READINGS_STORE, 'datasetId', datasetId)) as SensorReading[];
  return rows;
}

export async function deleteDataset(id: string): Promise<void> {
  const db = await getDb();
  const tx = db.transaction(READINGS_STORE, 'readwrite');
  const index = tx.store.index('datasetId');
  let cursor = await index.openCursor(IDBKeyRange.only(id));
  while (cursor) {
    await cursor.delete();
    cursor = await cursor.continue();
  }
  await tx.done;
  await db.delete(DATASETS_STORE, id);
}

export async function checkDuplicateDataset(
  firstTimeMs: number | null,
  lastTimeMs: number | null,
  readingCount: number,
): Promise<DatasetInfo | null> {
  const datasets = await listDatasets();
  return (
    datasets.find(
      (ds) =>
        ds.readingCount === readingCount &&
        ds.firstTimeMs === firstTimeMs &&
        ds.lastTimeMs === lastTimeMs,
    ) ?? null
  );
}
