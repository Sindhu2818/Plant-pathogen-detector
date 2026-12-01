import { useState, useMemo } from 'react';
import { SensorCard } from './SensorCard';
import {
  SENSOR_CONFIGS,
  SENSOR_GROUPS,
  type SensorGroupKey,
  type SensorKey,
  type SensorReading,
} from '../types';

type GridFilterTab = 'overview' | SensorGroupKey | 'all';

const OVERVIEW_KEYS: SensorKey[] = [
  'scd30Co2',
  'scd30Temperature',
  'scd30Humidity',
  'bmeTemp',
  'bmeHumidity',
  'pressure',
  'soilMoisture',
  'ds18b20Temperature',
  'ambientLight',
  'r0_320c',
  'r1_100c',
  'mq2Gas',
];

interface SensorGridProps {
  reading: SensorReading | null;
  presentSensors: Set<SensorKey>;
  selectedChartSensors?: SensorKey[];
  onToggleChartSensor?: (key: SensorKey) => void;
}

export function SensorGrid({
  reading,
  presentSensors,
  selectedChartSensors = [],
  onToggleChartSensor,
}: SensorGridProps) {
  const [activeTab, setActiveTab] = useState<GridFilterTab>('overview');

  const visibleConfigs = useMemo(() => {
    if (activeTab === 'all') {
      return SENSOR_CONFIGS.filter(
        (c) => !c.optionalCard || presentSensors.has(c.key) || (reading && reading[c.key] !== null),
      );
    }
    if (activeTab === 'overview') {
      const base = SENSOR_CONFIGS.filter((c) => OVERVIEW_KEYS.includes(c.key));
      // Hide optional SCD30 sub-cards if neither reading nor dataset has them yet, except keep SCD30 CO2 visible
      const filtered = base.filter(
        (c) =>
          c.key === 'scd30Co2' ||
          !c.optionalCard ||
          presentSensors.has(c.key) ||
          (reading && reading[c.key] !== null),
      );
      // If viewing a legacy DHT22/SGP30 dataset where BME688 isn't present, surface those legacy cards automatically
      if (!presentSensors.has('bmeTemp') && presentSensors.has('temperature')) {
        const legacy = SENSOR_CONFIGS.filter((c) =>
          ['temperature', 'humidity', 'tvoc', 'co2'].includes(c.key),
        );
        return [...legacy, ...filtered.filter((c) => presentSensors.has(c.key))];
      }
      return filtered;
    }
    return SENSOR_CONFIGS.filter((c) => c.group === activeTab);
  }, [activeTab, presentSensors, reading]);

  return (
    <section className="mb-8">
      {/* Category Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3.5">
        <div className="inline-flex flex-wrap gap-1.5 p-1 bg-white/80 border border-sage-200/50 rounded-xl shadow-sm">
          <button
            type="button"
            onClick={() => setActiveTab('overview')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
              activeTab === 'overview'
                ? 'bg-sage-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-sage-50'
            }`}
          >
            Key Overview
          </button>
          {SENSOR_GROUPS.map((grp) => (
            <button
              key={grp.key}
              type="button"
              onClick={() => setActiveTab(grp.key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                activeTab === grp.key
                  ? 'bg-sage-600 text-white shadow-sm'
                  : 'text-gray-600 hover:bg-sage-50'
              }`}
            >
              {grp.shortLabel}
            </button>
          ))}
          <button
            type="button"
            onClick={() => setActiveTab('all')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
              activeTab === 'all'
                ? 'bg-sage-600 text-white shadow-sm'
                : 'text-gray-600 hover:bg-sage-50'
            }`}
          >
            All Active ({presentSensors.size || SENSOR_CONFIGS.length})
          </button>
        </div>

        {onToggleChartSensor && (
          <span className="text-[11px] text-gray-400 font-light">
            Tip: Click any sensor card to add/remove its curve on the chart below
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5">
        {visibleConfigs.map((config) => (
          <SensorCard
            key={config.key}
            config={config}
            reading={reading}
            isSelectedInChart={selectedChartSensors.includes(config.key)}
            onToggleInChart={onToggleChartSensor}
          />
        ))}
      </div>
    </section>
  );
}
