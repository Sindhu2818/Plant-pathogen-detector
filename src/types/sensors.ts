export type SensorGroupKey = 'climate' | 'soil_light' | 'bme688_enose' | 'gas_legacy';

export interface SensorGroupInfo {
  key: SensorGroupKey;
  label: string;
  shortLabel: string;
  description: string;
}

export const SENSOR_GROUPS: SensorGroupInfo[] = [
  {
    key: 'climate',
    label: 'Climate, SCD30 CO₂ & Pressure',
    shortLabel: 'Climate & CO₂',
    description: 'SCD30 NDIR CO₂/Temp/RH and BME688 ambient pressure, temperature & humidity',
  },
  {
    key: 'soil_light',
    label: 'Soil, Root Probe & Light',
    shortLabel: 'Soil & Light',
    description: 'Capacitive soil moisture, DS18B20 root probe temperature, and BH1750 lux',
  },
  {
    key: 'bme688_enose',
    label: 'BME688 10-Step E-Nose Gas Scan',
    shortLabel: 'BME688 E-Nose',
    description: 'Temperature-modulated MOX heater resistance profile (100°C / 200°C / 320°C)',
  },
  {
    key: 'gas_legacy',
    label: 'MQ-2 Gas & Additional Datasheet Sensors',
    shortLabel: 'MQ-2 & Extra',
    description: 'MQ-2 combustible gas ADC/voltage/heater state plus DHT22 & SGP30 channels',
  },
];

export type SensorKey =
  // Climate & SCD30 + BME688 Env
  | 'scd30Co2'
  | 'scd30Temperature'
  | 'scd30Humidity'
  | 'bmeTemp'
  | 'bmeHumidity'
  | 'pressure'
  // Soil, Probe & Light
  | 'soilMoisture'
  | 'soilRaw'
  | 'ds18b20Temperature'
  | 'ambientLight'
  // BME688 10-Step MOX Heater Profile
  | 'r0_320c'
  | 'r1_100c'
  | 'r2_100c'
  | 'r3_100c'
  | 'r4_200c'
  | 'r5_200c'
  | 'r6_200c'
  | 'r7_320c'
  | 'r8_320c'
  | 'r9_320c'
  // MQ-2 + Legacy/Datasheet
  | 'mq2Gas'
  | 'mq2Voltage'
  | 'mq2Warm'
  | 'temperature'
  | 'humidity'
  | 'tvoc'
  | 'co2';

export interface SensorConfig {
  key: SensorKey;
  csvColumn: string;
  csvAliases: string[];
  displayName: string;
  shortName: string;
  unit: string;
  group: SensorGroupKey;
  /** Sensors with identical scaleGroup share a single Y-axis when overlaid together. */
  scaleGroup: string;
  decimals: number;
  format?: 'number' | 'resistance' | 'flag';
  isPercentage?: boolean;
  isNonNegative?: boolean;
  /** Optional/secondary sensors hidden in "Active Only" card view if dataset has no values for them. */
  optionalCard?: boolean;
  color: string;
  bgColor: string;
  borderColor: string;
  chartColor: string;
}

export const SENSOR_CONFIGS: SensorConfig[] = [
  /* ── Group 1: Climate, SCD30 & BME688 Env ────────────────── */
  {
    key: 'scd30Co2',
    csvColumn: 'SCD30_CO2_ppm',
    csvAliases: ['SCD30_CO2_ppm', 'SCD30_CO2', 'CO2_ppm', 'NDIR_CO2_ppm', 'scd30Co2'],
    displayName: 'SCD30 CO₂',
    shortName: 'SCD30 CO₂',
    unit: 'ppm',
    group: 'climate',
    scaleGroup: 'co2_ppm',
    decimals: 0,
    isNonNegative: true,
    color: '#2E7D6B',
    bgColor: '#e8f5f1',
    borderColor: '#B5DDD3',
    chartColor: '#2E7D6B',
  },
  {
    key: 'scd30Temperature',
    csvColumn: 'SCD30_Temp_C',
    csvAliases: ['SCD30_Temp_C', 'SCD30_Temperature_C', 'SCD30_Temp', 'scd30Temperature'],
    displayName: 'SCD30 Ambient Temp',
    shortName: 'SCD30 Temp',
    unit: '°C',
    group: 'climate',
    scaleGroup: 'temp_c',
    decimals: 2,
    optionalCard: true,
    color: '#4E8C6F',
    bgColor: '#edf7f2',
    borderColor: '#C1E2D2',
    chartColor: '#4E8C6F',
  },
  {
    key: 'scd30Humidity',
    csvColumn: 'SCD30_Hum_pct',
    csvAliases: ['SCD30_Hum_pct', 'SCD30_Humidity_percent', 'SCD30_RH', 'SCD30_Hum', 'scd30Humidity'],
    displayName: 'SCD30 Humidity',
    shortName: 'SCD30 RH',
    unit: '%',
    group: 'climate',
    scaleGroup: 'rh_pct',
    decimals: 1,
    isPercentage: true,
    optionalCard: true,
    color: '#3B82A6',
    bgColor: '#ebf4f9',
    borderColor: '#BDD9E8',
    chartColor: '#3B82A6',
  },
  {
    key: 'bmeTemp',
    csvColumn: 'Temp_C',
    csvAliases: ['Temp_C', 'BME688_Temp_C', 'BME_Temp_C', 'bmeTemp'],
    displayName: 'BME688 Temperature',
    shortName: 'BME Temp',
    unit: '°C',
    group: 'climate',
    scaleGroup: 'temp_c',
    decimals: 2,
    color: '#7A8F5C',
    bgColor: '#f0f4e8',
    borderColor: '#C1CFA1',
    chartColor: '#7A8F5C',
  },
  {
    key: 'bmeHumidity',
    csvColumn: 'Hum_pct',
    csvAliases: ['Hum_pct', 'BME688_Hum_pct', 'BME688_Humidity_percent', 'bmeHumidity'],
    displayName: 'BME688 Humidity',
    shortName: 'BME RH',
    unit: '%',
    group: 'climate',
    scaleGroup: 'rh_pct',
    decimals: 2,
    isPercentage: true,
    color: '#C48A5A',
    bgColor: '#fff3e6',
    borderColor: '#FFDAB9',
    chartColor: '#D98236',
  },
  {
    key: 'pressure',
    csvColumn: 'Pressure_hPa',
    csvAliases: ['Pressure_hPa', 'BME688_Pressure_hPa', 'Pressure', 'pressure'],
    displayName: 'Barometric Pressure',
    shortName: 'Pressure',
    unit: 'hPa',
    group: 'climate',
    scaleGroup: 'pressure_hpa',
    decimals: 2,
    isNonNegative: true,
    color: '#5C6F9E',
    bgColor: '#eef1f8',
    borderColor: '#C5CEE6',
    chartColor: '#5C6F9E',
  },

  /* ── Group 2: Soil, Root Probe & Light ───────────────────── */
  {
    key: 'soilMoisture',
    csvColumn: 'Soil_pct',
    csvAliases: ['Soil_pct', 'Soil_Moisture_percent', 'soilMoisture'],
    displayName: 'Soil Moisture',
    shortName: 'Soil %',
    unit: '%',
    group: 'soil_light',
    scaleGroup: 'soil_pct',
    decimals: 1,
    isPercentage: true,
    color: '#B05A74',
    bgColor: '#fdf0f4',
    borderColor: '#F3CCD8',
    chartColor: '#C25978',
  },
  {
    key: 'soilRaw',
    csvColumn: 'Soil_Raw_ADC',
    csvAliases: ['Soil_Raw_ADC', 'Soil_Raw', 'soilRaw'],
    displayName: 'Soil Raw ADC',
    shortName: 'Soil ADC',
    unit: 'ADC',
    group: 'soil_light',
    scaleGroup: 'adc_12bit',
    decimals: 0,
    isNonNegative: true,
    color: '#8B7058',
    bgColor: '#f5eee8',
    borderColor: '#E2D1C3',
    chartColor: '#9C7A5E',
  },
  {
    key: 'ds18b20Temperature',
    csvColumn: 'DS18B20_C',
    csvAliases: ['DS18B20_C', 'DS18B20_Temperature_C', 'ds18b20Temperature'],
    displayName: 'DS18B20 Probe Temp',
    shortName: 'Probe Temp',
    unit: '°C',
    group: 'soil_light',
    scaleGroup: 'temp_c',
    decimals: 2,
    color: '#A86448',
    bgColor: '#f9efe9',
    borderColor: '#E8C9BC',
    chartColor: '#B86B4B',
  },
  {
    key: 'ambientLight',
    csvColumn: 'BH1750_Lux',
    csvAliases: ['BH1750_Lux', 'ambientLight', 'Lux'],
    displayName: 'BH1750 Light',
    shortName: 'Light',
    unit: 'lux',
    group: 'soil_light',
    scaleGroup: 'lux',
    decimals: 1,
    isNonNegative: true,
    color: '#D49B27',
    bgColor: '#fef8e8',
    borderColor: '#F4DFAA',
    chartColor: '#D49B27',
  },

  /* ── Group 3: BME688 10-Step MOX Gas Scan ────────────────── */
  {
    key: 'r0_320c',
    csvColumn: 'R0_320C',
    csvAliases: ['R0_320C', 'r0_320c'],
    displayName: 'BME688 R0 (320°C)',
    shortName: 'R0 320°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_320c',
    decimals: 1,
    format: 'resistance',
    isNonNegative: true,
    color: '#C94A4A',
    bgColor: '#fdf0f0',
    borderColor: '#F2C6C6',
    chartColor: '#C94A4A',
  },
  {
    key: 'r1_100c',
    csvColumn: 'R1_100C',
    csvAliases: ['R1_100C', 'r1_100c'],
    displayName: 'BME688 R1 (100°C)',
    shortName: 'R1 100°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_100c',
    decimals: 2,
    format: 'resistance',
    isNonNegative: true,
    color: '#2B7BB9',
    bgColor: '#ecf4fb',
    borderColor: '#C1DCF2',
    chartColor: '#2B7BB9',
  },
  {
    key: 'r2_100c',
    csvColumn: 'R2_100C',
    csvAliases: ['R2_100C', 'r2_100c'],
    displayName: 'BME688 R2 (100°C)',
    shortName: 'R2 100°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_100c',
    decimals: 2,
    format: 'resistance',
    isNonNegative: true,
    color: '#3D94CC',
    bgColor: '#eef6fc',
    borderColor: '#C6E2F5',
    chartColor: '#3D94CC',
  },
  {
    key: 'r3_100c',
    csvColumn: 'R3_100C',
    csvAliases: ['R3_100C', 'r3_100c'],
    displayName: 'BME688 R3 (100°C)',
    shortName: 'R3 100°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_100c',
    decimals: 2,
    format: 'resistance',
    isNonNegative: true,
    color: '#56AEDD',
    bgColor: '#f0f8fd',
    borderColor: '#CCE7F7',
    chartColor: '#56AEDD',
  },
  {
    key: 'r4_200c',
    csvColumn: 'R4_200C',
    csvAliases: ['R4_200C', 'r4_200c'],
    displayName: 'BME688 R4 (200°C)',
    shortName: 'R4 200°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_200c',
    decimals: 2,
    format: 'resistance',
    isNonNegative: true,
    color: '#8B5FBF',
    bgColor: '#f4effa',
    borderColor: '#D9C8EC',
    chartColor: '#8B5FBF',
  },
  {
    key: 'r5_200c',
    csvColumn: 'R5_200C',
    csvAliases: ['R5_200C', 'r5_200c'],
    displayName: 'BME688 R5 (200°C)',
    shortName: 'R5 200°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_200c',
    decimals: 2,
    format: 'resistance',
    isNonNegative: true,
    color: '#A174D1',
    bgColor: '#f6f2fb',
    borderColor: '#E0D1F0',
    chartColor: '#A174D1',
  },
  {
    key: 'r6_200c',
    csvColumn: 'R6_200C',
    csvAliases: ['R6_200C', 'r6_200c'],
    displayName: 'BME688 R6 (200°C)',
    shortName: 'R6 200°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_200c',
    decimals: 2,
    format: 'resistance',
    isNonNegative: true,
    color: '#B68CE0',
    bgColor: '#f8f4fc',
    borderColor: '#E7DBF5',
    chartColor: '#B68CE0',
  },
  {
    key: 'r7_320c',
    csvColumn: 'R7_320C',
    csvAliases: ['R7_320C', 'r7_320c'],
    displayName: 'BME688 R7 (320°C)',
    shortName: 'R7 320°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_320c',
    decimals: 1,
    format: 'resistance',
    isNonNegative: true,
    color: '#D96B43',
    bgColor: '#fdf2ee',
    borderColor: '#F5D0C1',
    chartColor: '#D96B43',
  },
  {
    key: 'r8_320c',
    csvColumn: 'R8_320C',
    csvAliases: ['R8_320C', 'r8_320c'],
    displayName: 'BME688 R8 (320°C)',
    shortName: 'R8 320°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_320c',
    decimals: 1,
    format: 'resistance',
    isNonNegative: true,
    color: '#E3845B',
    bgColor: '#fef4f0',
    borderColor: '#F7D8CA',
    chartColor: '#E3845B',
  },
  {
    key: 'r9_320c',
    csvColumn: 'R9_320C',
    csvAliases: ['R9_320C', 'r9_320c'],
    displayName: 'BME688 R9 (320°C)',
    shortName: 'R9 320°C',
    unit: 'Ω',
    group: 'bme688_enose',
    scaleGroup: 'mox_320c',
    decimals: 1,
    format: 'resistance',
    isNonNegative: true,
    color: '#EB9B73',
    bgColor: '#fef6f2',
    borderColor: '#F9E0D4',
    chartColor: '#EB9B73',
  },

  /* ── Group 4: MQ-2 & Additional / Legacy Datasheet Sensors ─ */
  {
    key: 'mq2Gas',
    csvColumn: 'MQ2_Raw_ADC',
    csvAliases: ['MQ2_Raw_ADC', 'MQ2_Raw', 'mq2Gas'],
    displayName: 'MQ-2 Gas ADC',
    shortName: 'MQ-2 ADC',
    unit: 'ADC',
    group: 'gas_legacy',
    scaleGroup: 'mq2_adc',
    decimals: 1,
    isNonNegative: true,
    color: '#4F7CAC',
    bgColor: '#edf3f8',
    borderColor: '#C2D6E8',
    chartColor: '#4F7CAC',
  },
  {
    key: 'mq2Voltage',
    csvColumn: 'MQ2_Volt_V',
    csvAliases: ['MQ2_Volt_V', 'MQ2_ADC_Voltage', 'mq2Voltage'],
    displayName: 'MQ-2 Voltage',
    shortName: 'MQ-2 Volt',
    unit: 'V',
    group: 'gas_legacy',
    scaleGroup: 'voltage_v',
    decimals: 3,
    isNonNegative: true,
    color: '#5E8E79',
    bgColor: '#eef5f1',
    borderColor: '#C5DDD2',
    chartColor: '#5E8E79',
  },
  {
    key: 'mq2Warm',
    csvColumn: 'MQ2_Warm',
    csvAliases: ['MQ2_Warm', 'mq2Warm'],
    displayName: 'MQ-2 Heater State',
    shortName: 'MQ-2 Warm',
    unit: 'state',
    group: 'gas_legacy',
    scaleGroup: 'binary_flag',
    decimals: 0,
    format: 'flag',
    isNonNegative: true,
    optionalCard: true,
    color: '#7B8794',
    bgColor: '#f1f3f5',
    borderColor: '#D5DCE2',
    chartColor: '#7B8794',
  },
  {
    key: 'temperature',
    csvColumn: 'DHT22_Temperature_C',
    csvAliases: ['DHT22_Temperature_C', 'DHT22_Temp_C', 'temperature'],
    displayName: 'DHT22 Temperature',
    shortName: 'DHT22 Temp',
    unit: '°C',
    group: 'gas_legacy',
    scaleGroup: 'temp_c',
    decimals: 1,
    optionalCard: true,
    color: '#6E8F52',
    bgColor: '#eff4ea',
    borderColor: '#C5D6B6',
    chartColor: '#6E8F52',
  },
  {
    key: 'humidity',
    csvColumn: 'DHT22_Humidity_percent',
    csvAliases: ['DHT22_Humidity_percent', 'DHT22_Hum_pct', 'humidity'],
    displayName: 'DHT22 Humidity',
    shortName: 'DHT22 RH',
    unit: '%',
    group: 'gas_legacy',
    scaleGroup: 'rh_pct',
    decimals: 1,
    isPercentage: true,
    optionalCard: true,
    color: '#C7925E',
    bgColor: '#fcf3eb',
    borderColor: '#EED4BA',
    chartColor: '#C7925E',
  },
  {
    key: 'tvoc',
    csvColumn: 'SGP30_TVOC_ppb',
    csvAliases: ['SGP30_TVOC_ppb', 'TVOC_ppb', 'tvoc'],
    displayName: 'SGP30 TVOC',
    shortName: 'SGP30 TVOC',
    unit: 'ppb',
    group: 'gas_legacy',
    scaleGroup: 'tvoc_ppb',
    decimals: 0,
    isNonNegative: true,
    optionalCard: true,
    color: '#7A6B99',
    bgColor: '#eeebf5',
    borderColor: '#D0C4E0',
    chartColor: '#7A6B99',
  },
  {
    key: 'co2',
    csvColumn: 'SGP30_eCO2_ppm',
    csvAliases: ['SGP30_eCO2_ppm', 'eCO2_ppm', 'co2'],
    displayName: 'SGP30 eCO₂',
    shortName: 'SGP30 eCO₂',
    unit: 'ppm',
    group: 'gas_legacy',
    scaleGroup: 'co2_ppm',
    decimals: 0,
    isNonNegative: true,
    optionalCard: true,
    color: '#8B6FA8',
    bgColor: '#f0ebf5',
    borderColor: '#D5C6E0',
    chartColor: '#8B6FA8',
  },
];

export const SENSOR_CONFIG_MAP: Record<SensorKey, SensorConfig> = Object.fromEntries(
  SENSOR_CONFIGS.map((c) => [c.key, c]),
) as Record<SensorKey, SensorConfig>;

export const ALL_SENSOR_KEYS: SensorKey[] = SENSOR_CONFIGS.map((c) => c.key);

/** Presets for the multi-sensor overlay chart dropdown. */
export interface ChartSensorPreset {
  id: string;
  label: string;
  keys: SensorKey[];
}

export const CHART_SENSOR_PRESETS: ChartSensorPreset[] = [
  {
    id: 'climate_soil',
    label: 'Climate + Soil',
    keys: ['bmeTemp', 'bmeHumidity', 'soilMoisture'],
  },
  {
    id: 'scd30_light',
    label: 'SCD30 CO₂ + Light',
    keys: ['scd30Co2', 'ambientLight', 'scd30Temperature'],
  },
  {
    id: 'enose_profile',
    label: 'BME688 3-Temp Scan',
    keys: ['r1_100c', 'r4_200c', 'r0_320c'],
  },
  {
    id: 'temps_compare',
    label: 'All Temperatures',
    keys: ['bmeTemp', 'ds18b20Temperature', 'scd30Temperature'],
  },
];

/** Format a sensor numeric value with smart units (e.g. kΩ / MΩ for BME688 gas scan). */
export function formatSensorValue(
  key: SensorKey,
  value: number | null | undefined,
  options?: { includeUnit?: boolean; compact?: boolean },
): { text: string; unit: string } {
  const cfg = SENSOR_CONFIG_MAP[key];
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return { text: 'No data', unit: '' };
  }

  if (cfg.format === 'flag') {
    const ready = value >= 1;
    return {
      text: options?.compact ? (ready ? '1' : '0') : ready ? 'Warm (1)' : 'Warming (0)',
      unit: '',
    };
  }

  if (cfg.format === 'resistance') {
    const abs = Math.abs(value);
    let scaled = value;
    let unit = 'Ω';
    let digits = 0;
    if (abs >= 1_000_000) {
      scaled = value / 1_000_000;
      unit = 'MΩ';
      digits = 2;
    } else if (abs >= 1_000) {
      scaled = value / 1_000;
      unit = 'kΩ';
      digits = 1;
    }
    const text = scaled.toLocaleString(undefined, {
      minimumFractionDigits: 0,
      maximumFractionDigits: digits,
    });
    return {
      text: options?.includeUnit ? `${text} ${unit}` : text,
      unit,
    };
  }

  const text = value.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: cfg.decimals,
  });
  return {
    text: options?.includeUnit ? `${text} ${cfg.unit}` : text,
    unit: cfg.unit,
  };
}
