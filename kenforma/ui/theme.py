"""
kenforma.ui.theme
=================
Andrew-approved theme table (#3366 chunk 1). Palette A (``Futuristic
Blue``) is the default; Palette B (``Ubuntu Purple``) is View-menu
selectable and persisted in QSettings (``uiPalette``).

``dimension_driving`` and ``dimension_driven`` are first-class roles
for #3360 / #3421. Driving ink is main's near-white (Andrew #3477):
steel #6B849C / mauve #9A88A0 read dim at 1×. Driven is opaque sage.
Palette B ``accent`` (#E95420) is fills and focus rings only, never
small text.
Luminance: https://www.w3.org/TR/WCAG22/#dfn-relative-luminance
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)
_THEME_SYNC_ERRORS = (ImportError, AttributeError, TypeError, ValueError, RuntimeError, KeyError, OSError)

from dataclasses import dataclass, fields
from typing import Iterable, Optional

THEME_SETTING = 'uiPalette'

#: Viewport / sketch / section outline weight (#3366). 1 px AA lines
#: lose about half their contrast; keep model and sketch edges at ≥2.
EDGE_STROKE_PX = 2.0

PALETTE_A_NAME = 'futuristic_blue'
PALETTE_B_NAME = 'ubuntu_purple'
PALETTE_A_LABEL = 'Futuristic Blue'
PALETTE_B_LABEL = 'Ubuntu Purple'

# Roles whose contrast is tested against both gradient ends at ≥3:1.
_CONTRAST_3_ROLES = (
    'edges', 'hover', 'selection', 'sketch_fully_defined',
    'sketch_under_defined', 'construction', 'dimension_driving',
    'dimension_driven', 'error',
)

# Edit Sketch plate: a dark sheet, not the same blue as the strokes.
# Composited over the face / gradient; pin contrast against that mix.
SKETCH_PLANE_TINT_ROLE = 'panels'
SKETCH_PLANE_TINT_ALPHA = 140
# Other-sketch ink. Alpha 90 was 1.97:1 on both palettes; 140 is ≥2.5:1.
INACTIVE_SKETCH_ALPHA = 140


@dataclass(frozen=True)
class Theme:
    """One named palette. Every field except ``name`` / ``label`` is ``#RRGGBB``."""

    name: str
    label: str
    gradient_top: str
    gradient_bottom: str
    grid_minor: str
    grid_major: str
    edges: str
    edges_shaded: str
    faces: str
    hover: str
    selection: str
    sketch_fully_defined: str
    sketch_under_defined: str
    construction: str
    dimension_driving: str
    dimension_driven: str
    error: str
    # Amber for a note that warns but does not refuse (OK stays on).
    # At least 4.5:1 on the dialog window and the panels in both palettes.
    warning: str
    panels: str
    panel_text: str
    panel_text_secondary: str
    accent: str

    def hex(self, role: str) -> str:
        """``#RRGGBB`` for ``role``. ``AttributeError`` on an unknown name."""
        value = getattr(self, role)
        if not isinstance(value, str) or not value.startswith('#'):
            raise AttributeError(role)
        return value

    def rgb8(self, role: str) -> tuple[int, int, int]:
        return _rgb8(self.hex(role))

    def rgb01(self, role: str) -> tuple[float, float, float]:
        return tuple(c / 255.0 for c in self.rgb8(role))

    def rgba8(self, role: str, alpha: int = 255) -> tuple[int, int, int, int]:
        r, g, b = self.rgb8(role)
        return (r, g, b, int(alpha))

    @property
    def clear_rgba(self) -> tuple[float, float, float, float]:
        """``glClearColor`` tuple: gradient bottom, opaque."""
        r, g, b = self.rgb01('gradient_bottom')
        return (r, g, b, 1.0)

    def colour_roles(self) -> tuple[str, ...]:
        return tuple(
            f.name for f in fields(self) if f.name not in ('name', 'label'))


PALETTE_A = Theme(
    name=PALETTE_A_NAME,
    label=PALETTE_A_LABEL,
    gradient_top='#13233F',
    gradient_bottom='#081022',
    grid_minor='#1A2C4A',
    grid_major='#52719C',
    edges='#D7E3F2',
    edges_shaded='#0A1222',
    faces='#5E7898',
    hover='#7DF2FF',
    selection='#FFD24D',
    sketch_fully_defined='#F4F8FC',
    sketch_under_defined='#82C4FF',
    construction='#AE8B47',
    # Driving is main's white (Andrew #3477): at least #FFFFFF contrast
    # on both gradient ends. 11 px glyphs still take the edges_shaded
    # halo so a 1× stroke stays crisp. Driven is opaque sage.
    dimension_driving='#FFFFFF',
    dimension_driven='#8FA078',
    error='#FF8FAE',
    warning='#F2B84B',
    panels='#0E1A30',
    panel_text='#E8F0FA',
    panel_text_secondary='#C3D0E2',
    accent='#3FA9FF',
)

PALETTE_B = Theme(
    name=PALETTE_B_NAME,
    label=PALETTE_B_LABEL,
    gradient_top='#38102F',
    gradient_bottom='#2C001E',
    grid_minor='#45193C',
    grid_major='#8C5C82',
    edges='#F5ECF2',
    edges_shaded='#1E0014',
    faces='#806C8A',
    hover='#8AF4FF',
    selection='#FFDA66',
    sketch_fully_defined='#FFFFFF',
    sketch_under_defined='#96D2FF',
    construction='#D74BF2',
    # Driving matches main's white on Palette B too (Andrew #3477).
    # Driven is opaque sage.
    dimension_driving='#FFFFFF',
    dimension_driven='#94A884',
    error='#FF8FA8',
    warning='#FFB648',
    panels='#300A24',
    panel_text='#FFFFFF',
    panel_text_secondary='#E0CDDA',
    accent='#E95420',
)

THEMES: dict[str, Theme] = {
    PALETTE_A_NAME: PALETTE_A,
    PALETTE_B_NAME: PALETTE_B,
    'a': PALETTE_A,
    'b': PALETTE_B,
    PALETTE_A_LABEL.lower(): PALETTE_A,
    PALETTE_B_LABEL.lower(): PALETTE_B,
}

_CURRENT = PALETTE_A


def current_theme() -> Theme:
    """The palette in effect. Palette A until :func:`set_current_theme`."""
    return _CURRENT


def resolve_theme(name) -> Theme:
    """Map a stored name / label onto a palette. Unknown is Palette A."""
    if isinstance(name, Theme):
        return THEMES.get(name.name, PALETTE_A)
    key = str(name or '').strip().lower().replace(' ', '_')
    return THEMES.get(key, PALETTE_A)


def set_current_theme(name, settings=None) -> Theme:
    """Select a palette, persist it, and repaint.

    ``settings`` is the QSettings the rest of the UI uses. None skips
    the write so a test can switch palettes without opening the
    machine store. The stylesheet and module colour aliases refresh
    either way.
    """
    global _CURRENT
    theme = resolve_theme(name)
    changed = _CURRENT is not theme
    _CURRENT = theme
    if settings is not None:
        setter = getattr(settings, 'setValue', None)
        if callable(setter):
            setter(THEME_SETTING, theme.name)
            sync = getattr(settings, 'sync', None)
            if callable(sync):
                try:
                    sync()
                except _THEME_SYNC_ERRORS as exc:
                    logger.debug('theme sync skipped: %s', exc)
    # Same palette: persist only. Re-styling every QWidget (and
    # update() on every GL viewport) on MainWindow construction is
    # what pushed the display tier past 10 minutes when QSettings
    # already held uiPalette.
    if changed:
        _refresh_aliases(theme)
        _repaint_application(theme)
    return theme


def apply_stored_theme(settings) -> Theme:
    """Read ``uiPalette`` and make it current. Missing key is Palette A."""
    raw = None
    if settings is not None:
        getter = getattr(settings, 'value', None)
        if callable(getter):
            raw = getter(THEME_SETTING, PALETTE_A_NAME)
    return set_current_theme(raw if raw is not None else PALETTE_A_NAME,
                             settings=None)


def emphasis_rgb(theme: Optional[Theme] = None) -> dict:
    """GPU emphasis defaults: selection, hover, part (= faces)."""
    t = theme or current_theme()
    return {
        'selected_face': t.rgb01('selection'),
        'hover_face': t.rgb01('hover'),
        'selected_part': t.rgb01('faces'),
    }


def chrome_tokens(theme: Optional[Theme] = None) -> dict:
    """Named QSS colours for viewport chrome and the box-filter bar.

    Header, tabs, empty state, HUD, camera buttons, SOLID chip, and
    ``BoxSelectFilterBar`` read these on ``apply_theme``. Switching
    palettes rebuilds the stylesheets from this table.
    """
    t = theme or current_theme()
    return {
        'window': t.gradient_bottom,
        'surface': t.panels,
        'line': t.grid_minor,
        'text': t.panel_text,
        'secondary': t.panel_text_secondary,
        'muted': mix_hex(t.panel_text_secondary, t.panels, 0.45),
        'empty': mix_hex(t.panel_text_secondary, t.panels, 0.55),
        'accent': t.accent,
        'hover_bg': mix_hex(t.panels, t.grid_major, 0.40),
        'hover_fg': t.panel_text,
        'checked_bg': t.grid_minor,
        'checked_fg': t.panel_text,
        'hud_fg': t.edges_shaded,
        'hud_bg': t.panel_text,
        'button_fg': t.panel_text,
        'button_bg': t.panels,
        'button_border': t.grid_minor,
        'button_hover_fg': t.edges_shaded,
        'button_hover_bg': t.panel_text,
        'chip_fg': t.panel_text_secondary,
        'chip_bg': t.panels,
        'chip_border': t.grid_minor,
    }


def section_edge_rgb(style, theme: Optional[Theme] = None
                     ) -> tuple[float, float, float]:
    """Cap outline colour: shaded uses ``edges_shaded``, wire uses ``edges``.

    ``style`` is ``SECTION_STYLE_SHADED`` (0) or ``SECTION_STYLE_EDGES``
    (1). The integer is accepted so theme.py does not import the GL
    cap module at load.
    """
    t = theme or current_theme()
    try:
        kind = int(style)
    except (TypeError, ValueError):
        kind = 0
    role = 'edges' if kind == 1 else 'edges_shaded'
    return t.rgb01(role)


def default_face_albedo(theme: Optional[Theme] = None
                        ) -> tuple[float, float, float]:
    """Imported-mesh (and fallback) face colour: theme ``faces``."""
    return (theme or current_theme()).rgb01('faces')


def _rgb8(text: str) -> tuple[int, int, int]:
    raw = text.lstrip('#')
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))


def _linear(channel: int) -> float:
    value = channel / 255.0
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def relative_luminance(color: str) -> float:
    """WCAG 2.2 relative luminance of an ``#RRGGBB`` colour."""
    red, green, blue = _rgb8(color)
    return (0.2126 * _linear(red)
            + 0.7152 * _linear(green)
            + 0.0722 * _linear(blue))


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast of two ``#RRGGBB`` colours."""
    light = relative_luminance(foreground)
    dark = relative_luminance(background)
    if light < dark:
        light, dark = dark, light
    return (light + 0.05) / (dark + 0.05)


def mix_hex(front: str, back: str, t: float) -> str:
    """Channel mix, ``t=0`` is ``front``."""
    t = max(0.0, min(1.0, float(t)))
    out = []
    for a, b in zip(_rgb8(front), _rgb8(back)):
        out.append(int(round(a * (1.0 - t) + b * t)))
    return '#%02X%02X%02X' % tuple(out)


def composite_hex(foreground: str, background: str, alpha: int) -> str:
    """``foreground`` at ``alpha`` (0–255) over ``background``."""
    a = max(0, min(255, int(alpha))) / 255.0
    return mix_hex(foreground, background, 1.0 - a)


def tinted_plane_hex(theme: Theme, behind: str) -> str:
    """The Edit Sketch plate: plane tint composited over ``behind``."""
    return composite_hex(
        theme.hex(SKETCH_PLANE_TINT_ROLE), behind, SKETCH_PLANE_TINT_ALPHA)


def inactive_ink_hex(theme: Theme, behind: str) -> str:
    """Other-sketch ink composited over ``behind`` (the visible stroke)."""
    return composite_hex(
        theme.sketch_under_defined, behind, INACTIVE_SKETCH_ALPHA)


def _refresh_aliases(theme: Theme) -> None:
    """Push the live palette onto modules that still export tuples."""
    try:
        from kenforma.ui import sketch_overlay
        table = getattr(sketch_overlay, '_SKETCH_RGBA', None)
        builder = getattr(sketch_overlay, 'sketch_rgba_for_theme', None)
        if isinstance(table, dict) and callable(builder):
            table.clear()
            table.update(builder(theme))
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)
    try:
        from kenforma.ui import sketch_entity_feedback as feedback
        feedback.HOVER_STROKE_RGBA = theme.rgba8('hover')
        feedback.CONSTRUCTION_STROKE_RGBA = theme.rgba8('construction', 255)
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)
    try:
        from kenforma.ui import sketch_trim_preview as trim_preview
        trim_preview.REMOVE_STROKE_RGBA = theme.rgba8('error')
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)
    try:
        from kenforma.ui import sketch_dimension as dimension
        dimension.SELECTED_RGBA = theme.rgba8('selection', 230)
        dimension.REFERENCE_RGBA = theme.rgba8(
            'dimension_driven', dimension.REFERENCE_ALPHA)
        dimension.DRIVING_RGBA = theme.rgba8('dimension_driving')
        dimension.VIEWPORT_BG = theme.gradient_top
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)
    try:
        from kenforma.ui import sketch_dimension_paint as dim_paint
        refresh = getattr(dim_paint, 'refresh_preview_colours', None)
        if callable(refresh):
            refresh()
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)
    try:
        from kenforma.ui import emphasis as emphasis_mod
        live = getattr(emphasis_mod, 'DEFAULT_EMPHASIS_RGB', None)
        if isinstance(live, dict):
            mapped = emphasis_rgb(theme)
            live[emphasis_mod.SELECTION_TINT] = mapped['selected_face']
            live[emphasis_mod.HIGHLIGHT_TINT] = mapped['hover_face']
            live[emphasis_mod.PART_TINT] = mapped['selected_part']
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)
    try:
        from kenforma.ui.gl.viewport import KenformaGLViewport
        defaults = getattr(KenformaGLViewport, 'DEFAULT_EMPHASIS_COLORS', None)
        if isinstance(defaults, dict):
            defaults.update(emphasis_rgb(theme))
    except _THEME_SYNC_ERRORS as exc:
        logger.debug('theme sync skipped: %s', exc)


_THEMED_WIDGETS = ('KenformaViewport', 'BoxSelectFilterBar', 'SketchPreviewWidget')
_GL_VIEWPORT = 'KenformaGLViewport'


def _repaint_application(theme: Theme) -> None:
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    setter = getattr(app, 'setStyleSheet', None)
    if callable(setter):
        try:
            from kenforma.ui.app import application_stylesheet
            setter(application_stylesheet(theme))
        except _THEME_SYNC_ERRORS as exc:
            logger.debug('theme sync skipped: %s', exc)
    # QSS polish covers Qt chrome. Viewport header / box filter /
    # sketch preview keep their own stylesheets; apply_theme rebuilds
    # those. Only the GL viewport reads sky / grid uniforms, so do
    # not update() every label (llvmpipe).
    # QObject.__getattr__ on a dead wrapper reaches C++: RuntimeError
    # when sip knows the object is gone, segfault when it does not.
    # Filter by Python type name first, then qt_alive, before getattr.
    from kenforma.ui.qt_alive import qt_alive
    for widget in list(app.allWidgets()):
        name = type(widget).__name__
        if name not in _THEMED_WIDGETS and name != _GL_VIEWPORT:
            continue
        if not qt_alive(widget):
            continue
        if name in _THEMED_WIDGETS:
            try:
                apply = getattr(widget, 'apply_theme', None)
                if callable(apply):
                    apply(theme)
            except _THEME_SYNC_ERRORS as exc:
                logger.debug('theme sync skipped: %s', exc)
            continue
        try:
            update = getattr(widget, 'update', None)
            if callable(update):
                update()
        except _THEME_SYNC_ERRORS as exc:
            logger.debug('theme sync skipped: %s', exc)


def contrast_pairs(theme: Theme) -> Iterable[tuple[str, str, str, float]]:
    """``(role, foreground, background, minimum)`` checks for one palette."""
    yield ('panel_text', theme.panel_text, theme.panels, 4.5)
    yield ('panel_text_secondary', theme.panel_text_secondary, theme.panels, 4.5)
    yield ('grid_major', theme.grid_major, theme.gradient_top, 3.0)
    yield ('grid_major', theme.grid_major, theme.gradient_bottom, 3.0)
    yield ('warning', theme.warning, theme.panels, 4.5)
    yield ('warning', theme.warning, theme.gradient_bottom, 4.5)
    for role in _CONTRAST_3_ROLES:
        hex_ = theme.hex(role)
        yield (role, hex_, theme.gradient_top, 3.0)
        yield (role, hex_, theme.gradient_bottom, 3.0)
