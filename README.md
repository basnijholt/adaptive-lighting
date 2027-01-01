[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg?style=for-the-badge)](https://github.com/hacs/integration)
[![Version](https://img.shields.io/github/v/release/basnijholt/adaptive-lighting?style=for-the-badge)](https://github.com/basnijholt/adaptive-lighting/releases/latest)
[![Documentation](https://img.shields.io/badge/Documentation-Read%20the%20docs-blue?style=for-the-badge)](https://adaptive-lighting.nijho.lt/)
[![Simulator](https://img.shields.io/badge/Simulator-Try%20it-yellow?style=for-the-badge)](https://adaptive-lighting.nijho.lt/simulator/)
<!-- ALL-CONTRIBUTORS-BADGE:START - Do not remove or modify this section -->
[![All Contributors](https://img.shields.io/badge/all_contributors-209-orange.svg?style=flat-square)](#contributors-)
<!-- ALL-CONTRIBUTORS-BADGE:END -->

# 🌞 Adaptive Lighting

<img src="https://raw.githubusercontent.com/home-assistant/brands/master/custom_integrations/adaptive_lighting/icon@2x.png" alt="Adaptive Lighting logo" width="160" height="160" />

Adaptive Lighting is a custom integration for [Home Assistant](https://www.home-assistant.io/) that automatically adjusts the brightness and color of your lights based on the sun's position. It can adapt lights as soon as you turn them on and keep them in sync throughout the day, while letting you take manual control whenever you need it.

Cooler light around noon and warmer light around sunrise and sunset follow the natural daylight cycle to support your circadian rhythm. When you're winding down, sleep mode switches to a brightness and color you choose, typically dimmer and warmer.

The same lamp setting can feel too dim beside a bright window and too bright on a cloudy afternoon. With optional [Ambient Light Control](ALC.md), you can choose how each profile responds to daylight. Raise the lights to soften the contrast with a bright window, or dim them when sunlight fills the room. Both approaches work without a physical light sensor.

[![Install via HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=basnijholt&repository=adaptive-lighting&category=integration)

**[Documentation](https://adaptive-lighting.nijho.lt/)** · **[Interactive Simulator](https://adaptive-lighting.nijho.lt/simulator/)**

https://github.com/basnijholt/adaptive-lighting/assets/6897215/68908f7d-fbf1-4991-98ce-3f2af6df996f

## :books: Table of Contents

<!-- START doctoc generated TOC please keep comment here to allow auto update -->
<!-- DON'T EDIT THIS SECTION, INSTEAD RE-RUN doctoc TO UPDATE -->

- [:bulb: Features](#bulb-features)
- [:rocket: Installation & Quick Start](#rocket-installation--quick-start)
  - [Install via HACS (recommended)](#install-via-hacs-recommended)
  - [Manual installation](#manual-installation)
- [:bar_chart: How It Works: Graphs, Formulas & Custom Ramps](#bar_chart-how-it-works-graphs-formulas--custom-ramps)
  - [:sunny: Sun Position](#sunny-sun-position)
  - [:thermometer: Color Temperature](#thermometer-color-temperature)
  - [:high_brightness: Brightness](#high_brightness-brightness)
  - [While using `transition_until_sleep: true`](#while-using-transition_until_sleep-true)
  - [:triangular_ruler: Brightness & Color Temperature Formulas](#triangular_ruler-brightness--color-temperature-formulas)
  - [:chart_with_upwards_trend: Custom Ramps (`brightness_mode` & `color_temp_mode`)](#chart_with_upwards_trend-custom-ramps-brightness_mode--color_temp_mode)
- [:control_knobs: Core Concepts](#control_knobs-core-concepts)
  - [:control_knobs: Regain Manual Control](#control_knobs-regain-manual-control)
  - [:level_slider: Intensity](#level_slider-intensity)
- [:gear: Configuration](#gear-configuration)
  - [:memo: Options](#memo-options)
  - [Full YAML Configuration Example](#full-yaml-configuration-example)
- [:hammer_and_wrench: Services](#hammer_and_wrench-services)
  - [`adaptive_lighting.apply`](#adaptive_lightingapply)
  - [`adaptive_lighting.set_manual_control`](#adaptive_lightingset_manual_control)
  - [`adaptive_lighting.change_switch_settings`](#adaptive_lightingchange_switch_settings)
  - [`adaptive_lighting.get_configuration`](#adaptive_lightingget_configuration)
- [:robot: Automation Examples](#robot-automation-examples)
- [:sos: Troubleshooting](#sos-troubleshooting)
  - [:exclamation: Common Problems & Solutions](#exclamation-common-problems--solutions)
    - [:bulb: Lights Stop Adapting After a Physical Turn-On](#bulb-lights-stop-adapting-after-a-physical-turn-on)
    - [:bulb: Lights Not Responding or Turning On by Themselves](#bulb-lights-not-responding-or-turning-on-by-themselves)
    - [Color-temperature lights incorrectly detected as manually controlled](#color-temperature-lights-incorrectly-detected-as-manually-controlled)
    - [:signal_strength: WiFi Networks](#signal_strength-wifi-networks)
    - [:spider_web: Zigbee, Z-Wave, and Other Mesh Networks](#spider_web-zigbee-z-wave-and-other-mesh-networks)
    - [:rainbow: Light Colors Not Matching](#rainbow-light-colors-not-matching)
    - [:bulb: Bulb-Specific Issues](#bulb-bulb-specific-issues)
- [:eyes: See Also & Credits](#eyes-see-also--credits)
  - [Tutorials & Articles](#tutorials--articles)
  - [Additional Resources & Credits](#additional-resources--credits)
- [:globe_with_meridians: Translating Adaptive Lighting](#globe_with_meridians-translating-adaptive-lighting)
- [:busts_in_silhouette: Contributors](#busts_in_silhouette-contributors)

<!-- END doctoc generated TOC please keep comment here to allow auto update -->

<!-- SECTION:features:START -->
## :bulb: Features

- **Adapt on turn-on and throughout the day.** By default, Adaptive Lighting intercepts Home Assistant's `light.turn_on` calls to set brightness and color immediately. It then adjusts lights that are on at a regular interval. Use `only_once` if you only want the initial adjustment.
- **Use separate profiles.** Give each room or group of lights its own brightness range, color temperatures, and sleep settings.
- **Keep manual control.** Pause adaptation when you or an automation changes a light, then resume when you're ready.

Each profile creates four switches and an optional intensity dial. For a new profile named `living_room`, the default entity IDs are:

| Entity | What it controls |
| --- | --- |
| `switch.adaptive_lighting_living_room` | Turns adaptation on or off and exposes the calculated targets in its attributes. |
| `switch.adaptive_lighting_living_room_sleep_mode` | Uses the configured sleep brightness and color. |
| `switch.adaptive_lighting_living_room_adapt_brightness` | Toggles brightness adjustment on supported lights. |
| `switch.adaptive_lighting_living_room_adapt_color` | Toggles color adjustment on supported lights. |
| `number.adaptive_lighting_living_room_intensity` | Scales the adaptive range toward a configurable floor; disabled by default. |

Older profiles may still have child IDs such as `switch.adaptive_lighting_sleep_mode_living_room`.

On your profile's device, turn off **Adapt Brightness** for color-only adaptation, or turn off **Adapt Color** for brightness-only adaptation. The profile stops adjusting and ignores manual changes to the disabled attribute. The brightness and color limits only set a range when that adaptation is on.
<!-- SECTION:features:END -->

## :rocket: Installation & Quick Start

Adaptive Lighting requires Home Assistant **2026.1.0** or newer.

### Install via HACS (recommended)

[![Open Adaptive Lighting in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=basnijholt&repository=adaptive-lighting&category=integration)

1. Open Adaptive Lighting using the button above, or search for it in [HACS](https://hacs.xyz/).
2. Select **Download**.
3. Restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration → Adaptive Lighting**. Name your profile, then open its settings and select the lights to adapt.

### Manual installation

1. Download the [latest release](https://github.com/basnijholt/adaptive-lighting/releases/latest).
2. Copy the `custom_components/adaptive_lighting` folder into your Home Assistant `config/custom_components/` directory.
3. Restart Home Assistant and add the integration as in step 4 above.

For either install method, turn on the profile's main Adaptive Lighting switch, then turn on one of its lights to see it adapt. The UI setup needs no YAML. If you prefer to define a profile in `configuration.yaml`, follow the [configuration steps](#gear-configuration) instead of adding it in the UI.

<!-- SECTION:graphs:START -->
## :bar_chart: How It Works: Graphs, Formulas & Custom Ramps

These graphs use a fixed 06:00 sunrise and 18:00 sunset to show the daily cycle. They show the integration's calculated targets, before the limits of any individual light are applied.

### :sunny: Sun Position

<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/sun_position-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/graphs/sun_position-light.png" />
  <img alt="Normalized sun position: −1 at midnight, 0 at sunrise and sunset, and +1 at solar noon." src="https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/sun_position-light.png" loading="lazy" />
</picture>

### :thermometer: Color Temperature

<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/color_temperature-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/graphs/color_temperature-light.png" />
  <img alt="Default color temperature holds at 2000 K at night and peaks at 5500 K at noon, with a preview of the RGB targets." src="https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/color_temperature-light.png" loading="lazy" />
</picture>

### :high_brightness: Brightness

<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/brightness-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/graphs/brightness-light.png" />
  <img alt="Default brightness stays at 100% from sunrise to sunset and dims toward 1% at solar midnight." src="https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/brightness-light.png" loading="lazy" />
</picture>

### While using `transition_until_sleep: true`

<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/transition_until_sleep-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/graphs/transition_until_sleep-light.png" />
  <img alt="With transition until sleep, nighttime color warms from 2000 K toward 1000 K or an RGB ember at midnight." src="https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/transition_until_sleep-light.png" loading="lazy" />
</picture>
<!-- SECTION:graphs:END -->

<!-- SECTION:curve-formulas:START -->
### :triangular_ruler: Brightness & Color Temperature Formulas

These formulas describe the targets before device limits are applied. With sleep mode on, the configured sleep values replace the adaptive curves.

**Sun position**

The sun position is a normalized value from −1 to +1, not a solar elevation angle. The four daily events are `sunrise = 0`, `solar_noon = +1`, `sunset = 0`, and `solar_midnight = -1`. Adaptive Lighting uses a separate parabola between each pair of consecutive events:

```text
sun_position(t) = k * (1 - ((t - h) / (h - x))^2)
```

| Symbol | Meaning |
| --- | --- |
| `t` | Target timestamp. When adapting with a transition, `t = now + transition` so the target matches the end of the transition. |
| `k` | `+1` between sunrise and sunset; `−1` between sunset and the next sunrise. |
| `h` | Timestamp of the extremum in this interval: solar noon or solar midnight. |
| `x` | Timestamp of the horizon crossing in this interval: sunrise or sunset. |

**Default brightness (`brightness_mode: default`)**

```text
s = sun_position(t)

s > 0:   brightness = max_brightness
s <= 0:  brightness = min_brightness + (max_brightness - min_brightness) * (1 + s)
```

Brightness is a percentage: it stays at `max_brightness` during the day and reaches `min_brightness` at solar midnight.

**Default color temperature (`color_temp_mode: default`)**

```text
round5(v) = 5 * round(v / 5)

if s > 0:
    color_temp = round5(min_color_temp + (max_color_temp - min_color_temp) * s)
elif s == 0 or transition_until_sleep is false:
    color_temp = min_color_temp
else:  # s < 0 and transition_until_sleep is true
    color_temp = round5(sleep_color_temp
                       + (min_color_temp - sleep_color_temp) * (1 + s))
```

Temperatures are in Kelvin; `round5` rounds to the nearest 5 K. If `transition_until_sleep` is enabled and `sleep_rgb_or_color_temp: rgb_color`, the nighttime RGB target blends in HSV from the RGB equivalent of `min_color_temp` toward `sleep_rgb_color` with progress `-s`.

**Linear and tanh ramps (brightness or color temperature)**

The ramps use `x = t - t_event`, in seconds relative to the selected sunrise or sunset. Brightness uses the horizon event next to `t` in the sun-event sequence; color temperature uses the nearer of the surrounding horizon events. Use the dark and light durations for the chosen mode (`brightness_mode_time_dark` / `brightness_mode_time_light` or `color_temp_mode_time_dark` / `color_temp_mode_time_light`). `y_min` and `y_max` are the corresponding configured brightness or color temperature endpoints.

| Event | Window `[x1, x2]` | Linear values `(y1, y2)` | Tanh fractions `(p1, p2)` |
| --- | --- | --- | --- |
| Sunrise | `[−time_dark, +time_light]` | `(y_min, y_max)` | `(0.05, 0.95)` |
| Sunset | `[−time_light, +time_dark]` | `(y_max, y_min)` | `(0.95, 0.05)` |

```text
linear: y(x) = y1 + (x - x1) * (y2 - y1) / (x2 - x1)
tanh:   y(x) = y_min + (y_max - y_min) * 0.5 * (tanh(a * (x - b)) + 1)
```

Both outputs are clamped between the configured endpoints, even if those are inverted. The `tanh` fit passes through 5% and 95% of the range at the specified times (reversed at sunset), then continues toward the bounds outside the ramp window. If `x2 <= x1`, either mode switches immediately at the event instead of ramping.

<details markdown="1">
<summary>How the tanh coefficients are calculated</summary>

```text
u1 = atanh(2 * p1 - 1)
u2 = atanh(2 * p2 - 1)
a  = (u2 - u1) / (x2 - x1)
b  = x1 - u1 / a
```

`atanh` is the inverse hyperbolic tangent.

</details>

**Nighttime color blend with custom ramps**

With `color_temp_mode: linear` or `tanh` and `transition_until_sleep: true`, the blend runs between the dark end of the sunset ramp and the dark start of the sunrise ramp, if both leave room on either side of solar midnight. `t_midnight` is the solar midnight timestamp; `span` is the number of seconds from there to the ramp boundary on the relevant side of the night. `ramp_kelvin` is the color temperature at the dark sunset ramp endpoint.

```text
fraction   = (|t - t_midnight| / span)^2
color_temp = sleep_color_temp + (ramp_kelvin - sleep_color_temp) * fraction
```

Here `fraction` is the **ramp** weight: it falls to 0 at solar midnight. With `sleep_rgb_or_color_temp: rgb_color`, the RGB target blends in HSV from the ramp color toward `sleep_rgb_color` with progress `1 - fraction`. Custom-ramp Kelvin values and the Kelvin blend are rounded to the nearest 5 K without changing or overshooting their endpoints.

**Intensity scaling**

```text
output = floor_value + (adaptive_value - floor_value) * intensity / 100
```

[Intensity](#level_slider-intensity) scales the resulting brightness and color toward the configured floor. Interpolated color temperature is rounded to the nearest whole Kelvin. For an RGB sleep floor, color is blended in HSV. Scaling is skipped at 100% and in sleep mode.
<!-- SECTION:curve-formulas:END -->

<!-- SECTION:brightness-modes:START -->
### :chart_with_upwards_trend: Custom Ramps (`brightness_mode` & `color_temp_mode`)

Use `brightness_mode` to choose how lights brighten around sunrise and dim around sunset. Choose `default` ([as illustrated in the graphs section](#high_brightness-brightness)), `linear`, or `tanh`. For custom ramps, set `brightness_mode_time_dark` and `brightness_mode_time_light` in seconds.

| Ramp | Window | `linear` | `tanh` |
| --- | --- | --- | --- |
| Sunrise | From `time_dark` before sunrise to `time_light` after sunrise | `min_brightness` → `max_brightness` | 5% → 95% of the brightness range |
| Sunset | From `time_light` before sunset to `time_dark` after sunset | `max_brightness` → `min_brightness` | 95% → 5% of the brightness range |

Percentages for `tanh` are positions **within the range** from `min_brightness` to `max_brightness`, not percentages of either setting. A [hyperbolic tangent](https://mathworld.wolfram.com/HyperbolicTangent.html) makes the ramp change fastest near its midpoint and approach the configured limits farther from the event.

`color_temp_mode` supports the same `default`, `linear`, and `tanh` choices. Use `color_temp_mode_time_dark` and `color_temp_mode_time_light` to set independent durations for the color ramps.

<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/custom_ramps-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/graphs/custom_ramps-light.png" />
  <img alt="Four plots compare default, linear, and tanh brightness and color ramps, varying ramp durations and showing the nighttime sleep blend." src="https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/custom_ramps-light.png" loading="lazy" />
</picture>

> Try different values in the [Interactive Simulator](https://adaptive-lighting.nijho.lt/simulator/).
<!-- SECTION:brightness-modes:END -->

## :control_knobs: Core Concepts

<!-- SECTION:manual-control:START -->
### :control_knobs: Regain Manual Control

With `take_over_control` enabled, Adaptive Lighting can pause adaptation when you or an automation changes a light. Turn the light off and back on or call [`adaptive_lighting.set_manual_control`](#adaptive_lightingset_manual_control) with `manual_control: false` to resume. Set `autoreset_control_seconds` if you want it to resume after a timeout.

Turn off **Adapt Brightness** or **Adapt Color** on the profile's device to stop adapting and ignore manual changes to that attribute. For example, with **Adapt Brightness** off, manually dimming a light won't pause color adaptation, even in `pause_all` mode.

With `take_over_control` on, enabling `detect_non_ha_changes` does two things:

- **Adapts external turn-ons.** A light that goes from `off` to `on` without a matching Home Assistant turn-on (`light.turn_on` or `light.toggle` from `off`) can still adapt. This can happen with a physical switch, vendor app, Siri, or Google Assistant. Enable `manual_control_on_external_turn_on` to leave those turn-ons under manual control instead. A light returning from `unavailable` to `on` follows a separate reconnection path.
- **Pauses adaptation for external changes to already-on lights.** Once Adaptive Lighting has adapted a light, it compares reported brightness and color with the settings it last applied. If it detects a significant change, it marks the light as manually controlled and pauses both attributes or only the changed ones, depending on `take_over_control_mode`. This detection still works with `manual_control_on_external_turn_on` enabled.

Adaptive Lighting fires `adaptive_lighting.manual_control` when it detects a manual change to an already-on light (including through `light.turn_on`) or when `adaptive_lighting.set_manual_control` marks a light as manual. Unmatched `off` → `on` turn-ons do not fire this event.

With `expand_light_groups: false`, manual control belongs to the group. A direct member change cannot pause adaptation for only that member; use group-level manual control or enable expansion for individual tracking.
Explicit member targets in Adaptive Lighting services stay individual targets and do not mark or command the whole group.
Changing expansion at runtime discards tracking and pending adaptation for targets no longer used by any profile.

The Adaptive Lighting switch exposes these read-only attributes for its lights:

- `manual_control`: lights with any attribute marked as manually controlled.
- `manual_control_brightness`: lights with brightness marked as manually controlled.
- `manual_control_color`: lights with color marked as manually controlled.

These lists report manual-control flags. Actual adaptation also depends on `take_over_control_mode` and the brightness/color adaptation switches. For example, under the default `pause_all` mode, manually changing only brightness leaves `manual_control_color` empty while pausing both brightness and color adaptation. Under `pause_changed`, color can continue adapting.

The attributes are absent when the Adaptive Lighting switch is off. Use a fallback when checking them in templates:

```jinja
{{ 'light.bedroom' in (state_attr('switch.adaptive_lighting_bedroom', 'manual_control_brightness') or []) }}
```

> [!WARNING]
> `detect_non_ha_changes` calls `homeassistant.update_entity` every `interval`. Some lights falsely report that they're on and may turn on unexpectedly when adapted. Disable the option if this happens.
<!-- SECTION:manual-control:END -->

<!-- SECTION:intensity:START -->
### :level_slider: Intensity

Each profile has an optional number entity, such as `number.adaptive_lighting_living_room_intensity`. It is **disabled by default**. To enable it for a profile, go to **Settings → Devices & Services → Adaptive Lighting**, open that profile's device, and enable **Intensity** under disabled entities.

The dial scales how far the adaptive settings travel from their floor:

```
output = floor_value + (adaptive_value - floor_value) × intensity / 100
```

At 100%, the default, the lights receive the adaptive values unchanged and interpolation is skipped.
At 0%, the target stays at the configured floor. In between, the sun keeps moving the adaptive targets through a smaller range.

The floor is set per configuration with `intensity_floor`:

- `sleep` (the default) interpolates towards `sleep_brightness` and the configured sleep color, so 0% matches what sleep mode would do. Color-capable lights use `sleep_rgb_color` when configured; CT-only lights use `sleep_color_temp`.
- `minimum` interpolates towards `min_brightness` and `min_color_temp`. Both endpoints stay within the adaptive range. If you use an inverted brightness curve (`min_brightness > max_brightness`), lowering intensity can increase brightness. With `color_temp_mode: default` and `transition_until_sleep` disabled, the color temperature is already `min_color_temp` after sunset, so the dial leaves color alone then.

<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/intensity_scaling-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/graphs/intensity_scaling-light.png" />
  <img alt="Brightness and color curves at 100%, 70%, 40%, and 0% intensity, comparing the lower sleep floor with the minimum floor." src="https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/intensity_scaling-light.png" loading="lazy" />
</picture>

Enabling `transition_until_sleep` forces the `sleep` floor whatever `intensity_floor` says.
With warmer sleep settings, the adaptive color after sunset goes below `min_color_temp`; using the minimum endpoint could then make dial-down cool the light.
The switch's `intensity_floor` attribute reports the floor actually in use.

Sleep mode ignores the dial entirely — its output already *is* the sleep value.

The sleep endpoint can go below `min_brightness`. Lowering intensity dims and warms only when the endpoint is dimmer and warmer than the current adaptive target. Intensity 0 means the endpoint, not off.

Changes affect eligible, already-on lights and preserve manual control. Restarts restore intensity before adaptation and respect `only_once`; moving the dial explicitly adapts immediately. Runtime settings resets preserve intensity. Disabling the dial immediately restores the switch’s 100% target; eligible lights that are already on pick it up on the next adaptation, normally at the next interval or reload. See [Intensity](https://adaptive-lighting.nijho.lt/advanced/intensity/) for interactions and the existing helper-automation alternative.
<!-- SECTION:intensity:END -->

## :gear: Configuration

- **UI:** Open **Settings → Devices & Services → Adaptive Lighting**, then choose **Configure** for your profile. No `configuration.yaml` entry is needed.
- **YAML:** Define profiles in `configuration.yaml`. Edit YAML-configured profiles in YAML and restart Home Assistant to apply changes.

```yaml
adaptive_lighting:
  - name: "Living Room"
    lights:
      - light.living_room_lights
```

### :memo: Options

The options and defaults below apply to both YAML and UI setup.

<!-- CODE:START -->
<!-- from adaptive_lighting._docs_helpers import generate_config_markdown_table -->
<!-- print(generate_config_markdown_table()) -->
<!-- CODE:END -->

<!-- OUTPUT:START -->
<!-- ⚠️ This content is auto-generated by `markdown-code-runner`. -->
| Variable name                               | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Default        | Type                                                                           |
|:--------------------------------------------|:-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|:---------------|:-------------------------------------------------------------------------------|
| `ambient_preset`                            | Choose a starting point for Virtual daylight. A new preset replaces the ambient weights and tuning. Custom keeps the current settings. Explicit YAML or action values override the preset, including zero.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | `custom`       | one of `['custom', 'balanced', 'daylight', 'rhythm', 'strong_sun', 'weather']` |
| `weather_entity`                            | Simple and Windows require a weather entity. Ambient and Virtual can use solar position and time of day without one. Virtual assumes clear skies for the lux estimate when weather data is missing.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `None`         | weather `entity_id`                                                            |
| `daylight_reduction`                        | Maximum daytime brightness reduction in strong, clear daylight (0-100%). Used by the simple model when a weather entity is selected.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `30`           | `int` 0-100                                                                    |
| `daylight_mode`                             | Simple uses solar elevation. Windows filters a daylight factor. Ambient adjusts brightness and color temperature independently. Virtual uses the Ambient settings and adds estimated outdoor lux weighted by window direction.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | `simple`       | one of `['simple', 'windows', 'ambient', 'virtual']`                           |
| `daylight_facades`                          | Windows and Virtual modes. Enter comma-separated azimuth:weight:half-width entries in degrees, e.g. 180:1:90. Only Windows uses the cardinal sliders to override these weights.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | ``             | `str`                                                                          |
| `daylight_window_north`                     | Windows only. Set the total weight of windows facing 0°. Use -1 for no contribution, 0 for normal and +1 for double. Clearing uses the configured window directions. A new direction has a 90° half-width.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | `None`         | `float` -1-1                                                                   |
| `daylight_window_east`                      | Windows only. Set the total weight of windows facing 90°. Use -1 for no contribution, 0 for normal and +1 for double. Clearing uses the configured window directions. A new direction has a 90° half-width.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `None`         | `float` -1-1                                                                   |
| `daylight_window_south`                     | Windows only. Set the total weight of windows facing 180°. Use -1 for no contribution, 0 for normal and +1 for double. Clearing uses the configured window directions. A new direction has a 90° half-width.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `None`         | `float` -1-1                                                                   |
| `daylight_window_west`                      | Windows only. Set the total weight of windows facing 270°. Use -1 for no contribution, 0 for normal and +1 for double. Clearing uses the configured window directions. A new direction has a 90° half-width.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `None`         | `float` -1-1                                                                   |
| `daylight_sun_weight`                       | Windows model. Scale the daylight from solar elevation. Use -1 for no contribution, 0 for normal and +1 for double.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `0.0`          | `float` -1-1                                                                   |
| `daylight_cloud_weight`                     | Windows model. Scale the loss of daylight from cloud cover. Use -1 for no loss, 0 for normal and +1 for double.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `0.0`          | `float` -1-1                                                                   |
| `daylight_fog_weight`                       | Windows model. Scale the loss of daylight in fog. Use -1 for no loss, 0 for normal and +1 for double.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `0.0`          | `float` -1-1                                                                   |
| `daylight_precipitation_weight`             | Windows model. Scale the loss of daylight from rain, snow and hail. Use -1 for no loss, 0 for normal and +1 for double.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | `0.0`          | `float` -1-1                                                                   |
| `daylight_weather_curve`                    | Windows, Ambient and Virtual modes. Shape the response to cloud coverage. Linear treats equal changes equally, logarithmic emphasizes low coverage, and tanh emphasizes the middle of the range. The lux estimate uses its own cloud model.                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `linear`       | one of `['linear', 'logarithmic', 'tanh']`                                     |
| `daylight_calibration`                      | Windows model. Add this offset to lighting demand before applying the factor limits.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0.0`          | `float` -0.15-0.15                                                             |
| `daylight_response_up`                      | Windows model. Percentage of the distance towards a higher lighting demand applied per change in the raw factor.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | `30`           | `int` 0-100                                                                    |
| `daylight_response_down`                    | Windows model. Percentage of the distance towards a lower lighting demand applied per change in the raw factor.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `14`           | `int` 0-100                                                                    |
| `daylight_min_factor`                       | Windows model. Lowest allowed daylight factor (0-1).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0.7`          | `float` 0-1                                                                    |
| `daylight_max_factor`                       | Windows model. Highest allowed daylight factor (0-1).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `1.0`          | `float` 0-1                                                                    |
| `daylight_fallback_factor`                  | Windows model. Starting daylight factor when input and a saved factor are unavailable. The configured factor limits still apply.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | `0.85`         | `float` 0-1                                                                    |
| `daylight_apply_to_profile`                 | Apply daytime brightness compensation in Windows, Ambient and Virtual modes. Ambient and Virtual also adjust color temperature. Turn off to preview the results in the switch attributes. In Ambient and Virtual modes, look for `ambient_brightness_pct` and `ambient_color_temp_kelvin`.                                                                                                                                                                                                                                                                                                                                                                                                                             | `True`         | bool                                                                           |
| `ambient_base_brightness`                   | Ambient and Virtual modes. Set the neutral daytime brightness in percent. Zero uses the profile maximum. Choose a lower value to leave room to brighten. The profile limits still apply.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | `0`            | `int` 0-100                                                                    |
| `ambient_range`                             | Ambient and Virtual modes. Set the maximum change in either direction in percentage points. The weights add together before this limit applies.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `20`           | `int` 0-100                                                                    |
| `ambient_sun_weight`                        | Ambient and Virtual modes. Adjust brightness for sunny or partly cloudy skies. Sunlight increases from 0° to 15° elevation and decreases with cloud cover. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `0.0`          | `float` -1-1                                                                   |
| `ambient_cloud_weight`                      | Ambient and Virtual modes. Adjust brightness for cloud cover using the selected weather curve. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | `0.0`          | `float` -1-1                                                                   |
| `ambient_fog_weight`                        | Ambient and Virtual modes. Adjust brightness for fog. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | `0.0`          | `float` -1-1                                                                   |
| `ambient_precipitation_weight`              | Ambient and Virtual modes. Adjust brightness for rain, snow or hail. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `0.0`          | `float` -1-1                                                                   |
| `ambient_north_weight`                      | Ambient and Virtual modes. Adjust brightness for sunlight through north-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `0.0`          | `float` -1-1                                                                   |
| `ambient_east_weight`                       | Ambient and Virtual modes. Adjust brightness for sunlight through east-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | `0.0`          | `float` -1-1                                                                   |
| `ambient_south_weight`                      | Ambient and Virtual modes. Adjust brightness for sunlight through south-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `0.0`          | `float` -1-1                                                                   |
| `ambient_west_weight`                       | Ambient and Virtual modes. Adjust brightness for sunlight through west-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | `0.0`          | `float` -1-1                                                                   |
| `ambient_twilight_weight`                   | Ambient and Virtual modes. Adjust brightness for dusk as the sun descends from 0° to -6°. The effect stays at full strength until solar midnight. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `0.0`          | `float` -1-1                                                                   |
| `ambient_morning_weight`                    | Ambient and Virtual modes. Adjust brightness for the morning, peaking at 8 AM local time. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0.0`          | `float` -1-1                                                                   |
| `ambient_midday_weight`                     | Ambient and Virtual modes. Adjust brightness for midday, peaking at 1 PM local time. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `0.0`          | `float` -1-1                                                                   |
| `ambient_evening_weight`                    | Ambient and Virtual modes. Adjust brightness for the evening, peaking at 6 PM local time. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0.0`          | `float` -1-1                                                                   |
| `ambient_lux_weight`                        | Virtual only. Adjust brightness for estimated daylight through the configured windows. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `0.0`          | `float` -1-1                                                                   |
| `ambient_uv_weight`                         | Ambient and Virtual modes. Adjust brightness for the weather entity's UV index. The effect increases from zero at index 0 to full strength at 8 or higher. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `0.0`          | `float` -1-1                                                                   |
| `ambient_elevation_weight`                  | Ambient and Virtual modes. Adjust brightness for solar elevation. The effect follows the sine of the angle above the horizon and is zero below it. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | `0.0`          | `float` -1-1                                                                   |
| `ambient_sunrise_weight`                    | Ambient and Virtual modes. Adjust brightness for sunrise. As the sun rises, the effect peaks at 0° and fades to zero at -6° and +15°. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | `0.0`          | `float` -1-1                                                                   |
| `ambient_sunset_weight`                     | Ambient and Virtual modes. Adjust brightness for sunset. As the sun descends, the effect peaks at 0° and fades to zero at +15° and -6°. Positive values brighten, negative values dim and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | `0.0`          | `float` -1-1                                                                   |
| `ambient_base_color_temp`                   | Ambient and Virtual modes. Set the neutral daytime color temperature in kelvin. Clear to use the profile maximum. Choose a lower value to leave room for cooler light. The profile limits still apply.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | `None`         | `int` 1000-10000                                                               |
| `ambient_color_range`                       | Ambient and Virtual modes. Set the maximum color temperature change in either direction in kelvin. The color weights add together before this limit applies.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `500`          | `int` 0-9000                                                                   |
| `ambient_color_sun_weight`                  | Ambient and Virtual modes. Adjust color temperature for sunny or partly cloudy skies. Sunlight increases from 0° to 15° elevation and decreases with cloud cover. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_cloud_weight`                | Ambient and Virtual modes. Adjust color temperature for cloud cover using the selected weather curve. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_fog_weight`                  | Ambient and Virtual modes. Adjust color temperature for fog. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_precipitation_weight`        | Ambient and Virtual modes. Adjust color temperature for rain, snow or hail. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_north_weight`                | Ambient and Virtual modes. Adjust color temperature for sunlight through north-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                             | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_east_weight`                 | Ambient and Virtual modes. Adjust color temperature for sunlight through east-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                              | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_south_weight`                | Ambient and Virtual modes. Adjust color temperature for sunlight through south-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                             | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_west_weight`                 | Ambient and Virtual modes. Adjust color temperature for sunlight through west-facing windows. The effect peaks straight ahead and falls to zero at 90° on either side. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                              | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_twilight_weight`             | Ambient and Virtual modes. Adjust color temperature for dusk as the sun descends from 0° to -6°. The effect stays at full strength until solar midnight. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_morning_weight`              | Ambient and Virtual modes. Adjust color temperature for the morning, peaking at 8 AM local time. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_midday_weight`               | Ambient and Virtual modes. Adjust color temperature for midday, peaking at 1 PM local time. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_evening_weight`              | Ambient and Virtual modes. Adjust color temperature for the evening, peaking at 6 PM local time. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_lux_weight`                  | Virtual only. Adjust color temperature for estimated daylight through the configured windows. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_uv_weight`                   | Ambient and Virtual modes. Adjust color temperature for the weather entity's UV index. The effect increases from zero at index 0 to full strength at 8 or higher. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_elevation_weight`            | Ambient and Virtual modes. Adjust color temperature for solar elevation. The effect follows the sine of the angle above the horizon and is zero below it. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_sunrise_weight`              | Ambient and Virtual modes. Adjust color temperature for sunrise. As the sun rises, the effect peaks at 0° and fades to zero at -6° and +15°. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `0.0`          | `float` -1-1                                                                   |
| `ambient_color_sunset_weight`               | Ambient and Virtual modes. Adjust color temperature for sunset. As the sun descends, the effect peaks at 0° and fades to zero at +15° and -6°. Positive values make the light cooler, negative values make it warmer and zero ignores this input.                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `0.0`          | `float` -1-1                                                                   |
| `ambient_lux_reference`                     | Virtual only. Set the lux level for full effect after weighting outdoor light by window direction. The estimate requires solar elevation from `sun.sun`. See `ambient_estimated_lux` for outdoor lux and `ambient_light_factor` for the resulting 0-1 signal.                                                                                                                                                                                                                                                                                                                                                                                                                                                          | `10000`        | `int` 100-150000                                                               |
| `ambient_lux_smoothing`                     | Virtual only. Set the time constant in seconds for exponential smoothing of the daylight signal. Zero disables smoothing.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | `0`            | `int` 0-1800                                                                   |
| `ambient_lux_hysteresis`                    | Virtual only. Ignore small changes in the daylight signal. Set the threshold as a percentage of the full signal. Zero disables this filter.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `0`            | `int` 0-25                                                                     |
| `lights`                                    | List of light entity_ids to be controlled (may be empty). 🌟                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `[]`           | list of `entity_id`s                                                           |
| `interval`                                  | Frequency to adapt the lights, in seconds. 🔄                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | `90`           | `int >= 1`                                                                     |
| `transition`                                | Duration of transition when lights change, in seconds. 🕑                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | `45`           | `float` 0-6553                                                                 |
| `initial_transition`                        | Duration of the first transition when lights turn from `off` to `on` in seconds. ⏲️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `1`            | `float` 0-6553                                                                 |
| `min_brightness`                            | Minimum brightness percentage. 💡                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `1`            | `int` 1-100                                                                    |
| `max_brightness`                            | Maximum brightness percentage. 💡                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `100`          | `int` 1-100                                                                    |
| `min_color_temp`                            | Warmest color temperature in Kelvin. 🔥                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | `2000`         | `int` 1000-10000                                                               |
| `max_color_temp`                            | Coldest color temperature in Kelvin. ❄️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | `5500`         | `int` 1000-10000                                                               |
| `prefer_rgb_color`                          | Whether to prefer RGB color adjustment over light color temperature when possible. 🌈                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `False`        | `bool`                                                                         |
| `use_xy_for_color_temp`                     | Send CIE `xy_color` on the Planckian locus instead of `rgb_color` for color temperature adaptation on lights that support `xy` but not `color_temp`. Ignored when `prefer_rgb_color` is enabled or when using the RGB sleep color.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | `False`        | `bool`                                                                         |
| `sleep_brightness`                          | Brightness percentage of lights in sleep mode. 😴                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `1`            | `int` 1-100                                                                    |
| `sleep_rgb_or_color_temp`                   | Use either `"rgb_color"` or `"color_temp"` in sleep mode. 🌙                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `color_temp`   | one of `['color_temp', 'rgb_color']`                                           |
| `sleep_color_temp`                          | Color temperature in sleep mode (used when `sleep_rgb_or_color_temp` is `color_temp`) in Kelvin. 😴                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `1000`         | `int` 1000-10000                                                               |
| `sleep_rgb_color`                           | RGB color in sleep mode (used when `sleep_rgb_or_color_temp` is "rgb_color"). 🌈                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | `[255, 56, 0]` | RGB color                                                                      |
| `sleep_transition`                          | Duration of transition when "sleep mode" is toggled in seconds. 😴                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | `1`            | `float` 0-6553                                                                 |
| `transition_until_sleep`                    | Blend nighttime color toward the configured sleep color at solar midnight. Custom color ramps only blend if the dark ramp leaves room on both sides of solar midnight. Does not change the unscaled brightness curve. Forces the `sleep` intensity floor. 🌙                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `False`        | `bool`                                                                         |
| `intensity_floor`                           | What 0% on the intensity dial means. `sleep` blends towards `sleep_brightness` and the configured sleep color; `minimum` towards `min_brightness`/`min_color_temp`. `transition_until_sleep` forces the sleep endpoint. Lower intensity dims only when the endpoint is below the current adaptive value. 🎚️                                                                                                                                                                                                                                                                                                                                                                                                            | `sleep`        | one of `['sleep', 'minimum']`                                                  |
| `sunrise_time`                              | Set a fixed time (HH:MM:SS) for sunrise. 🌅                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | `None`         | `str`                                                                          |
| `min_sunrise_time`                          | Set the earliest virtual sunrise time (HH:MM:SS), allowing for later sunrises. 🌅                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `None`         | `str`                                                                          |
| `max_sunrise_time`                          | Set the latest virtual sunrise time (HH:MM:SS), allowing for earlier sunrises. 🌅                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `None`         | `str`                                                                          |
| `sunrise_offset`                            | Adjust sunrise time with a positive or negative offset in seconds. ⏰                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `0`            | `int`                                                                          |
| `sunset_time`                               | Set a fixed time (HH:MM:SS) for sunset. 🌇                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | `None`         | `str`                                                                          |
| `min_sunset_time`                           | Set the earliest virtual sunset time (HH:MM:SS), allowing for later sunsets. 🌇                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `None`         | `str`                                                                          |
| `max_sunset_time`                           | Set the latest virtual sunset time (HH:MM:SS), allowing for earlier sunsets. 🌇                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `None`         | `str`                                                                          |
| `sunset_offset`                             | Adjust sunset time with a positive or negative offset in seconds. ⏰                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0`            | `int`                                                                          |
| `brightness_mode`                           | Brightness mode to use. Possible values are `default`, `linear`, and `tanh` (uses `brightness_mode_time_dark` and `brightness_mode_time_light`). 📈                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `default`      | one of `['default', 'linear', 'tanh']`                                         |
| `brightness_mode_time_dark`                 | (Ignored if `brightness_mode='default'`) The duration in seconds to ramp up/down the brightness before/after sunrise/sunset. 📈📉                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `900`          | `int`                                                                          |
| `brightness_mode_time_light`                | (Ignored if `brightness_mode='default'`) The duration in seconds to ramp up/down the brightness after/before sunrise/sunset. 📈📉.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | `3600`         | `int`                                                                          |
| `color_temp_mode`                           | Color temperature mode to use. `default` follows the sun's position (coldest only at solar noon); `linear` and `tanh` ramp between `min_color_temp` and `max_color_temp` around sunrise/sunset, approaching `max_color_temp` between the ramps (uses `color_temp_mode_time_dark` and `color_temp_mode_time_light`). 🌡️                                                                                                                                                                                                                                                                                                                                                                                                 | `default`      | one of `['default', 'linear', 'tanh']`                                         |
| `color_temp_mode_time_dark`                 | (Ignored if `color_temp_mode='default'`) The duration in seconds to ramp the color temperature before sunrise/after sunset. 🌡️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | `900`          | `int`                                                                          |
| `color_temp_mode_time_light`                | (Ignored if `color_temp_mode='default'`) The duration in seconds to ramp the color temperature after sunrise/before sunset. 🌡️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | `3600`         | `int`                                                                          |
| `take_over_control`                         | Pause adaptation of individual lights and hand over (manual) control to other sources that issue `light.turn_on` calls for lights that are on. 🔒                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `True`         | `bool`                                                                         |
| `take_over_control_mode`                    | The adaptation pausing mode when other sources change brightness and/or color of lights. `pause_all` always pauses both brightness and color adaptation. `pause_changed` pauses the adaptation of only the changed attributes and continues adapting unchanged attributes, e.g., continues color adaptation when only brightness was changed.                                                                                                                                                                                                                                                                                                                                                                          | `pause_all`    | one of `['pause_all', 'pause_changed']`                                        |
| `detect_non_ha_changes`                     | Adapts lights that go from `off` to `on` without a matching Home Assistant turn-on (`light.turn_on` or `light.toggle` from `off`), unless `manual_control_on_external_turn_on` is enabled. This can happen with a physical switch, vendor app, Siri, or Google Assistant. Reconnecting from `unavailable` is handled separately. Pauses adaptation and marks manual control when it detects external changes to an already-on light. Needs `take_over_control` enabled. 🕵️ Caution: ⚠️ Some lights might falsely indicate an 'on' state, which could result in lights turning on unexpectedly. Note that this calls `homeassistant.update_entity` every `interval`! Disable this feature if you encounter such issues. | `False`        | `bool`                                                                         |
| `detect_color_mode_changes`                 | Treat a reported color-mode change alone as manual control when `detect_non_ha_changes` is enabled. Disable for lights that report requested color temperatures as RGB/HS; brightness and meaningful color changes are still detected. Equivalent-color mode-only changes will then be ignored.                                                                                                                                                                                                                                                                                                                                                                                                                        | `True`         | `bool`                                                                         |
| `autoreset_control_seconds`                 | Automatically reset the manual control after a number of seconds. Set to 0 to disable. ⏲️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | `0`            | `int` 0-31536000                                                               |
| `only_once`                                 | Adapt lights only when they are turned on (`true`) or keep adapting them (`false`). 🔄                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | `False`        | `bool`                                                                         |
| `adapt_only_on_bare_turn_on`                | When `true`, brightness or color specified in `light.turn_on` is marked as manually controlled only if that adaptation is enabled on the profile. This preserves values set by scenes; with `pause_changed`, other enabled attributes can still adapt. When `false`, explicit values do not pause adaptation on turn-on. Requires `take_over_control`. 🕵️                                                                                                                                                                                                                                                                                                                                                              | `False`        | `bool`                                                                         |
| `manual_control_on_external_turn_on`        | Treat turn-ons without a matching Home Assistant `light.turn_on` context as manual control. Normal manual-control resets apply. Still allows `detect_non_ha_changes` for already-on lights. Needs `take_over_control` enabled. 🕵️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `False`        | `bool`                                                                         |
| `reset_manual_control_on_sleep_mode_change` | Reset manual control when the sleep mode switch is toggled. Set to `false` to preserve manual control across sleep mode changes. 😴                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `True`         | `bool`                                                                         |
| `separate_turn_on_commands`                 | Use separate `light.turn_on` calls for color and brightness, needed for some light types. 🔀                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | `False`        | `bool`                                                                         |
| `send_split_delay`                          | Delay (ms) between `separate_turn_on_commands` for lights that don't support simultaneous brightness and color setting. ⏲️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | `0`            | `int` 0-10000                                                                  |
| `adapt_delay`                               | Wait time (seconds) between light turn on and Adaptive Lighting applying changes. Might help to avoid flickering. ⏲️                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `0`            | `float >= 0`                                                                   |
| `skip_redundant_commands`                   | Skip sending adaptation commands whose target state already equals the light's known state. Minimizes network traffic and improves the adaptation responsivity in some situations. 📉Disable if physical light states get out of sync with HA's recorded state.                                                                                                                                                                                                                                                                                                                                                                                                                                                        | `False`        | `bool`                                                                         |
| `intercept`                                 | Intercept and adapt `light.turn_on` calls to enabling instantaneous color and brightness adaptation. 🏎️ Disable for lights that do not support `light.turn_on` with color and brightness.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | `True`         | `bool`                                                                         |
| `multi_light_intercept`                     | Intercept and adapt `light.turn_on` calls that target multiple lights. ➗⚠️ This might result in splitting up a single `light.turn_on` call into multiple calls, e.g., when lights are in different switches. Requires `intercept` to be enabled.                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `True`         | `bool`                                                                         |
| `include_config_in_attributes`              | Show all options as attributes on the switch in Home Assistant when set to `true`. 📝                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | `False`        | `bool`                                                                         |
| `expand_light_groups`                       | Expand light groups to their members (`true`, default). Set `false` to send commands to the group and track manual control for the group. Explicit member targets in services stay individual targets.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | `True`         | `bool`                                                                         |

<!-- OUTPUT:END -->

### Full YAML Configuration Example

<!-- SECTION:config-example-full:START -->
Full example:

```yaml
# Example configuration.yaml entry
adaptive_lighting:
- name: "default"
  lights: []
  prefer_rgb_color: false
  transition: 45
  initial_transition: 1
  interval: 90
  min_brightness: 1
  max_brightness: 100
  min_color_temp: 2000
  max_color_temp: 5500
  sleep_brightness: 1
  sleep_color_temp: 1000
  sunrise_time: "08:00:00"  # override the sunrise time
  sunrise_offset:
  sunset_time:
  sunset_offset: 1800  # in seconds or '00:30:00'
  take_over_control: true
  detect_non_ha_changes: false
  only_once: false
```
<!-- SECTION:config-example-full:END -->

## :hammer_and_wrench: Services

### `adaptive_lighting.apply`

`adaptive_lighting.apply` applies Adaptive Lighting settings to lights on demand.
Provide a switch in `entity_id`, a list of `lights`, or both.

<!-- CODE:START -->
<!-- from adaptive_lighting._docs_helpers import generate_apply_markdown_table -->
<!-- print(generate_apply_markdown_table()) -->
<!-- CODE:END -->

<!-- OUTPUT:START -->
<!-- ⚠️ This content is auto-generated by `markdown-code-runner`. -->
| Service data attribute   | Description                                                                                                                                                                                       | Required   | Type                 |
|:-------------------------|:--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|:-----------|:---------------------|
| `entity_id`              | The `entity_id` of the switch with the settings to apply. 📝                                                                                                                                      | ❌         | list of `entity_id`s |
| `lights`                 | A light (or list of lights) to apply the settings to. 💡                                                                                                                                          | ❌         | list of `entity_id`s |
| `transition`             | Duration of transition when lights change, in seconds. 🕑                                                                                                                                         | ❌         | `float` 0-6553       |
| `adapt_brightness`       | Whether to adapt the brightness of the light. 🌞                                                                                                                                                  | ❌         | bool                 |
| `adapt_color`            | Whether to adapt the color on supporting lights. 🌈                                                                                                                                               | ❌         | bool                 |
| `prefer_rgb_color`       | Whether to prefer RGB color over color temperature for this call only (defaults to `false`). Use `adaptive_lighting.change_switch_settings` to change it for subsequent automatic adaptations. 🌈 | ❌         | bool                 |
| `turn_on_lights`         | Whether to turn on lights that are currently off. 🔆                                                                                                                                              | ❌         | bool                 |

<!-- OUTPUT:END -->

### `adaptive_lighting.set_manual_control`

Marks lights as manually controlled to pause adaptation, or clears manual control so they can adapt again.
Provide a switch in `entity_id`, a list of `lights`, or both.

<!-- CODE:START -->
<!-- from adaptive_lighting._docs_helpers import generate_set_manual_control_markdown_table -->
<!-- print(generate_set_manual_control_markdown_table()) -->
<!-- CODE:END -->

<!-- OUTPUT:START -->
<!-- ⚠️ This content is auto-generated by `markdown-code-runner`. -->
| Service data attribute   | Description                                                                                                                                                            | Required   | Type                                     |
|:-------------------------|:-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|:-----------|:-----------------------------------------|
| `entity_id`              | The `entity_id` of the switch in which to (un)mark the light as being `manually controlled`. 📝                                                                        | ❌         | list of `entity_id`s                     |
| `lights`                 | entity_id(s) of lights, if not specified, all lights in the switch are selected. 💡                                                                                    | ❌         | list of `entity_id`s                     |
| `manual_control`         | Whether to add ("true") or remove ("false") all adapted attributes of the light from the "manual_control" list, or the name of an attribute for selective addition. 🔒 | ❌         | bool or one of `['brightness', 'color']` |

<!-- OUTPUT:END -->

<!-- SECTION:change-switch-settings:START -->
### `adaptive_lighting.change_switch_settings`

Change settings such as `sunrise_time` or `prefer_rgb_color` at runtime from a script or automation. The disallowed keys are listed below.

> [!WARNING]
> These changes are not written to your configuration and are reset when Home Assistant restarts. Enable `include_config_in_attributes` to see the current settings in the main Adaptive Lighting switch’s attributes.

| Service data attribute                                    | Required | Description                                                                                                                                                                                                                                                                                                  |
| --------------------------------------------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `use_defaults`                                            | ❌        | (default: `current` for current settings) Choose from `factory`, `configuration`, or `current` to reset variables not being set with this service call. `current` leaves them as they are, `configuration` resets to initial startup values, `factory` resets to default values listed in the documentation. |
| **all other keys** (except the ones in the table below ⚠️) | ❌        | See the table below for disallowed keys.                                                                                                                                                                                                                                                                     |

The following keys are disallowed:

| **DISALLOWED** service data | Description                                                                                     |
| --------------------------- | ----------------------------------------------------------------------------------------------- |
| `entity_id`                 | You cannot change the switch's `entity_id`, as it has already been registered.                  |
| `lights`                    | You may call `adaptive_lighting.apply` with your lights or create a new config instead.         |
| `name`                      | You can rename your switch's display name in Home Assistant's UI.                               |
| `interval`                  | The interval is used only once when the config loads. A config change and restart are required. |
<!-- SECTION:change-switch-settings:END -->

<!-- SECTION:get-configuration:START -->
### `adaptive_lighting.get_configuration`

Reads the saved runtime-adjustable settings of one loaded Adaptive Lighting profile without changing it.
Set `data.entity_id` to one main or child switch (not a list).
Capture the response with `response_variable` to get the canonical main-switch `entity_id` and its saved `settings`, including defaults but not runtime overrides.
The action works when the switch is off or `include_config_in_attributes` is disabled.
Offsets and ramp durations are returned in seconds; `send_split_delay` is returned in milliseconds, and unset clock times are returned as `null`.

Pass only the settings you want to restore to [`adaptive_lighting.change_switch_settings`](#adaptive_lightingchange_switch_settings) with `use_defaults: current` to keep other runtime overrides.
Fractional offsets and ramp durations from YAML are preserved in the response, but `change_switch_settings` accepts only whole seconds for those fields.
To clear a clock time with that action, pass the string `"None"` rather than `null`.

<details markdown="1">
<summary>Restore selected settings without resetting other overrides.</summary>

```yaml
script:
  restore_living_room_settings:
    sequence:
      - action: adaptive_lighting.get_configuration
        data:
          entity_id: switch.adaptive_lighting_living_room
        response_variable: saved
      - action: adaptive_lighting.change_switch_settings
        target:
          entity_id: "{{ saved.entity_id }}"
        data:
          use_defaults: current
          min_brightness: "{{ saved.settings.min_brightness }}"
          sunrise_offset: "{{ saved.settings.sunrise_offset }}"
```

</details>
<!-- SECTION:get-configuration:END -->

<!-- SECTION:automation-examples:START -->
## :robot: Automation Examples

Replace every entity ID below with the IDs from your Home Assistant instance. Fresh Adaptive Lighting profiles use child IDs such as `switch.adaptive_lighting_living_room_sleep_mode`; profiles created before the device-based entity change may retain older IDs.

Blocks that begin with `- alias` are entries for `automations.yaml`. Blocks with a top-level `script:` or `adaptive_lighting:` key are complete `configuration.yaml` examples. If your configuration uses `script: !include scripts.yaml`, omit that outer key and place its contents in `scripts.yaml`.

Five examples also have blueprints with selectors, so you can configure them without editing YAML:

| Blueprint | Purpose | Import |
| --- | --- | --- |
| [Sleep mode](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/sleep_mode.yaml) | Synchronize several profiles with one sleep-mode helper. | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fbasnijholt%2Fadaptive-lighting%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fsleep_mode.yaml) |
| [Minimum brightness](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/turn_off_at_minimum.yaml) | Turn one light off when its target crosses down to the minimum. | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fbasnijholt%2Fadaptive-lighting%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fturn_off_at_minimum.yaml) |
| [Pause at minimum](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/manual_control_at_minimum.yaml) | Pause brightness through manual control, using its existing reset behavior. | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fbasnijholt%2Fadaptive-lighting%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fmanual_control_at_minimum.yaml) |
| [Schedule profile](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/schedule_profile.yaml) | Apply brightness and color temperature from Schedule helper blocks. | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fbasnijholt%2Fadaptive-lighting%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fschedule_profile.yaml) |
| [Daylight limit](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/daylight_limit.yaml) | Lower maximum brightness in strong daylight. | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fbasnijholt%2Fadaptive-lighting%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fdaylight_limit.yaml) |

Click a blueprint's import badge, confirm the import in Home Assistant, then create an automation and select your entities. You can also copy its source link into **Settings → Automations & scenes → Blueprints → Import Blueprint**. Read the matching example below for setup and behavior. Each blueprint is tested through Home Assistant alongside its YAML example. The built-in manual-control timeout needs no automation; the scripts below remain useful as actions in your own automations.

`change_switch_settings` updates a profile while its main switch is off, but lights are adapted only while that switch is on. It preserves manual-control flags, so manually controlled lights remain paused.

<details markdown="1">
<summary>Automatically reset manual control after one hour.</summary>

Use the built-in timeout so every new manual change renews a single timer for that light:

```yaml
adaptive_lighting:
  - name: "Living Room"
    lights:
      - light.living_room
    autoreset_control_seconds: 3600
```

This is a top-level `configuration.yaml` example. The timer clears manual control and immediately readapts a light when both it and the Adaptive Lighting switch are on.

</details>

<details markdown="1">
<summary>Toggle multiple Adaptive Lighting switches to "sleep mode" using an <code>input_boolean.sleep_mode</code>.</summary>

Also available as a [blueprint](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/sleep_mode.yaml). Select an input boolean and the sleep-mode switches it should control.

```yaml
- alias: "Adaptive lighting: toggle 'sleep mode'"
  mode: restart
  trigger:
    - platform: state
      entity_id: input_boolean.sleep_mode
    - platform: homeassistant
      event: start  # apply the helper's restored state
  variables:
    sleep_mode: "{{ states('input_boolean.sleep_mode') }}"
  conditions:
    - condition: template
      value_template: "{{ sleep_mode in ['on', 'off'] }}"
  actions:
    - action: "switch.turn_{{ sleep_mode }}"
      target:
        entity_id:
          - switch.adaptive_lighting_living_room_sleep_mode
          - switch.adaptive_lighting_bedroom_sleep_mode
```

</details>

<details markdown="1">
<summary>Turn a light off when its adaptive brightness target reaches the minimum.</summary>

Prefer a form over editing YAML? Import the [blueprint](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/turn_off_at_minimum.yaml) in Home Assistant under **Settings → Automations & scenes → Blueprints → Import Blueprint**. Select your profile, its matching adapt brightness switch, one light managed by that profile, and its minimum brightness percentage. Create one automation per light. If you change the profile's minimum later, update the automation too. The blueprint and YAML example below have the same behavior.

The Adaptive Lighting switch already exposes its calculated `brightness_pct` target. Use its state changes to choose a power policy in an automation; no custom event is needed. This example assumes `min_brightness: 1`. Change `minimum_pct` to match your profile, and replace the switch and light entity IDs with your own.

The comparison uses the same rounded 0–255 brightness as an adaptation command. Comparing floating-point percentages for exact equality can miss the minimum between updates. This detects the calculated target reaching its minimum command, not the bulb finishing a transition or reaching its physical dimming limit.

```yaml
- alias: "Adaptive lighting: turn off at minimum brightness"
  mode: single
  triggers:
    - trigger: state
      entity_id: switch.adaptive_lighting_living_room
      attribute: brightness_pct
  conditions:
    - condition: state
      entity_id:
        - switch.adaptive_lighting_living_room
        - switch.adaptive_lighting_living_room_adapt_brightness
      state: "on"
    - condition: template
      value_template: >-
        {% set minimum_pct = 1 %}
        {% set minimum = (minimum_pct * 255 / 100) | round(0) %}
        {% set before = trigger.from_state.attributes.get('brightness_pct')
                        if trigger.from_state else none %}
        {% set after = trigger.to_state.attributes.get('brightness_pct')
                       if trigger.to_state else none %}
        {{ is_number(before) and is_number(after)
           and (before | float * 255 / 100) | round(0) > minimum
           and (after | float * 255 / 100) | round(0) <= minimum }}
    - condition: state
      entity_id: light.living_room
      state: "on"
    - condition: template
      value_template: >-
        {{ 'light.living_room' not in
           (state_attr('switch.adaptive_lighting_living_room', 'manual_control') or []) }}
  actions:
    - action: light.turn_off
      target:
        entity_id: light.living_room
```

This runs once when a valid target crosses down into the minimum range. It skips lights currently marked as manually controlled, does not repeatedly turn them off while the target remains low, and does not turn them back on later. Startup or re-enabling the profile while already at the minimum is not a new crossing. Sleep mode can also cause a crossing if its brightness is at or below the chosen minimum. Changing sleep mode clears manual control by default; set `reset_manual_control_on_sleep_mode_change: false` if you want to preserve it. For a bedtime-only policy, trigger directly on the sleep-mode switch changing to `on` instead.

</details>

<details markdown="1">
<summary>Pause brightness at the minimum using manual control.</summary>

Use the [blueprint](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/manual_control_at_minimum.yaml) to mark an individual light's brightness as manually controlled when the calculated target reaches its minimum. The light stays on and the adaptation switches stay enabled. Set `take_over_control_mode: pause_changed` on the profile to keep adapting color; the default `pause_all` pauses both attributes.

Select the profile, its adapt-brightness switch, and a light managed by it. Match the minimum percentage to the profile's `min_brightness`. This YAML example assumes `min_brightness: 1`; change `minimum_pct` and the entity IDs to match your setup.

```yaml
- alias: "Adaptive lighting: pause brightness at minimum"
  mode: single
  variables:
    minimum_pct: 1
    minimum: "{{ (minimum_pct * 255 / 100) | round(0) }}"
  triggers:
    - trigger: state
      entity_id: switch.adaptive_lighting_living_room
      attribute: brightness_pct
  conditions:
    - condition: state
      entity_id:
        - switch.adaptive_lighting_living_room
        - switch.adaptive_lighting_living_room_adapt_brightness
      state: "on"
    - condition: template
      value_template: >-
        {% set before = trigger.from_state.attributes.get('brightness_pct')
                        if trigger.from_state else none %}
        {% set after = trigger.to_state.attributes.get('brightness_pct')
                       if trigger.to_state else none %}
        {{ is_number(before) and is_number(after)
           and (before | float * 255 / 100) | round(0) > minimum
           and (after | float * 255 / 100) | round(0) <= minimum }}
    - condition: state
      entity_id: light.living_room
      state: "on"
    - condition: template
      value_template: >-
        {{ 'light.living_room' not in
           (state_attr('switch.adaptive_lighting_living_room', 'manual_control_brightness') or []) }}
  actions:
    - variables:
        light_session: "{{ states.light.living_room.last_changed.isoformat() }}"
        profile_session: "{{ states.switch.adaptive_lighting_living_room.last_changed.isoformat() }}"
        brightness_session: "{{ states.switch.adaptive_lighting_living_room_adapt_brightness.last_changed.isoformat() }}"
    - wait_template: >-
        {% set target = state_attr('switch.adaptive_lighting_living_room', 'brightness_pct') %}
        {{ not is_state('light.living_room', 'on')
           or not is_state('switch.adaptive_lighting_living_room', 'on')
           or not is_state('switch.adaptive_lighting_living_room_adapt_brightness', 'on')
           or states.light.living_room.last_changed.isoformat() != light_session
           or states.switch.adaptive_lighting_living_room.last_changed.isoformat() != profile_session
           or states.switch.adaptive_lighting_living_room_adapt_brightness.last_changed.isoformat() != brightness_session
           or not is_number(target) or (target | float * 255 / 100) | round(0) > minimum
           or 'light.living_room' in
               (state_attr('switch.adaptive_lighting_living_room', 'manual_control_brightness') or [])
           or (state_attr('light.living_room', 'brightness') | float(256)) <= minimum }}
      timeout: "00:05:00"
      continue_on_timeout: false
    - condition: template
      value_template: >-
        {% set target = state_attr('switch.adaptive_lighting_living_room', 'brightness_pct') %}
        {{ is_state('light.living_room', 'on')
           and is_state('switch.adaptive_lighting_living_room', 'on')
           and is_state('switch.adaptive_lighting_living_room_adapt_brightness', 'on')
           and states.light.living_room.last_changed.isoformat() == light_session
           and states.switch.adaptive_lighting_living_room.last_changed.isoformat() == profile_session
           and states.switch.adaptive_lighting_living_room_adapt_brightness.last_changed.isoformat() == brightness_session
           and is_number(target) and (target | float * 255 / 100) | round(0) <= minimum
           and (state_attr('light.living_room', 'brightness') | float(256)) <= minimum
           and 'light.living_room' not in
               (state_attr('switch.adaptive_lighting_living_room', 'manual_control_brightness') or []) }}
    - action: adaptive_lighting.set_manual_control
      data:
        entity_id: switch.adaptive_lighting_living_room
        lights: light.living_room
        manual_control: >-
          {{ true if 'light.living_room' in
             (state_attr('switch.adaptive_lighting_living_room', 'manual_control_color') or [])
             else 'brightness' }}
```

The comparison uses the rounded 0–255 target, so it does not depend on sampling an exact floating-point minimum. It waits up to five minutes for the light to report that minimum before marking manual control, so the final dimming command can complete. Reported brightness does not prove physical fade completion. If the light, profile, or adapt-brightness switch is toggled, the target rises, brightness is marked manually controlled elsewhere, or brightness never reaches the minimum, the attempt is abandoned. Lights that cannot report the configured minimum will not be paused. Existing manual color flags are preserved, and lights whose brightness is already manually controlled are left alone. Manual-control state is shared for lights managed by multiple profiles, so their existing takeover policies still apply.

The usual resets apply: turning the light off, the configured `autoreset_control_seconds` timeout, clearing manual control through its service, and existing profile/sleep-switch reset behavior. After a reset, normal adaptation can increase brightness again. This runs once per downward crossing; resetting while the target remains at its minimum does not immediately mark the light again. Startup at the minimum is not a crossing either.

This pauses further dimming as well as brightening. To pause brightness immediately after a brightness change made through Home Assistant, use `take_over_control_mode: pause_changed` with `take_over_control: true`; that needs no additional automation.

</details>

<details markdown="1">
<summary>Set sunrise and sunset from an alarm.</summary>

Call this script from your alarm automation. It sets one Adaptive Lighting profile's sunrise to the current time and its sunset to 12 hours later on the local clock.

```yaml
script:
  set_adaptive_lighting_alarm_times:
    alias: "Adaptive lighting: set times from alarm"
    variables:
      alarm_time: '{{ now().strftime("%H:%M:%S") }}'
    sequence:
      - action: adaptive_lighting.change_switch_settings
        data:
          entity_id: switch.adaptive_lighting_alarm_lights
          sunrise_time: "{{ alarm_time }}"
          sunset_time: >
            {{ (strptime(alarm_time, "%H:%M:%S") + timedelta(hours=12))
               .strftime("%H:%M:%S") }}
```

</details>

<details markdown="1">
<summary>Use a Schedule helper as a step-based custom lighting profile.</summary>

Also available as a [blueprint](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/schedule_profile.yaml). Select the main profile switch and your Schedule helper.

Create a [Schedule helper](https://www.home-assistant.io/integrations/schedule/) named `Adaptive Lighting Profile`. Add time blocks with Additional data like this:

```yaml
brightness_pct: 20
color_temp_kelvin: 2500
```

Use different values for each block. The automation below applies the active block whenever the schedule state or its attributes change. Setting both brightness limits and both color temperature limits to the same value keeps each block at its setpoint. Outside a block, the configured Adaptive Lighting settings are restored.

```yaml
- alias: "Adaptive lighting: apply scheduled profile"
  triggers:
    - trigger: state
      entity_id: schedule.adaptive_lighting_profile
    - trigger: homeassistant
      event: start
  actions:
    - choose:
        - conditions:
            - condition: state
              entity_id: schedule.adaptive_lighting_profile
              state: "on"
          sequence:
            - action: adaptive_lighting.change_switch_settings
              data:
                entity_id: switch.adaptive_lighting_living_room
                min_brightness: >
                  {{ state_attr('schedule.adaptive_lighting_profile', 'brightness_pct') | int(1) }}
                max_brightness: >
                  {{ state_attr('schedule.adaptive_lighting_profile', 'brightness_pct') | int(1) }}
                min_color_temp: >
                  {{ state_attr('schedule.adaptive_lighting_profile', 'color_temp_kelvin') | int(2000) }}
                max_color_temp: >
                  {{ state_attr('schedule.adaptive_lighting_profile', 'color_temp_kelvin') | int(2000) }}
      default:
        - action: adaptive_lighting.change_switch_settings
          data:
            entity_id: switch.adaptive_lighting_living_room
            use_defaults: configuration
  mode: restart
```

This creates step changes at block boundaries. It does not interpolate between schedule points. Runtime settings also reset when Home Assistant restarts, so the startup trigger reapplies the active block. The default branch restores every configured setting; restore only the four fields explicitly if other automations also change runtime settings.

</details>

<details markdown="1">
<summary>Reduce daytime brightness when an illuminance sensor detects strong daylight.</summary>

Also available as a [blueprint](https://github.com/basnijholt/adaptive-lighting/blob/main/blueprints/automation/daylight_limit.yaml). Select the profile and sensor, then set the lux thresholds and brightness limits. The high lux threshold must exceed the low threshold; the blueprint does nothing if they are reversed or equal.

Keep a low configured `min_brightness` for late night and let an automation lower `max_brightness` while the room has ample daylight. Use a sensor that is not significantly affected by the controlled lights to avoid a feedback loop.

```yaml
- alias: "Adaptive lighting: limit brightness in daylight"
  triggers:
    - trigger: numeric_state
      entity_id: sensor.living_room_illuminance
      above: 300
    - trigger: numeric_state
      entity_id: sensor.living_room_illuminance
      below: 200
    - trigger: homeassistant
      event: start
      id: startup
  actions:
    - if:
        - condition: trigger
          id: startup
      then:
        - wait_template: >
            {{ is_number(states('sensor.living_room_illuminance')) }}
          timeout: "00:05:00"
          continue_on_timeout: false
    - choose:
        - conditions:
            - condition: numeric_state
              entity_id: sensor.living_room_illuminance
              above: 300
          sequence:
            - action: adaptive_lighting.change_switch_settings
              data:
                entity_id: switch.adaptive_lighting_living_room
                max_brightness: 30
        - conditions:
            - condition: numeric_state
              entity_id: sensor.living_room_illuminance
              below: 200
          sequence:
            - action: adaptive_lighting.change_switch_settings
              data:
                entity_id: switch.adaptive_lighting_living_room
                max_brightness: 100
  mode: restart
```

The separate 200 and 300 lux thresholds add hysteresis. After a restart, the automation waits for a numeric sensor state before evaluating it. If the initial value is between the thresholds, Adaptive Lighting keeps its configured maximum. Replace `30` and `100` with your desired daytime limit and normal maximum.

`min_brightness` and `max_brightness` are the solar-midnight and daytime endpoints of the brightness curve. Setting `min_brightness` higher than `max_brightness` is supported and creates an inverted curve that is brighter at night and dimmer during the day. If you only want a daytime limit, keep the reduced maximum at or above the configured minimum.

</details>

<details markdown="1">
<summary>Turn on Hue-controlled lights with the current Adaptive Lighting values.</summary>

For a Hue button exposed to Home Assistant, call this script from the button automation. It turns on the listed lights directly with the current Adaptive Lighting brightness and color.

```yaml
script:
  living_room_adaptive_lighting:
    alias: "Living room: adaptive lighting"
    sequence:
      - action: adaptive_lighting.apply
        data:
          entity_id: switch.adaptive_lighting_living_room
          lights:
            - light.living_room_ceiling
            - light.living_room_table
          turn_on_lights: true
          transition: 0
```

This requires Home Assistant to receive the button event. The one-shot `apply` call works while the main Adaptive Lighting switch is off, turns on the listed lights, and applies values even if a light is marked as manually controlled. It leaves the profile switch and manual-control state unchanged.

Adaptive Lighting does not update scenes stored on the Hue Bridge, so scenes activated only inside Hue cannot use this script and retain Hue's operation when Home Assistant is unavailable.

</details>

<details markdown="1">
<summary>Use a fixed RGB stage before sleep mode.</summary>

This script starts sleep mode with a fixed dim red color, waits 30 minutes, and then restores the configured Adaptive Lighting settings. The main profile switch and the light must already be on.

```yaml
script:
  adaptive_lighting_bedtime:
    alias: "Adaptive lighting: bedtime"
    mode: restart
    sequence:
      - action: adaptive_lighting.change_switch_settings
        data:
          entity_id: switch.adaptive_lighting_bedroom
          sleep_rgb_or_color_temp: rgb_color
          sleep_rgb_color: [255, 56, 0]
          sleep_brightness: 20
      - action: switch.turn_on
        target:
          entity_id: switch.adaptive_lighting_bedroom_sleep_mode
      - delay: "00:30:00"
      - action: adaptive_lighting.change_switch_settings
        data:
          entity_id: switch.adaptive_lighting_bedroom
          use_defaults: configuration
```

The light must support RGB color. The first stage uses a fixed brightness rather than following the normal brightness curve. When sleep mode changes from off to on, the default `reset_manual_control_on_sleep_mode_change: true` returns manually controlled lights to Adaptive Lighting control so they receive the stage. If you disable that option, manually controlled lights remain paused. Restoring configuration defaults resets every runtime setting on this Adaptive Lighting switch, so restore only the sleep fields explicitly if other automations also change runtime settings.

Stopping this script or reloading scripts during the delay prevents the final action, leaving the runtime overrides active. To recover, call `adaptive_lighting.change_switch_settings` for the profile with `use_defaults: configuration`. A Home Assistant restart reloads the configured settings.

</details>

<details markdown="1">
<summary>Run a fixed virtual day across midnight.</summary>

Fixed virtual sunrise and sunset times can cross midnight. This configuration ramps an indoor garden from its minimum at 16:00 to its maximum at 22:00, then back to its minimum at 04:00.

```yaml
adaptive_lighting:
  - name: "Indoor Garden"
    lights:
      - light.indoor_garden
    sunrise_time: "16:00:00"
    sunset_time: "04:00:00"
    min_brightness: 10
    max_brightness: 100
    brightness_mode: linear
    brightness_mode_time_dark: 0
    brightness_mode_time_light: 21600  # 6 hours
```

Adaptive Lighting changes brightness and color while a light is on; it does not manage the light's power schedule. This separate automation turns the example light on and off:

```yaml
- alias: "Indoor garden: power schedule"
  triggers:
    - trigger: time
      at: "16:00:00"
      id: turn_on
    - trigger: time
      at: "04:00:00"
      id: turn_off
    - trigger: homeassistant
      event: start
      id: startup
  actions:
    - choose:
        - conditions:
            - condition: trigger
              id: turn_on
          sequence:
            - action: light.turn_on
              target:
                entity_id: light.indoor_garden
        - conditions:
            - condition: trigger
              id: startup
            - condition: time
              after: "16:00:00"
              before: "04:00:00"
          sequence:
            - action: light.turn_on
              target:
                entity_id: light.indoor_garden
      default:
        - action: light.turn_off
          target:
            entity_id: light.indoor_garden
```

Use `min_sunrise_time`, `max_sunrise_time`, `min_sunset_time`, or `max_sunset_time` instead when you want to constrain astronomical sunrise or sunset to an earliest or latest time rather than replace it.

</details>
<!-- SECTION:automation-examples:END -->

## :sos: Troubleshooting

<!-- SECTION:troubleshooting-intro:START -->
To collect debug logs for a bug report:

1. In Home Assistant, go to **Settings** > **Devices & services** and select **Adaptive Lighting**.
2. Open the integration's three-dot menu and select **Enable debug logging**.
3. Reproduce the issue.
4. In the same menu, select **Disable debug logging**, then download the log file.
5. Redact any sensitive information before attaching the log to your bug report.

For more details, see [Home Assistant's debug logging guide](https://www.home-assistant.io/docs/configuration/troubleshooting/#enabling-debug-logging).

To collect diagnostics separately, open the three-dot menu next to the affected
Adaptive Lighting config entry and select **Download diagnostics**.
The download is an on-demand snapshot of the profile's current switches and
currently tracked light targets. It does not refresh group membership or predict
targets a disabled profile would use after being enabled. It does not create
live sensors; existing switch attributes remain the interface for automations.
The reported last adaptation values are the shared manager's latest retained
brightness, color, and transition values. Only the latest color target is
retained. The values can come from different commands and do not represent
one sent command or the current desired state.
<!-- SECTION:troubleshooting-intro:END -->

<!-- SECTION:common-problems:START -->
### :exclamation: Common Problems & Solutions

#### :bulb: Lights Stop Adapting After a Physical Turn-On

If lights stop adapting after you turn them on with a physical switch or a Zigbee-bound remote, check the Adaptive Lighting switch's `manual_control` attribute. With `take_over_control: true` and `detect_non_ha_changes: false`, a turn-on without a matching Home Assistant `light.turn_on` call marks the light as manually controlled. Reloading preserves that state for lights still in the profile. To resume adaptation, call `adaptive_lighting.set_manual_control` with `manual_control: false` for the affected lights.

To adapt these turn-ons while still detecting later manual changes, enable `detect_non_ha_changes` and leave `manual_control_on_external_turn_on` disabled. This requires the light integration to report its state reliably. If you want Adaptive Lighting to keep adapting regardless of manual changes, disable `take_over_control` along with the options that require it: `detect_non_ha_changes`, `adapt_only_on_bare_turn_on`, and `manual_control_on_external_turn_on`.

This explains the physical-switch case in [#1056](https://github.com/basnijholt/adaptive-lighting/issues/1056), but not every report in that thread. If the light is not listed in `manual_control`, include diagnostics and debug logs from the failed turn-on when reporting it. When a light returns directly from `unavailable` to `on`, Adaptive Lighting resumes eligible adaptation after `adapt_delay`, using `initial_transition`. Reconnection preserves existing manual overrides and their reset timeouts; it does not start a new adaptation cycle with `only_once`. A light still transitioning may wait until the next interval. A recent turn-off fade still prevents adaptation unless a newer turn-on targets that same light or group.

With `detect_non_ha_changes: true`, changed power-on brightness or color still follows normal manual-change detection and may pause adaptation. Availability alone cannot distinguish a physical power cycle from a temporary connection loss, so reconnection does not clear manual control or solve every power-cycle reset request in [#307](https://github.com/basnijholt/adaptive-lighting/issues/307).

#### :bulb: Lights Not Responding or Turning On by Themselves

Adaptive Lighting sends more commands to lights than a typical human user would. If your light control network is unhealthy, you may experience:

- Laggy manual commands (e.g., turning lights on or off).
- Unresponsive lights.
- Home Assistant reporting incorrect light states, causing Adaptive Lighting to inadvertently turn lights back on.

Most issues that appear to be caused by Adaptive Lighting are actually due to unrelated problems.
Addressing these issues will significantly improve your Home Assistant experience.

In case lights are suddenly turning on by themselves, this is most likely due to the light incorrectly reporting an "on" state to Home Assistant, leading to an undesired Adaptive Lighting action.
To prevent adapting in cases *where the state of the light is suddenly "on" and only adapt if there is an associated `light.turn_on` service call*, set `detect_non_ha_changes: false`.

To keep detecting manual changes to lights that are already on while leaving unmatched `off` to `on` state events unchanged, enable `manual_control_on_external_turn_on`. Matching uses the exact context of the most recently recorded `light.turn_on` call. Some integrations replace or omit that context, so Adaptive Lighting cannot distinguish every physical versus Home Assistant turn-on source.

#### Color-temperature lights incorrectly detected as manually controlled

Some integrations report a requested color temperature as RGB/HS instead of
reporting the active color-temperature mode. With `detect_non_ha_changes: true`,
that representation change alone normally counts as manual control, even if the
reported color is equivalent.

For those lights, set `detect_color_mode_changes: false` in their Adaptive
Lighting instance's advanced settings. Brightness and meaningful color changes
are still detected using the existing comparison tolerances; this does **not**
disable external-change detection. The default is `true`, preserving detection
of external scenes that change only the color mode. Disabling the option also
means an intentional mode-only change to an equivalent color is ignored.

This setting applies to the whole instance. Use separate instances for different
lights; if two instances share a light, a stricter instance can still mark it as
manually controlled. Changing this setting through Advanced Settings or
`adaptive_lighting.change_switch_settings` preserves existing manual-control
flags. Neither method corrects inaccurate readback. To clear an existing pause,
call `adaptive_lighting.set_manual_control` with `manual_control: false`.

#### :signal_strength: WiFi Networks

Ensure your light bulbs have a strong WiFi connection. If the signal strength is less than -70dBm, the connection may be weak and prone to dropping messages.

#### :spider_web: Zigbee, Z-Wave, and Other Mesh Networks

Mesh networks typically require powered devices to act as routers, relaying messages back to the central coordinator (the radio connected to Home Assistant).
Most modern lights function as routers, very early models may not.
If devices become unresponsive or fail to respond to commands, Adaptive Lighting can exacerbate the issue.
Use network maps (available in ZHA, zigbee2mqtt, deCONZ, and ZWaveJS UI) to evaluate your network health.
Smart plugs can be an affordable way to add more routers to your network.

For most Zigbee networks, **using groups is essential for optimal performance**.
For example, if you want to use Adaptive Lighting in a hallway with six bulbs, adding each bulb individually to the Adaptive Lighting configuration could overwhelm the network with commands.
Instead, create a group in your Zigbee software (not a regular Home Assistant group) and add that single group to the Adaptive Lighting configuration.
This sends a single broadcast command to adjust all bulbs, improving response times and keeping the bulbs in sync.

As a rule of thumb, if you always control lights together (e.g., bulbs in a ceiling fixture), they should be in a Zigbee group.
Expose only the group (not individual bulbs) in Home Assistant Dashboards and external systems like Google Home or Apple HomeKit.

> :warning: **If you control lights individually, `manual_control` cannot behave correctly! If you need to control lights individually as well, use a [Home Assistant Light Group](https://www.home-assistant.io/integrations/group/).**

When mixing group types, avoid nesting: do not add integration-level groups (e.g., Zigbee2MQTT groups) to a [Home Assistant Light Group](https://www.home-assistant.io/integrations/group/) that is managed by Adaptive Lighting, and do not nest Home Assistant Light Groups inside each other.
Adaptive Lighting cannot expand an integration-level group into its member lights, and nested groups make it unpredictable which entity Adaptive Lighting tracks and adapts, which can prevent lights from being adapted at all (see [#1378](https://github.com/basnijholt/adaptive-lighting/issues/1378)).
Instead, add the individual light entities or a single Zigbee group directly to the Adaptive Lighting configuration.
Also note that bulbs turned on via a Zigbee group broadcast may briefly flash their last (cached) brightness and color before the adapted values arrive; this happens inside the bulbs and cannot be prevented by Home Assistant or Adaptive Lighting.

#### :rainbow: Light Colors Not Matching

Bulbs from different manufacturers or models may have varying color temperature specifications. For instance, if you have two Adaptive Lighting configurations—one with only Philips Hue White Ambiance bulbs and another with a mix of Philips Hue White Ambiance and Sengled bulbs—the Philips Hue bulbs may appear to have different color temperatures despite having identical settings.

To resolve this:

1.  Include only bulbs of the same make and model in a single Adaptive Lighting configuration.
2.  Rearrange bulbs so that different color temperatures are not visible simultaneously.

#### :bulb: Bulb-Specific Issues

These lights are known to exhibit disadvantageous behaviour due to firmware bugs, insufficient functionality, or hardware limitations:

- [Sengled Z01-A19NAE26](https://www.zigbee2mqtt.io/devices/Z01-A19NAE26.html#sengled-z01-a19nae26)
  - Unexpected turn-ons: If Adaptive Lighting sends a long transition time (like the default 45 seconds), and the bulb is turned off during that time, it may turn back on after approximately 10 seconds to continue the transition command. Since the bulb is turning itself on, there will be no obvious trigger in Home Assistant or other logs indicating the cause of the light turning on. To fix this, set a much shorter `transition` time, such as 1 second.
  - Heat sensitivity: Additionally, these bulbs may perform poorly in enclosed "dome" style ceiling lights, particularly when hot. While most LEDs (even non-smart ones) state in the fine print that they do not support working in enclosed fixtures, in practice, more expensive bulbs like Philips Hue generally perform better. To resolve this issue, move the problematic bulbs to open-air fixtures.
- Ikea Tradfri bulbs/drivers (and related Ikea smart light products)
  - Unsupported simultaneous transition of brightness and color: When receiving such a command, they switch the brightness instantly and only transition the color. To get smooth transitions of both brightness and color, enable `separate_turn_on_commands`.
  - Unresponsiveness during color transitions: No other commands are processed during an ongoing color transition, e.g., turn-off commands are ignored and lights stay on despite being reported as off to Home Assistant. The default config with long transitions thus results in long periods of unresponsiveness. To work around this, disable transitions by setting `transition` to `0`, and increase the adaptation frequency by setting `interval` to a short time, e.g., `15` seconds, to retain the impression of smooth continuous adaptations. Keeping the `initial_transition` is recommended for a smooth fade-in (lights are usually not turned off momentarily after being turned on, in which case a short period of unresponsiveness is tolerable).
- [Lonsonho ZB-RGBCW](https://www.zigbee2mqtt.io/devices/ZB-RGBCW.html#lonsonho-zb-rgbcw)
  - Some Zigbee2MQTT/eWeLight firmware combinations do not turn the bulb on when the initial `light.turn_on` call includes brightness or color, although later adjustments work. Disable `intercept` for affected bulbs.
<!-- SECTION:common-problems:END -->

## :eyes: See Also & Credits

<!-- SECTION:see-also:START -->
### Tutorials & Articles

- [*Sleep better with Adaptive Lighting in Home Assistant*](https://wartner.io/sleep-better-with-adaptive-lightning-in-home-assistant/) by Florian Wartner on 2023-02-23 (blog post 📜)
- [*Automatic smart light brightness and color based on the sun*](https://www.youtube.com/watch?v=Rg3zI1Oyk3c) by Home Automation Guy on 2022-08-31 (YouTube video 📺)
- [*Adaptive Lighting Blew My Mind in Home Assistant - How to set it up*](https://www.youtube.com/watch?v=c1cnccmgl3k) by Smart Home Junkie on 2022-06-26 (YouTube video 📺)
<!-- SECTION:see-also:END -->

### Additional Resources & Credits

- [Adaptive Lighting documentation](https://adaptive-lighting.nijho.lt/) covers setup, options, and examples.
- [Video tutorial on Reddit](https://www.reddit.com/r/homeassistant/comments/jabhso/ha_has_it_before_apple_has_even_finished_it_i/) shows Adaptive Lighting in action.
- Thanks to @claytonjn: Adaptive Lighting was inspired by [hass-circadian_lighting](https://github.com/claytonjn/hass-circadian_lighting), then rewritten and expanded.

## :globe_with_meridians: Translating Adaptive Lighting

Help translate Adaptive Lighting on [Hosted Weblate](https://hosted.weblate.org/engage/adaptive-lighting/). You can translate in your browser; no programming knowledge is needed.

<a href="https://hosted.weblate.org/engage/adaptive-lighting/">
<img src="https://hosted.weblate.org/widget/adaptive-lighting/multi-auto.svg" alt="Translation status" />
</a>

<a name="contributors-"></a>

## :busts_in_silhouette: Contributors

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="http://www.nijho.lt/"><img src="https://avatars.githubusercontent.com/u/6897215?v=4&size=100" width="100px" height="100px" alt="Bas Nijholt"/><br /><sub><b>Bas Nijholt</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=basnijholt" title="Code">💻</a> <a href="#maintenance-basnijholt" title="Maintenance">🚧</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Abasnijholt" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/wrt54g"><img src="https://avatars.githubusercontent.com/u/85389871?v=4&size=100" width="100px" height="100px" alt="Sven Serlier"/><br /><sub><b>Sven Serlier</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=wrt54g" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/willpuckett"><img src="https://avatars.githubusercontent.com/u/12959477?v=4&size=100" width="100px" height="100px" alt="Will Puckett"/><br /><sub><b>Will Puckett</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=willpuckett" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/vapescherov"><img src="https://avatars.githubusercontent.com/u/9620482?v=4&size=100" width="100px" height="100px" alt="vapescherov"/><br /><sub><b>vapescherov</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=vapescherov" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/travisp"><img src="https://avatars.githubusercontent.com/u/165698?v=4&size=100" width="100px" height="100px" alt="Travis Pew"/><br /><sub><b>Travis Pew</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=travisp" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/sindrebroch"><img src="https://avatars.githubusercontent.com/u/10772085?v=4&size=100" width="100px" height="100px" alt="Sindre Broch"/><br /><sub><b>Sindre Broch</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=sindrebroch" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Shulyaka"><img src="https://avatars.githubusercontent.com/u/2741408?v=4&size=100" width="100px" height="100px" alt="Denis Shulyaka"/><br /><sub><b>Denis Shulyaka</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Shulyaka" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/RubenKelevra"><img src="https://avatars.githubusercontent.com/u/614929?v=4&size=100" width="100px" height="100px" alt="@RubenKelevra"/><br /><sub><b>@RubenKelevra</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=RubenKelevra" title="Documentation">📖</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=RubenKelevra" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Repsionu"><img src="https://avatars.githubusercontent.com/u/46962963?v=4&size=100" width="100px" height="100px" alt="Jüri Rebane"/><br /><sub><b>Jüri Rebane</b></sub></a><br /><a href="#translation-Repsionu" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/quantumlemur"><img src="https://avatars.githubusercontent.com/u/229782?v=4&size=100" width="100px" height="100px" alt="quantumlemur"/><br /><sub><b>quantumlemur</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=quantumlemur" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Oekn5w"><img src="https://avatars.githubusercontent.com/u/38046255?v=4&size=100" width="100px" height="100px" alt="Michael Kirsch"/><br /><sub><b>Michael Kirsch</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Oekn5w" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://nicholai.dev/"><img src="https://avatars.githubusercontent.com/u/7280931?v=4&size=100" width="100px" height="100px" alt="Nicholai Nissen"/><br /><sub><b>Nicholai Nissen</b></sub></a><br /><a href="#translation-Nicholaiii" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/myhrmans"><img src="https://avatars.githubusercontent.com/u/14261388?v=4&size=100" width="100px" height="100px" alt="Martin Myhrman"/><br /><sub><b>Martin Myhrman</b></sub></a><br /><a href="#translation-myhrmans" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/mpeterson"><img src="https://avatars.githubusercontent.com/u/11870?v=4&size=100" width="100px" height="100px" alt="Michel Peterson"/><br /><sub><b>Michel Peterson</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=mpeterson" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/MangoScango"><img src="https://avatars.githubusercontent.com/u/7623678?v=4&size=100" width="100px" height="100px" alt="MangoScango"/><br /><sub><b>MangoScango</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=MangoScango" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Lynilia"><img src="https://avatars.githubusercontent.com/u/89228568?v=4&size=100" width="100px" height="100px" alt="Lynilia"/><br /><sub><b>Lynilia</b></sub></a><br /><a href="#translation-Lynilia" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/LukaszP2"><img src="https://avatars.githubusercontent.com/u/44735995?v=4&size=100" width="100px" height="100px" alt="LukaszP2"/><br /><sub><b>LukaszP2</b></sub></a><br /><a href="#translation-LukaszP2" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/jowgn"><img src="https://avatars.githubusercontent.com/u/24966042?v=4&size=100" width="100px" height="100px" alt="Joscha Wagner"/><br /><sub><b>Joscha Wagner</b></sub></a><br /><a href="#translation-jowgn" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/josecarlosfernandez"><img src="https://avatars.githubusercontent.com/u/624242?v=4&size=100" width="100px" height="100px" alt="skdzzz"/><br /><sub><b>skdzzz</b></sub></a><br /><a href="#translation-josecarlosfernandez" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/itssimon"><img src="https://avatars.githubusercontent.com/u/1176585?v=4&size=100" width="100px" height="100px" alt="Simon Gurcke"/><br /><sub><b>Simon Gurcke</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=itssimon" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://hypfer.de/"><img src="https://avatars.githubusercontent.com/u/974410?v=4&size=100" width="100px" height="100px" alt="Sören Beye"/><br /><sub><b>Sören Beye</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Hypfer" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="http://medium.com/@hudsonbrendon"><img src="https://avatars.githubusercontent.com/u/5201888?v=4&size=100" width="100px" height="100px" alt="Hudson Brendon"/><br /><sub><b>Hudson Brendon</b></sub></a><br /><a href="#translation-hudsonbrendon" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/gvssr"><img src="https://avatars.githubusercontent.com/u/61377476?v=4&size=100" width="100px" height="100px" alt="Gabriel Visser"/><br /><sub><b>Gabriel Visser</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=gvssr" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/glebsterx"><img src="https://avatars.githubusercontent.com/u/8779304?v=4&size=100" width="100px" height="100px" alt="Gleb"/><br /><sub><b>Gleb</b></sub></a><br /><a href="#translation-glebsterx" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/ghost"><img src="https://avatars.githubusercontent.com/u/10137?v=4&size=100" width="100px" height="100px" alt="Deleted user"/><br /><sub><b>Deleted user</b></sub></a><br /><a href="#translation-ghost" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://omg.dje.li/"><img src="https://avatars.githubusercontent.com/u/103232?v=4&size=100" width="100px" height="100px" alt="Avi Miller"/><br /><sub><b>Avi Miller</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Djelibeybi" title="Documentation">📖</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Djelibeybi" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/denysdovhan"><img src="https://avatars.githubusercontent.com/u/3459374?v=4&size=100" width="100px" height="100px" alt="Denys Dovhan"/><br /><sub><b>Denys Dovhan</b></sub></a><br /><a href="#translation-denysdovhan" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://davidstenbeck.com/"><img src="https://avatars.githubusercontent.com/u/3330933?v=4&size=100" width="100px" height="100px" alt="David Stenbeck"/><br /><sub><b>David Stenbeck</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Davst" title="Documentation">📖</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/danaues"><img src="https://avatars.githubusercontent.com/u/24459240?v=4&size=100" width="100px" height="100px" alt="Kevin Addeman"/><br /><sub><b>Kevin Addeman</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=danaues" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/covid10"><img src="https://avatars.githubusercontent.com/u/71146231?v=4&size=100" width="100px" height="100px" alt="covid10"/><br /><sub><b>covid10</b></sub></a><br /><a href="#translation-covid10" title="Translation">🌍</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=covid10" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/chishm"><img src="https://avatars.githubusercontent.com/u/18148723?v=4&size=100" width="100px" height="100px" alt="Michael Chisholm"/><br /><sub><b>Michael Chisholm</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=chishm" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/blueshiftlabs"><img src="https://avatars.githubusercontent.com/u/1445520?v=4&size=100" width="100px" height="100px" alt="Justin Paupore"/><br /><sub><b>Justin Paupore</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=blueshiftlabs" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/bedaes"><img src="https://avatars.githubusercontent.com/u/8410205?v=4&size=100" width="100px" height="100px" alt="bedaes"/><br /><sub><b>bedaes</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=bedaes" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/awashingmachine"><img src="https://avatars.githubusercontent.com/u/79043726?v=4&size=100" width="100px" height="100px" alt="awashingmachine"/><br /><sub><b>awashingmachine</b></sub></a><br /><a href="#translation-awashingmachine" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/claytonjn"><img src="https://avatars.githubusercontent.com/u/3850252?v=4&size=100" width="100px" height="100px" alt="Clayton Nummer"/><br /><sub><b>Clayton Nummer</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=claytonjn" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/robert-crandall"><img src="https://avatars.githubusercontent.com/u/86014438?v=4&size=100" width="100px" height="100px" alt="Robert Crandall"/><br /><sub><b>Robert Crandall</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=robert-crandall" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://mattforster.ca/"><img src="https://avatars.githubusercontent.com/u/3375444?v=4&size=100" width="100px" height="100px" alt="Matt Forster"/><br /><sub><b>Matt Forster</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=matt-forster" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://www.dfki.de/en/web/about-us/employee/person/maho10"><img src="https://avatars.githubusercontent.com/u/64665067?v=4&size=100" width="100px" height="100px" alt="Mark Niemeyer"/><br /><sub><b>Mark Niemeyer</b></sub></a><br /><a href="#translation-Mark-Niemeyer" title="Translation">🌍</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Mark-Niemeyer" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://www.linkedin.com/in/elliottplack/"><img src="https://avatars.githubusercontent.com/u/1827881?v=4&size=100" width="100px" height="100px" alt="Elliott Plack"/><br /><sub><b>Elliott Plack</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=talllguy" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/ngommers"><img src="https://avatars.githubusercontent.com/u/82467671?v=4&size=100" width="100px" height="100px" alt="ngommers"/><br /><sub><b>ngommers</b></sub></a><br /><a href="#translation-ngommers" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/deviantintegral"><img src="https://avatars.githubusercontent.com/u/255023?v=4&size=100" width="100px" height="100px" alt="Andrew Berry"/><br /><sub><b>Andrew Berry</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=deviantintegral" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/brebtatv"><img src="https://avatars.githubusercontent.com/u/10747062?v=4&size=100" width="100px" height="100px" alt="Tomáš Valigura"/><br /><sub><b>Tomáš Valigura</b></sub></a><br /><a href="#translation-brebtatv" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/th3w1zard1"><img src="https://avatars.githubusercontent.com/u/2219836?v=4&size=100" width="100px" height="100px" alt="Benjamin Auquite"/><br /><sub><b>Benjamin Auquite</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=th3w1zard1" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Ath3w1zard1" title="Bug reports">🐛</a> <a href="#maintenance-th3w1zard1" title="Maintenance">🚧</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/skycarl"><img src="https://avatars.githubusercontent.com/u/43375685?v=4&size=100" width="100px" height="100px" alt="Skyler Carlson"/><br /><sub><b>Skyler Carlson</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=skycarl" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/firstof9"><img src="https://avatars.githubusercontent.com/u/1105672?v=4&size=100" width="100px" height="100px" alt="Chris"/><br /><sub><b>Chris</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=firstof9" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/raman325"><img src="https://avatars.githubusercontent.com/u/7243222?v=4&size=100" width="100px" height="100px" alt="Raman Gupta"/><br /><sub><b>Raman Gupta</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=raman325" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/igiannakas"><img src="https://avatars.githubusercontent.com/u/59056762?v=4&size=100" width="100px" height="100px" alt="igiannakas"/><br /><sub><b>igiannakas</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=igiannakas" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://protyposis.net"><img src="https://avatars.githubusercontent.com/u/189372?v=4&size=100" width="100px" height="100px" alt="Mario Guggenberger"/><br /><sub><b>Mario Guggenberger</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=protyposis" title="Code">💻</a> <a href="#ideas-protyposis" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://ktibow.github.io/"><img src="https://avatars.githubusercontent.com/u/10727862?v=4&size=100" width="100px" height="100px" alt="Kendell R"/><br /><sub><b>Kendell R</b></sub></a><br /><a href="#design-KTibow" title="Design">🎨</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/lukerix"><img src="https://avatars.githubusercontent.com/u/93864731?v=4&size=100" width="100px" height="100px" alt="lukerix"/><br /><sub><b>lukerix</b></sub></a><br /><a href="#translation-lukerix" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Mexx62"><img src="https://avatars.githubusercontent.com/u/8066485?v=4&size=100" width="100px" height="100px" alt="Maxime Bailleul"/><br /><sub><b>Maxime Bailleul</b></sub></a><br /><a href="#translation-Mexx62" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://michelbalzer.de"><img src="https://avatars.githubusercontent.com/u/1337412?v=4&size=100" width="100px" height="100px" alt="Michel Balzer"/><br /><sub><b>Michel Balzer</b></sub></a><br /><a href="#translation-michelbalzer" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/enrico1036"><img src="https://avatars.githubusercontent.com/u/9280405?v=4&size=100" width="100px" height="100px" alt="Enrico Gambini"/><br /><sub><b>Enrico Gambini</b></sub></a><br /><a href="#translation-enrico1036" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/MirCore"><img src="https://avatars.githubusercontent.com/u/9919366?v=4&size=100" width="100px" height="100px" alt="MirCore"/><br /><sub><b>MirCore</b></sub></a><br /><a href="#translation-MirCore" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://kilfer.es/"><img src="https://avatars.githubusercontent.com/u/290854?v=4&size=100" width="100px" height="100px" alt="Fernando Belaza"/><br /><sub><b>Fernando Belaza</b></sub></a><br /><a href="#translation-KilFer" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/wilcomir"><img src="https://avatars.githubusercontent.com/u/795981?v=4&size=100" width="100px" height="100px" alt="Vladimir Cravero"/><br /><sub><b>Vladimir Cravero</b></sub></a><br /><a href="#translation-wilcomir" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="http://www.latavernedutroll.fr"><img src="https://avatars.githubusercontent.com/u/255774?v=4&size=100" width="100px" height="100px" alt="Julien Quiévreux"/><br /><sub><b>Julien Quiévreux</b></sub></a><br /><a href="#translation-letroll" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/lightrabbit"><img src="https://avatars.githubusercontent.com/u/1521765?v=4&size=100" width="100px" height="100px" alt="lightrabbit"/><br /><sub><b>lightrabbit</b></sub></a><br /><a href="#translation-lightrabbit" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Arie6414"><img src="https://avatars.githubusercontent.com/u/129661911?v=4&size=100" width="100px" height="100px" alt="Arie6414"/><br /><sub><b>Arie6414</b></sub></a><br /><a href="#translation-Arie6414" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/luixcaetano"><img src="https://avatars.githubusercontent.com/u/4554163?v=4&size=100" width="100px" height="100px" alt="luixcaetano"/><br /><sub><b>luixcaetano</b></sub></a><br /><a href="#translation-luixcaetano" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/fmarcu"><img src="https://avatars.githubusercontent.com/u/81946691?v=4&size=100" width="100px" height="100px" alt="fmarcu"/><br /><sub><b>fmarcu</b></sub></a><br /><a href="#translation-fmarcu" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/michaelkmoch"><img src="https://avatars.githubusercontent.com/u/107689026?v=4&size=100" width="100px" height="100px" alt="michaelkmoch"/><br /><sub><b>michaelkmoch</b></sub></a><br /><a href="#translation-michaelkmoch" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/fbloemhof"><img src="https://avatars.githubusercontent.com/u/8753211?v=4&size=100" width="100px" height="100px" alt="Fred"/><br /><sub><b>Fred</b></sub></a><br /><a href="#translation-fbloemhof" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Z-weapon"><img src="https://avatars.githubusercontent.com/u/13939632?v=4&size=100" width="100px" height="100px" alt="Z-weapon"/><br /><sub><b>Z-weapon</b></sub></a><br /><a href="#translation-Z-weapon" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/kylebjordahl"><img src="https://avatars.githubusercontent.com/u/3489222?v=4&size=100" width="100px" height="100px" alt="Kyle Bjordahl"/><br /><sub><b>Kyle Bjordahl</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=kylebjordahl" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Akylebjordahl" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/olekbruks"><img src="https://avatars.githubusercontent.com/u/8738016?v=4&size=100" width="100px" height="100px" alt="Olek Bruks"/><br /><sub><b>Olek Bruks</b></sub></a><br /><a href="#translation-olekbruks" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://gabrielebaldassarre.com"><img src="https://avatars.githubusercontent.com/u/1724406?v=4&size=100" width="100px" height="100px" alt="Gabriele Baldassarre"/><br /><sub><b>Gabriele Baldassarre</b></sub></a><br /><a href="#translation-theclue" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/pbaart"><img src="https://avatars.githubusercontent.com/u/2856849?v=4&size=100" width="100px" height="100px" alt="Pepijn Baart"/><br /><sub><b>Pepijn Baart</b></sub></a><br /><a href="#translation-pbaart" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://ovoi.io"><img src="https://avatars.githubusercontent.com/u/3490616?v=4&size=100" width="100px" height="100px" alt="Artem Pastukhov"/><br /><sub><b>Artem Pastukhov</b></sub></a><br /><a href="#translation-pastukhov" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://stefany.eu"><img src="https://avatars.githubusercontent.com/u/57348587?v=4&size=100" width="100px" height="100px" alt="Martin Štefany"/><br /><sub><b>Martin Štefany</b></sub></a><br /><a href="#translation-mstefany" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/quenthal"><img src="https://avatars.githubusercontent.com/u/17827203?v=4&size=100" width="100px" height="100px" alt="quenthal"/><br /><sub><b>quenthal</b></sub></a><br /><a href="#translation-quenthal" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Luki72"><img src="https://avatars.githubusercontent.com/u/22493116?v=4&size=100" width="100px" height="100px" alt="Luki72"/><br /><sub><b>Luki72</b></sub></a><br /><a href="#translation-Luki72" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/pantan-cymk"><img src="https://avatars.githubusercontent.com/u/87476229?v=4&size=100" width="100px" height="100px" alt="pantan-cymk"/><br /><sub><b>pantan-cymk</b></sub></a><br /><a href="#translation-pantan-cymk" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/yousaf465"><img src="https://avatars.githubusercontent.com/u/83491212?v=4&size=100" width="100px" height="100px" alt="yousaf465"/><br /><sub><b>yousaf465</b></sub></a><br /><a href="#translation-yousaf465" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/baylanger"><img src="https://avatars.githubusercontent.com/u/5240348?v=4&size=100" width="100px" height="100px" alt="Pierre Belanger"/><br /><sub><b>Pierre Belanger</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=baylanger" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://www.jan-sigurd.com"><img src="https://avatars.githubusercontent.com/u/8410766?v=4&size=100" width="100px" height="100px" alt="Jan-Sigurd Sørensen"/><br /><sub><b>Jan-Sigurd Sørensen</b></sub></a><br /><a href="#translation-jansigu" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/EF01"><img src="https://avatars.githubusercontent.com/u/20759250?v=4&size=100" width="100px" height="100px" alt="EF01"/><br /><sub><b>EF01</b></sub></a><br /><a href="#translation-EF01" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/MrSnakeSPb"><img src="https://avatars.githubusercontent.com/u/68160409?v=4&size=100" width="100px" height="100px" alt="Mr Snake"/><br /><sub><b>Mr Snake</b></sub></a><br /><a href="#translation-MrSnakeSPb" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/hungrymachine1"><img src="https://avatars.githubusercontent.com/u/73683742?v=4&size=100" width="100px" height="100px" alt="hungrymachine1"/><br /><sub><b>hungrymachine1</b></sub></a><br /><a href="#translation-hungrymachine1" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/4D4M-Github"><img src="https://avatars.githubusercontent.com/u/123521171?v=4&size=100" width="100px" height="100px" alt="4D4M-Github"/><br /><sub><b>4D4M-Github</b></sub></a><br /><a href="#translation-4D4M-Github" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/sayaivan"><img src="https://avatars.githubusercontent.com/u/49090860?v=4&size=100" width="100px" height="100px" alt="Ivan"/><br /><sub><b>Ivan</b></sub></a><br /><a href="#translation-sayaivan" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://www.floca.be"><img src="https://avatars.githubusercontent.com/u/13313104?v=4&size=100" width="100px" height="100px" alt="Florent Cardoen"/><br /><sub><b>Florent Cardoen</b></sub></a><br /><a href="#translation-Fllorent0D" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/moemeli"><img src="https://avatars.githubusercontent.com/u/73445184?v=4&size=100" width="100px" height="100px" alt="moemeli"/><br /><sub><b>moemeli</b></sub></a><br /><a href="#translation-moemeli" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/saya6k"><img src="https://avatars.githubusercontent.com/u/63517312?v=4&size=100" width="100px" height="100px" alt="saya6k"/><br /><sub><b>saya6k</b></sub></a><br /><a href="#translation-saya6k" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/droans"><img src="https://avatars.githubusercontent.com/u/49721649?v=4&size=100" width="100px" height="100px" alt="droans"/><br /><sub><b>droans</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=droans" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://blogs.gnome.org/jonathankang/"><img src="https://avatars.githubusercontent.com/u/5607743?v=4&size=100" width="100px" height="100px" alt="Jonathan Kang"/><br /><sub><b>Jonathan Kang</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=JonathanKang" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/scuricvladimir"><img src="https://avatars.githubusercontent.com/u/46634162?v=4&size=100" width="100px" height="100px" alt="scuricvladimir"/><br /><sub><b>scuricvladimir</b></sub></a><br /><a href="#translation-scuricvladimir" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Welsyntoffie"><img src="https://avatars.githubusercontent.com/u/47089904?v=4&size=100" width="100px" height="100px" alt="Pieter"/><br /><sub><b>Pieter</b></sub></a><br /><a href="#translation-Welsyntoffie" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/san80068259"><img src="https://avatars.githubusercontent.com/u/68324107?v=4&size=100" width="100px" height="100px" alt="san80068259"/><br /><sub><b>san80068259</b></sub></a><br /><a href="#translation-san80068259" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/erdnaxela02"><img src="https://avatars.githubusercontent.com/u/21007415?v=4&size=100" width="100px" height="100px" alt="Frosh"/><br /><sub><b>Frosh</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=erdnaxela02" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://www.linkedin.com/in/rafaeltmiranda/"><img src="https://avatars.githubusercontent.com/u/47206949?v=4&size=100" width="100px" height="100px" alt="Rafael Miranda"/><br /><sub><b>Rafael Miranda</b></sub></a><br /><a href="#translation-rafaeltmiranda" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/rVlad93"><img src="https://avatars.githubusercontent.com/u/60452666?v=4&size=100" width="100px" height="100px" alt="rVlad93"/><br /><sub><b>rVlad93</b></sub></a><br /><a href="#translation-rVlad93" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://blog.ebbinghaus.me/"><img src="https://avatars.githubusercontent.com/u/2965273?v=4&size=100" width="100px" height="100px" alt="Björn Ebbinghaus"/><br /><sub><b>Björn Ebbinghaus</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=MrEbbinghaus" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Marck"><img src="https://avatars.githubusercontent.com/u/18088281?v=4&size=100" width="100px" height="100px" alt="Marck"/><br /><sub><b>Marck</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Marck" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://carmodsheaven.com"><img src="https://avatars.githubusercontent.com/u/11273726?v=4&size=100" width="100px" height="100px" alt="Lucho Gizdov"/><br /><sub><b>Lucho Gizdov</b></sub></a><br /><a href="#translation-lachezar-gizdov" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/MizterB"><img src="https://avatars.githubusercontent.com/u/5458030?v=4&size=100" width="100px" height="100px" alt="MizterB"/><br /><sub><b>MizterB</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=MizterB" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/brietman"><img src="https://avatars.githubusercontent.com/u/17436537?v=4&size=100" width="100px" height="100px" alt="brietman"/><br /><sub><b>brietman</b></sub></a><br /><a href="#translation-brietman" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/TamilNeram"><img src="https://avatars.githubusercontent.com/u/67970539?v=4&size=100" width="100px" height="100px" alt="தமிழ் நேரம்"/><br /><sub><b>தமிழ் நேரம்</b></sub></a><br /><a href="#translation-TamilNeram" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Thunderstrike116"><img src="https://avatars.githubusercontent.com/u/23220766?v=4&size=100" width="100px" height="100px" alt="Thunderstrike116"/><br /><sub><b>Thunderstrike116</b></sub></a><br /><a href="#translation-Thunderstrike116" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/immeteor2"><img src="https://avatars.githubusercontent.com/u/125735487?v=4&size=100" width="100px" height="100px" alt="immeteor2"/><br /><sub><b>immeteor2</b></sub></a><br /><a href="#translation-immeteor2" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/pbassut"><img src="https://avatars.githubusercontent.com/u/1500037?v=4&size=100" width="100px" height="100px" alt="Patrick Bassut"/><br /><sub><b>Patrick Bassut</b></sub></a><br /><a href="#translation-pbassut" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Ricky-Tigg"><img src="https://avatars.githubusercontent.com/u/26058215?v=4&size=100" width="100px" height="100px" alt="Ricky Tigg"/><br /><sub><b>Ricky Tigg</b></sub></a><br /><a href="#translation-Ricky-Tigg" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/marazmarci"><img src="https://avatars.githubusercontent.com/u/1349654?v=4&size=100" width="100px" height="100px" alt="Márton Maráz"/><br /><sub><b>Márton Maráz</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=marazmarci" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Sara492"><img src="https://avatars.githubusercontent.com/u/63058202?v=4&size=100" width="100px" height="100px" alt="Sara492"/><br /><sub><b>Sara492</b></sub></a><br /><a href="#translation-Sara492" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/enpaga"><img src="https://avatars.githubusercontent.com/u/180730931?v=4&size=100" width="100px" height="100px" alt="enpaga"/><br /><sub><b>enpaga</b></sub></a><br /><a href="#translation-enpaga" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/xuars"><img src="https://avatars.githubusercontent.com/u/197080354?v=4&size=100" width="100px" height="100px" alt="xuars"/><br /><sub><b>xuars</b></sub></a><br /><a href="#translation-xuars" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/tinutac"><img src="https://avatars.githubusercontent.com/u/2151553?v=4&size=100" width="100px" height="100px" alt="tinutac"/><br /><sub><b>tinutac</b></sub></a><br /><a href="#translation-tinutac" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/defaultpage"><img src="https://avatars.githubusercontent.com/u/22825202?v=4&size=100" width="100px" height="100px" alt="Default User"/><br /><sub><b>Default User</b></sub></a><br /><a href="#translation-defaultpage" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/amelenty"><img src="https://avatars.githubusercontent.com/u/29466876?v=4&size=100" width="100px" height="100px" alt="amelenty"/><br /><sub><b>amelenty</b></sub></a><br /><a href="#translation-amelenty" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://ua.linkedin.com/in/rostyslav-dudka"><img src="https://avatars.githubusercontent.com/u/15959384?v=4&size=100" width="100px" height="100px" alt="Rostyslav Dudka"/><br /><sub><b>Rostyslav Dudka</b></sub></a><br /><a href="#translation-yeaxi" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/helderfmf"><img src="https://avatars.githubusercontent.com/u/5622687?v=4&size=100" width="100px" height="100px" alt="Helder Ferreira"/><br /><sub><b>Helder Ferreira</b></sub></a><br /><a href="#translation-helderfmf" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://mrpiotr.dev"><img src="https://avatars.githubusercontent.com/u/11849621?v=4&size=100" width="100px" height="100px" alt="Piotr Laszczkowski"/><br /><sub><b>Piotr Laszczkowski</b></sub></a><br /><a href="#translation-mrpiotr-dev" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="http://rezaalmanda.github.io"><img src="https://avatars.githubusercontent.com/u/22217419?v=4&size=100" width="100px" height="100px" alt="Reza"/><br /><sub><b>Reza</b></sub></a><br /><a href="#translation-rezaalmanda" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/bittin"><img src="https://avatars.githubusercontent.com/u/43197?v=4&size=100" width="100px" height="100px" alt="Luna Jernberg"/><br /><sub><b>Luna Jernberg</b></sub></a><br /><a href="#translation-bittin" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://jeffalwilson.com"><img src="https://avatars.githubusercontent.com/u/1368827?v=4&size=100" width="100px" height="100px" alt="Jeff Wilson"/><br /><sub><b>Jeff Wilson</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=jawilson" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/TermeHansen"><img src="https://avatars.githubusercontent.com/u/6922018?v=4&size=100" width="100px" height="100px" alt="Rasmus Lundsgaard"/><br /><sub><b>Rasmus Lundsgaard</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=TermeHansen" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Tommatheussen"><img src="https://avatars.githubusercontent.com/u/13683094?v=4&size=100" width="100px" height="100px" alt="Tom Matheussen"/><br /><sub><b>Tom Matheussen</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Tommatheussen" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/ams2990"><img src="https://avatars.githubusercontent.com/u/488907?v=4&size=100" width="100px" height="100px" alt="ams2990"/><br /><sub><b>ams2990</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=ams2990" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/DataGhost"><img src="https://avatars.githubusercontent.com/u/3911340?v=4&size=100" width="100px" height="100px" alt="DataGhost"/><br /><sub><b>DataGhost</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=DataGhost" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://iamfurkan.com"><img src="https://avatars.githubusercontent.com/u/23127261?v=4&size=100" width="100px" height="100px" alt="Furkan Kaya"/><br /><sub><b>Furkan Kaya</b></sub></a><br /><a href="#translation-Wijt" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Rafael4A"><img src="https://avatars.githubusercontent.com/u/32150173?v=4&size=100" width="100px" height="100px" alt="Rafael do Amaral Porciuncula"/><br /><sub><b>Rafael do Amaral Porciuncula</b></sub></a><br /><a href="#translation-Rafael4A" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/hhjuhl"><img src="https://avatars.githubusercontent.com/u/84127693?v=4&size=100" width="100px" height="100px" alt="hhjuhl"/><br /><sub><b>hhjuhl</b></sub></a><br /><a href="#translation-hhjuhl" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Athishbalu"><img src="https://avatars.githubusercontent.com/u/177029556?v=4&size=100" width="100px" height="100px" alt="B.Athish"/><br /><sub><b>B.Athish</b></sub></a><br /><a href="#translation-Athishbalu" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/maksim2005UKR"><img src="https://avatars.githubusercontent.com/u/233082001?v=4&size=100" width="100px" height="100px" alt="Горпиніч Максим Олександрович"/><br /><sub><b>Горпиніч Максим Олександрович</b></sub></a><br /><a href="#translation-maksim2005UKR" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://plageoj.me"><img src="https://avatars.githubusercontent.com/u/10688301?v=4&size=100" width="100px" height="100px" alt="Masayuki Sugahara"/><br /><sub><b>Masayuki Sugahara</b></sub></a><br /><a href="#translation-plageoj" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/therealmate"><img src="https://avatars.githubusercontent.com/u/61843503?v=4&size=100" width="100px" height="100px" alt="therealmate"/><br /><sub><b>therealmate</b></sub></a><br /><a href="#translation-therealmate" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/dobby5"><img src="https://avatars.githubusercontent.com/u/1346316?v=4&size=100" width="100px" height="100px" alt="Dobby"/><br /><sub><b>Dobby</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=dobby5" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/lenucksi"><img src="https://avatars.githubusercontent.com/u/2451899?v=4&size=100" width="100px" height="100px" alt="lenucksi"/><br /><sub><b>lenucksi</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=lenucksi" title="Code">💻</a> <a href="#ideas-lenucksi" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://gitlab.com/edgimar"><img src="https://avatars.githubusercontent.com/u/393850?v=4&size=100" width="100px" height="100px" alt="edgimar"/><br /><sub><b>edgimar</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=edgimar" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/andrei-lazarov"><img src="https://avatars.githubusercontent.com/u/51081857?v=4&size=100" width="100px" height="100px" alt="Andrei LAZAROV"/><br /><sub><b>Andrei LAZAROV</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=andrei-lazarov" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/ademuri"><img src="https://avatars.githubusercontent.com/u/3051618?v=4&size=100" width="100px" height="100px" alt="Adam DeMuri"/><br /><sub><b>Adam DeMuri</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=ademuri" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/NatanDosAnjos"><img src="https://avatars.githubusercontent.com/u/45629905?v=4&size=100" width="100px" height="100px" alt="Natanael"/><br /><sub><b>Natanael</b></sub></a><br /><a href="#translation-NatanDosAnjos" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Yllelder"><img src="https://avatars.githubusercontent.com/u/6941502?v=4&size=100" width="100px" height="100px" alt="Yllelder Bamir"/><br /><sub><b>Yllelder Bamir</b></sub></a><br /><a href="#translation-Yllelder" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Esspel"><img src="https://avatars.githubusercontent.com/u/47383506?v=4&size=100" width="100px" height="100px" alt="Esspel"/><br /><sub><b>Esspel</b></sub></a><br /><a href="#translation-Esspel" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/cperuffo3"><img src="https://avatars.githubusercontent.com/u/87686305?v=4&size=100" width="100px" height="100px" alt="Corey Peruffo"/><br /><sub><b>Corey Peruffo</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=cperuffo3" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://badmotivator.io/"><img src="https://avatars.githubusercontent.com/u/1934074?v=4&size=100" width="100px" height="100px" alt="Samson Brock"/><br /><sub><b>Samson Brock</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=imwithsam" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Dennis-Dekker"><img src="https://avatars.githubusercontent.com/u/48018095?v=4&size=100" width="100px" height="100px" alt="Dennis Dekker"/><br /><sub><b>Dennis Dekker</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=Dennis-Dekker" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/proscar87"><img src="https://avatars.githubusercontent.com/u/68169114?v=4&size=100" width="100px" height="100px" alt="proscar87"/><br /><sub><b>proscar87</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=proscar87" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://jaredj.xyz/"><img src="https://avatars.githubusercontent.com/u/10385335?v=4&size=100" width="100px" height="100px" alt="Jared Jensen"/><br /><sub><b>Jared Jensen</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=jaredjxyz" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/mueslo"><img src="https://avatars.githubusercontent.com/u/847751?v=4&size=100" width="100px" height="100px" alt="mueslo"/><br /><sub><b>mueslo</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=mueslo" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/marijneken"><img src="https://avatars.githubusercontent.com/u/928998?v=4&size=100" width="100px" height="100px" alt="Marijn Eken"/><br /><sub><b>Marijn Eken</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=marijneken" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/kasiom"><img src="https://avatars.githubusercontent.com/u/2422245?v=4&size=100" width="100px" height="100px" alt="Milan K."/><br /><sub><b>Milan K.</b></sub></a><br /><a href="#translation-kasiom" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/callistoprime"><img src="https://avatars.githubusercontent.com/u/178052328?v=4&size=100" width="100px" height="100px" alt="Callisto"/><br /><sub><b>Callisto</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Acallistoprime" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/davidgeiger"><img src="https://avatars.githubusercontent.com/u/5699049?v=4&size=100" width="100px" height="100px" alt="David Geiger"/><br /><sub><b>David Geiger</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Adavidgeiger" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/MSL-DA"><img src="https://avatars.githubusercontent.com/u/134940586?v=4&size=100" width="100px" height="100px" alt="Jan"/><br /><sub><b>Jan</b></sub></a><br /><a href="#translation-MSL-DA" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/frankysan"><img src="https://avatars.githubusercontent.com/u/6353605?v=4&size=100" width="100px" height="100px" alt="frankysan"/><br /><sub><b>frankysan</b></sub></a><br /><a href="#translation-frankysan" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://belkinfahri.com"><img src="https://avatars.githubusercontent.com/u/3419659?v=4&size=100" width="100px" height="100px" alt="Belkin"/><br /><sub><b>Belkin</b></sub></a><br /><a href="#translation-belkin" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/LukTyn"><img src="https://avatars.githubusercontent.com/u/1812796?v=4&size=100" width="100px" height="100px" alt="LukTyn"/><br /><sub><b>LukTyn</b></sub></a><br /><a href="#translation-LukTyn" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/rutgerkra"><img src="https://avatars.githubusercontent.com/u/7963187?v=4&size=100" width="100px" height="100px" alt="rutgerkra"/><br /><sub><b>rutgerkra</b></sub></a><br /><a href="#translation-rutgerkra" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/sergeybelozorov"><img src="https://avatars.githubusercontent.com/u/94930734?v=4&size=100" width="100px" height="100px" alt="sergeybelozorov"/><br /><sub><b>sergeybelozorov</b></sub></a><br /><a href="#translation-sergeybelozorov" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://hosted.weblate.org/user/Lamster/"><img src="https://hosted.weblate.org/avatar/128/Lamster.png?size=100" width="100px" height="100px" alt="Allan Himidi-Rattenborg"/><br /><sub><b>Allan Himidi-Rattenborg</b></sub></a><br /><a href="#translation-weblate-Lamster" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://hosted.weblate.org/user/posemartonis/"><img src="https://hosted.weblate.org/avatar/128/posemartonis.png?size=100" width="100px" height="100px" alt="Pose marto"/><br /><sub><b>Pose marto</b></sub></a><br /><a href="#translation-weblate-posemartonis" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://hosted.weblate.org/user/jf.cosse/"><img src="https://hosted.weblate.org/avatar/128/jf.cosse.png?size=100" width="100px" height="100px" alt="Jean-Francois Cosse"/><br /><sub><b>Jean-Francois Cosse</b></sub></a><br /><a href="#translation-weblate-jf.cosse" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/bisquit2003"><img src="https://avatars.githubusercontent.com/u/98059406?v=4&size=100" width="100px" height="100px" alt="bisquit2003"/><br /><sub><b>bisquit2003</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Abisquit2003" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/chewth91"><img src="https://avatars.githubusercontent.com/u/29686018?v=4&size=100" width="100px" height="100px" alt="chewth91"/><br /><sub><b>chewth91</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Achewth91" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/rhtenhove"><img src="https://avatars.githubusercontent.com/u/10206967?v=4&size=100" width="100px" height="100px" alt="rhtenhove"/><br /><sub><b>rhtenhove</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=rhtenhove" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/mrbillpapas"><img src="https://avatars.githubusercontent.com/u/45721000?v=4&size=100" width="100px" height="100px" alt="Bill Papas"/><br /><sub><b>Bill Papas</b></sub></a><br /><a href="#ideas-mrbillpapas" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://niklashaas.de"><img src="https://avatars.githubusercontent.com/u/1149047?v=4&size=100" width="100px" height="100px" alt="Niklas Haas"/><br /><sub><b>Niklas Haas</b></sub></a><br /><a href="#ideas-haasn" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/djurny"><img src="https://avatars.githubusercontent.com/u/950171?v=4&size=100" width="100px" height="100px" alt="Tom Urlings"/><br /><sub><b>Tom Urlings</b></sub></a><br /><a href="#ideas-djurny" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://anastay.dev"><img src="https://avatars.githubusercontent.com/u/45088785?v=4&size=100" width="100px" height="100px" alt="Benoit Anastay"/><br /><sub><b>Benoit Anastay</b></sub></a><br /><a href="#ideas-BenoitAnastay" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://isjustawesome.com"><img src="https://avatars.githubusercontent.com/u/689204?v=4&size=100" width="100px" height="100px" alt="Jeremy Gollehon"/><br /><sub><b>Jeremy Gollehon</b></sub></a><br /><a href="#ideas-GollyJer" title="Ideas, Planning, & Feedback">🤔</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3AGollyJer" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/jrbergen"><img src="https://avatars.githubusercontent.com/u/6237646?v=4&size=100" width="100px" height="100px" alt="jrbergen"/><br /><sub><b>jrbergen</b></sub></a><br /><a href="#ideas-jrbergen" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/b-rad15"><img src="https://avatars.githubusercontent.com/u/25830163?v=4&size=100" width="100px" height="100px" alt="Bradley O'Connell"/><br /><sub><b>Bradley O'Connell</b></sub></a><br /><a href="#ideas-b-rad15" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/00schteven"><img src="https://avatars.githubusercontent.com/u/76514745?v=4&size=100" width="100px" height="100px" alt="00schteven"/><br /><sub><b>00schteven</b></sub></a><br /><a href="#ideas-00schteven" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Mariuss811"><img src="https://avatars.githubusercontent.com/u/54115696?v=4&size=100" width="100px" height="100px" alt="Wosten"/><br /><sub><b>Wosten</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3AMariuss811" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://zpriddy.com"><img src="https://avatars.githubusercontent.com/u/1858679?v=4&size=100" width="100px" height="100px" alt="Zachary Priddy"/><br /><sub><b>Zachary Priddy</b></sub></a><br /><a href="#ideas-zpriddy" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://blakeslee.me"><img src="https://avatars.githubusercontent.com/u/60765958?v=4&size=100" width="100px" height="100px" alt="Andrew Blakeslee Moore"/><br /><sub><b>Andrew Blakeslee Moore</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Aabkslm" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/jaynis"><img src="https://avatars.githubusercontent.com/u/1553675?v=4&size=100" width="100px" height="100px" alt="jaynis"/><br /><sub><b>jaynis</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=jaynis" title="Code">💻</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/alistairg"><img src="https://avatars.githubusercontent.com/u/272786?v=4&size=100" width="100px" height="100px" alt="Alistair Galbraith"/><br /><sub><b>Alistair Galbraith</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=alistairg" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/hesseleo"><img src="https://avatars.githubusercontent.com/u/44778508?v=4&size=100" width="100px" height="100px" alt="Leonhard Hesse"/><br /><sub><b>Leonhard Hesse</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=hesseleo" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="http://www.tim-maps.com"><img src="https://avatars.githubusercontent.com/u/6741938?v=4&size=100" width="100px" height="100px" alt="Tim Stallmann"/><br /><sub><b>Tim Stallmann</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=timstallmann" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/lehneres"><img src="https://avatars.githubusercontent.com/u/7437288?v=4&size=100" width="100px" height="100px" alt="lehneres"/><br /><sub><b>lehneres</b></sub></a><br /><a href="#ideas-lehneres" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/ahmadtawakol"><img src="https://avatars.githubusercontent.com/u/2355493?v=4&size=100" width="100px" height="100px" alt="Ahmad Tawakol"/><br /><sub><b>Ahmad Tawakol</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=ahmadtawakol" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Aahmadtawakol" title="Bug reports">🐛</a> <a href="#maintenance-ahmadtawakol" title="Maintenance">🚧</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=ahmadtawakol" title="Documentation">📖</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=ahmadtawakol" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/SGXander"><img src="https://avatars.githubusercontent.com/u/8619536?v=4&size=100" width="100px" height="100px" alt="SGXander"/><br /><sub><b>SGXander</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=SGXander" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3ASGXander" title="Bug reports">🐛</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=SGXander" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://fezvrasta.github.io"><img src="https://avatars.githubusercontent.com/u/5382443?v=4&size=100" width="100px" height="100px" alt="Federico Zivolo"/><br /><sub><b>Federico Zivolo</b></sub></a><br /><a href="#translation-FezVrasta" title="Translation">🌍</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://frenck.dev"><img src="https://avatars.githubusercontent.com/u/195327?v=4&size=100" width="100px" height="100px" alt="Franck Nijhof"/><br /><sub><b>Franck Nijhof</b></sub></a><br /><a href="#design-frenck" title="Design">🎨</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://geoffdavis.com"><img src="https://avatars.githubusercontent.com/u/146506?v=4&size=100" width="100px" height="100px" alt="Geoff Davis"/><br /><sub><b>Geoff Davis</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=geoffdavis" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Ageoffdavis" title="Bug reports">🐛</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=geoffdavis" title="Tests">⚠️</a> <a href="#maintenance-geoffdavis" title="Maintenance">🚧</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/paoloavezzano"><img src="https://avatars.githubusercontent.com/u/795633?v=4&size=100" width="100px" height="100px" alt="paoloavezzano"/><br /><sub><b>paoloavezzano</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=paoloavezzano" title="Code">💻</a> <a href="#maintenance-paoloavezzano" title="Maintenance">🚧</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/gjohansson-ST"><img src="https://avatars.githubusercontent.com/u/62932417?v=4&size=100" width="100px" height="100px" alt="G Johansson"/><br /><sub><b>G Johansson</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=gjohansson-ST" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=gjohansson-ST" title="Documentation">📖</a> <a href="#maintenance-gjohansson-ST" title="Maintenance">🚧</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/stefanbd"><img src="https://avatars.githubusercontent.com/u/12283808?v=4&size=100" width="100px" height="100px" alt="Stefan"/><br /><sub><b>Stefan</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=stefanbd" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Astefanbd" title="Bug reports">🐛</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=stefanbd" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/munitkala"><img src="https://avatars.githubusercontent.com/u/83668383?v=4&size=100" width="100px" height="100px" alt="Munit"/><br /><sub><b>Munit</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=munitkala" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=munitkala" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/alexisteleco"><img src="https://avatars.githubusercontent.com/u/17027081?v=4&size=100" width="100px" height="100px" alt="Alexis Sánchez Sanz"/><br /><sub><b>Alexis Sánchez Sanz</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=alexisteleco" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Aalexisteleco" title="Bug reports">🐛</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=alexisteleco" title="Tests">⚠️</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/HoneyBearTech"><img src="https://avatars.githubusercontent.com/u/31805425?v=4&size=100" width="100px" height="100px" alt="Sean Stoube"/><br /><sub><b>Sean Stoube</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=HoneyBearTech" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=HoneyBearTech" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/BrawnyBravo"><img src="https://avatars.githubusercontent.com/u/121905397?v=4&size=100" width="100px" height="100px" alt="BrawnyBravo"/><br /><sub><b>BrawnyBravo</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=BrawnyBravo" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3ABrawnyBravo" title="Bug reports">🐛</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=BrawnyBravo" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/colin-kiegel"><img src="https://avatars.githubusercontent.com/u/7691186?v=4&size=100" width="100px" height="100px" alt="Colin Kiegel"/><br /><sub><b>Colin Kiegel</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=colin-kiegel" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=colin-kiegel" title="Documentation">📖</a> <a href="#ideas-colin-kiegel" title="Ideas, Planning, & Feedback">🤔</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=colin-kiegel" title="Tests">⚠️</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/backcountrymountains"><img src="https://avatars.githubusercontent.com/u/29560911?v=4&size=100" width="100px" height="100px" alt="backcountrymountains"/><br /><sub><b>backcountrymountains</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=backcountrymountains" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=backcountrymountains" title="Documentation">📖</a> <a href="https://github.com/basnijholt/adaptive-lighting/commits?author=backcountrymountains" title="Tests">⚠️</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Abackcountrymountains" title="Bug reports">🐛</a> <a href="#ideas-backcountrymountains" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/pankrusheff"><img src="https://avatars.githubusercontent.com/u/15006105?v=4&size=100" width="100px" height="100px" alt="Dima Pankrushev"/><br /><sub><b>Dima Pankrushev</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Apankrusheff" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/stebl27"><img src="https://avatars.githubusercontent.com/u/169450388?v=4&size=100" width="100px" height="100px" alt="stebl27"/><br /><sub><b>stebl27</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Astebl27" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/alecrubin"><img src="https://avatars.githubusercontent.com/u/8213066?v=4&size=100" width="100px" height="100px" alt="Alec Rubin"/><br /><sub><b>Alec Rubin</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Aalecrubin" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="http://calibrated.one"><img src="https://avatars.githubusercontent.com/u/7447500?v=4&size=100" width="100px" height="100px" alt="Callum Walker"/><br /><sub><b>Callum Walker</b></sub></a><br /><a href="#ideas-calwalker1" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/the-cyberspace"><img src="https://avatars.githubusercontent.com/u/46862733?v=4&size=100" width="100px" height="100px" alt="Roy"/><br /><sub><b>Roy</b></sub></a><br /><a href="#translation-the-cyberspace" title="Translation">🌍</a> <a href="#ideas-the-cyberspace" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/PraxiGEN"><img src="https://avatars.githubusercontent.com/u/147622825?v=4&size=100" width="100px" height="100px" alt="z"/><br /><sub><b>z</b></sub></a><br /><a href="#translation-PraxiGEN" title="Translation">🌍</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/stanthewizzard"><img src="https://avatars.githubusercontent.com/u/1823450?v=4&size=100" width="100px" height="100px" alt="Stanislas"/><br /><sub><b>Stanislas</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=stanthewizzard" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://blog.horner.io/"><img src="https://avatars.githubusercontent.com/u/208283186?v=4&size=100" width="100px" height="100px" alt="Florian"/><br /><sub><b>Florian</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=florianhorner" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/BTexier"><img src="https://avatars.githubusercontent.com/u/23233335?v=4&size=100" width="100px" height="100px" alt="BTex"/><br /><sub><b>BTex</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3ABTexier" title="Bug reports">🐛</a> <a href="#ideas-BTexier" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/ruckusvol"><img src="https://avatars.githubusercontent.com/u/24803593?v=4&size=100" width="100px" height="100px" alt="ruckusvol"/><br /><sub><b>ruckusvol</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Aruckusvol" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/PaxonF"><img src="https://avatars.githubusercontent.com/u/25188107?v=4&size=100" width="100px" height="100px" alt="Paxon Fischer"/><br /><sub><b>Paxon Fischer</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3APaxonF" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/mikz"><img src="https://avatars.githubusercontent.com/u/154571?v=4&size=100" width="100px" height="100px" alt="Michal Cichra"/><br /><sub><b>Michal Cichra</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Amikz" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/erapade"><img src="https://avatars.githubusercontent.com/u/17324892?v=4&size=100" width="100px" height="100px" alt="erapade"/><br /><sub><b>erapade</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Aerapade" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/SergeantPup"><img src="https://avatars.githubusercontent.com/u/48838594?v=4&size=100" width="100px" height="100px" alt="SergeantPup"/><br /><sub><b>SergeantPup</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3ASergeantPup" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://victorl.in/"><img src="https://avatars.githubusercontent.com/u/13424970?v=4&size=100" width="100px" height="100px" alt="Victor Lin"/><br /><sub><b>Victor Lin</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Avictorlin" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://edmcman.github.io"><img src="https://avatars.githubusercontent.com/u/1017189?v=4&size=100" width="100px" height="100px" alt="Edward J. Schwartz"/><br /><sub><b>Edward J. Schwartz</b></sub></a><br /><a href="#ideas-edmcman" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://bartnagel.ca"><img src="https://avatars.githubusercontent.com/u/199635?v=4&size=100" width="100px" height="100px" alt="Bart Nagel"/><br /><sub><b>Bart Nagel</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Atremby" title="Bug reports">🐛</a></td>
    </tr>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/gpend"><img src="https://avatars.githubusercontent.com/u/2769832?v=4&size=100" width="100px" height="100px" alt="Greg Pendleton"/><br /><sub><b>Greg Pendleton</b></sub></a><br /><a href="#ideas-gpend" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/megabitus98"><img src="https://avatars.githubusercontent.com/u/8408927?v=4&size=100" width="100px" height="100px" alt="Nitu Bogdan"/><br /><sub><b>Nitu Bogdan</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=megabitus98" title="Code">💻</a> <a href="https://github.com/basnijholt/adaptive-lighting/issues?q=author%3Amegabitus98" title="Bug reports">🐛</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/tshow"><img src="https://avatars.githubusercontent.com/u/6439829?v=4&size=100" width="100px" height="100px" alt="tshow"/><br /><sub><b>tshow</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=tshow" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://monlex13.github.io/repofilm/"><img src="https://avatars.githubusercontent.com/u/136154954?v=4&size=100" width="100px" height="100px" alt="Monlex"/><br /><sub><b>Monlex</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=monlex13" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://arcnode.com.au"><img src="https://avatars.githubusercontent.com/u/72330925?v=4&size=100" width="100px" height="100px" alt="Oliver Maller"/><br /><sub><b>Oliver Maller</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=olliemaller" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/rolbr"><img src="https://avatars.githubusercontent.com/u/5709376?v=4&size=100" width="100px" height="100px" alt="Rolf Brocke"/><br /><sub><b>Rolf Brocke</b></sub></a><br /><a href="https://github.com/basnijholt/adaptive-lighting/commits?author=rolbr" title="Code">💻</a></td>
    </tr>
  </tbody>
  <tfoot>
    <tr>
      <td align="center" size="13px" colspan="7">
        <img src="https://raw.githubusercontent.com/all-contributors/all-contributors-cli/1b8533af435da9854653492b1327a23a4dbd0a10/assets/logo-small.svg">
          <a href="https://all-contributors.js.org/docs/en/bot/usage">Add your contributions</a>
        </img>
      </td>
    </tr>
  </tfoot>
</table>

<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->

<!-- ALL-CONTRIBUTORS-LIST:END -->
