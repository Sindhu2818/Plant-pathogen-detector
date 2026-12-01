import { createEmptyReading, type SensorReading } from '../types';

interface WalkState {
  scd30Co2: number;
  scd30Temperature: number;
  scd30Humidity: number;
  bmeTemp: number;
  bmeHumidity: number;
  pressure: number;
  soilMoisture: number;
  soilRaw: number;
  ds18b20Temperature: number;
  ambientLight: number;
  r0_320c: number;
  r1_100c: number;
  r2_100c: number;
  r3_100c: number;
  r4_200c: number;
  r5_200c: number;
  r6_200c: number;
  r7_320c: number;
  r8_320c: number;
  r9_320c: number;
  mq2Gas: number;
}

const state: WalkState = {
  scd30Co2: 465,
  scd30Temperature: 26.2,
  scd30Humidity: 54.0,
  bmeTemp: 37.9,
  bmeHumidity: 34.8,
  pressure: 948.2,
  soilMoisture: 64.5,
  soilRaw: 2040,
  ds18b20Temperature: 25.1,
  ambientLight: 340,
  r0_320c: 430_000,
  r1_100c: 55_500_000,
  r2_100c: 52_100_000,
  r3_100c: 47_200_000,
  r4_200c: 3_120_000,
  r5_200c: 2_910_000,
  r6_200c: 2_780_000,
  r7_320c: 358_000,
  r8_320c: 392_000,
  r9_320c: 416_000,
  mq2Gas: 116,
};

function step(val: number, delta: number, min: number, max: number, decimals = 2): number {
  const next = Math.min(max, Math.max(min, val + (Math.random() - 0.5) * 2 * delta));
  const mult = 10 ** decimals;
  return Math.round(next * mult) / mult;
}

export function generateDemoReading(atMs = Date.now(), elapsedMs = 0): SensorReading {
  state.scd30Co2 = step(state.scd30Co2, 12, 395, 920, 0);
  state.scd30Temperature = step(state.scd30Temperature, 0.15, 22.0, 32.0, 2);
  state.scd30Humidity = step(state.scd30Humidity, 0.6, 35.0, 82.0, 1);
  state.bmeTemp = step(state.bmeTemp, 0.12, 35.0, 40.5, 2);
  state.bmeHumidity = step(state.bmeHumidity, 0.45, 28.0, 50.0, 2);
  state.pressure = step(state.pressure, 0.08, 943.0, 954.0, 2);
  state.soilMoisture = step(state.soilMoisture, 0.35, 10.0, 88.0, 1);
  state.soilRaw = Math.round(3180 - state.soilMoisture * 18);
  state.ds18b20Temperature = step(state.ds18b20Temperature, 0.08, 23.0, 28.5, 2);
  state.ambientLight = step(state.ambientLight, 28, 15, 2400, 1);

  state.r0_320c = step(state.r0_320c, 6500, 250_000, 560_000, 0);
  state.r1_100c = step(state.r1_100c, 850_000, 25_000_000, 78_000_000, 0);
  state.r2_100c = step(state.r2_100c, 800_000, 23_000_000, 74_000_000, 0);
  state.r3_100c = step(state.r3_100c, 750_000, 20_000_000, 68_000_000, 0);
  state.r4_200c = step(state.r4_200c, 55_000, 1_600_000, 4_600_000, 0);
  state.r5_200c = step(state.r5_200c, 50_000, 1_500_000, 4_300_000, 0);
  state.r6_200c = step(state.r6_200c, 48_000, 1_400_000, 4_100_000, 0);
  state.r7_320c = step(state.r7_320c, 5200, 210_000, 480_000, 0);
  state.r8_320c = step(state.r8_320c, 5500, 230_000, 510_000, 0);
  state.r9_320c = step(state.r9_320c, 5800, 250_000, 535_000, 0);

  state.mq2Gas = step(state.mq2Gas, 4.5, 40, 175, 1);
  const mq2Volt = Math.round((0.2 + (state.mq2Gas / 4095) * 3.3 * 1.45) * 10000) / 10000;

  const reading = createEmptyReading(new Date(atMs).toISOString(), elapsedMs, 'demo');
  Object.assign(reading, {
    ...state,
    mq2Voltage: mq2Volt,
    mq2Warm: 1,
  });
  reading.monotonicMs = atMs;
  return reading;
}

export function generateDemoHistory(count = 60): SensorReading[] {
  const now = Date.now();
  const intervalMs = 15_000;
  return Array.from({ length: count }, (_, i) => {
    const elapsedMs = i * intervalMs;
    const ts = now - (count - 1 - i) * intervalMs;
    return generateDemoReading(ts, elapsedMs);
  });
}
