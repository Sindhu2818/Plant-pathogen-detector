import type {
  ConnectionState,
  DatasetInfo,
  ImportOptions,
  ImportProgress,
  SensorReading,
  ThingSpeakStatusSummary,
} from '../types';
import {
  BUNDLED_DATASET_ID,
  downloadReadingsCsv,
  fetchCsvHistory,
  parseCsvText,
} from './csvData';
import { fetchThingSpeakMultiChannel } from './thingspeak';
import * as store from './localDataStore';
import { ingestCsvToMl } from './mlApi';

export interface DataManagerState {
  liveLatest: SensorReading | null;
  liveHistory: SensorReading[];
  connectionState: ConnectionState;
  thingSpeakStatus: ThingSpeakStatusSummary;
  datasets: DatasetInfo[];
}

let bundledLoadPromise: Promise<void> | null = null;

/** Ensure public/session_006.csv is imported once into IndexedDB. */
export async function ensureBundledCsv(): Promise<void> {
  if (bundledLoadPromise) return bundledLoadPromise;

  bundledLoadPromise = (async () => {
    try {
      const existing = await store.getDatasetMeta(BUNDLED_DATASET_ID);
      if (existing && existing.readingCount > 0) return;

      const readings = await fetchCsvHistory();
      if (readings.length === 0) return;

      const info = store.buildDatasetInfo(
        BUNDLED_DATASET_ID,
        'Session 006 · BME688 Healthy Baseline',
        'bundled',
        readings,
      );
      await store.saveCompleteDataset(info, readings);
    } catch (err) {
      console.warn('Could not load bundled session_006.csv; continuing without it:', err);
    }
  })();

  return bundledLoadPromise;
}

export async function loadLiveAndDatasets(): Promise<DataManagerState> {
  await ensureBundledCsv();

  const [ts, datasets] = await Promise.all([
    fetchThingSpeakMultiChannel(),
    store.listDatasets(),
  ]);

  let connectionState: ConnectionState;
  if (ts.status.configuredCount > 0 && ts.status.onlineCount === ts.status.configuredCount && ts.latest) {
    connectionState = 'live';
  } else if (ts.status.onlineCount > 0) {
    connectionState = 'partial';
  } else if (datasets.length > 0) {
    connectionState = 'offline';
  } else {
    connectionState = 'no-data';
  }

  return {
    liveLatest: ts.latest,
    liveHistory: ts.history,
    connectionState,
    thingSpeakStatus: ts.status,
    datasets,
  };
}

export async function importCsvFile(
  file: File,
  options: ImportOptions,
  onProgress: (progress: ImportProgress) => void,
): Promise<{ success: boolean; datasetId: string; message: string }> {
  onProgress({ phase: 'reading', current: 0, total: 0, message: 'Reading CSV file…' });
  const text = await file.text();

  onProgress({ phase: 'parsing', current: 0, total: 0, message: 'Parsing sensor rows…' });
  const cleanName = options.datasetName?.trim() || file.name.replace(/\.csv$/i, '');
  const datasetId = `csv_${Date.now()}_${cleanName.replace(/[^a-zA-Z0-9]+/g, '_').toLowerCase().slice(0, 32)}`;

  const { readings, errors } = parseCsvText(text, {
    experimentStartTime: options.experimentStartTime,
    datasetId,
  });

  if (readings.length === 0) {
    const errorMsg = errors.length > 0 ? errors[0] : 'No valid sensor rows found in CSV.';
    onProgress({ phase: 'error', current: 0, total: 0, message: errorMsg });
    return { success: false, datasetId, message: errorMsg };
  }

  onProgress({ phase: 'checking', current: 0, total: readings.length, message: 'Checking for duplicates…' });
  const firstTimeMs = readings[0].monotonicMs ?? readings[0].timeMs;
  const lastTimeMs = readings[readings.length - 1].monotonicMs ?? readings[readings.length - 1].timeMs;

  if (!options.forceImport) {
    const duplicate = await store.checkDuplicateDataset(firstTimeMs, lastTimeMs, readings.length);
    if (duplicate) {
      const msg = `This dataset matches "${duplicate.name}" (${duplicate.readingCount.toLocaleString()} readings). It may have already been imported.`;
      onProgress({ phase: 'error', current: 0, total: readings.length, message: msg });
      return { success: false, datasetId, message: msg };
    }
  }

  const info = store.buildDatasetInfo(
    datasetId,
    cleanName,
    'csv',
    readings,
    options.experimentStartTime,
  );

  await store.saveCompleteDataset(info, readings, (saved, total) => {
    onProgress({
      phase: 'importing',
      current: saved,
      total,
      message: `Saving to IndexedDB: ${saved.toLocaleString()} / ${total.toLocaleString()}`,
    });
  });

  let mlNote = '';
  if (options.ingestToMl) {
    onProgress({
      phase: 'ml-ingest',
      current: readings.length,
      total: readings.length,
      message: 'Sending CSV to ML pipeline & triggering Isolation Forest retrain…',
    });
    const mlRes = await ingestCsvToMl(file, cleanName, true);
    mlNote = mlRes.ok
      ? ' Queued Isolation Forest retrain.'
      : ` (ML server offline — saved locally; start FastAPI to retrain.)`;
  }

  const msg = `Imported ${readings.length.toLocaleString()} readings (${info.presentSensors?.length ?? 0} sensor channels).${
    errors.length > 0 ? ` ${errors.length} parse warnings.` : ''
  }${mlNote}`;

  onProgress({ phase: 'complete', current: readings.length, total: readings.length, message: msg });
  return { success: true, datasetId, message: msg };
}

export async function deleteDataset(id: string): Promise<void> {
  await store.deleteDataset(id);
}

export function exportReadingsAsCsv(readings: SensorReading[], name = 'plantsense_export'): void {
  downloadReadingsCsv(readings, name);
}
