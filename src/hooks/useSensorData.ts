import { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import {
  getReadingTime,
  type ConnectionState,
  type DatasetInfo,
  type ImportOptions,
  type ImportProgress,
  type SensorReading,
  type ThingSpeakStatusSummary,
} from '../types';
import {
  ensureBundledCsv,
  exportReadingsAsCsv,
  importCsvFile,
  loadLiveAndDatasets,
} from '../services/dataManager';
import * as store from '../services/localDataStore';
import { BUNDLED_DATASET_ID } from '../services/csvData';
import { generateDemoHistory, generateDemoReading } from '../services/demoData';
import { ingestRowsToMl } from '../services/mlApi';

const REFRESH_INTERVAL = Number(import.meta.env.VITE_REFRESH_INTERVAL_MS || 15_000);
const INACTIVITY_TIMEOUT_MS = Number(import.meta.env.VITE_INACTIVITY_TIMEOUT_MS || 20 * 60 * 1000);
const MAX_LIVE_BUFFER = 5000;

const EMPTY_TS_STATUS: ThingSpeakStatusSummary = { configuredCount: 0, onlineCount: 0, channels: [] };

function sortReadings(rows: SensorReading[]): SensorReading[] {
  return [...rows].sort((a, b) => getReadingTime(a) - getReadingTime(b));
}

/** Merge incoming ThingSpeak rows into the live buffer, de-duplicated by timestamp. */
function mergeLive(prev: SensorReading[], incoming: SensorReading[]): SensorReading[] {
  if (incoming.length === 0) return prev;
  const byTime = new Map<number, SensorReading>();
  for (const r of prev) byTime.set(getReadingTime(r), r);
  for (const r of incoming) byTime.set(getReadingTime(r), r);
  const merged = sortReadings([...byTime.values()]);
  return merged.length > MAX_LIVE_BUFFER ? merged.slice(-MAX_LIVE_BUFFER) : merged;
}

export function useSensorData() {
  const [liveRecords, setLiveRecords] = useState<SensorReading[]>([]);
  const [liveLatest, setLiveLatest] = useState<SensorReading | null>(null);
  const [activeDataset, setActiveDataset] = useState<DatasetInfo | null>(null);
  const [activeReadings, setActiveReadings] = useState<SensorReading[]>([]);
  const [storedDatasets, setStoredDatasets] = useState<DatasetInfo[]>([]);

  const [isDemo, setIsDemo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionMessage, setSessionMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [connectionState, setConnectionState] = useState<ConnectionState>('offline');
  const [thingSpeakStatus, setThingSpeakStatus] = useState<ThingSpeakStatusSummary>(EMPTY_TS_STATUS);
  const [importProgress, setImportProgress] = useState<ImportProgress | null>(null);

  const liveRecordsRef = useRef<SensorReading[]>([]);
  const lastLiveActivityRef = useRef<number>(Date.now());
  const savedCountRef = useRef<number>(0);
  const autoOpenedBaselineRef = useRef(false);

  useEffect(() => {
    liveRecordsRef.current = liveRecords;
  }, [liveRecords]);

  /* ── Datasets ─────────────────────────────────────────── */

  const refreshStoredDatasets = useCallback(async () => {
    try {
      const all = await store.listDatasets();
      setStoredDatasets(all);
      return all;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not read IndexedDB.');
      return [];
    }
  }, []);

  const loadStoredDataset = useCallback(async (id: string) => {
    try {
      const meta = await store.getDatasetMeta(id);
      if (!meta) {
        setError('Dataset not found in IndexedDB.');
        return;
      }
      const rows = sortReadings(await store.loadReadingsByDataset(id));
      if (rows.length === 0) {
        setError(`Dataset "${meta.name}" has no rows.`);
        return;
      }
      setActiveReadings(rows);
      setActiveDataset(meta);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dataset.');
    }
  }, []);

  const returnToLiveSession = useCallback(() => {
    setActiveDataset(null);
    setActiveReadings([]);
  }, []);

  /* ── Live fetch ───────────────────────────────────────── */

  const fetchData = useCallback(async () => {
    if (isDemo) return;
    setIsLoading(true);
    try {
      const result = await loadLiveAndDatasets();
      setThingSpeakStatus(result.thingSpeakStatus);
      setConnectionState(result.connectionState);
      setStoredDatasets(result.datasets);

      if (result.liveLatest) {
        setLiveLatest(result.liveLatest);
        setLiveRecords((prev) => {
          const next = mergeLive(prev, result.liveHistory);
          if (next.length !== prev.length) lastLiveActivityRef.current = Date.now();
          return next;
        });
      }

      // With no live stream, open the bundled baseline once so the dashboard isn't empty.
      if (
        !result.liveLatest &&
        !autoOpenedBaselineRef.current &&
        result.datasets.some((d) => d.id === BUNDLED_DATASET_ID)
      ) {
        autoOpenedBaselineRef.current = true;
        setActiveDataset((current) => {
          if (!current) void loadStoredDataset(BUNDLED_DATASET_ID);
          return current;
        });
      }

      setError(result.connectionState === 'no-data' ? 'No data yet — import a CSV or configure ThingSpeak.' : null);
      setLastUpdated(new Date());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to retrieve sensor data.');
    } finally {
      setIsLoading(false);
    }
  }, [isDemo, loadStoredDataset]);

  /* ── Demo mode ────────────────────────────────────────── */

  useEffect(() => {
    if (!isDemo) return;
    const seed = generateDemoHistory(60);
    setLiveRecords(seed);
    setLiveLatest(seed[seed.length - 1]);
    setActiveDataset(null);
    setActiveReadings([]);
    setError(null);

    const startMs = Date.now() - 59 * 15_000;
    const timer = setInterval(() => {
      const now = Date.now();
      const r = generateDemoReading(now, now - startMs);
      setLiveLatest(r);
      setLiveRecords((prev) => [...prev, r].slice(-600));
      lastLiveActivityRef.current = now;
      setLastUpdated(new Date());
    }, 3000);
    return () => clearInterval(timer);
  }, [isDemo]);

  useEffect(() => {
    if (isDemo) return;
    void ensureBundledCsv().then(() => fetchData());
    const timer = setInterval(() => void fetchData(), REFRESH_INTERVAL);
    return () => clearInterval(timer);
  }, [isDemo, fetchData]);

  /* ── Session finalization ─────────────────────────────── */

  const finalizeLiveSession = useCallback(
    async (reason: 'inactivity' | 'manual' = 'manual') => {
      const records = liveRecordsRef.current.filter((r) => r.source === 'thingspeak' || r.source === 'demo');
      const unsaved = records.slice(savedCountRef.current);
      if (unsaved.length === 0) return;

      try {
        const stamp = new Date();
        const label = `${stamp.toLocaleDateString()} ${stamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
        const id = `session_${stamp.getTime()}`;
        const name = reason === 'inactivity' ? `Live Session (auto-saved ${label})` : `Live Session (${label})`;
        const info = store.buildDatasetInfo(id, name, 'thingspeak', unsaved);
        await store.saveCompleteDataset(info, unsaved);
        savedCountRef.current = records.length;
        exportReadingsAsCsv(unsaved, name);
        await refreshStoredDatasets();
        setSessionMessage(`Saved ${unsaved.length.toLocaleString()} live readings to IndexedDB and downloaded a CSV.`);
      } catch (err) {
        setError(err instanceof Error ? `Could not save session: ${err.message}` : 'Could not save session.');
      }
    },
    [refreshStoredDatasets],
  );

  useEffect(() => {
    if (isDemo) return;
    const timer = setInterval(() => {
      const idle = Date.now() - lastLiveActivityRef.current;
      if (idle >= INACTIVITY_TIMEOUT_MS && liveRecordsRef.current.length > savedCountRef.current) {
        void finalizeLiveSession('inactivity');
      }
    }, 15_000);
    return () => clearInterval(timer);
  }, [isDemo, finalizeLiveSession]);

  /* ── Dataset actions ──────────────────────────────────── */

  const deleteStoredDataset = useCallback(
    async (id: string) => {
      try {
        await store.deleteDataset(id);
        await refreshStoredDatasets();
        if (activeDataset?.id === id) returnToLiveSession();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Delete failed.');
      }
    },
    [activeDataset, refreshStoredDatasets, returnToLiveSession],
  );

  const downloadStoredDataset = useCallback(async (id: string) => {
    const meta = await store.getDatasetMeta(id);
    const rows = sortReadings(await store.loadReadingsByDataset(id));
    if (rows.length > 0) exportReadingsAsCsv(rows, meta?.name ?? id);
  }, []);

  const pushDatasetToMl = useCallback(async (id: string) => {
    const meta = await store.getDatasetMeta(id);
    const rows = sortReadings(await store.loadReadingsByDataset(id));
    if (rows.length === 0) return;
    setSessionMessage(`Sending "${meta?.name ?? id}" (${rows.length.toLocaleString()} rows) to the ML server…`);
    const res = await ingestRowsToMl(meta?.name ?? id, rows, true);
    setSessionMessage(
      res.ok
        ? `"${meta?.name ?? id}" added to the healthy baseline — Isolation Forest is retraining.`
        : `ML server unreachable (${res.message ?? 'offline'}). Start uvicorn on port 8000 and try again.`,
    );
  }, []);

  const importCsv = useCallback(
    async (file: File, options: ImportOptions) => {
      setImportProgress({ phase: 'reading', current: 0, total: 0, message: 'Starting…' });
      try {
        const result = await importCsvFile(file, options, setImportProgress);
        if (result.success) {
          await refreshStoredDatasets();
          await loadStoredDataset(result.datasetId);
        }
        return result;
      } catch (err) {
        const message = err instanceof Error ? err.message : 'Import failed.';
        setImportProgress({ phase: 'error', current: 0, total: 0, message });
        return { success: false, datasetId: '', message };
      }
    },
    [refreshStoredDatasets, loadStoredDataset],
  );

  /* ── Derived ──────────────────────────────────────────── */

  const history = activeDataset ? activeReadings : liveRecords;

  const latestReading = useMemo(() => {
    if (activeDataset) return activeReadings[activeReadings.length - 1] ?? null;
    return liveLatest;
  }, [activeDataset, activeReadings, liveLatest]);

  const exportCombinedCsv = useCallback(() => {
    if (history.length === 0) return;
    exportReadingsAsCsv(history, activeDataset?.name ?? 'plantsense_live');
  }, [history, activeDataset]);

  const injectDemoSpike = useCallback(() => {
    const now = Date.now();
    const base = generateDemoReading(now, liveRecordsRef.current.length * 15_000);
    // Inject realistic multi-sensor VOC + Soil conductivity surge
    base.r0_320c = 148_000; // sharp VOC resistance drop from ~430 kOhm
    base.r1_100c = 16_500_000; // sharp drop from ~55 MOhm
    base.mq2Gas = 265; // gas surge
    base.soilMoisture = Math.min(98, (base.soilMoisture ?? 60) + 26);
    setLiveLatest(base);
    setLiveRecords((prev) => [...prev, base].slice(-600));
    lastLiveActivityRef.current = now;
    setLastUpdated(new Date());
  }, []);

  return {
    latestReading,
    history,
    liveRecords,
    activeDataset,
    storedDatasets,
    isDemo,
    toggleDemo: useCallback(() => setIsDemo((p) => !p), []),
    injectDemoSpike,
    refresh: useCallback(() => void fetchData(), [fetchData]),
    lastUpdated,
    error,
    sessionMessage,
    setSessionMessage,
    isLoading,
    connectionState,
    thingSpeakStatus,
    importCsv,
    importProgress,
    clearImportProgress: useCallback(() => setImportProgress(null), []),
    exportCombinedCsv,
    loadStoredDataset,
    returnToLiveSession,
    deleteStoredDataset,
    downloadStoredDataset,
    pushDatasetToMl,
    finalizeLiveSession,
    refreshStoredDatasets,
  };
}
