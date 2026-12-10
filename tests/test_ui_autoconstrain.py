"""
tests/test_ui_autoconstrain.py
=============================
Wire the private auto-constrain engine to Add Relations Automatically.

No Qt. Proposals come from ``kenforma.sketch._autoconstrain``; Apply
writes ``sk.constrain`` through the public factories as one SourceEdit.
``kenforma.sketch.__all__`` stays the kernel surface.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import kenforma.sketch as sketch_pkg
import kenforma.units as units_mod
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.ui.sketch_on_plane import SketchOnPlane, place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.ui.sketch_relations import (
    ADD_RELATIONS_AUTOMATICALLY_LABEL, ADD_RELATIONS_AUTOMATICALLY_PALETTE_TITLE,
    APPLY_AUTO_RELATIONS_LABEL, AUTO_RELATION_KIND_ORDER,
    AUTO_RELATIONS_HINT_TOOLTIP, AUTO_RELATIONS_PREVIEW_HINT,
    CANCEL_AUTO_RELATIONS_LABEL, EMPTY_AUTO_RELATIONS,
    KEY_ADD_RELATIONS_AUTOMATICALLY, ERROR_NO_SKETCH, MSG_AUTO_ADDED_MANY,
    MSG_AUTO_ADDED_ONE, MSG_AUTO_DIAGNOSIS_UNKNOWN, MSG_AUTO_NONE_TICKED,
    MSG_AUTO_NO_SKETCH, MSG_AUTO_NO_SKETCH_FIX, MSG_AUTO_SKIPPED_EDIT,
    MSG_AUTO_SKIPPED_UNNAMED, MSG_AUTO_STALE_RUN,
    SELECT_ALL_AUTO_RELATIONS_LABEL,
    SELECT_NONE_AUTO_RELATIONS_LABEL, TIP_ADD_RELATIONS_AUTOMATICALLY,
    TIP_ADD_RELATIONS_NEED_SKETCH, AutoRelationProposal, apply_auto_relations,
    auto_relations_digest, auto_relations_status, dof_remaining_status,
    holds_status_over_dof, live_sketch_from_source, overconstrained_status,
    propose_auto_relations, relation_entities, selected_auto_relations,
    source_without_side_effects,
)


_SKETCH_ALL = [
    'SketchPlane',
    'ConstraintExpr',
    'ConstraintOrigin',
    'SketchEntity',
    'ArcEndOffCircleError',
    'ArcStartOnCentreError',
    'ConicDegenerateError',
    'ConicRhoError',
    'ParabolaOffCurveError',
    'SketchPoint',
    'SketchLine',
    'SketchArc',
    'SketchCircle',
    'SketchConstruction',
    'SketchCurve',
    'SketchConic',
    'SketchParabola',
    'SketchStyleSpline',
    'SketchText',
    'SketchPicture',
    'InfiniteLineError',
    'SketchInfiniteLine',
    'SKETCH_CLOSE_TO_MODEL_FORMAT',
    'CloseToModelError',
    'Sketch',
    'ModelCurve',
    'PierceError',
    'LINKED_SOURCE_MISSING',
    'LinkedError',
    'LinkedPolyline',
    'LinkedSource',
    'SKETCH_LINKED_FORMAT',
    'ConvertError',
    'ConvertSource',
    'LIVE_CONVERT_SOURCE_MISSING',
    'SKETCH_CONVERT_FORMAT',
    'SKETCH_BLOCK_FORMAT',
    'MSG_DUPLICATE',
    'MSG_EMPTY',
    'MSG_NAME',
    'MSG_SCALE',
    'MSG_UNKNOWN',
    'BlockError',
    'SketchBlock',
    'SketchBlockInstance',
    'ArcPiece',
    'LinePiece',
    'TrimError',
    'TrimPlan',
    'plan_trim',
    'ExtendError',
    'ExtendPlan',
    'plan_extend',
    'ConstraintFate',
    'SplitError',
    'SplitPlan',
    'plan_split',
    'SKETCH_REPLACE_FORMAT',
    'MSG_ALIAS_CYCLE',
    'MSG_ALIAS_NEW',
    'MSG_DEGENERATE',
    'MSG_FORMAT',
    'MSG_FORMAT_INT',
    'MSG_FORMAT_REQUIRED',
    'MSG_KIND',
    'MSG_MISSING_NEW',
    'MSG_MISSING_OLD',
    'MSG_OFF_CIRCLE',
    'MSG_ORIGIN',
    'MSG_ORIGIN_NEW',
    'MSG_RECORD',
    'MSG_SAME',
    'MSG_TYPE',
    'MSG_WRAPS',
    'ReplaceError',
    'SketchCornerError',
    'SketchTransformError',
    'circular_pattern_entities',
    'linear_pattern_entities',
    'mirror_entities',
    'move_entities',
    'rotate_entities',
    'scale_entities',
    'stretch_entities',
    'infer_relations',
    'SketchIssue',
]


# Corner gaps of 0.0005 mm (0.5 µm) sit inside the 1 µm engine floor.
# Exact coincidence is not a rough sketch.
_GAP_MM = 0.0005


def _gapped_rect_source(gap_mm: float) -> str:
    return f'''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    P0 = sk.point(0.0 * mm, 0.0 * mm, name='P0')
    P1 = sk.point(40.0 * mm, 0.0 * mm, name='P1')
    P2 = sk.point(40.0 * mm, {gap_mm} * mm, name='P2')
    P3 = sk.point(40.0 * mm, 20.0 * mm, name='P3')
    P4 = sk.point({40.0 - gap_mm} * mm, 20.0 * mm, name='P4')
    P5 = sk.point(0.0 * mm, 20.0 * mm, name='P5')
    P6 = sk.point(0.0 * mm, {20.0 - gap_mm} * mm, name='P6')
    P7 = sk.point(0.0 * mm, {gap_mm} * mm, name='P7')
    bottom = sk.line(P0, P1, name='bottom')
    right = sk.line(P2, P3, name='right')
    top = sk.line(P4, P5, name='top')
    left = sk.line(P6, P7, name='left')
    return sk
'''


RECT = _gapped_rect_source(_GAP_MM)


FIXED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(1.0 * mm, 0.0 * mm, name='A')
    B = sk.point(2.0 * mm, 0.0 * mm, name='B')
    L = sk.line(A, B, name='L')
    sk.constrain(
        sk.fixed_point(A),
        sk.fixed_point(B),
        sk.horizontal(L),
        sk.length(L) == 1.0 * mm,
        sk.coincident(A, sk.origin),
        sk.distance(A, B) == 1.0 * mm,
    )
    return sk
'''


SHADOW = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='L1')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    return sk
'''


INLINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(10.0 * mm, 0.0 * mm))
    sk.line(sk.point(10.0 * mm, 0.0 * mm), sk.point(10.0 * mm, 10.0 * mm))
    return sk
'''


HEAVY = RECT.rstrip() + '''

part.extrude(profile, depth=8.0 * mm, name='Pad')

def export_step(*args, **kwargs):
    raise RuntimeError('export must not run')

export_step(part, 'out.step')
'''


OVER_H = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L = sk.line(A, B, name='L')
    sk.constrain(sk.horizontal(L))
    return sk
'''


TANGENT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
import math

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    radius = 10.0
    start_deg = 30.0
    C = sk.point(0.0 * mm, 0.0 * mm, name='C')
    A = sk.arc(C, radius * mm, start_deg * degree, 90.0 * degree, name='A')
    sx = radius * math.cos(math.radians(start_deg))
    sy = radius * math.sin(math.radians(start_deg))
    tang = start_deg + 90.0 + 0.3
    length = 20.0
    P0 = sk.point(sx * mm, sy * mm, name='P0')
    P1 = sk.point(
        (sx + length * math.cos(math.radians(tang))) * mm,
        (sy + length * math.sin(math.radians(tang))) * mm,
        name='P1',
    )
    L = sk.line(P0, P1, name='L')
    return sk
'''


CONCENTRIC = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O1 = sk.point(0.0 * mm, 0.0 * mm, name='O1')
    O2 = sk.point(0.0 * mm, 0.0 * mm, name='O2')
    C1 = sk.circle(O1, 5.0 * mm, name='C1')
    C2 = sk.circle(O2, 5.0 * mm, name='C2')
    return sk
'''


PARALLEL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 10.0 * mm, name='B')
    C = sk.point(4.0 * mm, 0.0 * mm, name='C')
    D = sk.point(14.0 * mm, 10.0 * mm, name='D')
    E = sk.point(0.0 * mm, 8.0 * mm, name='E')
    F = sk.point(10.0 * mm, -2.0 * mm, name='F')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    L3 = sk.line(E, F, name='L3')
    return sk
'''


REBOUND = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    L1 = top
    return sk
'''


NESTED_REBIND = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    if True:
        L1 = top
    return sk
'''


ON_FACE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def pad_profile(sk):
    z = 0.0 * mm
    s = 40.0 * mm
    sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='pad')
    return sk

pad = part.extrude(pad_profile, depth=8.0 * mm, name='Pad')

@part.sketch(part.plane_from_face('Pad.top'))
def boss(sk):
    P0 = sk.point(0.0 * mm, 0.0 * mm, name='P0')
    P1 = sk.point(40.0 * mm, 0.0 * mm, name='P1')
    P2 = sk.point(40.0 * mm, 0.0005 * mm, name='P2')
    P3 = sk.point(40.0 * mm, 20.0 * mm, name='P3')
    P4 = sk.point(39.9995 * mm, 20.0 * mm, name='P4')
    P5 = sk.point(0.0 * mm, 20.0 * mm, name='P5')
    P6 = sk.point(0.0 * mm, 19.9995 * mm, name='P6')
    P7 = sk.point(0.0 * mm, 0.0005 * mm, name='P7')
    bottom = sk.line(P0, P1, name='bottom')
    right = sk.line(P2, P3, name='right')
    top = sk.line(P4, P5, name='top')
    left = sk.line(P6, P7, name='left')
    return sk
'''


def _placed():
    return place_on_standard('xy')


def _face_placed():
    return SketchOnPlane('Pad.top', sketch_plane_frame('XY'), 'face')


def _last_run_face_sketch(source=ON_FACE):
    from kenforma.ui.sketch_dof import sitting_sketch

    namespace = units_mod.execute_kenforma_source(source)
    part = namespace['part']
    sketch = sitting_sketch(part, _face_placed())
    if sketch is None:
        func = namespace.get('boss')
        assert callable(func), namespace
        sketch = func()
    assert sketch is not None
    assert not isinstance(sketch, Refusal), sketch
    return sketch


def _sketch(source=RECT):
    sketch = live_sketch_from_source(source, _placed())
    assert not isinstance(sketch, Refusal), sketch
    return sketch


def _kinds(proposals) -> Counter:
    return Counter(item.kind for item in proposals)


def _pin_dof(sketch) -> int:
    """Authored-point DOF: origin excluded; coincident / concentric cost 2."""
    n_pts = sum(
        1 for point in sketch._points.values()
        if not sketch.is_origin(point)
    )
    dof = 2 * n_pts + len(sketch._circles) + 2 * len(sketch._arcs)
    for expr in sketch.constraints:
        if expr.is_reference:
            continue
        dof -= 2 if expr.kind in ('coincident', 'concentric') else 1
    return dof


def _count_kind(source: str, kind: str) -> int:
    sketch = _sketch(source)
    return sum(1 for expr in sketch.constraints if expr.kind == kind)


def test_command_strings_are_pinned():
    assert ADD_RELATIONS_AUTOMATICALLY_LABEL == 'Add Relations Automatically'
    assert ADD_RELATIONS_AUTOMATICALLY_PALETTE_TITLE == (
        'Add Relations Automatically')
    assert KEY_ADD_RELATIONS_AUTOMATICALLY == 'add_relations_automatically'
    assert TIP_ADD_RELATIONS_AUTOMATICALLY == (
        'Infer relations on the open sketch, then apply the ones you keep.')
    assert TIP_ADD_RELATIONS_NEED_SKETCH == (
        'Sit a sketch on a plane, then add relations automatically.')
    assert EMPTY_AUTO_RELATIONS == 'No relations to add.'
    assert AUTO_RELATIONS_PREVIEW_HINT == (
        'Untick a relation to leave it out. Apply writes one undoable edit. '
        'Endpoints farther than 1 µm (or 1e-6 of the sketch size) stay free.')
    from kenforma.sketch._autoconstrain import _ANG_TOL_DEG

    assert AUTO_RELATIONS_HINT_TOOLTIP == (
        'Relates geometry that already matches: points within the larger of '
        '1 µm or 1e-6 × the sketch diagonal, and lines within 1° of '
        'horizontal, vertical or parallel. It does not close gaps.')
    assert f'{int(_ANG_TOL_DEG)}°' in AUTO_RELATIONS_HINT_TOOLTIP
    assert SELECT_ALL_AUTO_RELATIONS_LABEL == 'Select all'
    assert SELECT_NONE_AUTO_RELATIONS_LABEL == 'Select none'
    assert APPLY_AUTO_RELATIONS_LABEL == 'Apply'
    assert CANCEL_AUTO_RELATIONS_LABEL == 'Cancel'
    assert MSG_AUTO_STALE_RUN == (
        'The file changed since the last run. Run (F5), then add relations again.')
    assert MSG_AUTO_SKIPPED_UNNAMED == (
        'Skipped {m} relation(s): the geometry has no name. '
        'Name it in the file (L1 = sk.line(...)) and try again.')
    assert MSG_AUTO_SKIPPED_EDIT == 'Skipped {m}: could not edit the file there.'
    assert MSG_AUTO_ADDED_ONE == 'Added 1 relation. Ctrl+Z to undo.'
    assert MSG_AUTO_ADDED_MANY == 'Added {n} relations. Ctrl+Z to undo.'
    assert MSG_AUTO_NONE_TICKED == 'No relations selected; nothing was changed.'
    assert AUTO_RELATION_KIND_ORDER == (
        'coincident', 'horizontal', 'vertical', 'tangent', 'concentric',
        'parallel', 'perpendicular', 'equal',
    )
    assert auto_relations_status(1) == 'Added 1 relation. Ctrl+Z to undo.'
    assert auto_relations_status(8) == 'Added 8 relations. Ctrl+Z to undo.'
    assert auto_relations_status(0) == (
        'No relations selected; nothing was changed.')
    assert overconstrained_status() == '⚠ Sketch may be overconstrained'
    assert auto_relations_status(1, overconstrained=True) == (
        'Added 1 relation. Ctrl+Z to undo. ⚠ Sketch may be overconstrained')
    assert auto_relations_status(8, overconstrained=True) == (
        'Added 8 relations. Ctrl+Z to undo. ⚠ Sketch may be overconstrained')
    assert dof_remaining_status(4) == (
        '⚠ 4 degree(s) of freedom remaining — sketch is underconstrained')
    assert auto_relations_status(8, 4) == (
        'Added 8 relations. Ctrl+Z to undo. '
        '⚠ 4 degree(s) of freedom remaining — sketch is underconstrained')
    assert MSG_AUTO_DIAGNOSIS_UNKNOWN == (
        '⚠ Over-defining status could not be checked.')
    assert auto_relations_status(1, diagnosis_unknown=True) == (
        'Added 1 relation. Ctrl+Z to undo. '
        '⚠ Over-defining status could not be checked.')
    assert auto_relations_status(8, 4, diagnosis_unknown=True) == (
        'Added 8 relations. Ctrl+Z to undo. '
        '⚠ Over-defining status could not be checked.')
    assert MSG_AUTO_NO_SKETCH == (
        'This plane has no sketch to add relations to.')
    assert MSG_AUTO_NO_SKETCH_FIX == 'Draw on the overlay first.'
    assert ERROR_NO_SKETCH == 'no_sketch'
    from kenforma.ui.sketch_relation_delete import MSG_NO_SKETCH
    assert MSG_NO_SKETCH == 'This plane has no sketch to delete from.'


def test_added_status_clears_like_other_relation_holds():
    assert holds_status_over_dof('Added 1 relation. Ctrl+Z to undo.') is True
    assert holds_status_over_dof('Added 8 relations. Ctrl+Z to undo.') is True
    assert holds_status_over_dof('Added configuration Default.') is False
    assert holds_status_over_dof(
        'Added DiametralDimension to the annotation import') is False


def test_palette_row_is_add_relations_automatically():
    row = next(
        cmd for cmd in PALETTE_COMMANDS
        if cmd.key == KEY_ADD_RELATIONS_AUTOMATICALLY)
    assert row.title == ADD_RELATIONS_AUTOMATICALLY_LABEL
    assert row.action_attr == '_add_relations_automatically_action'
    assert row.shortcut == ''
    assert 'drawing' not in row.contexts


def test_rough_rectangle_proposes_four_coincident_and_four_hv():
    sketch = _sketch(RECT)
    assert _pin_dof(sketch) == 16
    p0 = sketch.get_entity('P0')
    p7 = sketch.get_entity('P7')
    assert p0 is not None and p7 is not None
    assert (p0.x, p0.y) != (p7.x, p7.y)
    proposals = propose_auto_relations(sketch)
    counts = _kinds(proposals)
    assert counts['coincident'] == 4
    assert counts['horizontal'] + counts['vertical'] == 4
    assert counts['horizontal'] == 2
    assert counts['vertical'] == 2
    assert set(counts) == {'coincident', 'horizontal', 'vertical'}
    kinds = [item.kind for item in proposals]
    assert kinds == sorted(kinds, key=AUTO_RELATION_KIND_ORDER.index)
    assert all(isinstance(item, AutoRelationProposal) for item in proposals)
    assert proposals[0].caption == (
        f'Coincident: {", ".join(proposals[0].names)}')


def test_gap_just_inside_tolerance_proposes_coincident():
    from kenforma.sketch._autoconstrain import _scaled_lin_tol

    sketch = _sketch(RECT)
    tol_m = _scaled_lin_tol(sketch, 1e-6)
    gap_mm = 0.5 * tol_m * 1000.0
    inside = _sketch(_gapped_rect_source(gap_mm))
    assert _kinds(propose_auto_relations(inside))['coincident'] == 4


def test_gap_just_outside_tolerance_proposes_no_coincident():
    from kenforma.sketch._autoconstrain import _scaled_lin_tol

    sketch = _sketch(RECT)
    tol_m = _scaled_lin_tol(sketch, 1e-6)
    gap_mm = 2.0 * tol_m * 1000.0
    outside = _sketch(_gapped_rect_source(gap_mm))
    assert 'coincident' not in _kinds(propose_auto_relations(outside))


def test_apply_drops_dof_and_status_shows_the_result():
    sketch = _sketch(RECT)
    before = _pin_dof(sketch)
    assert before == 16
    proposals = propose_auto_relations(sketch)
    edit = apply_auto_relations(RECT, _placed(), proposals)
    assert not isinstance(edit, Refusal), edit
    after_sketch = _sketch(edit.text)
    assert _pin_dof(after_sketch) == 4
    assert _pin_dof(after_sketch) == before - 12
    assert _count_kind(edit.text, 'coincident') == 4
    assert _count_kind(edit.text, 'horizontal') == 2
    assert _count_kind(edit.text, 'vertical') == 2
    dof = after_sketch.degrees_of_freedom()
    assert auto_relations_status(8, dof) == edit.summary
    if isinstance(dof, int) and dof > 0:
        assert edit.summary == (
            f'Added 8 relations. Ctrl+Z to undo. '
            f'⚠ {dof} degree(s) of freedom remaining — '
            f'sketch is underconstrained')
    else:
        assert edit.summary == 'Added 8 relations. Ctrl+Z to undo.'
    assert 'sk.constrain(sk.coincident(' in edit.text
    assert 'sk.constrain(sk.horizontal(' in edit.text
    assert 'sk.constrain(sk.vertical(' in edit.text


def test_unticked_relations_are_not_written():
    proposals = propose_auto_relations(_sketch(RECT))
    hv = [item for item in proposals if item.kind in ('horizontal', 'vertical')]
    kept = selected_auto_relations(proposals, unticked=hv)
    assert len(kept) == 4
    assert all(item.kind == 'coincident' for item in kept)
    edit = apply_auto_relations(RECT, _placed(), kept)
    assert not isinstance(edit, Refusal), edit
    assert _count_kind(edit.text, 'coincident') == 4
    assert _count_kind(edit.text, 'horizontal') == 0
    assert _count_kind(edit.text, 'vertical') == 0
    assert 'sk.horizontal' not in edit.text
    assert 'sk.vertical' not in edit.text


def test_fully_constrained_sketch_proposes_nothing():
    sketch = _sketch(FIXED)
    assert sketch.degrees_of_freedom() <= 0
    assert propose_auto_relations(sketch) == ()
    edit = apply_auto_relations(FIXED, _placed(), ())
    assert isinstance(edit, Refusal)
    assert str(edit) == (
        'No relations selected; nothing was changed. '
        'Tick at least one inferred relation, then Apply.')
    assert not getattr(edit, 'text', None)


def test_undo_restores_the_source_byte_for_byte():
    proposals = propose_auto_relations(_sketch(RECT))
    edit = apply_auto_relations(RECT, _placed(), proposals)
    assert not isinstance(edit, Refusal), edit
    assert edit.text != RECT
    assert edit.base == RECT
    assert edit.edits
    start, end, expected, replacement = edit.edits[0]
    assert RECT[start:end] == expected
    restored = (
        edit.text[:start] + expected + edit.text[start + len(replacement):]
    )
    assert restored == RECT
    span = text_change_span(RECT, edit.text)
    assert span == edit.edits[0]


def test_refusal_sentences_are_pinned():
    empty = apply_auto_relations(RECT, _placed(), ())
    assert isinstance(empty, Refusal)
    assert str(empty) == (
        'No relations selected; nothing was changed. '
        'Tick at least one inferred relation, then Apply.')

    no_sketch = live_sketch_from_source(
        "from kenforma.part import Part\npart = Part(name='plate')\n",
        _placed(),
    )
    assert isinstance(no_sketch, Refusal)
    assert no_sketch.error_code == ERROR_NO_SKETCH
    assert no_sketch.message == MSG_AUTO_NO_SKETCH
    assert no_sketch.fix == MSG_AUTO_NO_SKETCH_FIX
    assert str(no_sketch) == (
        'This plane has no sketch to add relations to. '
        'Draw on the overlay first.')
    assert str(no_sketch) == f'{MSG_AUTO_NO_SKETCH} {MSG_AUTO_NO_SKETCH_FIX}'

    no_part = apply_auto_relations(
        'x = 1\n',
        _placed(),
        (AutoRelationProposal(kind='horizontal', names=('L',)),),
    )
    assert isinstance(no_part, Refusal)
    assert str(no_part) == (
        'This file has no Part to add relations to. '
        'Open the part file — the one with part = Part(...) — '
        'and add relations there.')

    no_plane = apply_auto_relations(
        RECT,
        None,
        (AutoRelationProposal(kind='horizontal', names=('bottom',)),),
    )
    assert isinstance(no_plane, Refusal)
    assert str(no_plane) == (
        'nothing is not a planar face or reference plane a sketch '
        'can sit on. Sit the sketch on XY, XZ, YZ, an offset of those, or a '
        'named planar face, then add relations automatically.')


def test_empty_apply_writes_nothing():
    edit = apply_auto_relations(RECT, _placed(), ())
    assert isinstance(edit, Refusal)
    assert auto_relations_status(0) == MSG_AUTO_NONE_TICKED
    assert str(edit) == (
        'No relations selected; nothing was changed. '
        'Tick at least one inferred relation, then Apply.')


def test_kenforma_sketch_all_is_unchanged():
    assert list(sketch_pkg.__all__) == _SKETCH_ALL
    init = Path(sketch_pkg.__file__).read_text(encoding='utf-8')
    assert 'infer_relations' in init
    assert '_infer_relations' not in init
    assert '_infer_relations' not in sketch_pkg.__all__
    assert '_apply_relations' not in sketch_pkg.__all__
    assert 'propose_auto_relations' not in sketch_pkg.__all__
    assert 'AutoRelationProposal' not in sketch_pkg.__all__
    from kenforma.sketch._autoconstrain import _infer_relations
    assert callable(_infer_relations)


def test_proposals_come_from_current_source_not_a_stale_sketch():
    stale = _sketch(FIXED)
    assert propose_auto_relations(stale) == ()
    current = live_sketch_from_source(RECT, _placed())
    assert not isinstance(current, Refusal)
    assert propose_auto_relations(current)
    assert current is not stale


def test_side_effects_are_stripped_and_the_sitting_sketch_still_runs():
    stripped = source_without_side_effects(HEAVY)
    assert 'extrude(' not in stripped
    assert 'export_step(part' not in stripped
    sketch = live_sketch_from_source(HEAVY, _placed())
    assert not isinstance(sketch, Refusal), sketch
    assert propose_auto_relations(sketch)


def test_sitting_sketch_evaluates_once_per_source(monkeypatch):
    calls = []
    real = units_mod.execute_kenforma_source

    def counted(source, *args, **kwargs):
        calls.append(source)
        assert 'export_step(part' not in source
        assert 'extrude(' not in source
        return real(source, *args, **kwargs)

    monkeypatch.setattr(units_mod, 'execute_kenforma_source', counted)
    sketch = live_sketch_from_source(HEAVY, _placed())
    assert not isinstance(sketch, Refusal), sketch
    proposals = propose_auto_relations(sketch)
    assert len(calls) == 1
    digest = auto_relations_digest(HEAVY)
    edit = apply_auto_relations(
        HEAVY, _placed(), proposals, preview_digest=digest)
    assert not isinstance(edit, Refusal), edit
    assert len(calls) == 2
    assert calls[1] != calls[0]


def test_apply_rechecks_when_the_source_digest_changes():
    proposals = propose_auto_relations(_sketch(RECT))
    assert proposals
    digest = auto_relations_digest(RECT)
    edit = apply_auto_relations(
        FIXED, _placed(), proposals, preview_digest=digest)
    assert isinstance(edit, Refusal)
    assert str(edit) == (
        'No relations to add. The file changed since the preview; infer again.')
    assert not getattr(edit, 'text', None)


def test_shadowing_variable_writes_the_bound_entity():
    sketch = _sketch(SHADOW)
    verticals = [
        item for item in propose_auto_relations(sketch)
        if item.kind == 'vertical' and 'L1' in item.names
    ]
    assert verticals
    edit = apply_auto_relations(SHADOW, _placed(), verticals)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.vertical(L1)' not in edit.text
    assert (
        'sk.vertical(right)' in edit.text
        or "sk.get_entity('L1')" in edit.text
    )
    after = _sketch(edit.text)
    named = after.get_entity('L1')
    assert named is not None
    verts = [expr for expr in after.constraints if expr.kind == 'vertical']
    assert verts
    assert any(
        named in relation_entities(expr) for expr in verts
    )
    bottoms = after.get_entity('bottom')
    assert bottoms is not None
    assert all(bottoms not in relation_entities(expr) for expr in verts)


def test_inline_endpoints_write_get_entity_and_round_trip():
    sketch = _sketch(INLINE)
    coinc = [
        item for item in propose_auto_relations(sketch)
        if item.kind == 'coincident'
    ]
    assert coinc
    edit = apply_auto_relations(INLINE, _placed(), coinc)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.get_entity(' in edit.text
    after = _sketch(edit.text)
    assert _count_kind(edit.text, 'coincident') >= 1
    assert after.constraints


def test_overconstrained_apply_warns():
    prop = AutoRelationProposal(kind='horizontal', names=('L',))
    digest = auto_relations_digest(OVER_H)
    edit = apply_auto_relations(
        OVER_H, _placed(), (prop,), preview_digest=digest)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.horizontal' in edit.text
    assert edit.summary == (
        'Added 1 relation. Ctrl+Z to undo. ⚠ Sketch may be overconstrained')
    assert edit.summary == auto_relations_status(1, overconstrained=True)


def _round_trip_kind(source: str, kind: str) -> None:
    proposals = [
        item for item in propose_auto_relations(_sketch(source))
        if item.kind == kind
    ]
    assert proposals, kind
    edit = apply_auto_relations(source, _placed(), proposals)
    assert not isinstance(edit, Refusal), (kind, edit)
    assert f'sk.{kind}(' in edit.text
    after = _sketch(edit.text)
    assert any(expr.kind == kind for expr in after.constraints)


def test_tangent_round_trip():
    _round_trip_kind(TANGENT, 'tangent')


def test_concentric_round_trip():
    _round_trip_kind(CONCENTRIC, 'concentric')


def test_equal_round_trip():
    _round_trip_kind(CONCENTRIC, 'equal')


def test_parallel_round_trip():
    _round_trip_kind(PARALLEL, 'parallel')


def test_perpendicular_round_trip():
    _round_trip_kind(PARALLEL, 'perpendicular')


def test_sketch_on_model_face_falls_back_to_last_run():
    placed = _face_placed()
    stripped = source_without_side_effects(ON_FACE)
    assert 'extrude(' not in stripped
    assert "plane_from_face('Pad.top')" in stripped
    refused = live_sketch_from_source(ON_FACE, placed)
    assert isinstance(refused, Refusal)
    fallback = _last_run_face_sketch()
    sketch = live_sketch_from_source(ON_FACE, placed, fallback=fallback)
    assert not isinstance(sketch, Refusal), sketch
    assert sketch is fallback
    proposals = propose_auto_relations(sketch)
    assert proposals
    edit = apply_auto_relations(
        ON_FACE, placed, proposals, fallback=fallback)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.constrain' in edit.text
    assert 'def boss' in edit.text
    assert edit.summary.endswith(
        '⚠ Over-defining status could not be checked.')
    assert MSG_AUTO_DIAGNOSIS_UNKNOWN in edit.summary


def test_editor_syntax_error_refuses_instead_of_stale_fallback():
    placed = _face_placed()
    fallback = _last_run_face_sketch()
    broken = ON_FACE + '\nthis is not valid python !!!\n'
    got = live_sketch_from_source(broken, placed, fallback=fallback)
    assert isinstance(got, Refusal)
    assert got is not fallback
    assert 'invalid syntax' in str(got)
    assert MSG_AUTO_DIAGNOSIS_UNKNOWN not in str(got)


def test_user_name_error_refuses_instead_of_stale_fallback():
    fallback = _sketch(RECT)
    broken = RECT.replace('    return sk\n', '    missing_name\n    return sk\n')
    got = live_sketch_from_source(broken, _placed(), fallback=fallback)
    assert isinstance(got, Refusal)
    assert got is not fallback
    assert 'missing_name' in str(got)


def test_reassigned_variable_falls_back_to_get_entity():
    sketch = _sketch(REBOUND)
    horizontals = [
        item for item in propose_auto_relations(sketch)
        if item.kind == 'horizontal' and 'bottom' in item.names
    ]
    assert horizontals
    edit = apply_auto_relations(REBOUND, _placed(), horizontals)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.horizontal(L1)' not in edit.text
    assert "sk.get_entity('bottom')" in edit.text
    after = _sketch(edit.text)
    named = after.get_entity('bottom')
    assert named is not None
    horiz = [expr for expr in after.constraints if expr.kind == 'horizontal']
    assert horiz
    assert any(named in relation_entities(expr) for expr in horiz)
    top = after.get_entity('top')
    assert top is not None
    assert all(
        top not in relation_entities(expr)
        for expr in horiz
        if named in relation_entities(expr)
    )


def test_failed_overconstraint_check_is_unknown_not_clear(monkeypatch):
    import kenforma.solver as solver_mod

    def boom(_sketch):
        raise RuntimeError('diagnosis exploded')

    monkeypatch.setattr(solver_mod, 'diagnose_sketch', boom)
    proposals = propose_auto_relations(_sketch(RECT))
    assert proposals
    edit = apply_auto_relations(RECT, _placed(), proposals[:1])
    assert not isinstance(edit, Refusal), edit
    assert edit.summary == (
        'Added 1 relation. Ctrl+Z to undo. '
        '⚠ Over-defining status could not be checked.')
    assert edit.summary == auto_relations_status(1, diagnosis_unknown=True)
    assert edit.summary != auto_relations_status(1)
    assert edit.summary != auto_relations_status(1, overconstrained=False)


def test_unnamed_lines_propose_coincident_and_bind_on_apply():
    sketch = _sketch(INLINE)
    coinc = [
        item for item in propose_auto_relations(sketch)
        if item.kind == 'coincident'
    ]
    assert coinc
    assert coinc[0]._entities
    edit = apply_auto_relations(INLINE, _placed(), coinc)
    assert not isinstance(edit, Refusal), edit
    assert ' = sk.line(' in edit.text or ' = sk.point(' in edit.text
    assert 'sk.constrain(sk.coincident(' in edit.text
    assert _count_kind(edit.text, 'coincident') == 1


def test_unbindable_entity_reports_skipped():
    class _Unnamed:
        name = ''

    prop = AutoRelationProposal(
        kind='horizontal', names=('line@0#0',), _entities=(_Unnamed(),),
        _labels=('Line (line 0)',))
    edit = apply_auto_relations(RECT, _placed(), (prop,))
    assert isinstance(edit, Refusal)
    assert edit.message == (
        'Skipped 1 relation(s): the geometry has no name. '
        'Name it in the file (L1 = sk.line(...)) and try again.')


def test_unnamed_preview_label_is_not_at_key():
    from kenforma.ui.sketch_relations import _proposal_identity

    class _Line:
        name = ''
        lineno = 12
        start = object()
        end = object()

    names, labels = _proposal_identity((_Line(),))
    assert labels == ('Line (line 12)',)
    assert names == ('line@12#0',)
    prop = AutoRelationProposal(
        kind='horizontal', names=names, _entities=(_Line(),), _labels=labels)
    assert prop.caption == 'Horizontal: Line (line 12)'
    assert 'line@12' not in prop.caption
    assert prop.key == ('horizontal', ('line@12#0',))


def test_zero_lineno_keys_are_unique():
    from kenforma.ui.sketch_relations import _proposal_identity

    class _Line:
        name = ''
        lineno = 0
        start = object()
        end = object()

    names, labels = _proposal_identity((_Line(), _Line()))
    assert names == ('line@0#0', 'line@0#1')
    assert names[0] != names[1]
    assert labels == ('Line (line 0)', 'Line (line 0)')


def test_partial_skip_appends_unnamed_note():
    kept = [
        item for item in propose_auto_relations(_sketch(RECT))
        if item.kind == 'horizontal'
    ][:1]
    assert kept

    class _Unnamed:
        name = ''

    ghost = AutoRelationProposal(
        kind='vertical', names=('line@0#0',), _entities=(_Unnamed(),),
        _labels=('Line (line 0)',))
    edit = apply_auto_relations(RECT, _placed(), (*kept, ghost))
    assert not isinstance(edit, Refusal), edit
    assert 'sk.horizontal(' in edit.text
    assert edit.summary.startswith('Added 1 relation. Ctrl+Z to undo.')
    assert (
        'Skipped 1 relation(s): the geometry has no name. '
        'Name it in the file (L1 = sk.line(...)) and try again.'
    ) in edit.summary


def test_bind_failure_reports_edit_skip(monkeypatch):
    from kenforma.ui.picking import Refusal as BindRefusal
    from kenforma.ui.sketch_constraint import OverlayLine
    import kenforma.ui.sketch_constraint as constraint_mod

    def boom(source, func_node, entity, used):
        return BindRefusal('nope'), source, func_node, used

    monkeypatch.setattr(constraint_mod, '_bind_entity_name', boom)
    lineno = next(
        i + 1 for i, line in enumerate(INLINE.splitlines())
        if line.lstrip().startswith('sk.line('))
    prop = AutoRelationProposal(
        kind='horizontal',
        names=(f'line@{lineno}#0',),
        _entities=(OverlayLine(
            name='', start_name='', end_name='', lineno=lineno),),
        _labels=(f'Line (line {lineno})',))
    edit = apply_auto_relations(INLINE, _placed(), (prop,))
    assert isinstance(edit, Refusal)
    assert edit.message == 'Skipped 1: could not edit the file there.'


def test_face_sketch_changed_digest_refuses_run_first():
    placed = _face_placed()
    fallback = _last_run_face_sketch()
    dirty = ON_FACE.replace("name='P0'", "name='Orig'")
    proposals = propose_auto_relations(fallback)
    assert proposals
    digest = auto_relations_digest(ON_FACE)
    edit = apply_auto_relations(
        dirty, placed, proposals, preview_digest=digest, fallback=fallback)
    assert isinstance(edit, Refusal)
    assert edit.message == (
        'The file changed since the last run. Run (F5), then add relations again.')
    assert not getattr(edit, 'text', None)


def test_face_apply_status_unknown_when_fallback():
    placed = _face_placed()
    fallback = _last_run_face_sketch()
    proposals = propose_auto_relations(fallback)
    assert proposals
    edit = apply_auto_relations(
        ON_FACE, placed, proposals, fallback=fallback)
    assert not isinstance(edit, Refusal), edit
    assert edit.summary.endswith(
        '⚠ Over-defining status could not be checked.')
    assert edit.summary == auto_relations_status(
        len(proposals), diagnosis_unknown=True)


def test_user_keyerror_on_face_sketch_refuses():
    placed = _face_placed()
    fallback = _last_run_face_sketch()
    broken = ON_FACE.replace(
        "part = Part(name='plate')\n",
        "part = Part(name='plate')\nparams = {'width': 10.0}\n_ = params['wdth']\n",
    )
    got = live_sketch_from_source(broken, placed, fallback=fallback)
    assert isinstance(got, Refusal)
    assert got is not fallback
    assert 'wdth' in str(got)


def test_nameerror_on_face_path_refuses():
    placed = _face_placed()
    fallback = _last_run_face_sketch()
    broken = ON_FACE.replace(
        "part = Part(name='plate')\n",
        "part = Part(name='plate')\nmissing_face_name\n",
    )
    got = live_sketch_from_source(broken, placed, fallback=fallback)
    assert isinstance(got, Refusal)
    assert got is not fallback
    assert 'missing_face_name' in str(got)


def test_nested_rebind_drops_binding():
    sketch = _sketch(NESTED_REBIND)
    horizontals = [
        item for item in propose_auto_relations(sketch)
        if item.kind == 'horizontal' and 'bottom' in item.names
    ]
    assert horizontals
    edit = apply_auto_relations(NESTED_REBIND, _placed(), horizontals)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.horizontal(L1)' not in edit.text
    assert "sk.get_entity('bottom')" in edit.text
    after = _sketch(edit.text)
    named = after.get_entity('bottom')
    assert named is not None
    horiz = [expr for expr in after.constraints if expr.kind == 'horizontal']
    assert horiz
    assert any(named in relation_entities(expr) for expr in horiz)
