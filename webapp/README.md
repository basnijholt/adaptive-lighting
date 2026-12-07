# Adaptive Lighting Simulator

A static preview of Adaptive Lighting's brightness, color, and intensity calculations. No frontend install or build is required.

From the repository root:

```sh
python3 -m http.server -d webapp 8000
```

Open [localhost:8000](http://localhost:8000/). Scrub the timeline or any chart to inspect the same point in the day. The simulator uses a repeating 24-hour schedule with fixed times, not local astronomy or daylight saving time. In Color Temp sleep mode the preview shows the Kelvin target a color-temperature-capable bulb receives.

The YAML export covers the simulator's configuration options. Add your own light entities. Sleep Mode and Intensity are entity settings in Home Assistant, not YAML keys; the export dialog calls out any changes to them separately.

## Verify math parity and YAML export

With [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer installed, run from the repository root:

```sh
uv run --group docs python scripts/verify_webapp_parity.py
```

The verifier compares fixed-clock scenarios against the integration’s Python code and validates the simulator’s YAML exports with Home Assistant’s configuration schema. The docs workflow checks parity and copies only runtime files into `site/simulator/`.
