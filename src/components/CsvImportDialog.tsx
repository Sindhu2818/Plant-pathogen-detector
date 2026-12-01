import { useState, useCallback } from 'react';
import { Upload, X, Calendar, AlertTriangle, CheckCircle, Loader2 } from 'lucide-react';
import type { ImportProgress, ImportOptions } from '../types';

interface CsvImportDialogProps {
  open: boolean;
  onClose: () => void;
  onImport: (
    file: File,
    options: ImportOptions,
  ) => Promise<{ success: boolean; datasetId: string; message: string }>;
  importProgress: ImportProgress | null;
  clearProgress: () => void;
}

export function CsvImportDialog({
  open,
  onClose,
  onImport,
  importProgress,
  clearProgress,
}: CsvImportDialogProps) {
  const [file, setFile] = useState<File | null>(null);
  const [datasetName, setDatasetName] = useState('');
  const [useStartTime, setUseStartTime] = useState(false);
  const [startTime, setStartTime] = useState('');
  const [duplicateWarning, setDuplicateWarning] = useState<string | null>(null);

  const resetAndClose = useCallback(() => {
    setFile(null);
    setDatasetName('');
    setUseStartTime(false);
    setStartTime('');
    setDuplicateWarning(null);
    clearProgress();
    onClose();
  }, [clearProgress, onClose]);

  const handleImport = useCallback(
    async (forceImport = false) => {
      if (!file) return;
      setDuplicateWarning(null);
      const options: ImportOptions = {
        datasetName: datasetName || file.name.replace(/\.csv$/i, ''),
        forceImport,
      };
      if (useStartTime && startTime) options.experimentStartTime = new Date(startTime);

      const result = await onImport(file, options);
      if (!result.success && result.message.includes('already been imported')) {
        setDuplicateWarning(result.message);
      } else if (result.success) {
        setTimeout(resetAndClose, 1200);
      }
    },
    [file, datasetName, useStartTime, startTime, onImport, resetAndClose],
  );

  if (!open) return null;

  const busyPhases = ['reading', 'parsing', 'checking', 'importing', 'ml-ingest'];
  const isImporting = !!importProgress && busyPhases.includes(importProgress.phase);
  const isComplete = importProgress?.phase === 'complete';
  const isError = importProgress?.phase === 'error' && !duplicateWarning;
  const progressPercent =
    importProgress && importProgress.total > 0
      ? Math.round((importProgress.current / importProgress.total) * 100)
      : 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget && !isImporting) resetAndClose();
      }}
    >
      <div className="bg-white rounded-2xl border border-sage-200/40 shadow-soft-md w-full max-w-lg mx-4 p-6">
        <div className="flex items-center justify-between mb-5">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-sage-100 rounded-xl flex items-center justify-center">
              <Upload className="w-5 h-5 text-sage-600" strokeWidth={1.8} />
            </div>
            <div>
              <h2 className="font-display text-lg font-semibold text-gray-800">Import CSV</h2>
              <p className="text-xs text-gray-400 font-light">
                BME688 / SCD30 sessions (Elapsed_s) and legacy (Time_ms) files
              </p>
            </div>
          </div>
          <button
            onClick={resetAndClose}
            disabled={isImporting}
            className="p-1.5 rounded-lg hover:bg-gray-100 transition-colors disabled:opacity-50"
          >
            <X className="w-4 h-4 text-gray-400" />
          </button>
        </div>

        <div className="mb-4">
          <label className="block text-sm font-medium text-gray-600 mb-1.5">CSV File</label>
          <input
            type="file"
            accept=".csv"
            disabled={isImporting}
            onChange={(e) => {
              const selected = e.target.files?.[0] ?? null;
              setFile(selected);
              setDuplicateWarning(null);
              clearProgress();
              if (selected && !datasetName) setDatasetName(selected.name.replace(/\.csv$/i, ''));
            }}
            className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-full file:border file:border-sage-200/50 file:text-xs file:font-medium file:bg-sage-50 file:text-sage-700 hover:file:bg-sage-100 file:cursor-pointer disabled:opacity-50"
          />
        </div>

        <div className="mb-4">
          <label className="block text-sm font-medium text-gray-600 mb-1.5">Dataset Name</label>
          <input
            type="text"
            value={datasetName}
            onChange={(e) => setDatasetName(e.target.value)}
            placeholder="e.g. Session 007 · Post-watering"
            disabled={isImporting}
            className="w-full px-3 py-2 text-sm border border-sage-200/50 rounded-xl bg-sage-50/30 focus:outline-none focus:ring-2 focus:ring-sage-300/60 disabled:opacity-50"
          />
        </div>

        <div className="mb-4">
          <label className="flex items-center gap-2 text-sm font-medium text-gray-600 mb-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={useStartTime}
              onChange={(e) => setUseStartTime(e.target.checked)}
              disabled={isImporting}
              className="rounded border-sage-300 text-sage-600 focus:ring-sage-300"
            />
            <Calendar className="w-3.5 h-3.5" /> Align to a calendar start time
          </label>
          {useStartTime ? (
            <input
              type="datetime-local"
              value={startTime}
              onChange={(e) => setStartTime(e.target.value)}
              disabled={isImporting}
              className="ml-6 w-[calc(100%-1.5rem)] px-3 py-2 text-sm border border-sage-200/50 rounded-xl bg-sage-50/30 focus:outline-none focus:ring-2 focus:ring-sage-300/60"
            />
          ) : (
            <p className="text-[11px] text-gray-400 ml-6 font-light">
              Otherwise uses reboot-safe elapsed time from the file
            </p>
          )}
        </div>

        {duplicateWarning && (
          <div className="bg-amber-50/80 border border-amber-200/50 rounded-xl px-4 py-3 mb-4 flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-500 mt-0.5 flex-shrink-0" />
            <div>
              <p className="text-sm text-amber-700 font-medium">{duplicateWarning}</p>
              <div className="flex gap-2 mt-2">
                <button
                  onClick={() => void handleImport(true)}
                  className="px-3 py-1 text-xs font-medium bg-amber-100 text-amber-700 border border-amber-200 rounded-full hover:bg-amber-200"
                >
                  Import anyway
                </button>
                <button
                  onClick={() => {
                    setDuplicateWarning(null);
                    clearProgress();
                  }}
                  className="px-3 py-1 text-xs font-medium bg-gray-100 text-gray-600 border border-gray-200 rounded-full hover:bg-gray-200"
                >
                  Skip
                </button>
              </div>
            </div>
          </div>
        )}

        {importProgress && !duplicateWarning && (
          <div
            className={`rounded-xl px-4 py-3 mb-4 border ${
              isComplete
                ? 'bg-green-50/80 border-green-200/50'
                : isError
                  ? 'bg-red-50/80 border-red-200/50'
                  : 'bg-sage-50/80 border-sage-200/50'
            }`}
          >
            <div className="flex items-center gap-2">
              {isImporting && <Loader2 className="w-4 h-4 text-sage-600 animate-spin" />}
              {isComplete && <CheckCircle className="w-4 h-4 text-green-600" />}
              {isError && <AlertTriangle className="w-4 h-4 text-red-500" />}
              <p
                className={`text-xs sm:text-sm font-medium ${
                  isComplete ? 'text-green-700' : isError ? 'text-red-600' : 'text-sage-800'
                }`}
              >
                {importProgress.message}
              </p>
            </div>
            {isImporting && importProgress.total > 0 && (
              <div className="w-full bg-sage-200/50 rounded-full h-2 mt-2">
                <div
                  className="bg-sage-600 h-2 rounded-full transition-all duration-300"
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button
            onClick={resetAndClose}
            disabled={isImporting}
            className="px-4 py-2 text-sm font-medium text-gray-500 bg-gray-50 border border-gray-200 rounded-xl hover:bg-gray-100 disabled:opacity-50"
          >
            {isComplete ? 'Close' : 'Cancel'}
          </button>
          {!isComplete && !duplicateWarning && (
            <button
              onClick={() => void handleImport(false)}
              disabled={!file || isImporting}
              className="px-4 py-2 text-sm font-medium text-white bg-sage-600 rounded-xl hover:bg-sage-700 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {isImporting ? 'Importing…' : 'Import'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
