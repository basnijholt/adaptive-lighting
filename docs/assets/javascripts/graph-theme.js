/* Follow the site's palette switch as well as the system preference.
 * The shared <picture> markup works without this script (and on GitHub). */
function syncGraphTheme() {
  const dark = document.body.dataset.mdColorScheme === "slate";
  for (const source of document.querySelectorAll('.adaptive-graph source[srcset$="-dark.png"]')) {
    source.media = dark ? "all" : "not all";
  }
}

new MutationObserver(syncGraphTheme).observe(document.body, {
  attributes: true,
  attributeFilter: ["data-md-color-scheme"],
});

// Zensical's instant navigation replaces page content without reloading scripts.
document$.subscribe(syncGraphTheme);
