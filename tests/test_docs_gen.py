"""Tests for links in README sections imported into the documentation site."""

import pytest
from homeassistant.components.adaptive_lighting.docs_gen import (
    _transform_readme_links,
    make_graph_extension,
)

_RAW_GRAPHS = "https://raw.githubusercontent.com/basnijholt/adaptive-lighting/main/docs/assets/graphs/"


@pytest.mark.parametrize(
    ("page", "asset_dir"),
    [
        ("", "assets"),
        ("index.md", "assets"),
        ("advanced/brightness-modes.md", "../assets"),
    ],
)
def test_transform_readme_asset_links(page, asset_dir):
    """Relink the README pictures and Markdown images, but not unrelated remote URLs."""
    content = f"""\
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/chart-dark.png" />
  <source srcset='docs/assets/graphs/chart-light.png 1x, docs/assets/chart@2x.png 2x' />
  <img alt="Chart" src="{_RAW_GRAPHS}chart-light.png" />
</picture>

![Chart](docs/assets/graphs/chart-light.png "Example chart")
![Remote chart](https://example.org/docs/assets/chart.png)
<img src="docs/assets/graphs/other-chart.png" />
<img src="https://example.org/docs/assets/chart.png" data-src="docs/assets/chart.png" />
"""
    expected = (
        content.replace('srcset="docs/assets/', f'srcset="{asset_dir}/')
        .replace("srcset='docs/assets/", f"srcset='{asset_dir}/")
        .replace(", docs/assets/", f", {asset_dir}/")
        .replace('src="docs/assets/graphs/', f'src="{asset_dir}/graphs/')
        .replace(f'src="{_RAW_GRAPHS}', f'src="{asset_dir}/graphs/')
        .replace("](docs/assets/", f"]({asset_dir}/")
    )
    assert _transform_readme_links(content, page=page) == expected


def test_graph_extension_resolves_nested_page_assets():
    """Apply Zensical's real directory-URL resolver to raw picture markup."""
    links = pytest.importorskip("zensical.extensions.links")
    markdown = pytest.importorskip("markdown")
    md = markdown.Markdown(extensions=[make_graph_extension()])
    page = "advanced/brightness-modes.md"
    links.LinksExtension(
        path=page,
        use_directory_urls=True,
    ).extendMarkdown(md)

    readme = f"""\
<picture class="adaptive-graph">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/graphs/chart-dark.png" />
  <img alt="Chart" src="{_RAW_GRAPHS}chart-light.png" />
</picture>

<img alt="Unrelated raw HTML" src="../assets/graphs/unrelated.png" />
"""
    html = md.convert(_transform_readme_links(readme, page=page))

    assert 'srcset="../../assets/graphs/chart-dark.png"' in html
    assert 'src="../../assets/graphs/chart-light.png"' in html
    assert 'src="../assets/graphs/unrelated.png"' in html
