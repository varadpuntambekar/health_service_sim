"""Sphinx configuration for the NumPy-style class docstrings."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

project = "health_service_sim"
author = "Varad Puntambekar"
copyright = "2026, Varad Puntambekar"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
]
autoclass_content = "class"
autodoc_member_order = "bysource"
napoleon_google_docstring = False
napoleon_numpy_docstring = True
napoleon_include_init_with_doc = False
exclude_patterns = ["_build"]
html_theme = "pydata_sphinx_theme"
html_theme_options = {
    "github_url": "https://github.com/varadpuntambekar/health_service_sim",
    "navbar_align": "left",
    "show_toc_level": 2,
}
intersphinx_mapping = {"python": ("https://docs.python.org/3", None)}
