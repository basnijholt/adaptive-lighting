import { DEFAULT_CONFIG } from './lighting.js';

const DAY = 1440;
const RUNTIME_OPTIONS = new Set(['sleep_mode', 'intensity']);

export const PRESETS = {
  factory: {},
  cozy: { max_color_temp: 4000, min_color_temp: 1900, min_brightness: 8, max_brightness: 85, intensity: 70 },
  smooth: { brightness_mode: 'tanh', color_temp_mode: 'tanh', brightness_mode_time_light: 5400, color_temp_mode_time_light: 7200 },
  night: { transition_until_sleep: true, sleep_color_temp: 1200, sleep_brightness: 5, color_temp_mode: 'tanh' },
  ember: { transition_until_sleep: true, sleep_rgb_or_color_temp: 'rgb_color', sleep_rgb_color: [255, 40, 10], intensity: 35, sleep_brightness: 3 },
  nordic: { sunrise_time: 210, sunset_time: 1320 },
};

export const same = (left, right) => Array.isArray(left)
  ? Array.isArray(right) && left.length === right.length && left.every((channel, i) => channel === right[i])
  : left === right;

export function encodeHash(config) {
  const delta = Object.fromEntries(Object.entries(config).filter(([key, value]) => !same(value, DEFAULT_CONFIG[key])));
  return Object.keys(delta).length ? `#${new URLSearchParams({ setup: JSON.stringify(delta) })}` : '';
}

export function decodeHash(hash, fields) {
  const source = new URLSearchParams(hash.slice(1)).get('setup');
  if (!source) return {};
  const input = JSON.parse(source);
  const result = {};
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw new Error('Invalid setup');
  for (const [key, value] of Object.entries(input)) {
    if (!fields.has(key)) continue;
    const { type, options } = fields.get(key);
    let valid;
    if (type === 'range') valid = Number.isFinite(value) && value >= options.min && value <= options.max && (value - options.min) % options.step === 0;
    if (type === 'choices') valid = typeof value === 'string' && Object.hasOwn(options, value);
    if (type === 'checkbox') valid = typeof value === 'boolean';
    if (type === 'time') valid = value === null || (Number.isInteger(value) && value >= 0 && value < DAY);
    if (type === 'color') valid = Array.isArray(value) && value.length === 3 && value.every((x) => Number.isInteger(x) && x >= 0 && x <= 255);
    if (!valid) throw new Error('Invalid setup');
    result[key] = value;
  }
  return result;
}

function yamlTime(minute) {
  const pad = (value) => String(value).padStart(2, '0');
  return `${pad(Math.floor(minute / 60))}:${pad(minute % 60)}:00`;
}

export function exportYaml(config, full = false) {
  const options = { ...DEFAULT_CONFIG, ...config };
  const baseline = { ...DEFAULT_CONFIG };
  for (const event of ['sunrise', 'sunset']) {
    const key = `${event}_time`;
    if (options[key] === DAY) {
      // HA does not accept 24:00; carry the extra day in the offset.
      options[key] = 0;
      options[`${event}_offset`] += 86_400;
    }
    // Export the base time when offsets or clamps depend on the simulated schedule.
    if (options[`${event}_offset`] || options[`min_${event}_time`] !== null || options[`max_${event}_time`] !== null) baseline[key] = null;
  }
  const lines = [];
  for (const [key, value] of Object.entries(options)) {
    // Unset clamps must be absent; HA validates any supplied value as a time.
    if (value === null || RUNTIME_OPTIONS.has(key) || (!full && same(value, baseline[key]))) continue;
    const yamlValue = key.endsWith('_time') ? yamlTime(value) : value;
    lines.push(`    ${key}: ${JSON.stringify(yamlValue)}`);
  }
  return ['adaptive_lighting:', '  - name: "Studio"', '    lights: []  # Add your light entities', ...lines].join('\n') + '\n';
}
