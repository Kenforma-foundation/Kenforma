"""Live-font sizing for the viewport authoring-mode chip.

No public API. Viewport paints the chip; this module only turns
stylesheet box constants plus ``QFontMetrics`` into a minimum width.
"""

from __future__ import annotations

from kenforma.ui.mate_chrome import mode_chip_labels, mode_chip_min_width


def _label_paint_width(metrics, label: str) -> int:
    """Glyph box can be 1 px wider than ``horizontalAdvance`` (DRAWING)."""
    return max(
        int(metrics.horizontalAdvance(label)),
        int(metrics.boundingRect(label).width()),
    )


def size_mode_chip(chip) -> None:
    """Set ``chip`` minimum width from live fontMetrics of every label.

    Call after the stylesheet is applied so the metrics match the
    painted 11px bold mono (or whatever fallback Qt resolved).
    Uses the larger of advance and the tight glyph box so DRAWING
    cannot jump the chip 1 px when its bearings overhang the advance.
    """
    chip.ensurePolished()
    metrics = chip.fontMetrics()
    widest = max(_label_paint_width(metrics, label) for label in mode_chip_labels())
    chip.setMinimumWidth(mode_chip_min_width(widest))
