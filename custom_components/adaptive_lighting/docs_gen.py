"""Documentation generation utilities for Adaptive Lighting.

Provides functions to transform content for the documentation site.
Used by markdown-code-runner to generate documentation pages from README content.
"""

from __future__ import annotations

import posixpath
import re


def _transform_readme_links(content: str, *, page: str = "") -> str:
    """Relink README anchors and assets relative to a docs page."""
    link_map = {
        "#bulb-features": "index.md#features",
        "#rocket-installation--quick-start": "getting-started.md#installation",
        "#bar_chart-how-it-works-graphs-formulas--custom-ramps": "advanced/brightness-modes.md#graphs",
        "#sunny-sun-position": "advanced/brightness-modes.md#sun-position",
        "#thermometer-color-temperature": "advanced/brightness-modes.md#color-temperature",
        "#high_brightness-brightness": "advanced/brightness-modes.md#brightness",
        "#while-using-transition_until_sleep-true": "advanced/brightness-modes.md#while-using-transition_until_sleep-true",
        "#triangular_ruler-brightness--color-temperature-formulas": "advanced/brightness-modes.md#brightness-color-temperature-formulas",
        "#chart_with_upwards_trend-custom-ramps-brightness_mode--color_temp_mode": "advanced/brightness-modes.md#custom-ramps",
        "#control_knobs-core-concepts": "advanced/manual-control.md",
        "#control_knobs-regain-manual-control": "advanced/manual-control.md",
        "#level_slider-intensity": "advanced/intensity.md",
        "#gear-configuration": "configuration.md",
        "#memo-options": "configuration.md#all-options",
        "#full-yaml-configuration-example": "configuration.md#full-configuration-example",
        "#hammer_and_wrench-services": "services.md",
        "#adaptive_lightingapply": "services.md#adaptive_lightingapply",
        "#adaptive_lightingset_manual_control": "services.md#adaptive_lightingset_manual_control",
        "#adaptive_lightingchange_switch_settings": "services.md#adaptive_lightingchange_switch_settings",
        "#robot-automation-examples": "automation-examples.md",
        "#sos-troubleshooting": "troubleshooting.md",
        "#exclamation-common-problems--solutions": "troubleshooting.md#common-problems-solutions",
        "#eyes-see-also--credits": "see-also.md",
        "#tutorials--articles": "see-also.md#tutorials-articles",
        "#globe_with_meridians-translating-adaptive-lighting": "see-also.md#translation",
    }

    for anchor, target in link_map.items():
        if f"]({anchor})" not in content:
            continue
        path, separator, fragment = target.partition("#")
        relative_path = (
            ""
            if path == page and fragment
            else posixpath.relpath(path, posixpath.dirname(page))
        )
        content = content.replace(
            f"]({anchor})",
            f"]({relative_path}{separator}{fragment})",
        )

    assets = posixpath.relpath("assets", posixpath.dirname(page))

    def rewrite_asset_attribute(match: re.Match[str]) -> str:
        attribute, quote, urls = match.groups()
        urls = re.sub(r"(^|,\s*)docs/assets/", rf"\g<1>{assets}/", urls)
        return f"{attribute}{quote}{urls}{quote}"

    return re.sub(
        r"""(\s(?:src|srcset)=)(["'])(.*?)\2""",
        rewrite_asset_attribute,
        content.replace("](docs/assets/", f"]({assets}/"),
    )
