"""Tests for links in README sections imported into the documentation site."""

import pytest
from homeassistant.components.adaptive_lighting.docs_gen import _transform_readme_links


@pytest.mark.parametrize(
    ("page", "asset_dir"),
    [
        ("", "assets"),
        ("index.md", "assets"),
        ("advanced/brightness-modes.md", "../assets"),
    ],
)
def test_transform_readme_asset_links(page, asset_dir):
    """Relink picture sources and Markdown images, leaving remote URLs intact."""
    content = """\
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/chart-dark.png" />
  <source srcset='docs/assets/graphs/chart-light.png 1x, docs/assets/chart@2x.png 2x' />
  <img alt="Chart" src="docs/assets/graphs/chart-light.png" />
</picture>

![Chart](docs/assets/graphs/chart-light.png "Example chart")
![Remote chart](https://example.org/docs/assets/chart.png)
<img src="https://example.org/docs/assets/chart.png" data-src="docs/assets/chart.png" />
"""
    expected = (
        content.replace('srcset="docs/assets/', f'srcset="{asset_dir}/')
        .replace("srcset='docs/assets/", f"srcset='{asset_dir}/")
        .replace(", docs/assets/", f", {asset_dir}/")
        .replace('src="docs/assets/graphs/', f'src="{asset_dir}/graphs/')
        .replace("](docs/assets/", f"]({asset_dir}/")
    )
    assert _transform_readme_links(content, page=page) == expected
