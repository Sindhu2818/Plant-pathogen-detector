import { useState, useMemo, useCallback, useEffect, useRef } from 'react';
import { Database, Activity, X, CheckCircle2 } from 'lucide-react';
import { Header } from './components/Header';
import { SensorGrid } from './components/SensorGrid';
import { HistoryChart } from './components/HistoryChart';
import { ReadingsTable } from './components/ReadingsTable';
import { ConnectionStatus } from './components/ConnectionStatus';
import { CsvImportDialog } from './components/CsvImportDialog';
import { DatasetPanel } from './components/DatasetPanel';
import { ThingSpeakConfigDialog } from './components/ThingSpeakConfigDialog';
import { LiveSpikeAlertBanner } from './components/LiveSpikeAlertBanner';
import { SpikeEventsPanel } from './components/SpikeEventsPanel';
import { ChatbotWidget } from './components/ChatbotWidget';
import { useSensorData } from './hooks/useSensorData';
import { analyzeDatasetSpikesMl, checkLiveSpikeAlertMl } from './services/mlApi';
import type { DatasetSpikeAnalysis, SpikeEvent } from './utils/spikeDetector';
import { ALL_SENSOR_KEYS, getPresentSensorKeys, type SensorKey } from './types';

export default function App() {
  const data = useSensorData();
  const {
    latestReading,
    history,
    liveRecords,
    activeDataset,
    storedDatasets,
    connectionState,
    thingSpeakStatus,
  } = data;

  const [showImportDialog, setShowImportDialog] = useState(false);
  const [showDatasets, setShowDatasets] = useState(false);
  const [showTsConfig, setShowTsConfig] = useState(false);
  const [chartSensors, setChartSensors] = useState<SensorKey[]>([
    'bmeTemp',
    'bmeHumidity',
    'soilMoisture',
  ]);

  // Spike Alerts (Live) + Dataset Spike Root-Cause Analysis (Uploaded / Active)
  const [liveAlert, setLiveAlert] = useState<SpikeEvent | null>(null);
  const [sessionAlertCount, setSessionAlertCount] = useState(0);
  const lastAlertPeakRef = useRef<number | null>(null);

  const [spikeAnalysis, setSpikeAnalysis] = useState<DatasetSpikeAnalysis | null>(null);
  const [isAnalyzingSpikes, setIsAnalyzingSpikes] = useState(false);
  const [highlightedSpikeId, setHighlightedSpikeId] = useState<string | null>(null);

  const chartSectionRef = useRef<HTMLDivElement>(null);

  const presentSensors = useMemo(() => {
    const set = getPresentSensorKeys(history);
    if (set.size === 0 && latestReading) return getPresentSensorKeys([latestReading]);
    return set;
  }, [history, latestReading]);

  // 1. Live Spike Alert Watcher (runs whenever a new live/demo reading arrives)
  useEffect(() => {
    if (activeDataset || liveRecords.length < 5) return;
    let cancelled = false;
    void (async () => {
      const alert = await checkLiveSpikeAlertMl(liveRecords);
      if (cancelled || !alert) return;
      if (lastAlertPeakRef.current !== alert.peak_time_ms) {
        lastAlertPeakRef.current = alert.peak_time_ms;
        setLiveAlert(alert);
        setSessionAlertCount((c) => c + 1);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeDataset, liveRecords]);

  // 2. Full Dataset Spike Root-Cause Analyzer (runs when viewing an uploaded/stored CSV or live history)
  useEffect(() => {
    if (history.length < 5) {
      setSpikeAnalysis(null);
      return;
    }
    let cancelled = false;
    setIsAnalyzingSpikes(true);
    const timer = setTimeout(() => {
      void (async () => {
        const res = await analyzeDatasetSpikesMl(history, 40);
        if (!cancelled) {
          setSpikeAnalysis(res);
          setIsAnalyzingSpikes(false);
        }
      })();
    }, activeDataset ? 40 : 400);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [activeDataset?.id, history.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggleChartSensor = useCallback((key: SensorKey) => {
    setChartSensors((prev) => {
      if (prev.includes(key)) return prev.length > 1 ? prev.filter((k) => k !== key) : prev;
      return [...prev, key];
    });
  }, []);

  const focusSpikeOnChart = useCallback((ev: SpikeEvent) => {
    const validKeys = ev.affected_sensors
      .map((s) => s.sensorKey as SensorKey)
      .filter((k) => ALL_SENSOR_KEYS.includes(k));
    if (validKeys.length > 0) {
      setChartSensors(validKeys);
    }
    setHighlightedSpikeId(ev.id);
    chartSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, []);

  const spikeContextSummary = useMemo(() => {
    if (!spikeAnalysis) return '';
    if (spikeAnalysis.events.length === 0) return 'No abnormal spikes detected in current view.';
    const top3 = spikeAnalysis.events
      .slice(0, 3)
      .map((e) => `${e.category}: ${e.headline}`)
      .join(' | ');
    return `${spikeAnalysis.events.length} spike events detected. Key events: ${top3}`;
  }, [spikeAnalysis]);

  return (
    <div className="min-h-screen bg-cream">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        <Header
          isDemo={data.isDemo}
          toggleDemo={data.toggleDemo}
          onInjectDemoSpike={data.injectDemoSpike}
          refresh={data.refresh}
          lastUpdated={data.lastUpdated}
          isLoading={data.isLoading}
          connectionState={connectionState}
          thingSpeakStatus={thingSpeakStatus}
          onOpenThingSpeakConfig={() => setShowTsConfig(true)}
          onImportCsv={() => setShowImportDialog(true)}
          onExportCsv={data.exportCombinedCsv}
          onToggleDatasets={() =>
            setShowDatasets((prev) => {
              if (!prev) void data.refreshStoredDatasets();
              return !prev;
            })
          }
          showDatasets={showDatasets}
        />

        {/* Immediate Live Spike Alert Banner */}
        <LiveSpikeAlertBanner
          activeAlert={liveAlert}
          recentAlertCount={sessionAlertCount}
          onInspect={focusSpikeOnChart}
          onDismiss={() => setLiveAlert(null)}
        />

        <ConnectionStatus
          error={data.error}
          connectionState={connectionState}
          thingSpeakStatus={thingSpeakStatus}
          isDemo={data.isDemo}
          onOpenThingSpeakConfig={() => setShowTsConfig(true)}
        />

        {data.sessionMessage && (
          <div className="bg-sage-50 border border-sage-200/80 rounded-2xl p-4 mb-6 flex items-start justify-between gap-3 shadow-soft">
            <div className="flex items-center gap-3">
              <CheckCircle2 className="w-5 h-5 text-sage-600 flex-shrink-0" />
              <p className="text-sm font-medium text-sage-800">{data.sessionMessage}</p>
            </div>
            <button
              onClick={() => data.setSessionMessage(null)}
              className="p-1 rounded-lg hover:bg-sage-100 text-sage-500"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        <DatasetPanel
          storedDatasets={storedDatasets}
          activeDatasetId={activeDataset?.id ?? null}
          onSelectDataset={(id) => void data.loadStoredDataset(id)}
          onReturnToLive={data.returnToLiveSession}
          onDeleteDataset={(id) => void data.deleteStoredDataset(id)}
          onDownloadCsv={(id) => void data.downloadStoredDataset(id)}
          onFinalizeLiveSession={() => void data.finalizeLiveSession('manual')}
          liveRecordsCount={liveRecords.length}
          open={showDatasets}
        />

        {activeDataset && (
          <div className="bg-sage-50/90 border border-sage-200/70 rounded-2xl p-4 mb-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 shadow-soft">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 bg-sage-100 rounded-xl flex items-center justify-center flex-shrink-0">
                <Database className="w-5 h-5 text-sage-600" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-gray-800 truncate">
                  Viewing dataset: <span className="text-sage-700">{activeDataset.name}</span>
                </p>
                <p className="text-xs text-gray-500 font-light">
                  {activeDataset.readingCount.toLocaleString()} records · {activeDataset.startTime} →{' '}
                  {activeDataset.endTime}
                </p>
              </div>
            </div>
            <button
              onClick={data.returnToLiveSession}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-medium bg-sage-600 text-white hover:bg-sage-700 shadow-sm whitespace-nowrap"
            >
              <Activity className="w-3.5 h-3.5" /> Back to live stream
            </button>
          </div>
        )}

        <SensorGrid
          reading={latestReading}
          presentSensors={presentSensors}
          selectedChartSensors={chartSensors}
          onToggleChartSensor={toggleChartSensor}
        />

        {history.length > 0 ? (
          <>
            <div ref={chartSectionRef}>
              <HistoryChart
                history={history}
                selectedSensors={chartSensors}
                onSelectedSensorsChange={setChartSensors}
                spikeEvents={spikeAnalysis?.events ?? []}
                highlightedSpikeId={highlightedSpikeId}
              />
            </div>

            <SpikeEventsPanel
              analysis={spikeAnalysis}
              isAnalyzing={isAnalyzingSpikes}
              datasetTitle={
                activeDataset
                  ? `Dataset: ${activeDataset.name}`
                  : data.isDemo
                    ? 'Live Demo Stream'
                    : 'Live ThingSpeak Stream'
              }
              selectedSpikeId={highlightedSpikeId}
              onSelectSpike={focusSpikeOnChart}
            />

            <ReadingsTable history={history} />
          </>
        ) : (
          <div className="bg-white rounded-2xl border border-dashed border-sage-200/80 p-8 mb-8 text-center">
            <p className="text-sm font-medium text-gray-600">No readings to chart yet.</p>
            <p className="text-xs text-gray-400 font-light mt-1">
              Configure ThingSpeak, import a CSV, open a stored dataset, or start Demo mode.
            </p>
          </div>
        )}

        <footer className="text-center pt-4 pb-8">
          <p className="text-xs text-gray-400">
            PlantSense · Plant Pathogen &amp; Microclimate Monitoring
          </p>
          <p className="text-[11px] text-gray-300 mt-1">
            ESP32 · BME688 · SCD30 · ThingSpeak · IndexedDB · Spike Attribution ML
          </p>
        </footer>
      </div>

      <CsvImportDialog
        open={showImportDialog}
        onClose={() => setShowImportDialog(false)}
        onImport={data.importCsv}
        importProgress={data.importProgress}
        clearProgress={data.clearImportProgress}
      />

      <ThingSpeakConfigDialog
        open={showTsConfig}
        onClose={() => setShowTsConfig(false)}
        onSaved={data.refresh}
        status={thingSpeakStatus}
      />

      <ChatbotWidget
        latestReading={latestReading}
        activeDataset={activeDataset}
        mlContextSummary={spikeContextSummary}
      />
    </div>
  );
}
