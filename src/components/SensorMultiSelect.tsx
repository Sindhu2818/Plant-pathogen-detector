import { useState, useRef, useEffect } from 'react';
import { ChevronDown, Check, Sparkles, Search } from 'lucide-react';
import {
  CHART_SENSOR_PRESETS,
  SENSOR_CONFIGS,
  SENSOR_CONFIG_MAP,
  SENSOR_GROUPS,
  type SensorKey,
} from '../types';

interface SensorMultiSelectProps {
  selectedSensors: SensorKey[];
  onChange: (next: SensorKey[]) => void;
  presentSensors: Set<SensorKey>;
}

export function SensorMultiSelect({
  selectedSensors,
  onChange,
  presentSensors,
}: SensorMultiSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    if (open) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [open]);

  const toggleSensor = (key: SensorKey) => {
    const exists = selectedSensors.includes(key);
    if (exists) {
      if (selectedSensors.length <= 1) return; // Always keep at least 1 sensor plotted
      onChange(selectedSensors.filter((k) => k !== key));
    } else {
      onChange([...selectedSensors, key]);
    }
  };

  const applyPreset = (keys: SensorKey[]) => {
    // Prefer keys present in the dataset if available, otherwise apply all preset keys
    const available = keys.filter((k) => presentSensors.has(k));
    onChange(available.length > 0 ? available : keys);
  };

  const normalizedQuery = query.trim().toLowerCase();

  const summaryLabel =
    selectedSensors.length === 1
      ? `${SENSOR_CONFIG_MAP[selectedSensors[0]].displayName} (${SENSOR_CONFIG_MAP[selectedSensors[0]].unit})`
      : `${selectedSensors.length} Sensors Overlaid`;

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex items-center justify-between gap-3 min-w-[240px] bg-sage-50 hover:bg-sage-100/80 border border-sage-200/70 rounded-xl px-3.5 py-2 text-sm text-gray-800 font-medium focus:outline-none focus:ring-2 focus:ring-sage-300 transition-all"
      >
        <div className="flex items-center gap-2 truncate">
          <div className="flex -space-x-1">
            {selectedSensors.slice(0, 4).map((k) => (
              <span
                key={k}
                className="w-3 h-3 rounded-full ring-2 ring-white inline-block"
                style={{ backgroundColor: SENSOR_CONFIG_MAP[k].chartColor }}
              />
            ))}
          </div>
          <span className="truncate">{summaryLabel}</span>
        </div>
        <ChevronDown
          className={`w-4 h-4 text-gray-500 flex-shrink-0 transition-transform duration-200 ${
            open ? 'rotate-180' : ''
          }`}
        />
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 sm:w-96 bg-white rounded-2xl border border-sage-200/70 shadow-xl z-40 overflow-hidden">
          {/* Quick Presets */}
          <div className="p-3 bg-sage-50/60 border-b border-sage-100">
            <div className="flex items-center justify-between mb-1.5">
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-sage-700">
                <Sparkles className="w-3 h-3" /> Quick Overlay Presets
              </span>
              {selectedSensors.length > 1 && (
                <button
                  type="button"
                  onClick={() => onChange([selectedSensors[0]])}
                  className="text-[11px] text-gray-500 hover:text-sage-700 font-medium"
                >
                  Single graph only
                </button>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {CHART_SENSOR_PRESETS.map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => applyPreset(preset.keys)}
                  className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-white border border-sage-200/70 text-gray-700 hover:bg-sage-100 hover:text-sage-800 transition-colors"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          {/* Search filter */}
          <div className="px-3 py-2 border-b border-gray-100 flex items-center gap-2">
            <Search className="w-3.5 h-3.5 text-gray-400 flex-shrink-0" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter sensors (e.g. SCD30, R1, Soil, Lux)…"
              className="w-full text-xs text-gray-700 placeholder-gray-400 focus:outline-none"
            />
          </div>

          {/* Grouped Checkboxes */}
          <div className="max-h-72 overflow-y-auto p-2 space-y-3">
            {SENSOR_GROUPS.map((grp) => {
              const items = SENSOR_CONFIGS.filter((s) => {
                if (s.group !== grp.key) return false;
                if (!normalizedQuery) return true;
                return (
                  s.displayName.toLowerCase().includes(normalizedQuery) ||
                  s.csvColumn.toLowerCase().includes(normalizedQuery) ||
                  s.unit.toLowerCase().includes(normalizedQuery)
                );
              });
              if (items.length === 0) return null;

              return (
                <div key={grp.key}>
                  <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                    {grp.label}
                  </div>
                  <div className="space-y-0.5">
                    {items.map((sensor) => {
                      const checked = selectedSensors.includes(sensor.key);
                      const hasData = presentSensors.has(sensor.key);
                      return (
                        <button
                          key={sensor.key}
                          type="button"
                          onClick={() => toggleSensor(sensor.key)}
                          className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-left text-xs transition-colors ${
                            checked
                              ? 'bg-sage-50/90 text-gray-900 font-medium'
                              : 'hover:bg-gray-50 text-gray-700'
                          }`}
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <span
                              className={`w-4 h-4 rounded flex items-center justify-center border transition-colors flex-shrink-0 ${
                                checked
                                  ? 'bg-sage-600 border-sage-600 text-white'
                                  : 'border-gray-300 bg-white'
                              }`}
                            >
                              {checked && <Check className="w-3 h-3 stroke-[2.5]" />}
                            </span>
                            <span
                              className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                              style={{ backgroundColor: sensor.chartColor }}
                            />
                            <span className="truncate">{sensor.displayName}</span>
                            <span className="text-[11px] text-gray-400 font-normal">
                              ({sensor.unit})
                            </span>
                          </div>

                          {hasData ? (
                            <span className="text-[10px] text-green-600 bg-green-50 px-1.5 py-0.5 rounded-full font-medium flex-shrink-0">
                              Active
                            </span>
                          ) : (
                            <span className="text-[10px] text-gray-300 flex-shrink-0">Empty</span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
