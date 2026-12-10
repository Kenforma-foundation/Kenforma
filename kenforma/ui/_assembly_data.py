"""
kenforma.ui._assembly_data
==========================
Pure data helpers for assembly display — no Qt dependency.
Importable in test environments without PyQt6 installed.
"""

from __future__ import annotations
import numpy as np

from kenforma.constants import METER_TO_INCH

# ── Catppuccin Mocha colors ───────────────────────────────────────────────────
_BG       = '#11111b'
_SURFACE  = '#1e1e2e'
_MANTLE   = '#181825'
_OVERLAY  = '#313244'
_TEXT     = '#cdd6f4'
_SUBTEXT  = '#6c7086'
_GREEN    = '#a6e3a1'
_YELLOW   = '#f9e2af'
_RED      = '#f38ba8'
_PEACH    = '#fab387'
_BLUE     = '#89b4fa'
_MAUVE    = '#cba6f7'
_TEAL     = '#94e2d5'


def residual_color(residual: float) -> str:
    """Color code a mate residual: green=satisfied, yellow=close, red=violated."""
    abs_r = abs(residual)
    if abs_r < 1e-6:  return _GREEN
    if abs_r < 1e-3:  return _YELLOW
    return _RED


def residual_icon(residual: float) -> str:
    abs_r = abs(residual)
    if abs_r < 1e-6:  return '✓'
    if abs_r < 1e-3:  return '~'
    return '✗'


def fmt_translation(t: 'np.ndarray', scale: float = METER_TO_INCH) -> str:
    """Format a 3-vector translation. Default scale converts SI metres → inches."""
    x, y, z = t * scale
    return f't=[{x:.3g}, {y:.3g}, {z:.3g}] in'
