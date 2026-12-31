// Fixed-clock port of custom_components/adaptive_lighting/color_and_brightness.py
// and the Home Assistant color helpers it calls. No Astral or timezone/DST model.
// Clock inputs are minutes (including 1440); offsets and ramps are in seconds.
export const DEFAULT_CONFIG = Object.freeze({
  sunrise_time: 360,
  sunset_time: 1080,
  sunrise_offset: 0,
  sunset_offset: 0,
  min_sunrise_time: null,
  max_sunrise_time: null,
  min_sunset_time: null,
  max_sunset_time: null,
  min_brightness: 1,
  max_brightness: 100,
  min_color_temp: 2000,
  max_color_temp: 5500,
  brightness_mode: 'default',
  brightness_mode_time_dark: 900,
  brightness_mode_time_light: 3600,
  color_temp_mode: 'default',
  color_temp_mode_time_dark: 900,
  color_temp_mode_time_light: 3600,
  transition_until_sleep: false,
  sleep_mode: false,
  sleep_brightness: 1,
  sleep_color_temp: 1000,
  sleep_rgb_or_color_temp: 'color_temp',
  sleep_rgb_color: Object.freeze([255, 56, 0]),
  intensity: 100,
  intensity_floor: 'sleep',
});

const SUNRISE = 'sunrise';
const SUNSET = 'sunset';
const NOON = 'solar_noon';
const MIDNIGHT = 'solar_midnight';
const EVENT_ORDER = [SUNRISE, NOON, SUNSET, MIDNIGHT];
const DAY_MINUTES = 1440;
const SECOND_US = 1_000_000;
const MINUTE_US = 60 * SECOND_US;
const DAY_US = DAY_MINUTES * MINUTE_US;

const clamp = (value, a, b) => Math.max(Math.min(a, b), Math.min(value, Math.max(a, b)));
const mod = (value, modulus) => {
  const remainder = value % modulus;
  return remainder < 0 ? remainder + modulus : remainder;
};

function roundEven(value) {
  const floor = Math.floor(value);
  return value - floor === 0.5 ? floor + (floor % 2 !== 0 ? 1 : 0) : Math.round(value);
}

// Python round(x, 3) rounds the original binary float, not x * 1000.
// toFixed does too, but exact binary half-ties (multiples of 1/16) need round-to-even.
const round3 = (value) => Number.isInteger(value * 16)
  ? roundEven(value * 1000) / 1000
  : Number(value.toFixed(3));

function microseconds(value, unit) {
  const whole = Math.trunc(value);
  return whole * unit + roundEven((value - whole) * unit);
}

function clockTime(minute) {
  if (!Number.isFinite(minute) || minute < 0 || minute > DAY_MINUTES) {
    throw new RangeError('Fixed clock times must be in minutes from 0 to 1440.');
  }
  return microseconds(minute, MINUTE_US);
}

function adjustedTime(config, event) {
  let time = clockTime(config[`${event}_time`]) + microseconds(config[`${event}_offset`], SECOND_US);
  const min = config[`min_${event}_time`];
  const max = config[`max_${event}_time`];
  if (min != null) time = Math.max(time, clockTime(min));
  if (max != null) time = Math.min(time, clockTime(max));
  return time;
}

function schedule(config) {
  const sunrise = adjustedTime(config, SUNRISE);
  const sunset = adjustedTime(config, SUNSET);
  const middle = roundEven(Math.abs(sunset - sunrise) / 2);
  const noon = sunset > sunrise ? sunrise + middle : sunrise + roundEven((sunset + DAY_US - sunrise) / 2);
  const midnight = sunset > sunrise ? sunset + roundEven((sunrise + DAY_US - sunset) / 2) : sunset + middle;
  // Stable ordering matters when crossings coincide: match the Python insertion order.
  const daily = [[SUNRISE, sunrise], [SUNSET, sunset], [NOON, noon], [MIDNIGHT, midnight]];
  const byTime = (a, b) => a[1] - b[1];
  const order = [...daily].sort(byTime);
  const first = EVENT_ORDER.indexOf(order[0][0]);
  if (order.some(([event, time], i) => !Number.isFinite(time) || event !== EVENT_ORDER[(first + i) % 4])) {
    throw new RangeError('Sun events are not in the expected order. Check fixed times, offsets and clamps.');
  }
  const events = Object.fromEntries(daily.map(([event, time]) => [event, mod(time, DAY_US) / MINUTE_US]));
  const timedEvents = [-1, 0, 1].flatMap((day) => daily.map(([event, time]) => [
    event, (time + day * DAY_US) / SECOND_US,
  ])).sort(byTime);

  const intervals = [];
  const end = sunset < sunrise ? sunset + DAY_US : sunset;
  if (sunrise < end) {
    for (const day of [-2, -1, 0, 1, 2]) {
      const start = (sunrise + day * DAY_US) / SECOND_US;
      const stop = (end + day * DAY_US) / SECOND_US;
      const last = intervals.at(-1);
      if (last && start <= last[1]) last[1] = Math.max(last[1], stop);
      else intervals.push([start, stop]);
    }
  }
  const midnights = [-2, -1, 0, 1, 2].map((day) => (midnight + day * DAY_US) / SECOND_US);
  return { events, timedEvents, intervals, midnights };
}

function surroundingEvents({ timedEvents }, now) {
  // Python bisect_right: at a crossing use the event as the previous endpoint.
  const next = timedEvents.findIndex(([, time]) => time > now);
  if (next <= 0) throw new RangeError('No surrounding sun events. Check sunrise and sunset offsets.');
  return [timedEvents[next - 1], timedEvents[next]];
}

function horizonEvents({ intervals, midnights }, now) {
  let lastSunset;
  for (const [sunrise, sunset] of intervals) {
    if (now < sunrise) {
      if (lastSunset === undefined) break;
      const midnight = midnights.find((ts) => lastSunset < ts && ts < sunrise);
      return [[SUNSET, lastSunset], [SUNRISE, sunrise], midnight];
    }
    if (now < sunset) return [[SUNRISE, sunrise], [SUNSET, sunset], undefined];
    lastSunset = sunset;
  }
  return null;
}

function sunPosition([[, prev], [nextEvent, next]], now) {
  const [h, x] = nextEvent === SUNSET || nextEvent === SUNRISE ? [prev, next] : [next, prev];
  const k = nextEvent === SUNSET || nextEvent === NOON ? 1 : -1;
  return k * (1 - ((now - h) / (h - x)) ** 2);
}

// Home Assistant's Tanner Helland approximation returns unrounded components.
export function colorTemperatureToRgb(kelvin) {
  const t = clamp(kelvin, 1000, 40000) / 100;
  const red = t <= 66 ? 255 : 329.698727446 * (t - 60) ** -0.1332047592;
  const green = t <= 66
    ? 99.4708025861 * Math.log(t) - 161.1195681661
    : 288.1221695283 * (t - 60) ** -0.0755148492;
  const blue = t >= 66 ? 255 : t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
  return [red, green, blue].map((component) => clamp(component, 0, 255));
}

// Python colorsys, with normalized HSV coordinates and RGB on the 0..255 scale.
function rgbToHsv(rgb) {
  const [r, g, b] = rgb.map((x) => x / 255);
  const v = Math.max(r, g, b);
  const range = v - Math.min(r, g, b);
  if (range === 0) return [0, 0, v];
  const rc = (v - r) / range;
  const gc = (v - g) / range;
  const bc = (v - b) / range;
  const h = r === v ? bc - gc : g === v ? 2 + rc - bc : 4 + gc - rc;
  return [mod(h / 6, 1), range / v, v];
}

function hsvToRgb(h, s, v) {
  if (s === 0) return [v, v, v];
  const i = Math.trunc(h * 6);
  const f = h * 6 - i;
  const p = v * (1 - s);
  const q = v * (1 - s * f);
  const t = v * (1 - s * (1 - f));
  return [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][i % 6];
}

function lerpColorHsv(start, end, t) {
  const [h1, s1, v1] = rgbToHsv(start);
  const [h2, s2, v2] = rgbToHsv(end);
  // Gray borrows its partner's hue; retain the sign of an exact half-turn.
  const hue1 = s1 === 0 ? h2 : h1;
  const hue2 = s2 === 0 ? h1 : h2;
  let delta = hue2 - hue1;
  if (Math.abs(delta) > 0.5) delta -= Math.sign(delta);
  t = Math.abs(t);
  return hsvToRgb(mod(hue1 + t * delta, 1), s1 + t * (s2 - s1), v1 + t * (v2 - v1))
    .map((channel) => roundEven(channel * 255));
}

function rgbToXy(rgb) {
  if (rgb.every((channel) => channel === 0)) return [0, 0];
  const [r, g, b] = rgb.map((channel) => {
    const v = channel / 255;
    return v > 0.04045 ? ((v + 0.055) / (1 + 0.055)) ** 2.4 : v / 12.92;
  });
  const x = r * 0.664511 + g * 0.154324 + b * 0.162028;
  const y = r * 0.283881 + g * 0.668433 + b * 0.047685;
  const z = r * 0.000088 + g * 0.072310 + b * 0.986039;
  return [round3(x / (x + y + z)), round3(y / (x + y + z))];
}

function xyToHs([x, y]) {
  // Match HA's xy -> normalized RGB -> HS, not direct RGB -> HS.
  if (y === 0) y = 0.00000000001;
  const X = (1 / y) * x;
  const Z = (1 / y) * (1 - x - y);
  const components = [
    X * 1.656492 - 0.354851 - Z * 0.255038,
    -X * 0.707196 + 1.655397 + Z * 0.036152,
    X * 0.051713 - 0.121364 + Z * 1.011530,
  ].map((v) => Math.max(0, v <= 0.0031308 ? 12.92 * v : (1 + 0.055) * v ** (1 / 2.4) - 0.055));
  const max = Math.max(1, ...components);
  const [h, s] = rgbToHsv(components.map((v) => Math.trunc((v / max) * 255)));
  return [round3(h * 360), round3(s * 100)];
}

function sunEventRamp(event, x, mode, dark, light, min, max) {
  const rising = event === SUNRISE;
  const [x1, x2, y1, y2] = rising ? [-dark, light, min, max] : [-light, dark, max, min];
  if (x2 <= x1) return x >= 0 ? y2 : y1;
  if (mode === 'linear') return clamp(y1 + (x - x1) * (y2 - y1) / (x2 - x1), min, max);
  const t1 = Math.atanh(2 * (rising ? 0.05 : 0.95) - 1);
  const t2 = Math.atanh(2 * (rising ? 0.95 : 0.05) - 1);
  const a = (t2 - t1) / (x2 - x1);
  const b = x1 - t1 / a;
  return clamp(min + (max - min) * 0.5 * (Math.tanh(a * (x - b)) + 1), min, max);
}

function rampDuration(seconds) {
  return microseconds(seconds, SECOND_US) / SECOND_US;
}

function brightnessPct(config, surrounding, now, position) {
  const { min_brightness: min, max_brightness: max, brightness_mode: mode } = config;
  if (mode === 'default') return position > 0 ? max : (max - min) * (1 + position) + min;
  const closest = surrounding.find(([event]) => event === SUNRISE)
    ?? surrounding.find(([event]) => event === SUNSET);
  if (!closest) throw new RangeError('No sunrise or sunset event found.');
  return sunEventRamp(closest[0], now - closest[1], mode,
    rampDuration(config.brightness_mode_time_dark), rampDuration(config.brightness_mode_time_light), min, max);
}

function roundKelvin(value, a, b) {
  return Math.trunc(value === a || value === b ? value : clamp(5 * roundEven(value / 5), a, b));
}

const rgbAtKelvin = (kelvin) => colorTemperatureToRgb(kelvin).map(roundEven);

const GOLDEN_RATIO_CONJUGATE = (Math.sqrt(5) - 1) / 2;

function rgbToUv(rgb) {
  const [r, g, b] = rgb.map((channel) => {
    const v = channel / 255;
    return v > 0.04045 ? ((v + 0.055) / (1 + 0.055)) ** 2.4 : v / 12.92;
  });
  const x = r * 0.664511 + g * 0.154324 + b * 0.162028;
  const y = r * 0.283881 + g * 0.668433 + b * 0.047685;
  const z = r * 0.000088 + g * 0.072310 + b * 0.986039;
  const denom = x + 15 * y + 3 * z;
  if (denom === 0) return [0, 0];
  return [(4 * x) / denom, (6 * y) / denom];
}

const CCT_BREAK_6600_MIRED = 1e6 / 6600;
const CCT_BREAK_6600_EPS = 1e-6;
const CCT_RED_CLAMP_MIRED = 1e6 / (100 * (60 + (255 / 329.698727446) ** (-1 / 0.1332047592)));
const CCT_GREEN_CLAMP_MIRED = 1e6 / (100 * Math.exp((255 + 161.1195681661) / 99.4708025861));
const CCT_BLUE_CLAMP_MIRED = 1e6 / 1900;

const CCT_LOCUS_SEGMENTS = (() => {
  const grid = Array.from({ length: 94 }, (_, idx) => 70 + idx * 10);
  const sortUnique = (values) => [...new Set(values)].sort((a, b) => a - b);
  const cool = sortUnique([
    ...grid.filter((m) => m < CCT_BREAK_6600_MIRED - CCT_BREAK_6600_EPS),
    CCT_RED_CLAMP_MIRED,
    CCT_BREAK_6600_MIRED - CCT_BREAK_6600_EPS,
  ]);
  const warm = sortUnique([
    CCT_BREAK_6600_MIRED + CCT_BREAK_6600_EPS,
    CCT_GREEN_CLAMP_MIRED,
    CCT_BLUE_CLAMP_MIRED,
    ...grid.filter((m) => m > CCT_BREAK_6600_MIRED + CCT_BREAK_6600_EPS),
  ]);
  return [cool, [CCT_BREAK_6600_MIRED], warm].map((mireds) => mireds.map(
    (mired) => [mired, ...rgbToUv(colorTemperatureToRgb(1e6 / mired))],
  ));
})();

const RGB_TO_CCT_CACHE = new Map();
const RGB_TO_CCT_CACHE_LIMIT = 256;

function rgbToCct(rgb) {
  const key = `${rgb[0]},${rgb[1]},${rgb[2]}`;
  const cached = RGB_TO_CCT_CACHE.get(key);
  if (cached !== undefined) {
    RGB_TO_CCT_CACHE.delete(key);
    RGB_TO_CCT_CACHE.set(key, cached);
    return cached;
  }
  const [u0, v0] = rgbToUv(rgb);
  const distSq = (mired) => {
    const [uk, vk] = rgbToUv(colorTemperatureToRgb(1e6 / mired));
    return (u0 - uk) ** 2 + (v0 - vk) ** 2;
  };
  let bestMired = 70;
  let bestDist = Infinity;
  for (const segment of CCT_LOCUS_SEGMENTS) {
    const dists = segment.map(([, uk, vk]) => (u0 - uk) ** 2 + (v0 - vk) ** 2);
    const n = segment.length;
    for (let i = 0; i < n; i += 1) {
      const dist = dists[i];
      if (dist < bestDist) {
        bestDist = dist;
        bestMired = segment[i][0];
      }
      if (n === 1) continue;
      if ((i === 0 || dist <= dists[i - 1]) && (i === n - 1 || dist <= dists[i + 1])) {
        let lo = segment[Math.max(0, i - 1)][0];
        let hi = segment[Math.min(n - 1, i + 1)][0];
        let m1 = hi - GOLDEN_RATIO_CONJUGATE * (hi - lo);
        let m2 = lo + GOLDEN_RATIO_CONJUGATE * (hi - lo);
        let f1 = distSq(m1);
        let f2 = distSq(m2);
        for (let iter = 0; iter < 18; iter += 1) {
          if (f1 < f2) {
            hi = m2;
            m2 = m1;
            f2 = f1;
            m1 = hi - GOLDEN_RATIO_CONJUGATE * (hi - lo);
            f1 = distSq(m1);
          } else {
            lo = m1;
            m1 = m2;
            f1 = f2;
            m2 = lo + GOLDEN_RATIO_CONJUGATE * (hi - lo);
            f2 = distSq(m2);
          }
        }
        const mid = (lo + hi) / 2;
        const dm = distSq(mid);
        if (dm < bestDist) {
          bestDist = dm;
          bestMired = mid;
        }
      }
    }
  }
  const result = 1e6 / bestMired;
  if (RGB_TO_CCT_CACHE.size >= RGB_TO_CCT_CACHE_LIMIT) {
    RGB_TO_CCT_CACHE.delete(RGB_TO_CCT_CACHE.keys().next().value);
  }
  RGB_TO_CCT_CACHE.set(key, result);
  return result;
}

function colorTempKelvinMatchingRgb(baseCt, sleepCt, sleepRgb, rgb, linearKelvin) {
  if (baseCt === sleepCt || sleepRgb.every((c) => c === 0) || rgb.every((c) => c === 0)) {
    return linearKelvin;
  }
  const cctStart = rgbToCct(rgbAtKelvin(baseCt));
  const cctSleep = rgbToCct(sleepRgb);
  if ((cctSleep - cctStart) * (sleepCt - baseCt) <= 0) return linearKelvin;
  const miredBase = 1e6 / baseCt;
  const miredSleep = 1e6 / sleepCt;
  const miredStart = 1e6 / cctStart;
  const miredNow = 1e6 / rgbToCct(rgb);
  let miredOut;
  if ((miredSleep - miredStart) * (miredSleep - miredBase) > 0) {
    const t = clamp((miredNow - miredStart) / (miredSleep - miredStart), 0, 1);
    if (t === 0) return baseCt;
    if (t === 1) return sleepCt;
    miredOut = miredBase + t * (miredSleep - miredBase);
  } else {
    miredOut = Math.max(miredNow + (miredBase - miredStart), 1);
  }
  return roundKelvin(1e6 / miredOut, baseCt, sleepCt);
}

function adaptiveColor(config, sun, now, position) {
  const {
    min_color_temp: min, max_color_temp: max, color_temp_mode: mode,
    sleep_color_temp: sleep, transition_until_sleep: blend,
  } = config;
  const endpoints = mode === 'default' ? null : horizonEvents(sun, now);
  let kelvin;
  let nightRgb;
  if (!endpoints) {
    if (position > 0) kelvin = 5 * roundEven(((max - min) * position + min) / 5);
    else if (position === 0 || !blend) kelvin = min;
    else {
      kelvin = 5 * roundEven(((min - sleep) * (1 + position) + sleep) / 5);
      nightRgb = [min, -position];
    }
  } else {
    const [[prev, start], [next, end], midnight] = endpoints;
    const dark = rampDuration(config.color_temp_mode_time_dark);
    const light = rampDuration(config.color_temp_mode_time_light);
    const since = now - start;
    const until = end - now;
    let [event, x] = since <= until ? [prev, since] : [next, -until];
    let fraction;
    if (blend && midnight !== undefined && Math.min(midnight - start, end - midnight, since, until) > dark) {
      const span = (now < midnight ? midnight - start : end - midnight) - dark;
      fraction = (Math.abs(now - midnight) / span) ** 2;
      // Blend from the evening ramp endpoint, not from the ongoing tanh tail.
      [event, x] = [SUNSET, dark];
    }
    const ramp = roundKelvin(sunEventRamp(event, x, mode, dark, light, min, max), min, max);
    kelvin = ramp;
    if (fraction !== undefined) {
      kelvin = roundKelvin(sleep + (ramp - sleep) * fraction, ramp, sleep);
      nightRgb = [ramp, 1 - fraction];
    }
  }
  if (nightRgb && config.sleep_rgb_or_color_temp === 'rgb_color') {
    const [base, progress] = nightRgb;
    const rgb = lerpColorHsv(colorTemperatureToRgb(base), config.sleep_rgb_color, progress);
    return [
      colorTempKelvinMatchingRgb(base, sleep, config.sleep_rgb_color, rgb, kelvin),
      rgb,
      true,
    ];
  }
  return [kelvin, rgbAtKelvin(kelvin), false];
}

function settingsAtMinute(config, sun, minute) {
  if (!Number.isFinite(minute)) throw new RangeError('Evaluation minute must be finite.');
  const now = mod(microseconds(minute, MINUTE_US), DAY_US) / SECOND_US;
  const surrounding = surroundingEvents(sun, now);
  const position = sunPosition(surrounding, now);
  let brightness;
  let kelvin;
  let rgb;
  let forceRgb = false;
  if (config.sleep_mode) {
    brightness = config.sleep_brightness;
    kelvin = config.sleep_color_temp;
    rgb = config.sleep_rgb_or_color_temp === 'rgb_color'
      ? [...config.sleep_rgb_color]
      : rgbAtKelvin(kelvin);
  } else {
    brightness = brightnessPct(config, surrounding, now, position);
    [kelvin, rgb, forceRgb] = adaptiveColor(config, sun, now, position);
    if (config.intensity < 100) {
      const factor = clamp(config.intensity, 0, 100) / 100;
      const floorIsSleep = config.intensity_floor === 'sleep' || config.transition_until_sleep;
      const floorBrightness = floorIsSleep ? config.sleep_brightness : config.min_brightness;
      const floorKelvin = floorIsSleep ? config.sleep_color_temp : config.min_color_temp;
      brightness = floorBrightness + (brightness - floorBrightness) * factor;
      kelvin = roundEven(floorKelvin + (kelvin - floorKelvin) * factor);
      if (floorIsSleep && config.sleep_rgb_or_color_temp === 'rgb_color') {
        rgb = lerpColorHsv(config.sleep_rgb_color, rgb, factor);
        forceRgb = true;
      } else {
        rgb = rgbAtKelvin(kelvin);
      }
    }
  }
  const xy = rgbToXy(rgb);
  return {
    brightness_pct: brightness,
    color_temp_kelvin: kelvin,
    color_temp_mired: Math.floor(1_000_000 / kelvin),
    rgb_color: rgb,
    xy_color: xy,
    hs_color: xyToHs(xy),
    sun_position: position,
    force_rgb_color: forceRgb,
  };
}

/** Evaluate one minute of a repeating fixed-clock schedule. */
export function evaluateAtMinute(config, minute) {
  const options = { ...DEFAULT_CONFIG, ...config };
  return settingsAtMinute(options, schedule(options), minute);
}

/** Sample through minute 1440 and return event times wrapped into [0, 1440). */
export function simulateDay(config, stepMinutes = 2) {
  if (!Number.isFinite(stepMinutes) || stepMinutes <= 0) {
    throw new RangeError('Step must be a positive number of minutes.');
  }
  const options = { ...DEFAULT_CONFIG, ...config };
  const sun = schedule(options);
  const evaluate = (minute) => settingsAtMinute(options, sun, minute);
  const series = Array.from({ length: Math.ceil(DAY_MINUTES / stepMinutes) }, (_, index) => {
    const minute = index * stepMinutes;
    return { minute, ...evaluate(minute) };
  });
  series.push({ minute: DAY_MINUTES, ...evaluate(DAY_MINUTES) });
  return { series, events: sun.events, evaluateAtMinute: evaluate };
}
