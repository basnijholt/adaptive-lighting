# Ambient Light Control

A bright window can make the far side of a room look dark even when a lux
sensor on the table gives the same reading as before. In another room,
daylight may be enough to read by. Ambient Light Control (ALC) lets you choose
how each [Adaptive Lighting profile](README.md#gear-configuration) responds.

ALC uses the sun's position, optional window directions and local weather
reports. It follows the settings you choose. It does not measure indoor
illuminance or learn your preferences from manual adjustments. Existing
profiles keep their usual behavior until you configure daylight compensation.

## Try a sunny afternoon without changing your lights

In **Developer Tools → Actions**, select `adaptive_lighting.simulate`. Choose
the main switch for your room, a clear summer day and the **Balanced** preset
for comparison. In YAML mode, replace the switch ID below with your own.

```yaml
action: adaptive_lighting.simulate
data:
  entity_id: switch.adaptive_lighting_living_room
  season: summer
  weather: clear
  compare_preset: balanced
  sleep: false
```

Each entry in `samples` shows the time, solar position and two sets of
results. Compare `profile` with `comparison` around noon. In the comparison,
`day_brightness_pct` is the daytime target. The value in `brightness_pct`
also accounts for the daily curve, intensity and whether the adjustment
applies to the profile. Run the example again with `compare_preset: daylight`.
As estimated daylight increases, Balanced raises the daytime target to
soften the contrast with bright windows. Daylight lowers it to make use of
the available light.

The simulator leaves your settings, lights and live filters unchanged.
It starts with fresh filters at local midnight and holds the selected
weather constant all day. It cannot predict automations or manual changes.

- Choose `date` or `season`, or omit both for today. Set `step_minutes` to
  15, 30, 60 (default) or 120.
- Choose `clear`, `overcast`, `rain` or `fog` for a fixed sky. Use `current`
  for a snapshot of each profile's weather source. No forecast is requested.
- Use `compare_entity_id` instead of `compare_preset` to try a second profile.
  You can override `daylight_facades` in Windows or Virtual mode and
  `ambient_lux_reference` in Virtual mode for the comparison alone.

## Set up a profile

Open the profile's options or edit its entry in `configuration.yaml`. Choose
one of five editable presets with `ambient_preset`, or keep `custom` and
configure a mode yourself. Set `weather_entity` to a Home Assistant weather
entity to include current conditions.

| Preset | Daytime brightness before profile limits |
| --- | --- |
| `balanced` | Starts at 80%, adds up to 20 percentage points for daylight and subtracts up to 10 at dusk. |
| `daylight` | Starts at 90% and subtracts up to 20 points as daylight increases. |
| `strong_sun` | Starts at 90%, adds up to 10 points for daylight and subtracts up to 20 at dusk. |
| `weather` | Starts at 90% and adds up to 5 points each for cloud cover, fog and precipitation. |
| `rhythm` | Interpolates between 80% at 08:00, 90% at 13:00 and 70% at 18:00 local time. |

Balanced and Strong sun also request cooler white in fog and warmer white
at dusk. The other presets leave color unchanged. Each named preset selects
Virtual mode and resets the weights and tuning. It keeps your lights, window
directions, weather source, schedule and profile limits. Explicit YAML or
action settings override preset values, including zero.

To try temporary changes with `adaptive_lighting.change_switch_settings`,
omit the preset after selecting it once so that later adjustments keep
your tuning. Reloading the profile restores its saved settings.

## Choose a mode

| `daylight_mode` | Use it when you want to… | Weather source |
| --- | --- | --- |
| `simple` (default) | Dim in strong daylight. With `daylight_reduction: 30`, a 90% target can drop to 63% under clear skies at a solar elevation of 45° or higher. | Required |
| `windows` | Scale daytime brightness by the estimated need for artificial light, taking window direction into account. | Required |
| `ambient` | Set independent brightness and color temperature responses to sunlight, weather and time of day. | Optional |
| `virtual` | Add an estimate of available daylight to the Ambient controls. | Optional |

In Windows, Ambient and Virtual modes, set `daylight_apply_to_profile: false`
to preview the calculation in the main switch's attributes. The regular
lighting schedule continues. With compensation applied, profile limits
constrain the daytime targets. Sleep mode keeps its own settings. If another
automation uses the preview to adjust brightness, apply the correction only
once.

## Tune the response

### Window directions

In Windows and Virtual modes, enter `daylight_facades` as a comma-separated
list of `bearing:weight:half-width` entries. Bearings run clockwise from north.
For example, `135:1:80,270:0.6:70` gives a southeast window more influence
than a west window. The model counts direct sun within 80° on either side
of the southeast window's bearing. Windows mode also has sliders for north,
east, south and west. Leave the list empty and those sliders unset to
ignore orientation.

Windows mode publishes `daylight_raw_factor` and `daylight_factor`. A higher
factor calls for more artificial light. Use `daylight_min_factor` and
`daylight_max_factor` to bound the adjustment. The response settings
`daylight_response_up` and `daylight_response_down` control how much of the
gap to close each time the raw factor changes.

### Virtual daylight

The main switch shows `ambient_estimated_lux`, an estimate of outdoor
illuminance based on solar elevation and weather. Virtual mode uses selected
clear-sky values from [IALA G1038, table 3](https://www.iala.int/product/g1038/?download=true#page=7).
Window orientation affects the direct share of daylight. Diffuse light
reaches all orientations. The resulting `ambient_light_factor` ranges
from 0 to 1, with higher values indicating more daylight.

- Raise `ambient_lux_reference` if the room reaches full effect too early.
  At the default 10,000 lx, a window-adjusted estimate of 5,000 lx gives
  a factor of 0.5 before filtering.
- Increase `ambient_lux_smoothing` to soften sudden changes. With the
  presets' 300-second setting, the factor moves about 63% of the way to
  a sustained new value in five minutes.
- Set `ambient_lux_hysteresis` to 2 to ignore changes smaller than 0.02
  in the factor, except at the endpoints.

### Brightness and color temperature

Ambient and Virtual modes give each input a weight from −1 to +1 for each
output. Zero ignores the input. Positive weights give brighter or cooler
light. Negative weights give dimmer or warmer light. Each channel limits
the total adjustment to its configured range.

| Output | Starting point | Maximum change in either direction |
| --- | --- | --- |
| Brightness | `ambient_base_brightness` (0 uses `max_brightness`) | `ambient_range` in percentage points |
| Color temperature | `ambient_base_color_temp` (empty uses `max_color_temp`) | `ambient_color_range` in kelvin |

For example, in Virtual mode a base of 80%, a range of 20 and
`ambient_lux_weight: 0.5` give 85% at a light factor of 0.5 and 90% at
full daylight, with other weights at zero. Leave room below the profile
maximum for increases. Use `ambient_color_lux_weight` to control the white
point separately. This requires **Adapt Color** and a light that supports
color or color temperature.

## Check the result

Run `adaptive_lighting.explain` with the main switch as `entity_id`. The
response shows the calculated `current_target` and `weather_status` without
sending light commands. In Ambient and Virtual modes, inspect each channel's
`contributions`, `day_target` and `applied_to_curve` to see which inputs
changed the result and whether the profile uses it.

After three hours without a report from Home Assistant, weather data becomes
stale. A repeated report with identical values counts as a new report.
Missing, stale or unavailable weather triggers the following behavior.

| Mode | Behavior without current weather |
| --- | --- |
| Simple | Holds the last adjustment for 15 minutes, then returns to ordinary adaptation over 10 minutes. |
| Windows | Keeps the last valid factor or uses `daylight_fallback_factor` within the configured limits. |
| Ambient | Drops weather contributions and retains independent solar and clock inputs. |
| Virtual | Assumes a clear sky for the daylight estimate. Missing solar elevation also removes the lux contribution. |
