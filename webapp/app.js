import { colorTemperatureToRgb, DEFAULT_CONFIG, simulateDay } from './lighting.js';
import { createCharts } from './charts.js';

const $ = (id) => document.getElementById(id);
const DAY = 1440;
const PLAY_DURATION = 12000;
const START_MINUTE = 870;
const MODES = { default: 'Default', linear: 'Linear', tanh: 'Tanh' };
const SEASONS = { equinox: [360, 1080], summer: [300, 1200], winter: [540, 900], arctic: [210, 1320] };
const PRESETS = {
  factory: {},
  cozy: { max_color_temp: 4000, min_color_temp: 1900, min_brightness: 8, max_brightness: 85, intensity: 70 },
  smooth: { brightness_mode: 'tanh', color_temp_mode: 'tanh', brightness_mode_time_light: 5400, color_temp_mode_time_light: 7200 },
  night: { transition_until_sleep: true, sleep_color_temp: 1200, sleep_brightness: 5, color_temp_mode: 'tanh' },
  ember: { transition_until_sleep: true, sleep_rgb_or_color_temp: 'rgb_color', sleep_rgb_color: [255, 40, 10], intensity: 35, sleep_brightness: 3 },
  nordic: { sunrise_time: 210, sunset_time: 1320 },
};
const PRESET_TIMES = { cozy: 1155, night: 1350, ember: 1395 };
const numberFormat = new Intl.NumberFormat('en-US');
const number = (value) => numberFormat.format(value);
const pad = (value) => String(value).padStart(2, '0');
const clock = (minute) => `${pad(Math.floor(minute / 60))}:${pad(Math.floor(minute % 60))}`;
const duration = (seconds) => {
  const minutes = Math.floor(Math.abs(seconds) / 60);
  const hours = Math.floor(minutes / 60);
  return `${seconds < 0 ? '−' : ''}${hours ? `${hours}h ${pad(minutes % 60)}` : minutes}m`;
};
const rgb = (channels) => `rgb(${channels.join(',')})`;
const hex = (channels) => `#${channels.map((channel) => channel.toString(16).padStart(2, '0')).join('')}`;
const same = (left, right) => Array.isArray(left)
  ? Array.isArray(right) && left.length === right.length && left.every((channel, i) => channel === right[i])
  : left === right;
const changes = (values) => Object.entries(values).filter(([key, value]) => !same(value, DEFAULT_CONFIG[key]));
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;

const fields = new Map();
function field(parent, key, label, type, options = {}) {
  const container = document.createElement(type === 'choices' ? 'fieldset' : 'div');
  container.className = `field ${type}-field`;
  container.id = `field-${key}`;
  const chip = `<code class="key">${key}</code>`;
  const caption = `<label for="${key}">${label}</label>`;
  const name = `id="${key}" name="${key}"`;
  const output = `<span class="field-output">${options.swatch ? '<i class="swatch" aria-hidden="true"></i>' : ''}<span data-value></span></span>`;
  if (type === 'choices') {
    container.innerHTML = `<legend class="field-title">${label}</legend>${chip}<div class="segmented">${Object.entries(options).map(([value, text]) =>
      `<label><input class="sr-only" type="radio" name="${key}" value="${value}">${text}</label>`).join('')}</div>`;
  } else if (type === 'checkbox') {
    container.innerHTML = `<div class="switch-row"><div><div class="field-title">${caption}</div>${chip}</div><input ${name} type="checkbox" class="switch" role="switch"></div>`;
  } else if (type === 'range') {
    container.innerHTML = `<div class="field-title">${caption}${output}</div>${chip}<input ${name} class="range" type="range" min="${options.min}" max="${options.max}" step="${options.step}">`;
  } else {
    container.innerHTML = `<div><div class="field-title">${caption}</div>${chip}</div>${type === 'color' ? output : ''}<input ${name} type="${type}">`;
  }
  parent.append(container);
  fields.set(key, { type, options, inputs: [...container.querySelectorAll('input')], output: container.querySelector('[data-value]'), swatch: container.querySelector('.swatch') });
}
const pct = { min: 1, max: 100, step: 1, format: (value) => `${value}%` };
const kelvin = { min: 1000, max: 10000, step: 1, format: (value) => `${number(value)} K`, swatch: true };
const ramp = { min: 0, max: 18000, step: 60, format: duration };
const offset = { min: -43200, max: 43200, step: 60, format: duration };
const eventTime = { min: 0, max: DAY, step: 15, format: clock };

for (const [kind, panel, bounds] of [['brightness', $('brightness-fields'), pct], ['color_temp', $('temperature-fields'), kelvin]]) {
  field(panel, `${kind}_mode`, 'Curve mode', 'choices', MODES);
  field(panel, `min_${kind}`, kind === 'brightness' ? 'Minimum brightness' : 'Warm endpoint', 'range', bounds);
  field(panel, `max_${kind}`, kind === 'brightness' ? 'Maximum brightness' : 'Cool endpoint', 'range', bounds);
  const context = document.createElement('div');
  context.id = `${kind}-ramps`;
  context.className = 'context';
  field(context, `${kind}_mode_time_dark`, 'Ramp in darkness', 'range', ramp);
  field(context, `${kind}_mode_time_light`, 'Ramp in daylight', 'range', ramp);
  panel.append(context);
}
const sleep = $('sleep-fields');
field(sleep, 'sleep_mode', 'Preview sleep mode', 'checkbox');
field(sleep, 'transition_until_sleep', 'Blend toward sleep at night', 'checkbox');
field(sleep, 'sleep_brightness', 'Sleep brightness', 'range', pct);
field(sleep, 'sleep_rgb_or_color_temp', 'Sleep color source', 'choices', { color_temp: 'Color Temp', rgb_color: 'RGB Color' });
field(sleep, 'sleep_color_temp', 'Sleep temperature', 'range', kelvin);
field(sleep, 'sleep_rgb_color', 'Sleep color', 'color');
const intensity = $('intensity-fields');
field(intensity, 'intensity', 'Adaptive intensity', 'range', { ...pct, min: 0 });
field(intensity, 'intensity_floor', 'At 0% intensity', 'choices', { sleep: 'Sleep', minimum: 'Minimum' });
intensity.append($('intensity-hint'));
const sun = $('sun-fields');
field(sun, 'sunrise_time', 'Sunrise', 'range', eventTime);
field(sun, 'sunset_time', 'Sunset', 'range', eventTime);
sun.append(sun.querySelector('.seasons'), sun.querySelector('.advanced'), sun.querySelector('.field-hint'));
const schedule = $('schedule-fields');
for (const event of ['sunrise', 'sunset']) {
  field(schedule, `${event}_offset`, `${event === 'sunrise' ? 'Sunrise' : 'Sunset'} offset`, 'range', offset);
  field(schedule, `min_${event}_time`, `Earliest ${event}`, 'time');
  field(schedule, `max_${event}_time`, `Latest ${event}`, 'time');
}

let config = { ...DEFAULT_CONFIG };
let day;
let minute = START_MINUTE;
let playFrame;
let scrubFrame;
let pendingMinute;
let scheduleValid = true;
let toastTimeout;
const comparison = { color_temp: false, brightness: null };
const root = document.documentElement;
const prefersDark = matchMedia('(prefers-color-scheme: dark)');
let manualTheme;
try { manualTheme = ['light', 'dark'].includes(localStorage.getItem('al-studio-theme')); } catch {}
const charts = createCharts((at) => seek(at));
const room = $('room').closest('.hero');
const timeInput = $('time-scrubber');
const markerLabels = { sunrise: 'Sunrise', solar_noon: 'Noon', sunset: 'Sunset' };
const markers = $('time-markers');
let markerKey;
const runtime = new Set(['sleep_mode', 'intensity']);

function decodeHash() {
  const source = new URLSearchParams(location.hash.slice(1)).get('setup');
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

function showToast(message) {
  const toast = $('toast');
  const dialog = $('yaml-dialog');
  (dialog.open ? dialog : document.body).append(toast);
  clearTimeout(toastTimeout);
  toast.hidden = false;
  toast.textContent = message;
  toastTimeout = window.setTimeout(() => { toast.hidden = true; }, 3300);
}

function renderControls() {
  for (const [key, { type, inputs, options, output, swatch }] of fields) {
    const value = config[key];
    const [input] = inputs;
    if (type === 'choices') inputs.forEach((radio) => { radio.checked = radio.value === value; });
    if (type === 'checkbox') input.checked = value;
    if (type === 'time') {
      const time = value === null ? '' : clock(value);
      if (input.value !== time) input.value = time;
    }
    if (type === 'color') { input.value = hex(value); output.textContent = value.join(', '); }
    if (type === 'range') {
      input.value = value;
      input.style.setProperty('--progress', `${100 * (value - options.min) / (options.max - options.min)}%`);
      output.textContent = options.format(value);
      input.setAttribute('aria-valuetext', output.textContent);
      if (swatch) swatch.style.setProperty('--swatch', rgb(colorTemperatureToRgb(value)));
    }
  }
  for (const kind of ['brightness', 'color_temp']) $(`${kind}-ramps`).hidden = config[`${kind}_mode`] === 'default';
  const rgbSleep = config.sleep_rgb_or_color_temp === 'rgb_color';
  $('field-sleep_color_temp').hidden = rgbSleep;
  $('field-sleep_rgb_color').hidden = !rgbSleep;
  const hint = $('intensity-hint');
  hint.textContent = config.sleep_mode ? 'Sleep mode bypasses the intensity dial.'
    : config.transition_until_sleep && config.intensity_floor === 'minimum' ? 'Night blend overrides the floor to Sleep.' : '';
  hint.hidden = !hint.textContent;
  $('presets').value = Object.keys(PRESETS).find((key) => Object.entries(config).every(([name, value]) =>
    same(value, PRESETS[key][name] ?? DEFAULT_CONFIG[name]))) || 'custom';
  document.querySelectorAll('[data-season]').forEach((button) => {
    button.setAttribute('aria-pressed', same(SEASONS[button.dataset.season], [config.sunrise_time, config.sunset_time]));
  });
}

function makeDay(options) {
  const result = simulateDay(options);
  if (!options.sleep_mode || options.sleep_rgb_or_color_temp !== 'color_temp') return result;
  // The integration reports both targets in sleep mode; the fixture uses Kelvin here.
  const color = colorTemperatureToRgb(options.sleep_color_temp).map(Math.round);
  const applied = (sample) => ({ ...sample, rgb_color: color });
  return { ...result, series: result.series.map(applied), evaluateAtMinute: (at) => applied(result.evaluateAtMinute(at)) };
}

function setChartData(current) {
  const enabled = { color_temp: comparison.color_temp, brightness: comparison.brightness ?? current.brightness_mode !== 'default' };
  for (const [kind, id] of [['color_temp', 'temperature'], ['brightness', 'brightness']]) {
    const mode = current[`${kind}_mode`];
    const toggle = $(`compare-${id}`);
    const showComparison = enabled[kind] && !current.sleep_mode;
    const showNormal = current.intensity < 100 && !current.sleep_mode;
    $(`${id}-mode`).textContent = current.sleep_mode ? 'Sleep' : MODES[mode];
    toggle.disabled = current.sleep_mode || !scheduleValid;
    toggle.setAttribute('aria-pressed', showComparison);
    const legend = $(`${id}-legend`);
    const items = [['active', `${MODES[mode]} · active`]];
    if (showComparison) items.push(...Object.entries(MODES).filter(([key]) => key !== mode));
    if (showNormal) items.push(['normal', '100% reference']);
    legend.innerHTML = items.map(([key, text]) => `<span class="legend-item legend-${key}">${text}</span>`).join('');
    legend.hidden = items.length === 1;
  }
  charts.update(current, day, enabled);
}

function positionMarkers() {
  const timelineWidth = markers.clientWidth;
  // Keep all three event times distinct even with unusually short daylight.
  let edge = -6;
  const labels = [...markers.children].sort((a, b) => a.offsetLeft - b.offsetLeft);
  const positioned = labels.map((label) => {
    const width = label.offsetWidth;
    const start = Math.max(label.offsetLeft - width / 2, edge);
    edge = start + width + 5;
    return { label, start, width };
  });
  edge = timelineWidth + 6;
  for (const { label, start, width } of positioned.reverse()) {
    const left = Math.min(start, edge - width);
    label.style.translate = `${left - label.offsetLeft}px 0`;
    label.style.setProperty('--tick', `${label.offsetLeft - left}px`);
    edge = left - 5;
  }
}

function updateMarkers() {
  const key = Object.keys(markerLabels).map((event) => day.events[event]).join(',');
  if (key === markerKey) return;
  markerKey = key;
  markers.innerHTML = Object.entries(markerLabels).map(([event, label]) => {
    const at = day.events[event];
    return `<span style="--at:${at / DAY * 100}%"><b>${label}</b> ${clock(at)}</span>`;
  }).join('');
  requestAnimationFrame(positionMarkers);
}

function renderDay() {
  let activeConfig = config;
  const warning = $('schedule-error');
  try {
    day = makeDay(config);
    warning.hidden = true;
    scheduleValid = true;
  } catch (error) {
    scheduleValid = false;
    warning.textContent = `${error.message} Preview paused until the schedule is valid.`;
    warning.hidden = false;
    pause();
    cancelSeek();
    if (day) {
      $('play').disabled = timeInput.disabled = true;
      $('compare-brightness').disabled = $('compare-temperature').disabled = true;
      $('export').disabled = true;
      return;
    }
    activeConfig = DEFAULT_CONFIG;
    day = makeDay(activeConfig);
  }
  $('play').disabled = timeInput.disabled = $('export').disabled = !scheduleValid;
  setChartData(activeConfig);
  timeInput.style.setProperty('--range-track', `linear-gradient(90deg,${day.series.filter((sample, i) => i % 4 === 0 || sample.minute === DAY)
    .map((sample) => `${rgb(sample.rgb_color)} ${sample.minute / DAY * 100}%`).join(',')})`);
  updateMarkers();
  showMinute(minute);
}

function phase(at, position) {
  if (position < 0) return 'Night';
  const sinceRise = (at - day.events.sunrise + DAY) % DAY;
  const toSunset = (day.events.sunset - at + DAY) % DAY;
  if (sinceRise < 1) return 'Sunrise';
  if (toSunset < 1) return 'Sunset';
  const fromNoon = Math.abs(at - day.events.solar_noon);
  if (Math.min(fromNoon, DAY - fromNoon) < 20) return 'Solar noon';
  if (toSunset < 60) return 'Golden hour';
  return sinceRise <= toSunset ? 'Morning' : 'Afternoon';
}

function showMinute(at) {
  minute = Math.min(DAY, Math.max(0, at));
  const sample = day.evaluateAtMinute(minute);
  const { brightness_pct: brightness, color_temp_kelvin: temp, color_temp_mired: mired, rgb_color: channels, sun_position: position } = sample;
  const strength = Math.sqrt(brightness / 100);
  const light = rgb(channels);
  room.style.setProperty('--lamp', light);
  room.style.setProperty('--glow', strength);
  room.style.setProperty('--spread', 0.58 + 0.47 * strength);
  room.style.setProperty('--bulb', 0.18 + 0.82 * strength);
  room.style.setProperty('--aura', strength * 0.10);
  $('live-brightness').firstChild.nodeValue = `${Number(brightness.toFixed(1))}`;
  $('live-temperature').firstChild.nodeValue = `${number(temp)} `;
  $('live-mired').textContent = `${mired} mired`;
  $('live-rgb').textContent = channels.join(', ');
  $('rgb-badge').hidden = !sample.force_rgb_color;
  $('live-sun').textContent = `${position >= 0 ? '+' : ''}${position.toFixed(2)}`;
  $('live-phase').textContent = phase(minute % DAY, position);
  $('time-label').value = clock(minute);
  timeInput.value = minute;
  timeInput.setAttribute('aria-valuetext', clock(minute));
  charts.scrub(minute, sample);
}

function togglePlayButton(playing) {
  const button = $('play');
  const label = playing ? 'Pause 24-hour cycle' : 'Play 24-hour cycle';
  button.title = label;
  button.setAttribute('aria-label', label);
  button.innerHTML = icon(playing ? 'pause' : 'play');
}

function pause() {
  if (playFrame === undefined) return;
  cancelAnimationFrame(playFrame);
  playFrame = undefined;
  togglePlayButton(false);
}

function cancelSeek() {
  if (scrubFrame !== undefined) cancelAnimationFrame(scrubFrame);
  scrubFrame = pendingMinute = undefined;
}

function play() {
  const origin = performance.now() - minute / DAY * PLAY_DURATION;
  togglePlayButton(true);
  const tick = (now) => {
    showMinute(((now - origin) % PLAY_DURATION) / PLAY_DURATION * DAY);
    playFrame = requestAnimationFrame(tick);
  };
  playFrame = requestAnimationFrame(tick);
}

function seek(at) {
  if (!scheduleValid) return;
  pause();
  pendingMinute = at;
  if (scrubFrame !== undefined) return;
  scrubFrame = requestAnimationFrame(() => {
    const next = pendingMinute;
    scrubFrame = pendingMinute = undefined;
    showMinute(next);
  });
}

function applyConfig(next) {
  config = { ...DEFAULT_CONFIG, ...next };
  if (location.hash.startsWith('#setup=')) history.replaceState(null, '', location.pathname + location.search);
  renderControls();
  renderDay();
}

$('controls').addEventListener('submit', (event) => event.preventDefault());
$('controls').addEventListener('input', ({ target }) => {
  const spec = fields.get(target.name);
  if (!spec) return;
  let value = target.value;
  if (spec.type === 'range') value = target.valueAsNumber;
  if (spec.type === 'checkbox') value = target.checked;
  if (spec.type === 'color') value = value.slice(1).match(/../g).map((pair) => parseInt(pair, 16));
  if (spec.type === 'time') value = value ? target.valueAsNumber / 60000 : null;
  applyConfig({ ...config, [target.name]: value });
});
$('presets').addEventListener('change', ({ target }) => {
  pause();
  cancelSeek();
  minute = PRESET_TIMES[target.value] ?? START_MINUTE;
  applyConfig(PRESETS[target.value]);
});
$('reset').addEventListener('click', () => {
  pause();
  cancelSeek();
  minute = START_MINUTE;
  comparison.color_temp = false;
  comparison.brightness = null;
  applyConfig({});
  showToast('Factory defaults restored');
});
for (const button of document.querySelectorAll('[data-season]')) button.addEventListener('click', () => {
  const [sunrise_time, sunset_time] = SEASONS[button.dataset.season];
  applyConfig({ ...config, sunrise_time, sunset_time });
});
for (const [id, kind] of [['temperature', 'color_temp'], ['brightness', 'brightness']]) $(`compare-${id}`).addEventListener('click', ({ currentTarget }) => {
  comparison[kind] = currentTarget.getAttribute('aria-pressed') !== 'true';
  setChartData(config);
});
$('play').addEventListener('click', () => {
  cancelSeek();
  if (playFrame !== undefined) pause();
  else play();
});
timeInput.addEventListener('input', () => seek(timeInput.valueAsNumber));
// `step=any` keeps the thumb smooth during playback; give its keyboard controls explicit minute steps.
timeInput.addEventListener('keydown', (event) => {
  const increments = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -60, PageUp: 60 };
  const at = event.key === 'Home' ? 0 : event.key === 'End' ? DAY : Math.round(pendingMinute ?? minute) + increments[event.key];
  if (Number.isFinite(at) && !event.altKey && !event.ctrlKey && !event.metaKey) {
    event.preventDefault();
    seek(at);
  }
});

function themeButton() {
  const dark = root.dataset.theme === 'dark';
  const label = `Switch to ${dark ? 'light' : 'dark'} theme`;
  const button = $('theme');
  button.innerHTML = icon(dark ? 'sun' : 'moon');
  button.title = label;
  button.setAttribute('aria-label', label);
}
function setTheme(theme) {
  root.dataset.theme = theme;
  themeButton();
  charts.refreshTheme();
}
$('theme').addEventListener('click', () => {
  const theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  manualTheme = true;
  try { localStorage.setItem('al-studio-theme', theme); } catch {}
  setTheme(theme);
});
prefersDark.addEventListener('change', ({ matches }) => { if (!manualTheme) setTheme(matches ? 'dark' : 'light'); });

function yamlConfig(full) {
  const options = { ...config };
  const baseline = { ...DEFAULT_CONFIG };
  for (const event of ['sunrise', 'sunset']) {
    const key = `${event}_time`;
    if (options[key] === DAY) {
      // HA's clock parser takes HH:MM:SS, not 24:00. Keep next-day semantics via the offset.
      options[key] = 0;
      options[`${event}_offset`] += 86400;
    }
    // Offsets/clamps depend on whether the base time is fixed or astronomical.
    if (options[`${event}_offset`] || options[`min_${event}_time`] !== null || options[`max_${event}_time`] !== null) baseline[key] = null;
  }
  const entries = Object.entries(options).filter(([key, value]) => !runtime.has(key) && (full || !same(value, baseline[key])));
  const lines = entries.map(([key, value]) => {
    const formatted = key.endsWith('_time') ? JSON.stringify(value === null ? 'None' : `${clock(value)}:00`) : JSON.stringify(value);
    return `    ${key}: ${formatted}`;
  });
  return ['adaptive_lighting:', '  - name: "Studio"', '    lights: []  # Add your light entities', ...lines].join('\n') + '\n';
}

const yamlDialog = $('yaml-dialog');
function renderYaml() {
  const full = yamlDialog.querySelector('[name="export-scope"]:checked').value === 'full';
  $('yaml-output').value = yamlConfig(full);
  const notes = [full ? 'Full config includes every simulator option accepted in YAML.' : 'Compares against simulator defaults. Unchanged sun times use local astronomy in Home Assistant.'];
  if (config.sleep_mode) notes.push('Turn on the Sleep Mode switch in Home Assistant.');
  if (config.intensity !== 100) notes.push(`Set the Intensity number entity to ${config.intensity}%.`);
  $('yaml-note').textContent = notes.join(' ');
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch {}
  const active = document.activeElement;
  const temp = document.createElement('textarea');
  temp.value = text;
  temp.className = 'sr-only';
  (yamlDialog.open ? yamlDialog : document.body).append(temp);
  temp.select();
  let copied = false;
  try { copied = document.execCommand('copy'); } catch {}
  temp.remove();
  active?.focus();
  return copied;
}
$('export').addEventListener('click', () => { renderYaml(); yamlDialog.showModal(); });
yamlDialog.addEventListener('change', renderYaml);
$('copy-yaml').addEventListener('click', async () => {
  const text = $('yaml-output');
  if (await copy(text.value)) showToast('YAML copied to clipboard');
  else { text.select(); showToast('Clipboard unavailable. Copy the selected YAML.'); }
});
$('share').addEventListener('click', async () => {
  const url = new URL(location.href);
  const delta = changes(config);
  url.hash = delta.length ? new URLSearchParams({ setup: JSON.stringify(Object.fromEntries(delta)) }).toString() : '';
  history.replaceState(null, '', url);
  showToast(await copy(url.href) ? 'Share link copied to clipboard' : 'Copy the share link from the address bar');
});

function loadHash() {
  try { config = { ...DEFAULT_CONFIG, ...decodeHash() }; }
  catch { config = { ...DEFAULT_CONFIG }; showToast('This share link was invalid. Factory defaults loaded.'); }
  renderControls();
  renderDay();
}
window.addEventListener('hashchange', () => {
  pause();
  cancelSeek();
  loadHash();
});
for (const link of document.querySelectorAll('.mobile-tune')) link.addEventListener('click', (event) => {
  event.preventDefault();
  const target = link.hash === '#controls' ? $('brightness-controls').querySelector('summary') : $('live-studio');
  target.focus();
  target.scrollIntoView({ block: 'start' });
});
new ResizeObserver(positionMarkers).observe(markers);
const refreshFonts = () => { charts.refreshTheme(); positionMarkers(); };
document.fonts.ready.then(refreshFonts);
document.fonts.addEventListener('loadingdone', refreshFonts);
themeButton();
loadHash();
