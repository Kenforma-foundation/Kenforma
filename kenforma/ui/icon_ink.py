"""
kenforma.ui.icon_ink
====================
Colours for a sketch menu icon and a dead ring wedge. No Qt.

A disabled icon stays readable: the ink on the disabled fill, and on
the menu surface, is at least 3:1. The dead northwest wedge is an
opaque step darker than the ring base: no icon, no border, and never
brighter than a normal slot.
"""

from __future__ import annotations


SURFACE = '#1e1e2e'
#: Catppuccin Mocha subtext0. Same hex as ``kenforma.ui.editor._SUBTEXT``.
SUBTEXT0 = '#a6adc8'
ENABLED_ICON_INK = '#cdd6f4'
#: Reduced, and still at least 3:1 on the surface and the disabled fill.
DISABLED_ICON_INK = '#7f849c'
DISABLED_FILL = '#1a1a28'
DISABLED_FILL_ALPHA = 238
#: Mantle. A step darker than :data:`SURFACE`, and not the disabled
#: fill. Opaque, so a translucent ring cannot composite it to grey.
DEAD_FILL = '#181825'
DEAD_FILL_ALPHA = 255


def _channel(text: str) -> tuple:
    raw = text.lstrip('#')
    return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))


def _linear(channel: int) -> float:
    value = channel / 255.0
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    """Relative luminance of an ``#rrggbb`` colour, from 0 to 1."""
    red, green, blue = _channel(color)
    return (0.2126 * _linear(red)
            + 0.7152 * _linear(green)
            + 0.0722 * _linear(blue))


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast of two ``#rrggbb`` colours."""
    light = luminance(foreground)
    dark = luminance(background)
    if light < dark:
        light, dark = dark, light
    return (light + 0.05) / (dark + 0.05)
