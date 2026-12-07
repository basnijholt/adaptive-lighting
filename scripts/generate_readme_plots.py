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
EVENTS = ((6, "Sunrise"), (12, "Solar noon"), (18, "Sunset"))
CLOCK = "Sunrise 06:00  ·  Sunset 18:00"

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
    sunrise_time=time(6),
    min_sunrise_time=None,
    max_sunrise_time=None,
    sunset_time=time(18),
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


def _figure(theme, height, number, title, subtitle):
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
    ax.axvspan(0, 6, color=theme.night, lw=0, zorder=0)
    ax.axvspan(18, 24, color=theme.night, lw=0, zorder=0)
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


def _callout(ax, theme, point, label, offset, *, ha="left", size=12):
    ax.annotate(
        label,
        xy=point,
        xytext=offset,
        textcoords="offset points",
        color=theme.ink,
        ha=ha,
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
    fig = _figure(
        theme,
        5.7,
        1,
        "Sun position",
        f"{CLOCK}  ·  Normalized position, −1 to +1",
    )
    ax = _panel(fig, theme, 0.56, 3.55, (-1.23, 1.26), (-1, -0.5, 0, 0.5, 1))
    ax.set_ylabel("Normalized sun position", labelpad=12)
    ax.axhspan(0, 1.26, color=theme.amber, alpha=0.065, lw=0, zorder=1)
    ax.axhspan(-1.23, 0, color=theme.sky, alpha=0.046, lw=0, zorder=1)
    ax.axhline(0, color=theme.muted, alpha=0.7, lw=1.25, zorder=2.1)
    _curve(ax, day.sun, theme.amber)
    for x, y, label, offset, ha in (
        (0, day.sun[0], "Solar midnight (−1)", (20, 64), "left"),
        (6, _at(day.sun, 6), "Sunrise (0)", (10, -24), "left"),
        (12, _at(day.sun, 12), "Solar noon (+1)", (0, -27), "center"),
        (18, _at(day.sun, 18), "Sunset (0)", (-10, -24), "right"),
    ):
        _dot(ax, theme, x, y, theme.amber)
        _callout(ax, theme, (x, y), label, offset, ha=ha)
    ax.text(
        0.55,
        0.73,
        "Above horizon (k = +1)\nDrives color temperature",
        color=theme.muted,
        fontsize=13,
        linespacing=1.5,
    )
    ax.text(
        12,
        -0.81,
        "Below horizon (k = −1)\nDrives brightness dimming",
        color=theme.muted,
        ha="center",
        fontsize=13,
        linespacing=1.5,
    )
    return fig


def _color_temperature(theme, day):
    fig = _figure(
        theme,
        6.65,
        2,
        "Color temperature",
        f"{CLOCK}  ·  Default mode  ·  2000–5500 K",
    )
    _text(fig, LEFT, 5.21, "True-color light preview", fontsize=12, fontweight="bold")
    _text(
        fig,
        WIDTH - RIGHT,
        5.21,
        "RGB target · brightness not shown",
        fontsize=11,
        ha="right",
        color=theme.muted,
    )
    _rgb_strip(fig, day.rgb, LEFT, 4.74, DAY_WIDTH, 0.34)
    ax = _panel(fig, theme, 0.56, 3.82, (1500, 6100), (2000, 3000, 4000, 5000, 5500))
    ax.set_ylabel("Color temperature (K)", labelpad=11)
    rgba = np.column_stack((day.rgb / 255, np.full(len(HOURS), 0.42)))
    _gradient(ax, day.kelvin, BASE.min_color_temp, rgba[None, :, :])
    for level, name in (
        (BASE.min_color_temp, "min_color_temp"),
        (BASE.max_color_temp, "max_color_temp"),
    ):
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
    for x, label, offset, ha in (
        (3, "Night plateau · 2000 K", (-102, 35), "left"),
        (12, "12:00 · 5500 K", (0, -43), "center"),
    ):
        y = _at(day.kelvin, x)
        _dot(ax, theme, x, y, theme.amber)
        _callout(ax, theme, (x, y), label, offset, ha=ha)
    return fig


def _brightness(theme, day):
    fig = _figure(theme, 5.7, 3, "Brightness", f"{CLOCK}  ·  Default mode  ·  1–100%")
    ax = _panel(fig, theme, 0.56, 3.55, (-7, 112), (1, 25, 50, 75, 100))
    ax.set_ylabel("Brightness (%)", labelpad=12)
    rgba = np.ones((256, 1, 4))
    rgba[:, :, :3] = to_rgb(theme.amber)
    rgba[:, 0, 3] = np.linspace(0.02, 0.29, len(rgba))
    _gradient(ax, day.brightness, BASE.min_brightness, rgba)
    # Leave the dashed event marks visible through the luminance wash.
    _curve(ax, day.brightness, theme.amber)
    _dot(ax, theme, 12, _at(day.brightness, 12), theme.amber)
    _callout(
        ax,
        theme,
        (12, _at(day.brightness, 12)),
        "Daytime plateau · max_brightness = 100%\nHeld while the sun is above the horizon",
        (0, -49),
        ha="center",
    )
    _dot(ax, theme, 0, day.brightness[0], theme.amber)
    _callout(
        ax,
        theme,
        (0, day.brightness[0]),
        "Solar midnight\nmin_brightness = 1%",
        (27, 160),
    )
    _callout(
        ax,
        theme,
        (20.5, _at(day.brightness, 20.5)),
        "Parabolic dimming\nFollows 1 + sun_position",
        (-64, -37),
        ha="right",
    )
    _callout(
        ax,
        theme,
        (3.35, _at(day.brightness, 3.35)),
        "Parabolic brightening",
        (45, -29),
    )
    return fig


def _transition(theme, day):
    fig = _figure(
        theme,
        7.85,
        4,
        "Transition until sleep",
        f"{CLOCK}  ·  Default color mode  ·  2000–5500 K  ·  Sleep 1000 K / RGB [255, 56, 0]",
    )
    ct_sleep = _sample(replace(BASE, adapt_until_sleep=True))
    rgb_sleep = _sample(
        replace(BASE, adapt_until_sleep=True, sleep_rgb_or_color_temp="rgb_color"),
    )
    ax = _panel(fig, theme, 2.34, 3.7, (650, 5950), (1000, 2000, 3000, 4000, 5500))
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
    _dot(ax, theme, 0, ct_sleep.kelvin[0], theme.amber)
    _callout(ax, theme, (0, ct_sleep.kelvin[0]), "Solar midnight · 1000 K", (29, 72))
    _callout(
        ax,
        theme,
        (21.1, BASE.min_color_temp),
        "Without the blend,\ncolor holds at 2000 K",
        (14, 44),
        ha="center",
    )
    _callout(
        ax,
        theme,
        (22.2, _at(ct_sleep.kelvin, 22.2)),
        "With the blend, color warms\ntoward the sleep target",
        (-101, -7),
        ha="right",
    )
    for y, rgb, mode, label in (
        (1.37, ct_sleep.rgb, "color_temp", "Night: 2000 K → 1000 K"),
        (0.49, rgb_sleep.rgb, "rgb_color", "Night: 2000 K → RGB [255, 56, 0] in HSV"),
    ):
        _text(
            fig,
            LEFT,
            y + 0.44,
            f"sleep_rgb_or_color_temp: {mode}",
            fontsize=12,
            fontweight="bold",
        )
        _text(
            fig,
            WIDTH - RIGHT,
            y + 0.44,
            label,
            ha="right",
            fontsize=11,
            color=theme.muted,
        )
        _rgb_strip(fig, rgb, LEFT, y, DAY_WIDTH, 0.31)
    _text(
        fig,
        LEFT,
        0.22,
        "Strips show the RGB targets at the same times as the plot; brightness is not shown.",
        fontsize=11,
        color=theme.muted,
    )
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
        ticks = (1000, 2000, 3500, 5500)
        formatter = "{x:.0f} K"
    else:
        ylim = (-6, 107)
        ticks = (0, 25, 50, 75, 100)
        formatter = "{x:.0f}%"
    ax = _panel(fig, theme, y, h, ylim, ticks, x=x, w=w, compact=True)
    ax.yaxis.set_major_formatter(formatter)
    return ax


def _grid_rgb(fig, ax, samples):
    rect = ax.get_position()
    x, w = rect.x0 * WIDTH, rect.width * WIDTH
    for i, day in enumerate(samples):
        _rgb_strip(fig, day.rgb, x, 0.95 - i * 0.115, w, 0.088)


def _ramp_panel(fig, theme, position, title, subtitle, *, kelvin=False, **settings):
    ax = _grid_panel(fig, theme, position, title, subtitle, kelvin=kelvin)
    mode_key = "color_temp_mode" if kelvin else "brightness_mode"
    samples = [
        _sample(replace(BASE, **settings, **{mode_key: mode}))
        for mode in ("default", "linear", "tanh")
    ]
    colors = (theme.muted, theme.sky, theme.coral)
    styles = ((0, (4, 3)), "-", (0, (5, 2)))
    for i, (day, c, ls) in enumerate(zip(samples, colors, styles, strict=True)):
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
    return ax, samples, colors, styles


def _custom_ramps(theme):
    fig = _figure(
        theme,
        9.4,
        5,
        "Custom ramps",
        f"{CLOCK}  ·  Brightness 1–100%  ·  Color 2000–5500 K",
    )
    for col, dark, light, title, subtitle in (
        (
            0,
            15,
            60,
            "A · Brightness modes",
            "Factory ramps  ·  15 min dark / 1 h light",
        ),
        (1, 120, 30, "B · Asymmetric brightness ramps", "2 h dark / 30 min light"),
    ):
        ax, samples, colors, styles = _ramp_panel(
            fig,
            theme,
            (0, col),
            title,
            subtitle,
            brightness_mode_time_dark=timedelta(minutes=dark),
            brightness_mode_time_light=timedelta(minutes=light),
        )
        windows = ((6 - dark / 60, 6 + light / 60), (18 - light / 60, 18 + dark / 60))
        for start, end in windows:
            ax.axvspan(start, end, color=theme.sky, alpha=0.12, lw=0, zorder=0.5)
            if col == 0:
                for hour in (start, end):
                    _dot(
                        ax,
                        theme,
                        hour,
                        _at(samples[2].brightness, hour),
                        theme.coral,
                    )
    _legend(fig, ("default", "linear", "tanh"), colors, styles, 8.07)
    _ramp_panel(
        fig,
        theme,
        (1, 0),
        "C · Color temperature modes",
        "Factory ramps  ·  15 min dark / 1 h light",
        kelvin=True,
    )
    ax, samples, _, _ = _ramp_panel(
        fig,
        theme,
        (1, 1),
        "D · Color modes + sleep blend",
        "transition_until_sleep: true  ·  Sleep 1000 K",
        kelvin=True,
        adapt_until_sleep=True,
    )
    handoff = 18 + BASE.color_temp_mode_time_dark.total_seconds() / 3600
    handoff_ct = _at(samples[2].kelvin, handoff)
    _dot(ax, theme, handoff, handoff_ct, theme.green)
    _callout(
        ax,
        theme,
        (handoff, handoff_ct),
        "18:15\nSleep blend starts",
        (13, 33),
        size=11,
    )
    _text(
        fig,
        LEFT,
        0.40,
        "Shading marks brightness ramp windows. Dots in A mark 5% and 95% of the tanh range.",
        fontsize=11.5,
        color=theme.muted,
    )
    _text(
        fig,
        LEFT,
        0.17,
        "RGB previews under C and D follow the legend order, top to bottom.",
        fontsize=11.5,
        color=theme.muted,
    )
    return fig


def _intensity_scaling(theme):
    fig = _figure(
        theme,
        9.4,
        6,
        "Intensity scales the daily curve",
        f"{CLOCK}  ·  Brightness 25–100%  ·  Color 2200–5500 K",
    )
    settings = replace(BASE, min_brightness=25, min_color_temp=2200)
    levels = (100, 70, 40, 0)
    styles = ("-", (0, (6, 2)), (0, (3, 2)), (0, (1.3, 1.7)))
    _legend(
        fig,
        [f"Intensity {level}%" for level in levels],
        theme.intensity,
        styles,
        8.07,
    )
    for col, floor, name, brightness_floor, color_floor in (
        (
            0,
            "sleep",
            "Sleep floor",
            "1% · sleep_brightness",
            "1000 K · sleep_color_temp",
        ),
        (
            1,
            "minimum",
            "Minimum floor",
            "25% · min_brightness",
            "2200 K · min_color_temp",
        ),
    ):
        samples = [
            _sample(replace(settings, intensity_floor=floor, intensity=level))
            for level in levels
        ]
        for row, kind, endpoint in (
            (0, "Brightness", brightness_floor),
            (1, "Color temperature", color_floor),
        ):
            ax = _grid_panel(
                fig,
                theme,
                (row, col),
                f"{name} · {kind}",
                f"0% → {endpoint}",
                kelvin=bool(row),
            )
            for day, color, style in reversed(
                list(zip(samples, theme.intensity, styles, strict=True)),
            ):
                _curve(
                    ax,
                    day.kelvin if row else day.brightness,
                    color,
                    lw=2.4,
                    ls=style,
                )
            if row:
                _grid_rgb(fig, ax, samples)
    _text(
        fig,
        LEFT,
        0.39,
        "70% and 40% still follow the sun. With the minimum floor, every color curve meets at 2200 K overnight.",
        fontsize=11.5,
        color=theme.muted,
    )
    _text(
        fig,
        LEFT,
        0.16,
        "RGB previews follow the legend order, from 100% at the top to 0% at the bottom.",
        fontsize=11.5,
        color=theme.muted,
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
