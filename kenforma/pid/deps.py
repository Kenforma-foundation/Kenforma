"""Lazy imports for optional P&ID extras.

``networkx`` is required for graph checks (the ``kenforma[pid]`` extra).
Graphviz (the ``dot`` binary) and ``pydexpi`` are optional and skipped
with a clear message when absent.
"""

from __future__ import annotations

import shutil
from typing import Any

from kenforma.pid.errors import MissingExtraError

NETWORKX_HINT = (
    "kenforma.pid requires networkx for graph checks. "
    "Install with: pip install 'kenforma[pid]'"
)
YAML_HINT = (
    "kenforma.pid requires PyYAML to read tag/connection source files. "
    "Install with: pip install 'kenforma[pid]'"
)
FONTTOOLS_HINT = (
    "kenforma.pid requires fontTools for text metrics. "
    "Install with: pip install 'kenforma[pid]'"
)
PYDEXPI_SKIP = (
    "pyDEXPI is not installed; skipping DEXPI XML export. "
    "Install pydexpi to enable it."
)
GRAPHVIZ_SKIP = (
    "Graphviz 'dot' is not on PATH; using the deterministic fallback layout."
)


def require_networkx() -> Any:
    try:
        import networkx as nx
    except ImportError as exc:
        raise MissingExtraError(NETWORKX_HINT) from exc
    return nx


def require_yaml() -> Any:
    try:
        import yaml
    except ImportError as exc:
        raise MissingExtraError(YAML_HINT) from exc
    return yaml


def require_fonttools() -> Any:
    try:
        from fontTools.ttLib import TTFont
    except ImportError as exc:
        raise MissingExtraError(FONTTOOLS_HINT) from exc
    return TTFont


def graphviz_dot() -> str | None:
    """Path to the Graphviz ``dot`` binary, or None."""
    return shutil.which('dot')


def pydexpi_available() -> bool:
    try:
        import pydexpi  # noqa: F401
    except ImportError:
        return False
    return True
