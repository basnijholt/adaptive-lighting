---
icon: lucide/rocket
---

# Getting Started

This guide will help you install and configure Adaptive Lighting for the first time.

## Prerequisites

- [Home Assistant](https://www.home-assistant.io/) 2026.1.0 or newer
- [HACS](https://hacs.xyz/) (Home Assistant Community Store) installed

## Installation

### Via HACS (Recommended)

1. Open HACS in your Home Assistant instance
2. Click on **Integrations**
3. Click the **+ Explore & Download Repositories** button
4. Search for "Adaptive Lighting"
5. Click **Download**
6. Restart Home Assistant

Or use this button to open HACS directly:

[![Open your Home Assistant instance and open the Adaptive Lighting integration inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=basnijholt&repository=adaptive-lighting&category=integration)

### Manual Installation

1. Download the latest release from [GitHub](https://github.com/basnijholt/adaptive-lighting/releases)
2. Extract the `adaptive_lighting` folder to your `config/custom_components/` directory
3. Restart Home Assistant

## Configuration

Choose one of two configuration methods:

=== "Via UI"

    1. Go to **Settings** → **Devices & Services**
    2. Click **+ Add Integration**
    3. Search for "Adaptive Lighting"
    4. Follow the setup wizard to name your Adaptive Lighting instance
    5. Find Adaptive Lighting and click **Configure**
    6. Select your lights and adjust the settings

    No `adaptive_lighting:` entry is needed in `configuration.yaml`.

=== "Via YAML"

    Instances configured through YAML must be edited in YAML.

    ```yaml
    adaptive_lighting:
      - name: "Living Room"
        lights:
          - light.living_room_ceiling
          - light.living_room_lamp
        min_brightness: 20
        max_brightness: 100
        min_color_temp: 2200
        max_color_temp: 5500
    ```

    Restart Home Assistant after changing the YAML configuration.

For either setup, open your profile's device in **Settings** → **Devices & Services**. Turn off **Adapt Brightness** for color-only adaptation, or turn off **Adapt Color** for brightness-only adaptation. The profile stops adjusting and ignores manual changes to the disabled attribute. The limits in the configuration only set the range when adaptation is on.

## Basic YAML Configuration Example

Here's a simple configuration to get you started:

```yaml
adaptive_lighting:
  - name: "Main Lights"
    lights:
      - light.living_room
      - light.bedroom
      - light.kitchen
    transition: 30
    min_brightness: 10
    max_brightness: 100
    min_color_temp: 2000
    max_color_temp: 5500
```

## Verifying Installation

A new profile named `Main Lights` typically creates these switches in Home Assistant:

- `switch.adaptive_lighting_main_lights`
- `switch.adaptive_lighting_main_lights_sleep_mode`
- `switch.adaptive_lighting_main_lights_adapt_brightness`
- `switch.adaptive_lighting_main_lights_adapt_color`

Older profiles may use different entity IDs. Turn on your profile’s main Adaptive Lighting switch, then turn on one of its lights to see it adapt.

## Next Steps

- [Configuration Reference](configuration.md) - Explore all available options
- [Services](services.md) - Learn about service calls for automations
- [Automation Examples](automation-examples.md) - See real-world automation recipes
- [Troubleshooting](troubleshooting.md) - Common issues and solutions
