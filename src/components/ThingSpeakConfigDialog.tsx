import { useState, useEffect } from 'react';
import { Radio, X, RotateCcw, Plus, Trash2, CheckCircle2 } from 'lucide-react';
import {
  SENSOR_CONFIGS,
  SENSOR_GROUPS,
  type SensorKey,
  type ThingSpeakChannelConfig,
  type ThingSpeakStatusSummary,
} from '../types';
import {
  loadThingSpeakConfigs,
  saveThingSpeakConfigs,
  resetThingSpeakConfigs,
} from '../services/thingspeak';

interface ThingSpeakConfigDialogProps {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
  status: ThingSpeakStatusSummary;
}

const FIELD_NUMBERS = [1, 2, 3, 4, 5, 6, 7, 8] as const;

export function ThingSpeakConfigDialog({
  open,
  onClose,
  onSaved,
  status,
}: ThingSpeakConfigDialogProps) {
  const [channels, setChannels] = useState<ThingSpeakChannelConfig[]>([]);
  const [savedBanner, setSavedBanner] = useState(false);

  useEffect(() => {
    if (open) {
      setChannels(loadThingSpeakConfigs());
      setSavedBanner(false);
    }
  }, [open]);

  if (!open) return null;

  const updateChannel = (idx: number, patch: Partial<ThingSpeakChannelConfig>) => {
    setChannels((prev) => prev.map((ch, i) => (i === idx ? { ...ch, ...patch } : ch)));
  };

  const updateField = (idx: number, fieldNum: (typeof FIELD_NUMBERS)[number], sensorKey: string) => {
    setChannels((prev) =>
      prev.map((ch, i) => {
        if (i !== idx) return ch;
        const nextFields = { ...ch.fields };
        if (!sensorKey) {
          delete nextFields[fieldNum];
        } else {
          nextFields[fieldNum] = sensorKey as SensorKey;
        }
        return { ...ch, fields: nextFields };
      }),
    );
  };

  const addChannel = () => {
    const nextNum = channels.length + 1;
    setChannels((prev) => [
      ...prev,
      {
        id: `ch${Date.now()}`,
        label: `Channel ${nextNum} · Custom`,
        channelId: '',
        readApiKey: '',
        enabled: true,
        fields: {},
      },
    ]);
  };

  const removeChannel = (idx: number) => {
    setChannels((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSave = () => {
    saveThingSpeakConfigs(channels);
    setSavedBanner(true);
    onSaved();
    setTimeout(() => {
      onClose();
    }, 600);
  };

  const handleReset = () => {
    const defaults = resetThingSpeakConfigs();
    setChannels(defaults);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 backdrop-blur-sm p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="bg-white rounded-2xl border border-sage-200/50 shadow-soft-md w-full max-w-4xl max-h-[88vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-sage-100">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-sage-100 rounded-xl flex items-center justify-center">
              <Radio className="w-5 h-5 text-sage-600" />
            </div>
            <div>
              <h2 className="font-display text-lg font-semibold text-gray-800">
                Multi-Channel ThingSpeak Configuration
              </h2>
              <p className="text-xs text-gray-500 font-light">
                Map multiple 8-field ThingSpeak channels (BME688 10-step E-Nose, SCD30, Soil, MQ-2) & merge feeds automatically
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-gray-100 text-gray-400 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4 bg-cream-50/40">
          <div className="bg-sage-50/80 border border-sage-200/60 rounded-xl p-3.5 text-xs text-gray-600 leading-relaxed">
            <strong className="text-sage-800">ESP32 ThingSpeak MQTT Tip:</strong> Publish each channel to{' '}
            <code className="bg-white px-1.5 py-0.5 rounded border border-sage-200 text-sage-700">
              channels/&lt;CHANNEL_ID&gt;/publish
            </code>{' '}
            on <code className="bg-white px-1.5 py-0.5 rounded border border-sage-200 text-sage-700">mqtt3.thingspeak.com:1883</code>{' '}
            every ≥15 seconds. Feeds published within ±8 seconds across channels are automatically merged into a single row.
          </div>

          {channels.map((ch, idx) => {
            const liveInfo = status.channels.find((s) => s.id === ch.id);
            return (
              <div
                key={ch.id}
                className="bg-white rounded-xl border border-sage-200/60 p-4 shadow-sm space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 flex-1 min-w-[220px]">
                    <input
                      type="checkbox"
                      checked={ch.enabled}
                      onChange={(e) => updateChannel(idx, { enabled: e.target.checked })}
                      className="rounded border-sage-300 text-sage-600 focus:ring-sage-400"
                    />
                    <input
                      type="text"
                      value={ch.label}
                      onChange={(e) => updateChannel(idx, { label: e.target.value })}
                      className="text-sm font-semibold text-gray-800 bg-transparent border-b border-transparent hover:border-sage-200 focus:border-sage-400 focus:outline-none px-1 py-0.5 flex-1"
                    />
                  </div>

                  <div className="flex items-center gap-2">
                    {ch.channelId.trim() ? (
                      liveInfo?.online ? (
                        <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-green-50 text-green-700 border border-green-200">
                          Online
                        </span>
                      ) : liveInfo?.error ? (
                        <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-red-50 text-red-600 border border-red-200">
                          {liveInfo.error}
                        </span>
                      ) : (
                        <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-gray-100 text-gray-600">
                          Configured
                        </span>
                      )
                    ) : (
                      <span className="text-[11px] text-gray-400">Not set</span>
                    )}

                    {channels.length > 1 && (
                      <button
                        onClick={() => removeChannel(idx)}
                        title="Remove channel"
                        className="p-1 rounded-lg text-gray-400 hover:text-red-500 hover:bg-red-50 transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>

                {/* Credentials row */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-medium text-gray-500 mb-1">
                      ThingSpeak Channel ID
                    </label>
                    <input
                      type="text"
                      value={ch.channelId}
                      onChange={(e) => updateChannel(idx, { channelId: e.target.value })}
                      placeholder="e.g. 2748192"
                      className="w-full px-3 py-1.5 text-xs border border-sage-200/70 rounded-lg bg-sage-50/30 focus:outline-none focus:ring-2 focus:ring-sage-300"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-gray-500 mb-1">
                      Read API Key <span className="text-gray-400 font-normal">(leave blank if public)</span>
                    </label>
                    <input
                      type="password"
                      value={ch.readApiKey || ''}
                      onChange={(e) => updateChannel(idx, { readApiKey: e.target.value })}
                      placeholder="16-char ThingSpeak Read Key"
                      className="w-full px-3 py-1.5 text-xs border border-sage-200/70 rounded-lg bg-sage-50/30 focus:outline-none focus:ring-2 focus:ring-sage-300"
                    />
                  </div>
                </div>

                {/* Field 1-8 mapping */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
                  {FIELD_NUMBERS.map((fieldNum) => (
                    <div key={fieldNum}>
                      <label className="block text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-0.5">
                        Field {fieldNum}
                      </label>
                      <select
                        value={ch.fields[fieldNum] || ''}
                        onChange={(e) => updateField(idx, fieldNum, e.target.value)}
                        className="w-full px-2 py-1.5 text-xs border border-gray-200 rounded-lg bg-white text-gray-700 focus:outline-none focus:ring-1 focus:ring-sage-400"
                      >
                        <option value="">— Unused —</option>
                        {SENSOR_GROUPS.map((grp) => (
                          <optgroup key={grp.key} label={grp.shortLabel}>
                            {SENSOR_CONFIGS.filter((s) => s.group === grp.key).map((s) => (
                              <option key={s.key} value={s.key}>
                                {s.displayName} ({s.unit})
                              </option>
                            ))}
                          </optgroup>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}

          <button
            onClick={addChannel}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-medium bg-white border border-dashed border-sage-300 text-sage-700 hover:bg-sage-50 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Another ThingSpeak Channel
          </button>
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-sage-100 bg-white flex flex-wrap items-center justify-between gap-3">
          <button
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Reset to .env Defaults
          </button>

          <div className="flex items-center gap-2">
            {savedBanner && (
              <span className="inline-flex items-center gap-1 text-xs text-green-600 font-medium mr-2">
                <CheckCircle2 className="w-4 h-4" /> Saved!
              </span>
            )}
            <button
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium text-gray-600 bg-gray-50 border border-gray-200 rounded-xl hover:bg-gray-100 transition-colors"
            >
              Cancel
            </button>
            <button
              onClick={handleSave}
              className="px-4 py-2 text-xs font-semibold text-white bg-sage-600 rounded-xl hover:bg-sage-700 transition-colors shadow-sm"
            >
              Save & Reconnect
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
