"""Build the same static site locally, on Read the Docs and in release archives."""

import sys
from pathlib import Path

from atm import __version__

sys.path.insert(0, str(Path(__file__).parent / "_ext"))

project = "Auto Torrent Manage"
author = "ATM contributors"
copyright = f"2026, {author}"
release = __version__
extensions = ["myst_parser", "sphinx_copybutton", "atm_docs"]
myst_enable_extensions = ["colon_fence"]
myst_heading_anchors = 3
exclude_patterns = ["_build", "_ext", "requirements.txt"]
html_theme = "furo"
html_title = f"ATM · {release}"
html_static_path = ["_static"]
html_css_files = ["atm.css"]
html_js_files = ["atm.js"]
html_favicon = "_static/mark.svg"
html_copy_source = False
html_show_sourcelink = False
html_theme_options = {
    "light_css_variables": {"color-brand-primary": "#00675f", "color-brand-content": "#00675f"},
    "dark_css_variables": {"color-brand-primary": "#63e2cb", "color-brand-content": "#63e2cb"},
    "footer_icons": [],
}
