#!/usr/bin/env python3
# ruff: noqa: S603, T201
"""Verify browser math and YAML exports against the Adaptive Lighting integration.

Run from the repo root with the docs dependencies installed and Node on PATH:
    .venv/bin/python scripts/verify_webapp_parity.py
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import fields
from datetime import UTC, datetime, time, timedelta
from itertools import product
from pathlib import Path
from shutil import which
from unittest.mock import patch

import voluptuous as vol
import yaml
from adaptive_lighting import color_and_brightness as engine
from adaptive_lighting import const
from adaptive_lighting.config import CONFIG_SCHEMA
from astral import Observer
from homeassistant.util.color import (
    color_RGB_to_xy,
    color_temperature_to_rgb,
    color_xy_to_hs,
)

ROOT = Path(__file__).resolve().parents[1]
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
DAY = 1440
STEP = 17
KELVINS = (900, 1000, 1900, 1900.1, 2000, 5500, 6600, 6600.1, 10000, 40000, 41000)
MODES = ("default", "linear", "tanh")
BLEND = {"transition_until_sleep": True}
ASYMMETRIC = {
    "brightness_mode_time_dark": 5410,
    "brightness_mode_time_light": 1730,
    "color_temp_mode_time_dark": 1320,
    "color_temp_mode_time_light": 7205,
}
SLEEP = {
    "sleep_brightness": 3,
    "sleep_color_temp": 1237,
    "sleep_rgb_color": [71, 0, 245],
}
CURVES = {"brightness_mode": "tanh", "color_temp_mode": "linear"}
BOUNDS = {
    "min_brightness": 18,
    "max_brightness": 87,
    "min_color_temp": 2203,
    "max_color_temp": 6231,
}
TOLERANCES = {
    "brightness_pct": 1e-4,
    "color_temp_kelvin": 5,
    "rgb_color": 1,
    "sun_position": 1e-6,
}
CUSTOM_EXPORT = {
    "min_sunrise_time": 345,
    "max_sunrise_time": 390,
    "min_sunset_time": 1050,
    "max_sunset_time": 1105,
    "sunrise_offset": -1800,
    "sunset_offset": 2700,
    "intensity": 42,
    "sleep_mode": True,
    "transition_until_sleep": True,
}
NODE = """
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const lightingUrl = pathToFileURL(process.argv[1]);
const {simulateDay, evaluateAtMinute, colorTemperatureToRgb} = await import(lightingUrl);
const {exportYaml, PRESETS} = await import(new URL('./codec.js', lightingUrl));
const {cases, step, kelvins, customExport} = JSON.parse(readFileSync(0, 'utf8'));
const results = cases.map(({config, minutes, invalid}) => {
  if (invalid) {
    try { simulateDay(config); }
    catch (error) { if (error instanceof RangeError && /expected order/.test(error.message)) return null; throw error; }
    throw new Error('Expected invalid sun event order');
  }
  const {series, events, evaluateAtMinute: evaluate} = simulateDay(config, step);
  const points = minutes.map(minute => {
    const at = evaluate(minute);
    if (JSON.stringify(at) !== JSON.stringify(evaluateAtMinute(config, minute))) {
      throw new Error('Standalone evaluator differs at minute ' + minute);
    }
    return at;
  });
  return {series, events, points};
});
const defaults = simulateDay({}).series.map(({minute}) => minute);
const exports = [
  ['defaults', {}], ...Object.entries(PRESETS), ['custom', customExport],
  ['next midnight', { sunset_time: 1440, sunset_offset: -900 }],
].flatMap(([name, config]) => [false, true].map(full => ({name, config, full, yaml: exportYaml(config, full)})));
console.log(JSON.stringify({results, defaults, colors: kelvins.map(colorTemperatureToRgb), exports}));
"""


class _FollowingMidnight(time):
    """Marker for the browser's inclusive 1440 clock value."""


def _clock(minute):
    if minute == DAY:
        return _FollowingMidnight(0)
    return None if minute is None else (EPOCH + timedelta(minutes=minute)).time()


def _python_config(case):
    options = {"name": "Webapp parity", "astral_observer": Observer()}
    for field in fields(engine.SunLightSettings):
        name = field.name
        if name in options:
            continue
        key = "transition_until_sleep" if name == "adapt_until_sleep" else name
        default = getattr(const, f"DEFAULT_{name.upper()}", field.default)
        if key.endswith("_time"):
            fixed = {"sunrise_time": 360, "sunset_time": 1080}
            options[name] = _clock(case.get(key, fixed.get(key)))
        else:
            value = case.get(key, default)
            if key.endswith(("_dark", "_light", "_offset")):
                value = timedelta(seconds=value)
            options[name] = value
    return engine.SunLightSettings(**options)


def _cases():
    yield "defaults", {}
    inverted = {
        "min_brightness": 83,
        "max_brightness": 7,
        "min_color_temp": 6227,
        "max_color_temp": 2033,
    }
    for bm, cm in product(MODES, repeat=2):
        curves = {"brightness_mode": bm, "color_temp_mode": cm}
        yield f"asymmetric {bm}/{cm}", curves | ASYMMETRIC
        if bm == cm:
            yield f"inverted {bm}", curves | inverted
            if bm != "default":
                yield f"instant {bm}", curves | dict.fromkeys(ASYMMETRIC, 0)
    for mode, rgb in product(MODES, ("color_temp", "rgb_color", "warm_rgb", "gray")):
        sleep = SLEEP | {"sleep_rgb_or_color_temp": rgb}
        if rgb == "warm_rgb":
            sleep.update(
                sleep_rgb_or_color_temp="rgb_color",
                sleep_rgb_color=[255, 56, 0],
            )
        elif rgb == "gray":
            sleep.update(
                sleep_rgb_or_color_temp="rgb_color",
                sleep_rgb_color=[127, 127, 127],
            )
        config = sleep | ASYMMETRIC | BLEND | {"color_temp_mode": mode}
        yield f"night blend {mode} {rgb}", config
    floors, colors, levels = (
        ("minimum", "sleep"),
        ("color_temp", "rgb_color"),
        (0, 35, 70, 100),
    )
    for floor, rgb, intensity in product(floors, colors, levels):
        config = (
            BOUNDS
            | SLEEP
            | CURVES
            | {
                "intensity_floor": floor,
                "sleep_rgb_or_color_temp": rgb,
                "intensity": intensity,
            }
        )
        yield f"intensity {floor} {rgb} {intensity}", config
        if floor == "minimum":
            yield f"overridden floor {rgb} {intensity}", config | BLEND
        if floor == "sleep" and intensity == 35:
            yield f"sleep mode {rgb}", config | {"sleep_mode": True}
    yield (
        "black sleep",
        {
            "sleep_mode": True,
            "sleep_rgb_or_color_temp": "rgb_color",
            "sleep_rgb_color": [0, 0, 0],
        },
    )
    yield (
        "breakpoint competing minima",
        {
            "min_color_temp": 8000,
            "max_color_temp": 9000,
            "sleep_color_temp": 1000,
            "sleep_rgb_or_color_temp": "rgb_color",
            "sleep_rgb_color": [45, 120, 0],
            "transition_until_sleep": True,
        },
    )

    schedule_base = (
        CURVES | ASYMMETRIC | SLEEP | BLEND | {"sleep_rgb_or_color_temp": "rgb_color"}
    )
    for label, sunrise, sunset, rise_offset, set_offset in (
        ("odd seconds", 360, 1080, -73.25, 128.125),
        ("whole day", 0, DAY, 0, 0),
        ("touching adjusted days", 360, 1080, -21600, 21600),
        ("no daylight", DAY, 0, 0, 0),
        ("reverse", 1100, 300, 0, 0),
        ("wrapped night", 5, 1430, -600, -600),
        ("wrapped day", 1000, 1430, 0, 3600),
        ("short day", 450, 453, 0, 0),
        ("short night (no blend room)", 10, 1430, 0, 0),
    ):
        config = schedule_base | {
            "sunrise_time": sunrise,
            "sunset_time": sunset,
            "sunrise_offset": rise_offset,
            "sunset_offset": set_offset,
        }
        yield label, config
    keys = [
        f"{bound}_{event}_time"
        for event in ("sunrise", "sunset")
        for bound in ("min", "max")
    ]
    for label, offset, clips in (
        ("lower clamps", -3700, (350, None, 1070, None)),
        ("upper clamps", 3700, (None, 370, None, 1090)),
        ("min then max", 0, (400, 300, 1120, 1040)),
        ("raise sunrise to next midnight", 0, (DAY, None, None, None)),
        ("cap sunset at next midnight", 30000, (None, 500, None, DAY)),
    ):
        config = {"sunrise_offset": offset, "sunset_offset": offset}
        yield label, config | dict(zip(keys, clips, strict=True))


def _points(config, expected_events):
    points = [-30, *range(0, DAY + 1, 60), DAY + 30]
    for name, minute in expected_events.items():
        anchors = [minute]
        if name in ("sunrise", "sunset"):
            for curve in ("brightness_mode", "color_temp_mode"):
                dark = config.get(f"{curve}_time_dark", 900) / 60
                light = config.get(f"{curve}_time_light", 3600) / 60
                before, after = (dark, light) if name == "sunrise" else (light, dark)
                anchors.extend((minute - before, minute + after))
        points.extend(
            (anchor + shift) % DAY
            for anchor, shift in product(anchors, (-1 / 60, 0, 1 / 60))
        )
    return sorted(set(points))


def _max_rgb_diff(actual, expected):
    return max(abs(a - b) for a, b in zip(actual, expected, strict=True))


def _compare(actual, expected, label, worst):
    assert actual.keys() == expected.keys(), label
    for key, tolerance in TOLERANCES.items():
        if key == "rgb_color":
            error = _max_rgb_diff(actual[key], expected[key])
        else:
            error = abs(actual[key] - expected[key])
        assert error <= tolerance, (label, key, actual[key], expected[key])
        worst[key] = max(worst[key], error)
    assert actual["force_rgb_color"] is expected["force_rgb_color"], label
    xy = color_RGB_to_xy(*actual["rgb_color"])
    assert tuple(actual["xy_color"]) == xy, (label, actual["xy_color"], xy)
    hs = color_xy_to_hs(*xy)
    assert tuple(actual["hs_color"]) == hs, (label, actual["hs_color"], hs)
    assert actual["color_temp_mired"] == 1_000_000 // actual["color_temp_kelvin"], label


def _verify_exports(exports):
    for export in exports:
        name, full = export["name"], export["full"]
        label = (name, "full" if full else "changed only")
        document = yaml.safe_load(export["yaml"])
        try:
            validated = CONFIG_SCHEMA(document)
        except vol.Invalid as error:
            msg = f"YAML export {label} failed Home Assistant validation: {error}"
            raise AssertionError(msg) from error
        [profile] = document[const.DOMAIN]
        [parsed] = validated[const.DOMAIN]
        assert "intensity" not in profile, label
        assert "sleep_mode" not in profile, label
        for edge, event in product(("min", "max"), ("sunrise", "sunset")):
            key = f"{edge}_{event}_time"
            requested = export["config"].get(key)
            if requested is None:
                assert key not in profile, (label, key)
            else:
                assert parsed[key] == str(_clock(requested)), (label, key, parsed[key])
        if name == "custom":
            # Schedule adjustments require their fixed base times in both modes.
            assert parsed["sunrise_time"] == "06:00:00", label
            assert parsed["sunset_time"] == "18:00:00", label
            for key in ("sunrise_offset", "sunset_offset", "transition_until_sleep"):
                assert parsed[key] == CUSTOM_EXPORT[key], (label, key, parsed[key])
        if name == "defaults":
            if full:
                assert profile["sunrise_time"] == "06:00:00", label
                assert profile["sunset_time"] == "18:00:00", label
            else:
                assert profile == {"name": "Studio", "lights": []}, label
        if name == "next midnight":
            assert profile["sunset_time"] == "00:00:00", label
            assert profile["sunset_offset"] == 86_400 - 900, label
    print(f"YAML export passed: {len(exports)} documents validated by CONFIG_SCHEMA.")


def main():
    """Run browser schedule parity and YAML export validation."""

    class _FixedSunEvents(engine.SunEvents):
        def _replace_time(self, day, clock):
            # Bridge 24:00, the lone browser value datetime.time cannot represent.
            if isinstance(clock, _FollowingMidnight):
                day += timedelta(days=1)
            return super()._replace_time(day, clock)

    with (
        patch.object(engine, "SunEvents", _FixedSunEvents),
        patch.object(engine._LOGGER, "disabled", new=True),
    ):
        _run()


def _run():
    cases, references = [], []
    for label, config in _cases():
        reference = _python_config(config)
        events = {
            name.value: (seconds / 60) % DAY
            for name, seconds in reference.sun.sun_events(EPOCH)
        }
        cases.append(
            {"config": config, "minutes": _points(config, events), "invalid": False},
        )
        references.append((label, reference, events))
    for config in (
        {"sunrise_time": 400, "sunset_time": 400},
        {"sunset_offset": 50000},
        {"sunrise_offset": 130000},
    ):
        try:
            _python_config(config).sun.sun_events(EPOCH)
        except ValueError as error:
            if "not in the expected order" not in str(error):
                raise
        else:
            msg = f"Expected Python to reject {config}"
            raise AssertionError(msg)
        cases.append({"config": config, "minutes": [], "invalid": True})
        references.append(None)

    node = which("node")
    assert node is not None, "Node is required for the browser parity check"
    response = subprocess.run(
        [node, "--input-type=module", "-e", NODE, ROOT / "webapp" / "lighting.js"],
        input=json.dumps(
            {
                "cases": cases,
                "step": STEP,
                "kelvins": KELVINS,
                "customExport": CUSTOM_EXPORT,
            },
        ),
        stdout=subprocess.PIPE,
        check=True,
        timeout=15,
        text=True,
    )
    result = json.loads(response.stdout)
    assert result["defaults"] == list(range(0, DAY + 1, 2))
    for kelvin, rgb in zip(KELVINS, result["colors"], strict=True):
        assert _max_rgb_diff(rgb, color_temperature_to_rgb(kelvin)) <= 1e-10, kelvin

    count = 0
    worst = dict.fromkeys(TOLERANCES, 0)
    for case, reference, actual in zip(
        cases,
        references,
        result["results"],
        strict=True,
    ):
        if reference is None:
            assert actual is None, case
            continue
        label, settings, expected_events = reference
        assert actual["events"].keys() == expected_events.keys(), label
        for event, minute in actual["events"].items():
            label_and_event = (label, event, minute, expected_events[event])
            assert 0 <= minute < DAY, label_and_event
            assert abs(minute - expected_events[event]) <= 1e-8, label_and_event
        chart_minutes = [*range(0, DAY, STEP), DAY]
        series = actual["series"]
        assert [point.pop("minute") for point in series] == chart_minutes, label
        minutes = case["minutes"] + chart_minutes
        sleep_mode = case["config"].get("sleep_mode", False)
        for minute, point in zip(minutes, actual["points"] + series, strict=True):
            when = EPOCH + timedelta(minutes=minute)
            expected = settings.brightness_and_color(when, is_sleep=sleep_mode)
            _compare(point, expected, (label, minute), worst)
            count += 1
    invalid = references.count(None)
    print(
        f"Parity passed: {len(cases)} schedules ({invalid} invalid), {count:,} samples.",
    )
    print(f"Maximum absolute differences: {worst}")
    _verify_exports(result["exports"])


if __name__ == "__main__":
    main()
