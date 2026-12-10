"""
kenforma.ui.emphasis
====================
User-configurable selection, highlight, and part tints.

The GPU widget already accepts overrides
(:meth:`KenformaGLViewport.set_emphasis_colors`). This is the settings
half: decision 3c shipped selection + highlight (#471); the leftover
``selected_part`` GPU slot lives in the same QSettings store and is
applied when the GL widget is built. Multi-face / multi-part stay
derived from those two plus the part tint — not a fourth picker.

Defaults are today's look. Missing keys are a no-op, so an existing
install that has never been asked keeps the cyan that shipped.
"""

from __future__ import annotations

from typing import Optional


#: QSettings keys. Camel-case, like ``namedFacesVisible``.
SELECTION_TINT_KEY = 'emphasisSelectedFace'
HIGHLIGHT_TINT_KEY = 'emphasisHoverFace'
PART_TINT_KEY = 'emphasisSelectedPart'

#: The three names ``set_emphasis_colors`` takes. Decision 3c shipped
#: selection + highlight (#471); ``selected_part`` was the leftover
#: GPU slot this seat exposes the same way. Multi-face / multi-part
#: stay derived — not a fourth picker.
SELECTION_TINT = 'selected_face'
HIGHLIGHT_TINT = 'hover_face'
PART_TINT = 'selected_part'

EMPHASIS_KEYS = {
    SELECTION_TINT: SELECTION_TINT_KEY,
    HIGHLIGHT_TINT: HIGHLIGHT_TINT_KEY,
    PART_TINT: PART_TINT_KEY,
}

def _theme_emphasis_rgb() -> dict:
    """Selection / hover / part defaults from the live theme table."""
    from kenforma.ui.theme import emphasis_rgb
    mapped = emphasis_rgb()
    return {
        SELECTION_TINT: mapped['selected_face'],
        HIGHLIGHT_TINT: mapped['hover_face'],
        PART_TINT: mapped['selected_part'],
    }


#: Live theme defaults. ``set_current_theme`` refreshes this dict in
#: place so importers keep the same object.
DEFAULT_EMPHASIS_RGB = _theme_emphasis_rgb()

#: How many instance indices the shader's multi-tint list can hold.
#: Status still reports the real count; extras stay selected, they just
#: keep the un-tinted material. 32 is the smallest useful CAD box.
MAX_MULTI_SELECTED = 32

#: Mix of the user's selection tint and the part tint that makes a
#: multi-selection read as "also selected" rather than as the one
#: primary, and rather than as hover (which is a stored highlight tint).
_MULTI_FACE_SEL = 0.62
_MULTI_FACE_PART = 0.20
_MULTI_PART_SEL = 0.35
_MULTI_PART_PART = 0.50


def multi_emphasis_rgb(selected_face, selected_part=None) -> dict:
    """Softer sibling of the selection tint, for a multi-selection.

    Decision 3c named selection and highlight. A box that grabbed
    many instances should not invent a fourth picker, and it should
    not reuse hover: hover is pre-selection of one face. Same hue
    family as the user's selection colour, pulled toward the part
    tint so every listed instance reads as selected-together.

    ``selected_part`` defaults to a dimmed selection colour when the
    caller has no part tint. The stored part tint is a third setting,
    not a derived multi colour.
    """
    face = tuple(float(c) for c in selected_face)
    if selected_part is None:
        part = tuple(0.5 * c for c in face)
    else:
        part = tuple(float(c) for c in selected_part)
    return {
        'multi_face': tuple(
            _MULTI_FACE_SEL * f + _MULTI_FACE_PART * p
            for f, p in zip(face, part)),
        'multi_part': tuple(
            _MULTI_PART_SEL * f + _MULTI_PART_PART * p
            for f, p in zip(face, part)),
    }


def parse_rgb(value) -> Optional[tuple]:
    """Accept ``#rrggbb``, ``r,g,b`` floats in 0..1, or a 3-seq.

    None when the value cannot be a colour — a corrupt settings key
    must not take the shader down with it.
    """
    if value is None:
        return None
    if isinstance(value, (tuple, list)) and len(value) == 3:
        try:
            rgb = tuple(float(c) for c in value)
        except (TypeError, ValueError):
            return None
        if all(0.0 <= c <= 1.0 for c in rgb):
            return rgb
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.startswith('#'):
        hex_part = text[1:]
        if len(hex_part) != 6:
            return None
        try:
            return tuple(int(hex_part[i:i + 2], 16) / 255.0
                         for i in (0, 2, 4))
        except ValueError:
            return None
    parts = [p.strip() for p in text.split(',')]
    if len(parts) != 3:
        return None
    try:
        rgb = tuple(float(p) for p in parts)
    except ValueError:
        return None
    if all(0.0 <= c <= 1.0 for c in rgb):
        return rgb
    return None


def format_rgb(rgb) -> str:
    """Store as ``r,g,b`` floats so a default write-back is exact."""
    return ','.join(f'{float(c):.8g}' for c in rgb)


def emphasis_rgb(settings, name: str):
    """The tint in effect for ``name``, or today's default.

    A missing or unreadable key is the default, not an error: the
    first launch has no keys, and a hand-edited ini should not blank
    the viewport.
    """
    default = DEFAULT_EMPHASIS_RGB[name]
    if settings is None:
        return default
    raw = settings.value(EMPHASIS_KEYS[name], None)
    parsed = parse_rgb(raw)
    return parsed if parsed is not None else default


def load_emphasis_overrides(settings) -> dict:
    """Only the tints that are actually stored and readable.

    Missing keys stay out so ``set_emphasis_colors`` leaves them at
    the widget default. Multi-face / multi-part stay derived and
    never land in this store.
    """
    if settings is None:
        return {}
    found = {}
    for name, key in EMPHASIS_KEYS.items():
        parsed = parse_rgb(settings.value(key, None))
        if parsed is not None:
            found[name] = parsed
    return found


def store_emphasis_color(settings, name: str, rgb) -> None:
    """Write one tint. ``name`` is a key of ``EMPHASIS_KEYS``."""
    if name not in EMPHASIS_KEYS:
        raise ValueError(
            f'unknown emphasis tint {name!r}; expected one of '
            f'{sorted(EMPHASIS_KEYS)}')
    parsed = parse_rgb(rgb)
    if parsed is None:
        raise ValueError(f'{name} needs an rgb triple in 0..1, got {rgb!r}')
    settings.setValue(EMPHASIS_KEYS[name], format_rgb(parsed))


def rgb_to_qcolor(rgb):
    """A ``QColor`` for a picker, from an 0..1 triple."""
    from PyQt6.QtGui import QColor
    return QColor(*[max(0, min(255, round(c * 255))) for c in rgb])


def qcolor_to_rgb(color) -> tuple:
    """An 0..1 triple from a ``QColor``."""
    return (color.red() / 255.0, color.green() / 255.0, color.blue() / 255.0)


def apply_emphasis_settings(gl, settings) -> dict:
    """Push stored tints onto a widget that has ``set_emphasis_colors``.

    ``settings`` is the same QSettings the rest of the UI uses; None
    applies nothing, so a viewport with no window above it keeps
    today's look rather than opening the machine store. Returns the
    overrides that were applied.
    """
    overrides = load_emphasis_overrides(settings)
    setter = getattr(gl, 'set_emphasis_colors', None)
    if overrides and callable(setter):
        setter(**overrides)
    return overrides
