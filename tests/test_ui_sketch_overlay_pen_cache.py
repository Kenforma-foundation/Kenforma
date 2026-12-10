"""
Highlighted and selected sketch-entity pens live on the overlay cache.

#2663's peach selected stroke and the main hover (preselection)
highlight are keyed in ``_entity_pen_cache`` so a paint reuses the
QPen rather than constructing one per entity. Normal DOF / active
pens stay ``NORMAL_STROKE_WIDTH`` (``EDGE_STROKE_PX``). Offscreen Qt;
not a GL widget constructor.
"""

from __future__ import annotations

import inspect

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.sketch_constraint import (                  # noqa: E402
    OverlayLine, attach_sketch_geometry, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import (             # noqa: E402
    CONSTRUCTION_STROKE_RGBA, HOVER_STROKE_RGBA, HOVER_STROKE_WIDTH,
    NORMAL_STROKE_WIDTH, EntityHover,
)
from kenforma.ui.sketch_on_plane import place_on_standard     # noqa: E402
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    SketchOverlay, _SKETCH_RGBA, _build_projection, sketch_color,
)
from kenforma.units import UnitSystem, mm                    # noqa: E402


class _Camera:
    def __init__(self, pos=(0.0, 0.0, 0.4), target=(0.005, 0.005, 0.0),
                 fov=45.0):
        self._pos = np.array(pos, dtype=np.float64)
        self.target = np.array(target, dtype=np.float64)
        self.fov = fov
        self.distance = 0.4

    def position(self):
        return self._pos


class _PenRecorder:
    """Painter stand-in that records ``setPen`` for the stroke path."""

    def __init__(self):
        self.pens = []

    def setPen(self, pen):
        self.pens.append(pen)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _part_and_sketch():
    part = Part(
        name='pen_cache',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 10.0 * mm, name='C')
        sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        return sk

    return part, profile()


def _overlay(qapp):
    overlay = SketchOverlay()
    overlay.resize(400, 300)
    overlay.set_camera(_Camera())
    return overlay


def _rgba(pen):
    color = pen.color()
    return (color.red(), color.green(), color.blue(), color.alpha())


def test_a_selected_entity_uses_the_peach_2_5_pen(qapp):
    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    overlay.set_selected_names(['L1'])
    selected = overlay._entity_pen(
        sketch, sketch.get_entity('L1'), suppressed=False)
    assert _rgba(selected) == _SKETCH_RGBA['selected']
    assert selected.widthF() == 2.5
    overlay.deleteLater()


def test_a_hovered_entity_uses_the_orange_3_5_pen(qapp):
    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    line = sketch.get_entity('L2')
    overlay.set_entity_hover(EntityHover(
        entity=line, badge='line', kind='line'))
    highlighted = overlay._entity_pen(sketch, line, suppressed=False)
    assert _rgba(highlighted) == HOVER_STROKE_RGBA
    assert highlighted.widthF() == HOVER_STROKE_WIDTH
    assert highlighted.widthF() > 2.5
    overlay.deleteLater()


def test_hovering_a_construction_line_keeps_the_dash(qapp):
    """#3419: hover is orange and thicker; construction stays DashDot."""
    part = Part(
        name='centreline',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L1')
        sk.construction(line, name='CL')
        return sk

    sketch = profile()
    overlay = _overlay(qapp)
    line = sketch.get_entity('L1')
    overlay.set_entity_hover(EntityHover(
        entity=line, badge='line', kind='line'))
    highlighted = overlay._entity_pen(sketch, line, suppressed=False)
    assert _rgba(highlighted) == HOVER_STROKE_RGBA
    assert highlighted.widthF() == HOVER_STROKE_WIDTH
    assert highlighted.style() == Qt.PenStyle.DashDotLine
    overlay.deleteLater()


def test_a_construction_line_uses_the_dashed_mauve_pen(qapp):
    part = Part(
        name='centreline',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L1')
        sk.construction(line, name='CL')
        return sk

    sketch = profile()
    overlay = _overlay(qapp)
    pen = overlay._entity_pen(sketch, sketch.get_entity('L1'), suppressed=False)
    assert _rgba(pen) == CONSTRUCTION_STROKE_RGBA
    assert pen.widthF() == NORMAL_STROKE_WIDTH
    assert pen.style() == Qt.PenStyle.DashDotLine
    overlay.deleteLater()


def test_selected_and_highlight_pens_come_from_the_cache(qapp):
    """Two cache walks, and two selected names, share one QPen."""
    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    overlay.set_selected_names(['L1', 'L2'])
    first = overlay._entity_pen_cache(sketch, suppressed=False)
    second = overlay._entity_pen_cache(sketch, suppressed=False)
    a = first(sketch.get_entity('L1'))
    b = first(sketch.get_entity('L2'))
    c = second(sketch.get_entity('L1'))
    assert a is b
    assert a is c
    assert a is overlay._style_pen('selected', 2.5)
    hover_line = sketch.get_entity('L1')
    overlay.set_selected_names(())
    overlay.set_entity_hover(EntityHover(
        entity=hover_line, badge='line', kind='line'))
    hover_a = overlay._entity_pen_cache(sketch, suppressed=False)(hover_line)
    hover_b = overlay._entity_pen_cache(sketch, suppressed=False)(hover_line)
    assert hover_a is hover_b
    assert hover_a is overlay._style_pen('hover', HOVER_STROKE_WIDTH)
    overlay.deleteLater()


def test_a_normal_entity_keeps_the_1_5_active_pen(qapp):
    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    overlay.set_selected_names(['L1'])
    normal = overlay._entity_pen(
        sketch, sketch.get_entity('L2'), suppressed=False)
    assert _rgba(normal) == _SKETCH_RGBA['active']
    assert normal.widthF() == NORMAL_STROKE_WIDTH
    assert normal is overlay._style_pen('active', NORMAL_STROKE_WIDTH)
    again = overlay._entity_pen(
        sketch, sketch.get_entity('L2'), suppressed=False)
    assert again is normal
    overlay.deleteLater()


def test_draw_uses_the_cached_pens(qapp):
    part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    overlay.load_part(part)
    overlay.set_selected_names(['L1'])
    hover_line = sketch.get_entity('L2')
    overlay.set_entity_hover(EntityHover(
        entity=hover_line, badge='line', kind='line'))
    mvp = _build_projection(_Camera(), 400, 300)
    painter = _PenRecorder()
    overlay._draw_sketch_entities(
        painter, mvp, 400, 300, sketch, 0.0, suppressed=False)
    selected = overlay._style_pen('selected', 2.5)
    hover = overlay._style_pen('hover', HOVER_STROKE_WIDTH)
    active = overlay._style_pen('active', NORMAL_STROKE_WIDTH)
    assert selected in painter.pens
    assert hover in painter.pens
    assert painter.pens.count(selected) >= 1
    assert painter.pens.count(hover) >= 1
    for pen in painter.pens:
        if pen is selected:
            assert _rgba(pen) == _SKETCH_RGBA['selected']
            assert pen.widthF() == 2.5
        elif pen is hover:
            assert _rgba(pen) == HOVER_STROKE_RGBA
            assert pen.widthF() == HOVER_STROKE_WIDTH
        elif pen is active:
            assert _rgba(pen) == _SKETCH_RGBA['active']
            assert pen.widthF() == NORMAL_STROKE_WIDTH
    overlay.deleteLater()


def test_deselect_and_unhover_restore_the_1_5_pen(qapp):
    """Clearing a pick and a hover returns the DOF / active pen."""
    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    line = sketch.get_entity('L1')
    hover_line = sketch.get_entity('L2')
    overlay.set_selected_names(['L1'])
    overlay.set_entity_hover(EntityHover(
        entity=hover_line, badge='line', kind='line'))
    selected = overlay._entity_pen(sketch, line, suppressed=False)
    highlighted = overlay._entity_pen(sketch, hover_line, suppressed=False)
    assert selected.widthF() == 2.5
    assert highlighted.widthF() == HOVER_STROKE_WIDTH
    overlay.set_selected_names(())
    overlay.set_entity_hover(None)
    restored = overlay._entity_pen(sketch, line, suppressed=False)
    idle = overlay._entity_pen(sketch, hover_line, suppressed=False)
    assert restored.widthF() == NORMAL_STROKE_WIDTH
    assert idle.widthF() == NORMAL_STROKE_WIDTH
    assert restored is overlay._style_pen('active', NORMAL_STROKE_WIDTH)
    assert idle is overlay._style_pen('active', NORMAL_STROKE_WIDTH)
    assert _rgba(restored) == _SKETCH_RGBA['active']
    overlay.deleteLater()


def test_an_overconstrained_entity_is_dashed_not_selected(qapp):
    """#3417: over / conflict DashLine at EDGE_STROKE_PX; selected stays Solid 2.5."""
    from kenforma.solver.config import ConstraintSystemStatus

    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    overlay.set_constraint_status(
        ConstraintSystemStatus.OVERCONSTRAINED, sketch)
    line = sketch.get_entity('L1')
    pen = overlay._entity_pen(sketch, line, suppressed=False)
    assert _rgba(pen) == _SKETCH_RGBA['overconstrained']
    assert pen.widthF() == NORMAL_STROKE_WIDTH
    assert pen.style() == Qt.PenStyle.DashLine
    selected = overlay._style_pen('selected', 2.5)
    assert selected.style() == Qt.PenStyle.SolidLine
    assert selected.widthF() == 2.5
    overlay.set_selected_names(['L1'])
    picked = overlay._entity_pen(sketch, line, suppressed=False)
    assert picked.style() == Qt.PenStyle.SolidLine
    assert picked.widthF() == 2.5
    conflict = overlay._style_pen(
        'conflict', NORMAL_STROKE_WIDTH, pattern='dash')
    assert conflict.style() == Qt.PenStyle.DashLine
    assert _rgba(conflict) == _SKETCH_RGBA['selected']
    overlay.deleteLater()


def test_an_unsolvable_entity_stays_solid_error(qapp):
    """#3417: unsolvable shares error RGBA but not the conflict dash."""
    overlay = _overlay(qapp)
    unsolvable = overlay._style_pen('unsolvable', NORMAL_STROKE_WIDTH)
    over = overlay._style_pen(
        'overconstrained', NORMAL_STROKE_WIDTH, pattern='dash')
    assert _rgba(unsolvable) == _SKETCH_RGBA['overconstrained']
    assert unsolvable.style() == Qt.PenStyle.SolidLine
    assert over.style() == Qt.PenStyle.DashLine
    overlay.deleteLater()


def test_overconstrained_paint_emits_the_over_glyph(qapp):
    """#3417: overlay-top "!" on an over-defined stroke."""
    from kenforma.solver.config import ConstraintSystemStatus
    from kenforma.ui.sketch_status import OVERDEFINED_GLYPH, UNSOLVABLE_GLYPH

    class Recorder:
        def __init__(self):
            self.texts = []

        def setPen(self, *a, **k):
            return None

        def drawText(self, *args):
            self.texts.append(args[-1] if args else '')

        def __getattr__(self, name):
            return lambda *a, **k: None

    _part, sketch = _part_and_sketch()
    overlay = _overlay(qapp)
    overlay.set_constraint_status(
        ConstraintSystemStatus.OVERCONSTRAINED, sketch)
    painter = Recorder()
    overlay._paint_entity_state_cues(
        painter, [sketch.get_entity('L1')],
        lambda uv: (10, 10), sketch=sketch)
    assert OVERDEFINED_GLYPH in painter.texts
    assert UNSOLVABLE_GLYPH not in painter.texts
    overlay.deleteLater()


def test_the_draw_paths_do_not_construct_style_pens(qapp):
    """Selected / highlight QPens are cache hits, not per-paint ``QPen(``."""
    entities = inspect.getsource(SketchOverlay._draw_sketch_entities)
    committed = inspect.getsource(SketchOverlay._draw_committed_entities)
    cache = inspect.getsource(SketchOverlay._entity_pen_cache)
    style = inspect.getsource(SketchOverlay._style_pen)
    assert 'QPen(' not in entities
    assert 'QPen(' not in committed
    assert '_name_pen' not in entities
    assert 'hover' in cache
    assert 'selected' in cache
    assert "sketch_color(key)" in style
    assert "'highlight'" in style
    assert _SKETCH_RGBA['hover'] == HOVER_STROKE_RGBA
    # Palette peach is unchanged for a normal selected overlay entity.
    from kenforma.ui.theme import current_theme
    assert _SKETCH_RGBA['selected'] == current_theme().rgba8('selection', 230)
    assert sketch_color('selected').alpha() == 230
    _ = qapp


# ── #3375: construction dash on the sitting path with two sketches ────────────
#
# QA1 on #3369 r3: Edit Sketch on ``profile`` (fully defined rectangle
# plus a construction diagonal) with a second visible sketch ``other``
# on an offset XZ plane. The diagonal painted solid ('active' on main).
# One sketch loaded stayed DashDot. The sitting draw uses
# ``_entity_pen_cache(None, …)`` on the underlying overlay row and
# skips the construction alias. Attach through the #3378 pin
# (``_sitting_feature_pin``) stamps ``construction_name`` ``CL``.
#
# Pin fails on main f05aa50b: sitting pen for L5 is SolidLine / active.
# A plain duplicate that shares the construction line's endpoints must
# stay SolidLine (#3235: identity is lineno, never name strings).
# Mutants (each turns a #3375 pin red):
#
# =================  ========================================================
# id                 mutant
# =================  ========================================================
# M1                 drop the sitting-alias construction lookup
# M2                 ``DashDotLine if dashed`` → ``SolidLine if dashed``
# M3                 construction branch uses ``dashed=False``
# M4                 ``_sitting_construction`` always returns False
# M5                 match the sitting alias by start/end names
# =================  ========================================================

TWO_SKETCH_SRC = '''\
from kenforma.units import mm
from kenforma.part import Part, Material
from kenforma.units import UnitSystem

part = Part(name='two', units=UnitSystem('mm', 'degree'), material=Material.aluminum())

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 40.0 * mm, name='C')
    D = sk.point(0.0 * mm, 40.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    L5 = sk.line(A, C, name='L5')
    CL = sk.construction(L5, name='CL')
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(L1), sk.horizontal(L3),
        sk.vertical(L2), sk.vertical(L4),
        sk.length(L1) == 40.0 * mm,
        sk.length(L2) == 40.0 * mm,
    )
    return sk

xz = part.offset_plane(part.XZ_plane, offset=10.0 * mm)

@part.sketch(xz, name='other')
def other(sk):
    P = sk.point(0.0 * mm, 0.0 * mm, name='P')
    Q = sk.point(10.0 * mm, 0.0 * mm, name='Q')
    sk.line(P, Q, name='O1')
    return sk

profile()
other()
'''


def _two_sketch_part():
    part = Part(
        name='two',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(40.0 * mm, 40.0 * mm, name='C')
        d = sk.point(0.0 * mm, 40.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b, c, name='L2')
        l3 = sk.line(c, d, name='L3')
        l4 = sk.line(d, a, name='L4')
        diag = sk.line(a, c, name='L5')
        sk.construction(diag, name='CL')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1),
            sk.horizontal(l3),
            sk.vertical(l2),
            sk.vertical(l4),
            sk.length(l1) == 40.0 * mm,
            sk.length(l2) == 40.0 * mm,
        )
        return sk

    xz = part.offset_plane(part.XZ_plane, offset=10.0 * mm)

    @part.sketch(xz, name='other')
    def other(sk):
        p0 = sk.point(0.0 * mm, 0.0 * mm, name='P')
        p1 = sk.point(10.0 * mm, 0.0 * mm, name='Q')
        sk.line(p0, p1, name='O1')
        return sk

    profile()
    other()
    return part


def _sit_profile_with_two_sketches(overlay_cls):
    """Edit Sketch on ``profile`` while ``other`` is also loaded.

    Matches the window: overlay entities come from the file, then
    ``attach_sketch_geometry`` uses ``sitting_sketch`` on the #3378
    FeatureNode pin (``profile``), not the last feature.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_dof import sitting_sketch
    from kenforma.ui.sketch_on_plane import pin_placed

    part = _two_sketch_part()
    profile = None
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        if (feat.params or {}).get('function') == 'profile':
            profile = feat
            break
    assert profile is not None
    placed = place_on_standard('xy')
    live = sitting_sketch(part, pin_placed(placed, profile), feature=profile)
    assert live is not None
    assert getattr(live.get_entity('L5'), 'name', '') == 'L5'

    overlay = overlay_cls()
    overlay.resize(400, 300)
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    overlay.set_sketch_frame(
        sketch_plane_frame('XY'), 'profile', feature=profile)
    entities = overlay_entities(TWO_SKETCH_SRC, placed)
    overlay.set_committed_entities(attach_sketch_geometry(entities, live))
    return overlay


def _sitting_construction_diagonal_pen(overlay):
    """The sitting-path pen for the construction diagonal (underlying L5)."""
    diag = next(
        item for item in overlay.committed_entities
        if isinstance(item, OverlayLine) and item.name == 'L5')
    side = next(
        item for item in overlay.committed_entities
        if isinstance(item, OverlayLine) and item.name == 'L1')
    assert diag.construction_name == 'CL'
    cache = overlay._entity_pen_cache(None, suppressed=False)
    return cache(diag), cache(side), diag


def _assert_construction_diagonal_dashed(overlay_cls):
    overlay = _sit_profile_with_two_sketches(overlay_cls)
    try:
        pen, side, diag = _sitting_construction_diagonal_pen(overlay)
        assert pen.style() == Qt.PenStyle.DashDotLine
        assert side.style() == Qt.PenStyle.SolidLine
        mvp = _build_projection(_Camera(), 400, 300)
        painter = _PenRecorder()
        overlay._draw_committed_entities(painter, mvp, 400, 300)
        assert pen in painter.pens
    finally:
        overlay.deleteLater()


def test_construction_diagonal_is_dashed_with_two_sketches_sitting(qapp):
    """#3375: construction stays DashDot when a second sketch is loaded."""
    _ = qapp
    _assert_construction_diagonal_dashed(SketchOverlay)


def _plain_duplicate_of_construction_line(overlay_cls):
    """Sitting list: construction A→C plus a plain duplicate of those ends."""
    overlay = overlay_cls()
    overlay.resize(400, 300)
    overlay.set_camera(_Camera())
    diag = OverlayLine(
        name='L5', start_name='A', end_name='C',
        start_uv=(0.0, 0.0), end_uv=(0.04, 0.04), lineno=10)
    alias = OverlayLine(
        name='CL', start_name='A', end_name='C',
        start_uv=(0.0, 0.0), end_uv=(0.04, 0.04), lineno=10,
        construction_name='CL')
    dup = OverlayLine(
        name='L6', start_name='A', end_name='C',
        start_uv=(0.0, 0.0), end_uv=(0.04, 0.04), lineno=11)
    overlay.set_committed_entities([diag, alias, dup])
    return overlay, diag, dup


def _assert_plain_duplicate_stays_solid(overlay_cls):
    overlay, diag, dup = _plain_duplicate_of_construction_line(overlay_cls)
    try:
        cache = overlay._entity_pen_cache(None, suppressed=False)
        assert cache(diag).style() == Qt.PenStyle.DashDotLine
        assert cache(dup).style() == Qt.PenStyle.SolidLine
    finally:
        overlay.deleteLater()


def test_plain_duplicate_of_construction_line_stays_solid(qapp):
    """#3235: a name-sharing duplicate must not pick up the construction dash."""
    _ = qapp
    _assert_plain_duplicate_stays_solid(SketchOverlay)


_3375_MUTANTS = (
    (
        'M1_no_sitting_lookup',
        '            if not construction and sketch is None:\n'
        '                construction = self._sitting_construction(entity)\n',
        '',
    ),
    (
        'M2_solid_when_dashed',
        '            style = (Qt.PenStyle.DashDotLine if dashed\n'
        '                     else Qt.PenStyle.SolidLine)',
        '            style = Qt.PenStyle.SolidLine',
    ),
    (
        'M3_construction_branch_solid',
        "                    'construction', CONSTRUCTION_STROKE_WIDTH, dashed=True)",
        "                    'construction', CONSTRUCTION_STROKE_WIDTH, dashed=False)",
    ),
    (
        'M4_sitting_construction_false',
        '        if not entities or entity is None:\n'
        '            return False',
        '        return False',
    ),
    (
        'M5_name_match_endpoints',
        '            if int(getattr(item, \'lineno\', 0) or 0) == lineno:\n'
        '                return True\n'
        '        return False',
        '            if int(getattr(item, \'lineno\', 0) or 0) == lineno:\n'
        '                return True\n'
        '            start = str(getattr(entity, \'start_name\', \'\') or \'\')\n'
        '            end = str(getattr(entity, \'end_name\', \'\') or \'\')\n'
        '            if start and end and (\n'
        '                    str(getattr(item, \'start_name\', \'\') or \'\') == start\n'
        '                    and str(getattr(item, \'end_name\', \'\') or \'\') == end):\n'
        '                return True\n'
        '        return False',
    ),
)


def _overlay_class_mutant(old: str, new: str):
    import importlib.util
    from pathlib import Path

    import kenforma.ui.sketch_overlay as overlay_mod

    text = Path(overlay_mod.__file__).read_text(encoding='utf-8')
    assert old in text, f'mutant anchor gone:\n{old}'
    spec = importlib.util.spec_from_loader('sketch_overlay_3375_mutant', loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(text.replace(old, new, 1), 'sketch_overlay_3375_mutant', 'exec'),  # noqa: S102
         module.__dict__)
    return module.SketchOverlay


def test_each_3375_mutant_fails_the_two_sketch_construction_pin(qapp):
    """Each mutant turns a #3375 pin red. A survivor is decorative.

    M1–M4 fail the two-sketch DashDot pin. M5 (name-matching) keeps
    that pin green and fails the plain-duplicate SolidLine pin.
    """
    _ = qapp
    survivors = []
    for name, old, new in _3375_MUTANTS:
        mutant_cls = _overlay_class_mutant(old, new)
        failed = False
        try:
            _assert_construction_diagonal_dashed(mutant_cls)
        except AssertionError:
            failed = True
        try:
            _assert_plain_duplicate_stays_solid(mutant_cls)
        except AssertionError:
            failed = True
        if not failed:
            survivors.append(name)
    assert not survivors, f'mutants survived: {survivors}'
