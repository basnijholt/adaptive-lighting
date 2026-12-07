#!/usr/bin/env python3
# ruff: noqa: RUF001  # Use typographic dashes and minus signs in figure copy.
"""Render the README and documentation figures directly from Adaptive Lighting.

From the repository root (Python 3.14):
    uv run --locked --group docs --with matplotlib==3.11.2 python scripts/generate_readme_plots.py
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import numpy as np
from adaptive_lighting import const
from adaptive_lighting.color_and_brightness import SunLightSettings
from astral import Observer
from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import PathPatch
from PIL import Image

OUTPUT = Path(__file__).resolve().parents[1] / "docs/assets/graphs"
WIDTH = 12.6
DPI = 210
LEFT, RIGHT = 0.86, 0.42  # Inches, shared by headers, panels and RGB strips.
DAY_WIDTH = WIDTH - LEFT - RIGHT
START = datetime(2026, 1, 1, tzinfo=UTC)
HOURS = np.linspace(0, 24, 24 * 60 + 1)
TIMES = [START + timedelta(hours=h) for h in HOURS]
SUNRISE, SUNSET = 6, 18
NOON = (SUNRISE + SUNSET) // 2
EVENTS = ((SUNRISE, "Sunrise"), (NOON, "Solar noon"), (SUNSET, "Sunset"))

BASE = SunLightSettings(
    name="Documentation example",
    astral_observer=Observer(),  # Fixed horizon times below, independent of location.
    adapt_until_sleep=const.DEFAULT_ADAPT_UNTIL_SLEEP,
    max_brightness=const.DEFAULT_MAX_BRIGHTNESS,
    max_color_temp=const.DEFAULT_MAX_COLOR_TEMP,
    min_brightness=const.DEFAULT_MIN_BRIGHTNESS,
    min_color_temp=const.DEFAULT_MIN_COLOR_TEMP,
    sleep_brightness=const.DEFAULT_SLEEP_BRIGHTNESS,
    sleep_rgb_or_color_temp=const.DEFAULT_SLEEP_RGB_OR_COLOR_TEMP,
    sleep_color_temp=const.DEFAULT_SLEEP_COLOR_TEMP,
    sleep_rgb_color=tuple(const.DEFAULT_SLEEP_RGB_COLOR),
    sunrise_time=time(SUNRISE),
    min_sunrise_time=None,
    max_sunrise_time=None,
    sunset_time=time(SUNSET),
    min_sunset_time=None,
    max_sunset_time=None,
    brightness_mode_time_dark=timedelta(
        seconds=const.DEFAULT_BRIGHTNESS_MODE_TIME_DARK,
    ),
    brightness_mode_time_light=timedelta(
        seconds=const.DEFAULT_BRIGHTNESS_MODE_TIME_LIGHT,
    ),
    color_temp_mode_time_dark=timedelta(
        seconds=const.DEFAULT_COLOR_TEMP_MODE_TIME_DARK,
    ),
    color_temp_mode_time_light=timedelta(
        seconds=const.DEFAULT_COLOR_TEMP_MODE_TIME_LIGHT,
    ),
)


def _clock(hour):
    return f"{START + timedelta(hours=hour):%H:%M}"


def _brightness_range(settings):
    return f"{settings.min_brightness}–{settings.max_brightness}%"


def _kelvin_range(settings):
    return f"{settings.min_color_temp}–{settings.max_color_temp} K"


@dataclass(frozen=True)
class _Theme:
    canvas: str
    panel: str
    hairline: str
    ink: str
    muted: str
    amber: str
    sky: str
    coral: str
    green: str
    night: str
    intensity: tuple[str, str, str, str]

    @property
    def ramp_colors(self):
        return self.muted, self.sky, self.coral


THEMES = {
    "light": _Theme(
        canvas="#FFFFFF",
        panel="#F8FAFC",
        hairline="#E2E8F0",
        ink="#0F172A",
        muted="#475569",
        amber="#D97706",
        sky="#0284C7",
        coral="#EA580C",
        green="#059669",
        night="#EEF2F7",
        intensity=("#92400E", "#B45309", "#D97706", "#B97727"),
    ),
    "dark": _Theme(
        canvas="#0D1117",
        panel="#161B22",
        hairline="#30363D",
        ink="#F0F6FC",
        muted="#8B949E",
        amber="#FBBF24",
        sky="#38BDF8",
        coral="#FB923C",
        green="#34D399",
        night="#11161E",
        intensity=("#FDE68A", "#FBBF24", "#FB923C", "#D68E62"),
    ),
}


@dataclass(frozen=True)
class _Day:
    sun: np.ndarray
    kelvin: np.ndarray
    brightness: np.ndarray
    rgb: np.ndarray


def _sample(settings=BASE):
    """Sample one UTC day, inclusive of both midnight endpoints."""
    samples = [settings.brightness_and_color(t, is_sleep=False) for t in TIMES]
    return _Day(
        sun=np.array([s["sun_position"] for s in samples]),
        kelvin=np.array([s["color_temp_kelvin"] for s in samples]),
        brightness=np.array([s["brightness_pct"] for s in samples]),
        rgb=np.array([s["rgb_color"] for s in samples], dtype=np.uint8),
    )


def _at(values, hour):
    return values[round(hour * 60)]


def _text(fig, x, y, text, **style):
    """Place figure text in inches, independent of the figure's height."""
    return fig.text(x / WIDTH, y / fig.get_figheight(), text, **style)


def _figure(theme, height, number, title, *details):
    fig = Figure(figsize=(WIDTH, height), dpi=DPI, facecolor=theme.canvas)
    FigureCanvasAgg(fig)
    _text(
        fig,
        LEFT,
        height - 0.32,
        f"ADAPTIVE LIGHTING   /   {number:02}",
        fontsize=10,
        fontweight="bold",
        color=theme.muted,
    )
    _text(fig, LEFT, height - 0.76, title, fontsize=27, fontweight="bold")
    clock = f"Sunrise {_clock(SUNRISE)}  ·  Sunset {_clock(SUNSET)}"
    subtitle = "  ·  ".join((clock, *details))
    _text(fig, LEFT, height - 1.06, subtitle, fontsize=13, color=theme.muted)
    return fig


def _axes(fig, x, y, w, h):
    height = fig.get_figheight()
    return fig.add_axes((x / WIDTH, y / height, w / WIDTH, h / height))


def _panel(fig, theme, y, h, ylim, ticks, *, x=LEFT, w=DAY_WIDTH, compact=False):
    ax = _axes(fig, x, y, w, h)
    ax.set(xlim=(0, 24), ylim=ylim, yticks=ticks)
    ax.set_xticks(range(0, 25, 3), [f"{h:02}:00" for h in range(0, 25, 3)])
    ax.tick_params(axis="both", length=0, pad=7, labelsize=11 if compact else 12)
    ax.axvspan(0, SUNRISE, color=theme.night, lw=0, zorder=0)
    ax.axvspan(SUNSET, 24, color=theme.night, lw=0, zorder=0)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=theme.hairline, linewidth=0.8)
    for hour, label in EVENTS:
        ax.axvline(hour, color=theme.muted, alpha=0.42, lw=0.9, ls=(0, (3, 4)))
        ax.text(
            hour,
            1.04,
            label,
            transform=ax.get_xaxis_transform(),
            ha="center",
            fontsize=10.5 if compact else 12,
            color=theme.muted,
        )
    return ax


def _curve(ax, series, color, *, lw=3, ls="-", zorder=4):
    ax.plot(HOURS, series, color=color, lw=lw, ls=ls, zorder=zorder)


def _dot(ax, theme, x, y, color):
    ax.scatter(
        x,
        y,
        s=48,
        color=color,
        edgecolors=theme.canvas,
        lw=1.4,
        zorder=7,
        clip_on=False,
    )


def _callouts(ax, theme, series, notes, *, dot=None, size=12):
    """Place labels with optional dots at the sampled targets."""
    for hour, label, offset, align in notes:
        point = hour, _at(series, hour)
        if dot:
            _dot(ax, theme, *point, dot)
        ax.annotate(
            label,
            xy=point,
            xytext=offset,
            textcoords="offset points",
            color=theme.ink,
            ha=align,
            va="center",
            fontsize=size,
            arrowprops={
                "arrowstyle": "->",
                "mutation_scale": 9,
                "color": theme.muted,
                "lw": 0.8,
                "shrinkB": 5,
            },
            zorder=8,
        )


def _rgb_strip(fig, rgb, x, y, w, h):
    ax = _axes(fig, x, y, w, h)
    ax.set_label("RGB preview")
    # Six-minute swatches leave room in the PNG palette for antialiased text
    # without approximating the preview colors or losing the solar endpoints.
    step = 6
    half_span = step / 120  # Half the swatch width in hours.
    ax.imshow(
        rgb[None, ::step, :],
        aspect="auto",
        interpolation="nearest",
        extent=(-half_span, 24 + half_span, 0, 1),
    )
    ax.set_xlim(0, 24)
    ax.set_axis_off()


def _preview(fig, theme, rgb, y, height, heading, detail):
    baseline = y + height + 0.13
    _text(fig, LEFT, baseline, heading, fontsize=12, fontweight="bold")
    _text(
        fig,
        WIDTH - RIGHT,
        baseline,
        detail,
        fontsize=11,
        ha="right",
        color=theme.muted,
    )
    _rgb_strip(fig, rgb, LEFT, y, DAY_WIDTH, height)


def _gradient(ax, series, base, rgba):
    """Clip a color field to the actual device-target curve."""
    outline = ax.fill_between(HOURS, base, series, facecolor="none", edgecolor="none")
    bounds = (*ax.get_xlim(), base, ax.get_ylim()[1])
    image = ax.imshow(rgba, extent=bounds, origin="lower", aspect="auto", zorder=1.5)
    image.set_clip_path(PathPatch(outline.get_paths()[0], transform=ax.transData))


def _legend(fig, labels, colors, styles, y):
    handles = [
        Line2D([], [], color=color, lw=2.6, ls=style)
        for color, style in zip(colors, styles, strict=True)
    ]
    fig.legend(
        handles,
        labels,
        loc="center left",
        bbox_to_anchor=(LEFT / WIDTH, y / fig.get_figheight()),
        borderaxespad=0,
        frameon=False,
        ncols=len(labels),
        handlelength=2.8,
        fontsize=12,
    )


def _sun_position(theme, day):
    fig = _figure(theme, 5.7, 1, "Sun position", "Normalized position, −1 to +1")
    ax = _panel(fig, theme, 0.56, 3.55, (-1.23, 1.26), (-1, -0.5, 0, 0.5, 1))
    ax.set_ylabel("Normalized sun position", labelpad=12)
    ax.axhspan(0, 1.26, color=theme.amber, alpha=0.065, lw=0, zorder=1)
    ax.axhspan(-1.23, 0, color=theme.sky, alpha=0.046, lw=0, zorder=1)
    ax.axhline(0, color=theme.muted, alpha=0.7, lw=1.25, zorder=2.1)
    _curve(ax, day.sun, theme.amber)
    notes = (
        (0, "Solar midnight (−1)", (20, 64), "left"),
        (SUNRISE, "Sunrise (0)", (10, -24), "left"),
        (NOON, "Solar noon (+1)", (0, -27), "center"),
        (SUNSET, "Sunset (0)", (-10, -24), "right"),
    )
    _callouts(ax, theme, day.sun, notes, dot=theme.amber)
    for x, y, note, align in (
        (0.55, 0.73, "Above horizon (k = +1)\nDrives color temperature", "left"),
        (12, -0.81, "Below horizon (k = −1)\nDrives brightness dimming", "center"),
    ):
        ax.text(x, y, note, color=theme.muted, ha=align, fontsize=13, linespacing=1.5)
    return fig


def _color_temperature(theme, day):
    low, high = BASE.min_color_temp, BASE.max_color_temp
    fig = _figure(
        theme,
        6.65,
        2,
        "Color temperature",
        "Default mode",
        _kelvin_range(BASE),
    )
    _preview(
        fig,
        theme,
        day.rgb,
        4.74,
        0.34,
        "True-color light preview",
        "RGB target · brightness not shown",
    )
    ax = _panel(fig, theme, 0.56, 3.82, (1500, 6100), (low, 3000, 4000, 5000, high))
    ax.set_ylabel("Color temperature (K)", labelpad=11)
    rgba = np.column_stack((day.rgb / 255, np.full(len(HOURS), 0.42)))
    _gradient(ax, day.kelvin, low, rgba[None, :, :])
    for level, name in ((low, "min_color_temp"), (high, "max_color_temp")):
        ax.axhline(level, color=theme.muted, alpha=0.7, lw=1.15, ls=":", zorder=2.2)
        ax.text(
            23.6,
            level + 105,
            f"{name} = {level} K",
            ha="right",
            fontsize=12,
            color=theme.muted,
        )
    _curve(ax, day.kelvin, theme.amber)
    notes = (
        (3, f"Night plateau · {low} K", (-102, 35), "left"),
        (NOON, f"{_clock(NOON)} · {high} K", (0, -43), "center"),
    )
    _callouts(ax, theme, day.kelvin, notes, dot=theme.amber)
    return fig


def _brightness(theme, day):
    low, high = BASE.min_brightness, BASE.max_brightness
    fig = _figure(theme, 5.7, 3, "Brightness", "Default mode", _brightness_range(BASE))
    ax = _panel(fig, theme, 0.56, 3.55, (-7, 112), (low, 25, 50, 75, high))
    ax.set_ylabel("Brightness (%)", labelpad=12)
    rgba = np.ones((256, 1, 4))
    rgba[:, :, :3] = to_rgb(theme.amber)
    rgba[:, 0, 3] = np.linspace(0.02, 0.29, len(rgba))
    _gradient(ax, day.brightness, low, rgba)
    _curve(ax, day.brightness, theme.amber)
    plateau = f"Daytime plateau · max_brightness = {high}%\nHeld while the sun is above the horizon"
    endpoints = (
        (NOON, plateau, (0, -49), "center"),
        (0, f"Solar midnight\nmin_brightness = {low}%", (27, 160), "left"),
    )
    night = (
        (20.5, "Parabolic dimming\nFollows 1 + sun_position", (-64, -37), "right"),
        (3.35, "Parabolic brightening", (45, -29), "left"),
    )
    _callouts(ax, theme, day.brightness, endpoints, dot=theme.amber)
    _callouts(ax, theme, day.brightness, night)
    return fig


def _transition(theme, day):
    ct = replace(BASE, adapt_until_sleep=True)
    rgb = replace(ct, sleep_rgb_or_color_temp="rgb_color")
    low, high, sleep = ct.min_color_temp, ct.max_color_temp, ct.sleep_color_temp
    ember = list(rgb.sleep_rgb_color)
    fig = _figure(
        theme,
        7.85,
        4,
        "Transition until sleep",
        "Default color mode",
        _kelvin_range(ct),
        f"Sleep {sleep} K / RGB {ember}",
    )
    ct_sleep = _sample(ct)
    ax = _panel(fig, theme, 2.34, 3.7, (650, 5950), (sleep, low, 3000, 4000, high))
    ax.set_ylabel("Color temperature (K)", labelpad=11)
    ax.fill_between(
        HOURS,
        ct_sleep.kelvin,
        day.kelvin,
        color=theme.amber,
        alpha=0.17,
        lw=0,
    )
    dashed = (0, (5, 3))
    _curve(ax, ct_sleep.kelvin, theme.amber, lw=3.2)
    _curve(ax, day.kelvin, theme.muted, lw=1.9, ls=dashed, zorder=5)
    _legend(
        fig,
        ("transition_until_sleep: false", "transition_until_sleep: true"),
        (theme.muted, theme.amber),
        (dashed, "-"),
        6.49,
    )
    midnight = (0, f"Solar midnight · {sleep} K", (29, 72), "left")
    unblended = (
        21.1,
        f"Without the blend,\ncolor holds at {low} K",
        (14, 44),
        "center",
    )
    blended = (
        22.2,
        "With the blend, color warms\ntoward the sleep target",
        (-101, -7),
        "right",
    )
    _callouts(ax, theme, ct_sleep.kelvin, (midnight,), dot=theme.amber)
    _callouts(ax, theme, day.kelvin, (unblended,))
    _callouts(ax, theme, ct_sleep.kelvin, (blended,))
    for y, preview_rgb, settings, target in (
        (1.37, ct_sleep.rgb, ct, f"{sleep} K"),
        (0.49, _sample(rgb).rgb, rgb, f"RGB {ember} in HSV"),
    ):
        heading = f"sleep_rgb_or_color_temp: {settings.sleep_rgb_or_color_temp}"
        _preview(
            fig,
            theme,
            preview_rgb,
            y,
            0.31,
            heading,
            f"Night: {low} K → {target}",
        )
    caption = "Strips show the RGB targets at the same times as the plot; brightness is not shown."
    _text(fig, LEFT, 0.22, caption, fontsize=11, color=theme.muted)
    return fig


def _grid_panel(fig, theme, position, title, subtitle, *, kelvin):
    row, col = position
    gutter = 0.89
    w = (DAY_WIDTH - gutter) / 2
    x = LEFT + col * (w + gutter)
    y, h = (4.84 if row == 0 else 1.47), 2.22
    _text(fig, x, y + h + 0.66, title, fontsize=15, fontweight="bold")
    _text(fig, x, y + h + 0.39, subtitle, fontsize=11.5, color=theme.muted)
    if kelvin:
        ylim = (750, 5810)
        ticks = (BASE.sleep_color_temp, BASE.min_color_temp, 3500, BASE.max_color_temp)
        formatter = "{x:.0f} K"
    else:
        ylim = (-6, 107)
        ticks = (0, 25, 50, 75, BASE.max_brightness)
        formatter = "{x:.0f}%"
    ax = _panel(fig, theme, y, h, ylim, ticks, x=x, w=w, compact=True)
    ax.yaxis.set_major_formatter(formatter)
    return ax


def _grid_rgb(fig, ax, samples):
    rect = ax.get_position()
    x, w = rect.x0 * WIDTH, rect.width * WIDTH
    for i, day in enumerate(samples):
        _rgb_strip(fig, day.rgb, x, 0.95 - i * 0.115, w, 0.088)


MODES = ("default", "linear", "tanh")
MODE_STYLES = ((0, (4, 3)), "-", (0, (5, 2)))


def _ramp_caption(dark, light):
    def duration(delta):
        seconds = delta.total_seconds()
        if not seconds % 3600:
            return f"{seconds / 3600:g} h"
        if not seconds % 60:
            return f"{seconds / 60:g} min"
        return f"{seconds:g} s"

    return f"{duration(dark)} dark / {duration(light)} light"


def _ramp_panel(fig, theme, position, title, subtitle, settings, *, kelvin=False):
    ax = _grid_panel(fig, theme, position, title, subtitle, kelvin=kelvin)
    mode_key = "color_temp_mode" if kelvin else "brightness_mode"
    samples = [_sample(replace(settings, **{mode_key: mode})) for mode in MODES]
    for i, (day, c, ls) in enumerate(
        zip(samples, theme.ramp_colors, MODE_STYLES, strict=True),
    ):
        _curve(
            ax,
            day.kelvin if kelvin else day.brightness,
            c,
            ls=ls,
            lw=2.1 + i * 0.2,
            zorder=4 + i,
        )
    if kelvin:
        _grid_rgb(fig, ax, samples)
    return ax, samples


def _comparison_figure(theme, number, title, settings):
    return _figure(
        theme,
        9.4,
        number,
        title,
        f"Brightness {_brightness_range(settings)}",
        f"Color {_kelvin_range(settings)}",
    )


def _footnotes(fig, theme, y, first, second):
    for baseline, note in ((y, first), (y - 0.23, second)):
        _text(fig, LEFT, baseline, note, fontsize=11.5, color=theme.muted)


def _custom_ramps(theme):
    fig = _comparison_figure(theme, 5, "Custom ramps", BASE)
    asymmetric = replace(
        BASE,
        brightness_mode_time_dark=timedelta(hours=2),
        brightness_mode_time_light=timedelta(minutes=30),
    )
    brightness_panels = (
        (BASE, "A · Brightness modes"),
        (asymmetric, "B · Asymmetric brightness ramps"),
    )
    for col, (settings, title) in enumerate(brightness_panels):
        dark, light = (
            settings.brightness_mode_time_dark,
            settings.brightness_mode_time_light,
        )
        subtitle = _ramp_caption(dark, light)
        if col == 0:
            subtitle = f"Factory ramps  ·  {subtitle}"
        ax, samples = _ramp_panel(fig, theme, (0, col), title, subtitle, settings)
        dark_hours = dark.total_seconds() / 3600
        light_hours = light.total_seconds() / 3600
        windows = (
            (SUNRISE - dark_hours, SUNRISE + light_hours),
            (SUNSET - light_hours, SUNSET + dark_hours),
        )
        for start, end in windows:
            ax.axvspan(start, end, color=theme.sky, alpha=0.12, lw=0, zorder=0.5)
            if col == 0:
                for hour in (start, end):
                    _dot(ax, theme, hour, _at(samples[2].brightness, hour), theme.coral)
    _legend(fig, MODES, theme.ramp_colors, MODE_STYLES, 8.07)
    dark, light = BASE.color_temp_mode_time_dark, BASE.color_temp_mode_time_light
    _ramp_panel(
        fig,
        theme,
        (1, 0),
        "C · Color temperature modes",
        f"Factory ramps  ·  {_ramp_caption(dark, light)}",
        BASE,
        kelvin=True,
    )
    sleep = replace(BASE, adapt_until_sleep=True)
    ax, samples = _ramp_panel(
        fig,
        theme,
        (1, 1),
        "D · Color modes + sleep blend",
        f"transition_until_sleep: true  ·  Sleep {sleep.sleep_color_temp} K",
        sleep,
        kelvin=True,
    )
    handoff = SUNSET + sleep.color_temp_mode_time_dark.total_seconds() / 3600
    note = (handoff, f"{_clock(handoff)}\nSleep blend starts", (13, 33), "left")
    _callouts(ax, theme, samples[2].kelvin, (note,), dot=theme.green, size=11)
    _footnotes(
        fig,
        theme,
        0.40,
        "Shading marks brightness ramp windows. Dots in A mark 5% and 95% of the tanh range.",
        "RGB previews under C and D follow the legend order, top to bottom.",
    )
    return fig


def _intensity_scaling(theme):
    profile = replace(BASE, min_brightness=25, min_color_temp=2200)
    fig = _comparison_figure(theme, 6, "Intensity scales the daily curve", profile)
    levels = (100, 70, 40, 0)
    styles = ("-", (0, (6, 2)), (0, (3, 2)), (0, (1.3, 1.7)))
    _legend(
        fig,
        [f"Intensity {level}%" for level in levels],
        theme.intensity,
        styles,
        8.07,
    )
    for col, floor in enumerate(("sleep", "minimum")):
        settings = replace(profile, intensity_floor=floor)
        samples = [_sample(replace(settings, intensity=level)) for level in levels]
        prefix = "sleep" if settings.intensity_floor_is_sleep else "min"
        lines = list(zip(samples, theme.intensity, styles, strict=True))
        for kelvin, kind, spec, unit in (
            (False, "Brightness", "brightness", "%"),
            (True, "Color temperature", "color_temp", " K"),
        ):
            attr = f"{prefix}_{spec}"
            title = f"{floor.capitalize()} floor · {kind}"
            subtitle = f"{levels[-1]}% → {getattr(settings, attr)}{unit} · {attr}"
            ax = _grid_panel(
                fig,
                theme,
                (int(kelvin), col),
                title,
                subtitle,
                kelvin=kelvin,
            )
            for day, color, style in reversed(lines):
                _curve(
                    ax,
                    day.kelvin if kelvin else day.brightness,
                    color,
                    lw=2.4,
                    ls=style,
                )
            if kelvin:
                _grid_rgb(fig, ax, samples)
    _footnotes(
        fig,
        theme,
        0.39,
        f"{levels[1]}% and {levels[2]}% still follow the sun. With the minimum floor, every color curve meets at {profile.min_color_temp} K overnight.",
        f"RGB previews follow the legend order, from {levels[0]}% at the top to {levels[-1]}% at the bottom.",
    )
    return fig


def _save(fig, path):
    """Compress the chart while preserving every sampled RGB swatch exactly."""
    fig.canvas.draw()
    img = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[:, :, :3])
    strips = []
    for ax in fig.axes:
        if ax.get_label() != "RGB preview":
            continue
        x0, y0, x1, y1 = ax.bbox.extents
        box = (round(x0), img.height - round(y1), round(x1), img.height - round(y0))
        # Every row in the preview is identical. Keep only one scanline.
        mid = (box[1] + box[3]) // 2
        scanline = np.asarray(img.crop((box[0], mid, box[2], mid + 1)))[0]
        strips.append((box, scanline))

    colors = sorted({tuple(rgb) for _, row in strips for rgb in row})
    compact = img.quantize(colors=256 - len(colors), method=Image.Quantize.MEDIANCUT)
    palette = compact.getpalette()
    # Keep the figure canvas an exact match for the surrounding page.
    canvas = 3 * compact.getpixel((0, 0))
    palette[canvas : canvas + 3] = img.getpixel((0, 0))
    start = len(palette) // 3
    compact.putpalette([*palette, *(channel for rgb in colors for channel in rgb)])
    indexes = {rgb: i for i, rgb in enumerate(colors, start)}
    for box, row in strips:
        pixels = np.array([[indexes[tuple(rgb)] for rgb in row]], dtype=np.uint8)
        swatch = Image.fromarray(pixels).resize(
            (box[2] - box[0], box[3] - box[1]),
            Image.Resampling.NEAREST,
        )
        compact.paste(swatch, box)
    compact.save(path, dpi=(DPI, DPI), optimize=True)


def main():
    """Write light and dark PNGs for every plot."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    day = _sample()
    for name, theme in THEMES.items():
        with rc_context(
            {
                "font.family": "DejaVu Sans",
                "text.color": theme.ink,
                "axes.facecolor": theme.panel,
                "axes.labelcolor": theme.muted,
                "axes.edgecolor": theme.hairline,
                "axes.spines.right": False,
                "axes.spines.top": False,
                "axes.labelsize": 13,
                "xtick.color": theme.muted,
                "ytick.color": theme.muted,
            },
        ):
            figures = {
                "sun_position": _sun_position(theme, day),
                "color_temperature": _color_temperature(theme, day),
                "brightness": _brightness(theme, day),
                "transition_until_sleep": _transition(theme, day),
                "custom_ramps": _custom_ramps(theme),
                "intensity_scaling": _intensity_scaling(theme),
            }
            for plot, fig in figures.items():
                _save(fig, OUTPUT / f"{plot}-{name}.png")
                fig.clear()


if __name__ == "__main__":
    main()
