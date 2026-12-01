import { useState, useMemo } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import {
  SENSOR_CONFIGS,
  formatSensorValue,
  getPresentSensorKeys,
  type SensorReading,
} from '../types';

const PAGE_SIZE = 100;

function formatElapsed(ms: number | null | undefined): string {
  if (ms == null) return '—';
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const days = Math.floor(totalSeconds / 86400);
  const hours = Math.floor((totalSeconds % 86400) / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return `${days ? `${days}d ` : ''}${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

function sourceLabel(source?: string): string {
  if (source === 'thingspeak') return 'ThingSpeak';
  if (source === 'demo') return 'Demo';
  if (source === 'bundled') return 'Baseline';
  if (source === 'csv') return 'CSV';
  return 'Local';
}

function sourceBadgeClasses(source?: string): string {
  if (source === 'thingspeak') return 'bg-green-50 text-green-700 border-green-200/60';
  if (source === 'demo') return 'bg-amber-50 text-amber-700 border-amber-200/60';
  if (source === 'bundled') return 'bg-powder-50 text-powder-400 border-powder-200/60';
  return 'bg-sage-50 text-sage-700 border-sage-200/60';
}

interface ReadingsTableProps {
  history: SensorReading[];
}

export function ReadingsTable({ history }: ReadingsTableProps) {
  const [page, setPage] = useState(0);

  // Only show columns that have data in the active dataset (keeps table clean across hardware revisions)
  const activeColumns = useMemo(() => {
    const present = getPresentSensorKeys(history);
    if (present.size === 0) return SENSOR_CONFIGS.slice(0, 12);
    return SENSOR_CONFIGS.filter((c) => present.has(c.key));
  }, [history]);

  const reversed = useMemo(() => [...history].reverse(), [history]);
  const totalPages = Math.max(1, Math.ceil(reversed.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);
  const visible = reversed.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE);

  const goToPage = (p: number) => setPage(Math.max(0, Math.min(p, totalPages - 1)));

  return (
    <section className="bg-white rounded-2xl border border-sage-200/30 shadow-soft overflow-hidden mb-8">
      <div className="p-5 sm:p-6 pb-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 className="font-display text-xl font-semibold text-gray-800">Readings Table</h2>
          <p className="text-xs text-gray-400 font-light">
            Page {safePage + 1} of {totalPages} · {history.length.toLocaleString()} total records ·{' '}
            {activeColumns.length} active sensor columns
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => goToPage(safePage - 1)}
            disabled={safePage === 0}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium bg-sage-50 text-sage-600 border border-sage-200/50 hover:bg-sage-100 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <ChevronLeft className="w-3.5 h-3.5" /> Prev
          </button>
          <span className="text-xs text-gray-400 tabular-nums px-1">
            {safePage + 1} / {totalPages}
          </span>
          <button
            onClick={() => goToPage(safePage + 1)}
            disabled={safePage >= totalPages - 1}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium bg-sage-50 text-sage-600 border border-sage-200/50 hover:bg-sage-100 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Next <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm min-w-[1100px]">
          <thead>
            <tr className="bg-sage-50/50 border-y border-sage-100/60">
              <th className="text-left px-4 py-3 text-[11px] font-semibold text-gray-500 uppercase tracking-wider whitespace-nowrap">
                Elapsed
              </th>
              <th className="text-left px-4 py-3 text-[11px] font-semibold text-gray-500 uppercase tracking-wider whitespace-nowrap">
                Source
              </th>
              {activeColumns.map((c) => (
                <th
                  key={c.key}
                  className="text-right px-3.5 py-3 text-[11px] font-semibold text-gray-500 uppercase tracking-wider whitespace-nowrap"
                >
                  {c.shortName}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((reading, i) => (
              <tr
                key={`${reading.monotonicMs ?? reading.timeMs}-${reading.source}-${i}`}
                className={`border-b border-gray-50 transition-colors hover:bg-sage-50/20 ${
                  i % 2 === 0 ? 'bg-white' : 'bg-cream-50/40'
                }`}
              >
                <td className="px-4 py-2.5 text-xs text-gray-500 whitespace-nowrap font-medium tabular-nums">
                  {formatElapsed(reading.monotonicMs ?? reading.timeMs)}
                </td>
                <td className="px-4 py-2.5 whitespace-nowrap">
                  <span
                    className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider border ${sourceBadgeClasses(
                      reading.source,
                    )}`}
                  >
                    {sourceLabel(reading.source)}
                  </span>
                </td>
                {activeColumns.map((c) => {
                  const val = reading[c.key];
                  const formatted = formatSensorValue(c.key, val, { compact: true });
                  return (
                    <td
                      key={c.key}
                      className="text-right px-3.5 py-2.5 text-xs whitespace-nowrap tabular-nums"
                    >
                      {val == null ? (
                        <span className="text-gray-300">—</span>
                      ) : (
                        <>
                          <span className="font-medium text-gray-700">{formatted.text}</span>
                          {formatted.unit && (
                            <span className="text-gray-400 font-normal ml-1 text-[10px]">
                              {formatted.unit}
                            </span>
                          )}
                        </>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
