import {
  Leaf,
  RefreshCw,
  Wifi,
  WifiOff,
  Database,
  Upload,
  Download,
  FolderOpen,
  Radio,
  FlaskConical,
} from 'lucide-react';
import type { ConnectionState, ThingSpeakStatusSummary } from '../types';

interface HeaderProps {
  isDemo: boolean;
  toggleDemo: () => void;
  onInjectDemoSpike?: () => void;
  refresh: () => void;
  lastUpdated: Date | null;
  isLoading: boolean;
  connectionState: ConnectionState;
  thingSpeakStatus: ThingSpeakStatusSummary;
  onOpenThingSpeakConfig: () => void;
  onImportCsv: () => void;
  onExportCsv: () => void;
  onToggleDatasets: () => void;
  showDatasets: boolean;
}

const pill =
  'inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-medium border transition-all active:scale-95';
const pillIdle = 'bg-sage-50 text-sage-700 border-sage-200/60 hover:bg-sage-100';

export function Header({
  isDemo,
  toggleDemo,
  onInjectDemoSpike,
  refresh,
  lastUpdated,
  isLoading,
  connectionState,
  thingSpeakStatus,
  onOpenThingSpeakConfig,
  onImportCsv,
  onExportCsv,
  onToggleDatasets,
  showDatasets,
}: HeaderProps) {
  const { onlineCount, configuredCount } = thingSpeakStatus;

  return (
    <header className="mb-6">
      <div className="bg-white/85 backdrop-blur-sm rounded-2xl border border-sage-200/40 shadow-soft p-5 sm:p-6 mb-3">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <div className="w-12 h-12 bg-sage-100 rounded-xl flex items-center justify-center shadow-sm">
              <Leaf className="w-7 h-7 text-sage-600" strokeWidth={1.8} />
            </div>
            <div>
              <h1 className="font-display text-2xl sm:text-3xl font-semibold text-gray-800 tracking-tight leading-tight">
                PlantSense
              </h1>
              <p className="text-xs sm:text-sm text-gray-400 font-light tracking-wide">
                BME688 E-Nose · SCD30 CO₂ · ThingSpeak · Pathogen ML
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:gap-2.5">
            {isDemo ? (
              <span className={`${pill} bg-amber-50 text-amber-700 border-amber-200/60`}>
                <FlaskConical className="w-3.5 h-3.5" /> Demo Stream
              </span>
            ) : connectionState === 'live' ? (
              <span className={`${pill} bg-green-50 text-green-700 border-green-200/60`}>
                <Wifi className="w-3.5 h-3.5" /> ThingSpeak {onlineCount}/{configuredCount} Live
              </span>
            ) : connectionState === 'partial' ? (
              <span className={`${pill} bg-amber-50 text-amber-700 border-amber-200/60`}>
                <Wifi className="w-3.5 h-3.5" /> ThingSpeak {onlineCount}/{configuredCount} Partial
              </span>
            ) : connectionState === 'offline' ? (
              <span className={`${pill} bg-amber-50 text-amber-700 border-amber-200/60`}>
                <WifiOff className="w-3.5 h-3.5" /> Offline · Local Data
              </span>
            ) : (
              <span className={`${pill} bg-red-50 text-red-600 border-red-200/60`}>
                <Database className="w-3.5 h-3.5" /> No Data
              </span>
            )}

            {lastUpdated && (
              <span className="text-xs text-gray-400 whitespace-nowrap hidden xl:inline">
                Updated <span className="font-medium text-gray-500">{lastUpdated.toLocaleTimeString()}</span>
              </span>
            )}

            <button onClick={onOpenThingSpeakConfig} className={`${pill} ${pillIdle}`}>
              <Radio className="w-3.5 h-3.5" /> ThingSpeak
            </button>
            <button onClick={onImportCsv} className={`${pill} ${pillIdle}`}>
              <Upload className="w-3.5 h-3.5" /> Import CSV
            </button>
            <button onClick={onExportCsv} className={`${pill} ${pillIdle}`}>
              <Download className="w-3.5 h-3.5" /> Export CSV
            </button>
            <button
              onClick={onToggleDatasets}
              className={`${pill} ${showDatasets ? 'bg-sage-600 text-white border-sage-600 shadow-sm' : pillIdle}`}
            >
              <FolderOpen className="w-3.5 h-3.5" /> Datasets
            </button>
            <button
              onClick={toggleDemo}
              className={`${pill} ${
                isDemo
                  ? 'bg-amber-100 text-amber-800 border-amber-300 shadow-sm'
                  : 'bg-gray-50 text-gray-600 border-gray-200 hover:bg-gray-100'
              }`}
            >
              <FlaskConical className="w-3.5 h-3.5" /> {isDemo ? 'Stop Demo' : 'Demo'}
            </button>
            <button
              onClick={refresh}
              disabled={isLoading}
              className={`${pill} bg-sage-100 text-sage-800 border-sage-200/60 hover:bg-sage-200 disabled:opacity-50`}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} /> Refresh
            </button>
          </div>
        </div>
      </div>

      {isDemo && (
        <div className="bg-amber-50/90 border border-amber-200/60 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm text-amber-800 font-medium">
          <span>
            Simulated stream — BME688 E-Nose, SCD30 CO₂, Soil &amp; MQ-2 readings every 3 seconds
          </span>
          {onInjectDemoSpike && (
            <button
              type="button"
              onClick={onInjectDemoSpike}
              className="px-3 py-1 rounded-full text-xs font-semibold bg-amber-600 text-white hover:bg-amber-700 active:scale-95 transition-all shadow-sm"
            >
              Inject Test Spike
            </button>
          )}
        </div>
      )}
    </header>
  );
}
