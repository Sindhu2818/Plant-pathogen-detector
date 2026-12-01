/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_THINGSPEAK_BASE_URL?: string;
  readonly VITE_THINGSPEAK_RESULTS?: string;
  readonly VITE_THINGSPEAK_MERGE_WINDOW_MS?: string;
  readonly VITE_THINGSPEAK_CH1_ID?: string;
  readonly VITE_THINGSPEAK_CH1_READ_KEY?: string;
  readonly VITE_THINGSPEAK_CH2_ID?: string;
  readonly VITE_THINGSPEAK_CH2_READ_KEY?: string;
  readonly VITE_THINGSPEAK_CH3_ID?: string;
  readonly VITE_THINGSPEAK_CH3_READ_KEY?: string;
  readonly VITE_THINGSPEAK_CH4_ID?: string;
  readonly VITE_THINGSPEAK_CH4_READ_KEY?: string;
  readonly VITE_REFRESH_INTERVAL_MS?: string;
  readonly VITE_INACTIVITY_TIMEOUT_MS?: string;
  readonly VITE_ML_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
