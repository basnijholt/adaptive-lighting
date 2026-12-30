import { simulateDay } from './lighting.js';

const DAY = 1440;
const LEFT = 47;
const RIGHT = 19;
const AMBER = '#e99a42';
const MODES = {
  default: ['muted', [2, 4]],
  linear: ['accent', [7, 4]],
  tanh: ['night', [7, 3, 2, 3]],
};
const FIELDS = { color_temp: 'color_temp_kelvin', brightness: 'brightness_pct', sun: 'sun_position' };
const EVENTS = { sunrise: 'SR', solar_noon: 'Noon', sunset: 'SS', solar_midnight: 'MN' };
const FALLBACK_THEME = {
  text: '#f5f0e9', muted: '#aaa3b7', border: '#454050', accent: '#b38ce8',
  surface: '#211c2a', night: '#8484e5', mono: 'ui-monospace, monospace',
};

const clamp = (x, low, high) => Math.min(high, Math.max(low, x));
const clock = (minute) => `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(Math.floor(minute % 60)).padStart(2, '0')}`;
const wrap = (minute) => ((minute % DAY) + DAY) % DAY;
const rgb = (channels) => `rgb(${channels.join(', ')})`;

function throughMidnight(series) {
  // Some sampling intervals end just before midnight. Close the display at 24:00.
  if (series.length && series.at(-1).minute < DAY) return [...series, { ...series[0], minute: DAY }];
  return series;
}

function domain(kind, values) {
  if (kind === 'sun') return [-1, 1, 1];
  if (kind === 'brightness') return [0, 100, 25];
  const min = Math.min(...values);
  const max = Math.max(...values);
  const pad = Math.max(250, (max - min) * 0.09);
  const raw = (max - min + 2 * pad) / 4;
  const exp = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].find((n) => n * exp >= raw) * exp;
  return [Math.max(0, Math.floor((min - pad) / step) * step), Math.ceil((max + pad) / step) * step, step];
}

function line(ctx, x1, y1, x2, y2) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}

function trace(ctx, p, series, baseline) {
  ctx.beginPath();
  series.forEach((point, index) => {
    const x = p.x(point.minute), y = p.y(point[p.field]);
    if (index) ctx.lineTo(x, y);
    else ctx.moveTo(x, y);
  });
  if (baseline !== undefined) {
    ctx.lineTo(p.right, baseline);
    ctx.lineTo(p.left, baseline);
    ctx.closePath();
  }
}

function stroke(ctx, p, series, color, width, alpha = 1, dash = []) {
  ctx.save();
  Object.assign(ctx, { strokeStyle: color, lineWidth: width, globalAlpha: alpha, lineJoin: 'round', lineCap: 'round' });
  ctx.setLineDash(dash);
  trace(ctx, p, series);
  ctx.stroke();
  ctx.restore();
}

function fill(ctx, p, series, baseline, color, alpha = 1) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.globalAlpha = alpha;
  trace(ctx, p, series, baseline);
  ctx.fill();
  ctx.restore();
}

function spectrum(ctx, p, series, getColor) {
  const gradient = ctx.createLinearGradient(p.left, 0, p.right, 0);
  for (const point of series) gradient.addColorStop(clamp(point.minute / DAY, 0, 1), getColor(point));
  return gradient;
}

function fade(ctx, from, to, color) {
  const gradient = ctx.createLinearGradient(0, from, 0, to);
  gradient.addColorStop(0, color);
  gradient.addColorStop(1, 'transparent');
  return gradient;
}

function windows(config, events, kind) {
  if (!['linear', 'tanh'].includes(config[`${kind}_mode`]) || config.sleep_mode) return [];
  const dark = Math.max(0, +(config[`${kind}_mode_time_dark`] ?? 900) / 60);
  const light = Math.max(0, +(config[`${kind}_mode_time_light`] ?? 3600) / 60);
  const { sunrise, sunset } = events;
  return [
    { from: sunrise - dark, to: sunrise, dark: true, anchor: sunrise - dark },
    { from: sunrise, to: sunrise + light, dark: false, anchor: sunrise + light },
    { from: sunset - light, to: sunset, dark: false, anchor: sunset - light },
    { from: sunset, to: sunset + dark, dark: true, anchor: sunset + dark },
  ].filter(({ from, to }) => Number.isFinite(from) && Number.isFinite(to) && (dark || light));
}

function grid(ctx, p, theme, events, ranges, guides) {
  const { left, right, top, bottom, x, y, min, max, step, kind, sx } = p;
  ctx.font = `10px ${theme.mono}`;
  ctx.textBaseline = 'middle';
  for (const { from, to, dark } of ranges) {
    const start = wrap(from), end = start + Math.min(DAY, to - from);
    ctx.fillStyle = dark ? theme.night : AMBER;
    ctx.globalAlpha = dark ? 0.14 : 0.12;
    ctx.fillRect(x(start), top, x(Math.min(DAY, end)) - x(start), bottom - top);
    if (end > DAY) ctx.fillRect(left, top, x(end - DAY) - left, bottom - top);
  }
  ctx.globalAlpha = 1;
  ctx.strokeStyle = theme.border;
  ctx.fillStyle = theme.muted;
  ctx.textAlign = 'right';
  ctx.lineWidth = 1;
  for (let value = min; value <= max; value += step) {
    const tick = kind === 'color_temp' && value >= 1000 ? `${value / 1000}k`
      : kind === 'brightness' ? `${value}%` : String(value);
    ctx.fillText(tick, left - 8, y(value));
    line(ctx, left, y(value), right, y(value));
  }
  const interval = right - left < 375 ? 360 : 180;
  const pixel = (px) => (Math.round(px * sx - 0.5) + 0.5) / sx;
  ctx.lineWidth = 1 / sx;
  for (let minute = 0; minute <= DAY; minute += interval) {
    ctx.textAlign = minute === 0 ? 'left' : minute === DAY ? 'right' : 'center';
    ctx.fillText(clock(minute), x(minute), bottom + 15);
    line(ctx, pixel(x(minute)), top, pixel(x(minute)), bottom);
  }
  const labels = Object.entries(EVENTS).filter(([key]) => Number.isFinite(events[key])).map(([key, text]) => ({
    x: x(events[key]), text, width: ctx.measureText(text).width + 8,
    color: key === 'solar_midnight' ? theme.night : key === 'solar_noon' ? theme.muted : AMBER,
  })).sort((a, b) => a.x - b.x);
  let edge = left - 5;
  for (const label of labels) {
    ctx.strokeStyle = label.color;
    ctx.globalAlpha = 0.58;
    ctx.setLineDash([3, 4]);
    line(ctx, pixel(label.x), top, pixel(label.x), bottom);
    label.left = Math.max(edge, label.x - label.width / 2);
    edge = label.left + label.width;
  }
  edge = right + 5;
  ctx.textAlign = 'center';
  ctx.globalAlpha = 1;
  for (const label of labels.reverse()) {
    edge = Math.min(label.left, edge - label.width);
    ctx.fillStyle = label.color;
    ctx.fillText(label.text, edge + label.width / 2, 8);
  }
  ctx.textAlign = 'right';
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  let lastY = -Infinity;
  for (const [value, label] of guides) {
    const guideY = y(value);
    ctx.strokeStyle = ctx.fillStyle = label.includes('SLEEP') ? theme.night : theme.muted;
    ctx.globalAlpha = 0.55;
    line(ctx, left, guideY, right, guideY);
    const labelY = clamp(guideY - 8, top + 8, bottom - 8);
    if (labelY - lastY < 13) continue;
    ctx.globalAlpha = 1;
    ctx.fillText(label, right - 5, labelY);
    lastY = labelY;
  }
  ctx.globalAlpha = 1;
  ctx.setLineDash([]);
}

function dot(ctx, x, y, radius, color, outline) {
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, 2 * Math.PI);
  ctx.fillStyle = color;
  ctx.strokeStyle = outline;
  ctx.lineWidth = 1.5;
  ctx.fill();
  ctx.stroke();
}

function plot(ctx, p, theme, series, config, ranges, references, evaluateAtMinute) {
  const { kind, left, right, top, bottom, x, y } = p;
  ctx.save();
  ctx.beginPath();
  ctx.rect(left, top - 2, right - left, bottom - top + 4);
  ctx.clip();
  if (kind === 'sun') {
    const horizon = y(0);
    for (const [start, end, color] of [[top - 2, horizon, AMBER], [horizon, bottom + 2, theme.night]]) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(left, start, right - left, end - start);
      ctx.clip();
      fill(ctx, p, series, horizon, fade(ctx, start < horizon ? top : bottom, horizon, color), 0.56);
      stroke(ctx, p, series, color, 2);
      ctx.restore();
    }
  } else {
    const temperature = kind === 'color_temp';
    const color = temperature ? spectrum(ctx, p, series, (s) => rgb(s.rgb_color)) : AMBER;
    fill(ctx, p, series, bottom, temperature ? color : fade(ctx, top, bottom, color), temperature ? 0.25 : 0.52);
    for (const [mode, data] of references) {
      const [tint, dash] = MODES[mode] ?? ['text', [2, 5]];
      stroke(ctx, p, data, theme[tint], 1.45, mode === 'normal' ? 0.60 : 0.90, dash);
    }
    stroke(ctx, p, series, theme.text, 3.8, 0.27);
    stroke(ctx, p, series, color, 2.2);
    if (kind === 'brightness' && config.brightness_mode === 'tanh') {
      const { min_brightness: min = 1, max_brightness: max = 100, sleep_brightness: sleep = 1 } = config;
      const floor = config.intensity_floor === 'minimum' && !config.transition_until_sleep ? min : sleep;
      const strength = clamp(+(config.intensity ?? 100), 0, 100) / 100;
      for (const range of ranges) {
        const value = min + (max - min) * (range.dark ? 0.05 : 0.95);
        const at = wrap(range.anchor);
        const anchorValue = floor + (value - floor) * strength;
        // Overlapping dawn/dusk ramps can hide an anchor on the inactive branch.
        if (Math.abs(evaluateAtMinute(at).brightness_pct - anchorValue) < 1e-7) {
          dot(ctx, x(at), y(anchorValue), 2.8, theme.surface, AMBER);
        }
      }
    }
  }
  ctx.restore();
  if (kind === 'color_temp') {
    ctx.fillStyle = spectrum(ctx, p, series, (s) => rgb(s.rgb_color));
    ctx.beginPath();
    ctx.roundRect(left, 17, right - left, 9, 4.5);
    ctx.fill();
  }
}

function readout(ctx, p, theme, minute, sample) {
  const value = sample?.[p.field];
  if (!Number.isFinite(value)) return;
  const { x, y, right, top, bottom, kind, sx } = p;
  const px = x(minute), py = clamp(y(value), top, bottom);
  const tint = kind === 'color_temp' ? rgb(sample.rgb_color) : kind === 'sun' && value < 0 ? theme.night : AMBER;
  ctx.strokeStyle = theme.text;
  ctx.lineWidth = 1 / sx;
  ctx.globalAlpha = 0.48;
  const vertical = (Math.round(px * sx - 0.5) + 0.5) / sx;
  line(ctx, vertical, kind === 'color_temp' ? 17 : top, vertical, bottom);
  ctx.globalAlpha = 1;
  dot(ctx, px, py, 4, tint, theme.text);
  const formatted = kind === 'color_temp' ? `${value.toLocaleString('en-US')} K`
    : kind === 'brightness' ? `${+value.toFixed(1)}%` : `${value > 0 ? '+' : ''}${value.toFixed(2)}`;
  const text = `${clock(minute)}  ·  ${formatted}`;
  ctx.font = `11px ${theme.mono}`;
  const width = ctx.measureText(text).width + 16;
  const tx = clamp(px + 10 + width > right ? px - 10 - width : px + 10, 2, right - width + 8);
  const ty = clamp(py - 28, top + 2, bottom - 24);
  ctx.beginPath();
  ctx.roundRect(tx, ty, width, 22, 6);
  ctx.fillStyle = theme.surface;
  ctx.strokeStyle = theme.border;
  ctx.fill();
  ctx.stroke();
  Object.assign(ctx, { fillStyle: theme.text, textAlign: 'left', textBaseline: 'middle' });
  ctx.fillText(text, tx + 8, ty + 11);
}

export function createCharts(onScrub) {
  const charts = Object.entries(FIELDS).map(([kind, field]) => {
    const canvas = document.querySelector(`#${kind === 'color_temp' ? 'temperature' : kind}-chart`);
    const cache = document.createElement('canvas');
    return { kind, field, canvas, cache, ctx: canvas.getContext('2d'), staticCtx: cache.getContext('2d') };
  });
  let config, series, events, evaluateAtMinute, theme, minute, sample;
  let references = {};
  let queued = false;
  function paint(chart) {
    const { ctx, p, cache } = chart;
    if (!p) return;
    ctx.resetTransform();
    ctx.clearRect(0, 0, cache.width, cache.height);
    ctx.drawImage(cache, 0, 0);
    ctx.setTransform(p.sx, 0, 0, p.sy, 0, 0);
    readout(ctx, p, theme, minute, sample);
  }
  function rebuild() {
    if (!series?.length) return;
    const style = getComputedStyle(charts[0].canvas);
    theme = Object.fromEntries(Object.entries(FALLBACK_THEME).map(([key, value]) => [key, style.getPropertyValue(`--${key}`).trim() || value]));
    const dimensions = charts.map(({ canvas }) => canvas.getBoundingClientRect());
    for (const [i, chart] of charts.entries()) {
      const { canvas, cache, staticCtx: ctx, kind, field } = chart;
      const { width, height } = dimensions[i];
      if (width <= LEFT + RIGHT || height < 65) { chart.p = null; continue; }
      const dpr = window.devicePixelRatio || 1;
      const dw = Math.round(width * dpr), dh = Math.round(height * dpr);
      if (canvas.width !== dw || canvas.height !== dh) {
        canvas.width = dw;
        canvas.height = dh;
      }
      if (cache.width !== dw || cache.height !== dh) {
        cache.width = dw;
        cache.height = dh;
      }
      const sx = dw / width, sy = dh / height;
      ctx.setTransform(sx, 0, 0, sy, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const left = LEFT, right = width - RIGHT, top = kind === 'color_temp' ? 35 : 21, bottom = height - 25;
      const guides = new Map();
      if (kind !== 'sun') {
        const defaults = kind === 'color_temp' ? [5500, 2000, 1000] : [100, 1, 1];
        const toSleep = config.transition_until_sleep || (config.intensity < 100 && config.intensity_floor === 'sleep');
        for (const [i, key] of ['max', 'min', 'sleep'].entries()) {
          if (key === 'sleep' && !config.sleep_mode && !toSleep) continue;
          const value = +(config[`${key}_${kind}`] ?? defaults[i]);
          guides.set(value, [guides.get(value), key.toUpperCase()].filter(Boolean).join(' / '));
        }
      }
      const values = [...guides.keys(), ...series.map((point) => point[field])];
      for (const [, reference] of references[kind] ?? []) values.push(...reference.map((point) => point[field]));
      const [min, max, step] = domain(kind, values);
      const x = (m) => left + (right - left) * m / DAY;
      const y = (v) => bottom - (bottom - top) * (v - min) / (max - min);
      const p = chart.p = { left, right, top, bottom, x, y, min, max, step, kind, field, sx, sy };
      const ranges = windows(config, events, kind);
      grid(ctx, p, theme, events, ranges, [...guides].sort(([a], [b]) => b - a));
      plot(ctx, p, theme, series, config, ranges, references[kind] ?? [], evaluateAtMinute);
      paint(chart);
    }
  }
  function refreshTheme() {
    // A config edit, resize and font/theme update can arrive in the same frame.
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      rebuild();
    });
  }
  function update(nextConfig, day, comparison = {}) {
    config = nextConfig;
    series = throughMidnight(day.series);
    events = day.events;
    evaluateAtMinute = day.evaluateAtMinute;
    const modes = new Map();
    const normal = !config.sleep_mode && config.intensity < 100
      ? throughMidnight(simulateDay({ ...config, intensity: 100 }).series) : null;
    references = {};
    for (const kind of ['color_temp', 'brightness']) {
      const data = references[kind] = normal ? [['normal', normal]] : [];
      if (config.sleep_mode || !comparison[kind]) continue;
      for (const mode of Object.keys(MODES)) {
        if (mode === (config[`${kind}_mode`] ?? 'default')) continue;
        if (!modes.has(mode)) modes.set(mode, throughMidnight(simulateDay({ ...config, color_temp_mode: mode, brightness_mode: mode }).series));
        data.push([mode, modes.get(mode)]);
      }
    }
    refreshTheme();
  }
  function scrub(nextMinute, nextSample) {
    minute = clamp(nextMinute, 0, DAY);
    sample = nextSample;
    charts.forEach(paint);
  }
  const observer = new ResizeObserver(refreshTheme);
  for (const { canvas } of charts) observer.observe(canvas);
  // A display move can change DPR without changing CSS dimensions.
  function watchDpr() {
    matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`).addEventListener('change', () => {
      refreshTheme();
      watchDpr();
    }, { once: true });
  }
  watchDpr();
  for (const chart of charts) bindPointer(chart, (next) => { if (next !== minute) onScrub(next); });
  return { update, scrub, refreshTheme };
}

function bindPointer(chart, onScrub) {
  const { canvas } = chart;
  let drag;
  function seek(event) {
    if (!chart.p) return;
    const x = event.clientX - canvas.getBoundingClientRect().left;
    onScrub(clamp(Math.round(DAY * (x - chart.p.left) / (chart.p.right - chart.p.left)), 0, DAY));
  }
  canvas.style.touchAction = 'pan-y pinch-zoom';
  canvas.addEventListener('pointerdown', (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY, horizontal: event.pointerType !== 'touch' };
    canvas.setPointerCapture(event.pointerId);
    if (drag.horizontal) seek(event);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!drag) { if (event.pointerType !== 'touch') seek(event); return; }
    if (drag.id !== event.pointerId) return;
    const dx = Math.abs(event.clientX - drag.x), dy = Math.abs(event.clientY - drag.y);
    if (dx >= 5 && dx > dy) drag.horizontal = true;
    if (drag.horizontal) seek(event);
  });
  canvas.addEventListener('pointerup', (event) => {
    if (drag?.id !== event.pointerId) return;
    if (drag.horizontal || Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 5) seek(event);
    drag = null;
  });
  canvas.addEventListener('lostpointercapture', (event) => { if (drag?.id === event.pointerId) drag = null; });
}
