import {
  Thermometer,
  Droplets,
  Sun,
  Wind,
  Sprout,
  Cloud,
  Flame,
  Gauge,
  Zap,
  Cpu,
  Activity,
} from 'lucide-react';
import {
  formatSensorValue,
  type SensorConfig,
  type SensorKey,
  type SensorReading,
} from '../types';

function getSensorIcon(key: SensorKey) {
  if (key === 'scd30Co2' || key === 'co2') return Wind;
  if (key === 'scd30Temperature' || key === 'bmeTemp' || key === 'ds18b20Temperature' || key === 'temperature')
    return Thermometer;
  if (key === 'scd30Humidity' || key === 'bmeHumidity' || key === 'humidity') return Droplets;
  if (key === 'pressure' || key === 'soilRaw') return Gauge;
  if (key === 'soilMoisture') return Sprout;
  if (key === 'ambientLight') return Sun;
  if (key.startsWith('r') && key.includes('_')) return Cpu;
  if (key === 'mq2Gas') return Flame;
  if (key === 'mq2Voltage') return Zap;
  if (key === 'mq2Warm') return Activity;
  return Cloud;
}

function formatTime(reading: SensorReading | null): string {
  if (!reading) return '';
  const d = new Date(reading.timestamp);
  if (!Number.isNaN(d.getTime()) && d.getFullYear() > 2000) {
    return d.toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  }
  const sec = Math.max(0, Math.floor((reading.monotonicMs ?? reading.timeMs ?? 0) / 1000));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

interface SensorCardProps {
  config: SensorConfig;
  reading: SensorReading | null;
  isSelectedInChart?: boolean;
  onToggleInChart?: (key: SensorKey) => void;
}

export function SensorCard({
  config,
  reading,
  isSelectedInChart,
  onToggleInChart,
}: SensorCardProps) {
  const Icon = getSensorIcon(config.key);
  const rawValue = reading ? reading[config.key] : null;
  const formatted = formatSensorValue(config.key, rawValue);
  const noData = formatted.text === 'No data';

  return (
    <div
      onClick={onToggleInChart ? () => onToggleInChart(config.key) : undefined}
      title={onToggleInChart ? 'Click to toggle this sensor on the overlay chart' : undefined}
      className={`group bg-white rounded-2xl border shadow-soft p-4 sm:p-5 transition-all duration-200 ease-out hover:shadow-soft-md hover:-translate-y-0.5 ${
        onToggleInChart ? 'cursor-pointer' : ''
      } ${isSelectedInChart ? 'ring-2 ring-sage-400/70' : ''}`}
      style={{ borderColor: config.borderColor }}
    >
      <div className="flex items-start justify-between mb-2.5">
        <div
          className="w-9 h-9 rounded-xl flex items-center justify-center transition-transform duration-300 group-hover:scale-110"
          style={{ backgroundColor: config.bgColor }}
        >
          <Icon className="w-4 h-4" style={{ color: config.color }} strokeWidth={1.9} />
        </div>
        <div className="flex items-center gap-1.5">
          {isSelectedInChart && (
            <span
              className="text-[10px] font-semibold px-1.5 py-0.5 rounded-full bg-sage-100 text-sage-700"
            >
              Plotted
            </span>
          )}
          <span className="text-[11px] text-gray-400 font-light tabular-nums">
            {formatTime(reading)}
          </span>
        </div>
      </div>

      <h3 className="text-xs font-medium text-gray-500 mb-1 tracking-wide truncate">
        {config.displayName}
      </h3>

      <div className="flex items-baseline gap-1.5">
        <span
          className={`font-semibold transition-colors ${
            noData ? 'text-gray-300 text-sm' : 'text-gray-800 text-2xl tabular-nums'
          }`}
        >
          {formatted.text}
        </span>
        {!noData && formatted.unit && (
          <span className="text-xs text-gray-400 font-medium">{formatted.unit}</span>
        )}
      </div>
    </div>
  );
}
