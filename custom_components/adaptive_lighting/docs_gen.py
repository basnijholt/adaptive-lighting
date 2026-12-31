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
        "#adaptive_lightingget_configuration": "services.md#adaptive_lightingget_configuration",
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

    # HACS keeps the absolute <img> fallback when it drops the <picture> sources.
    raw_assets = "https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/"
    asset_prefix = rf"(?:docs/assets/|{re.escape(raw_assets)}(?=graphs/))"

    def rewrite_asset_attribute(match: re.Match[str]) -> str:
        attribute, quote, urls = match.groups()
        urls = re.sub(rf"(^|,\s*){asset_prefix}", rf"\g<1>{assets}/", urls)
        return f"{attribute}{quote}{urls}{quote}"

    return re.sub(
        r"""(\s(?:src|srcset)=)(["'])(.*?)\2""",
        rewrite_asset_attribute,
        re.sub(rf"\]\({asset_prefix}", f"]({assets}/", content),
    )


def make_graph_extension() -> object:
    """Resolve graph picture URLs that Zensical's Markdown pass cannot see."""
    from xml.etree.ElementTree import Element

    from markdown import Extension
    from markdown.postprocessors import Postprocessor

    class GraphLinks(Postprocessor):
        """Apply Zensical's page-relative asset resolver to raw graph HTML."""

        def run(self, text: str) -> str:
            resolver = self.md.treeprocessors["zrelpath"]

            def resolve_url(match: re.Match[str]) -> str:
                attribute, path = match.groups()
                image = Element("img", src=path)
                resolver.run(image)
                return f'{attribute}="{image.attrib["src"]}"'

            def resolve_picture(match: re.Match[str]) -> str:
                return re.sub(
                    r'\b(src|srcset)="((?:\.\./)*assets/graphs/[\w.-]+\.png)"',
                    resolve_url,
                    match[0],
                )

            return re.sub(
                r'<picture class="adaptive-graph">.*?</picture>',
                resolve_picture,
                text,
                flags=re.DOTALL,
            )

    class GraphExtension(Extension):
        """Register the graph link pass after Markdown restores raw HTML."""

        def extendMarkdown(self, md):  # noqa: N802 -- Python-Markdown's extension API
            md.postprocessors.register(GraphLinks(md), "adaptive-graph-links", 25)

    return GraphExtension()
