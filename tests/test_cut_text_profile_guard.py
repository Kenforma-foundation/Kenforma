"""No-thin ``Part.cut_extrude`` closure guard vs SketchText glyphs.

Plain-tier tests exercise the public cut path and the guard. Volume
and B-rep validity need pythonocc-core and are marked ``occ``.
"""

from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

from kenforma.export.sketch_loops import (
    classify_sketch_profile,
    loop_abs_area_m2,
)
from kenforma.part import Material, Part
from kenforma.part._cut_extrude import (
    _other_cut_boundary_collections,
    refuse_open_profile_without_thin,
    sketch_is_closed_cut_profile,
)
from kenforma.sketch import Sketch, SketchEntity
from kenforma.units import UnitSystem, degree, mm

deg = degree

_OPEN_WITHOUT_THIN = (
    'Part.cut_extrude refuses an open profile without thin.'
)
# Decision 5: the words the user reads, not a substring.
_NO_PROFILE_TO_SWEEP = (
    "Part.cut_extrude(sketch=...) got sketch 'cut', which has no "
    "profile to sweep: 0 point(s) and no line, polyline, circle, "
    "arc, ellipse or curve joining them. A feature built from it "
    "would produce no geometry while still naming faces that no "
    "solid has."
)
_THIN_DRAFT_NEEDS_CLOSED = (
    'Part.cut_extrude thin/draft needs a closed circle, ellipse, '
    'or polyline.'
)
# SketchEntity stores that are not an ordinary cut section. Text is
# the collection the closed-text helper inspects itself.
_NOT_A_CUT_SECTION = frozenset({
    'SketchPoint',
    'SketchText',
    'SketchConstruction',
    'SketchInfiniteLine',
    'SketchPicture',
})


def _part(name='cut_text'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _text_sketch(content, *, construction=False, extra=None):
    sk = _sketch()
    if extra is not None:
        extra(sk)
    sk.text(
        content, at=(0 * mm, 0 * mm), height=10 * mm,
        construction=construction,
    )
    return sk


def _slab_with_cut(cut_builder, *, depth=None, name='CutA', **cut_kwargs):
    part = _part()
    thick = 4.0 * mm

    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
             (40 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='outline',
        )
        return sk

    part.extrude(plate, depth=thick, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=thick)

    @part.sketch(top, name='cut')
    def cut(sk):
        return cut_builder(sk)

    kwargs = dict(cut_kwargs)
    part.cut_extrude(
        cut, depth=depth if depth is not None else thick + 1.0 * mm,
        name=name, **kwargs)
    return part


def _cut_sketch(part, name='cut'):
    for node in part.features:
        if node.kind == 'sketch' and node.name == name:
            return node.params.get('sketch')
    return None


def _letter_cut(sk, letter='A', *, construction=False):
    sk.text(
        letter, at=(8 * mm, 4 * mm), height=10 * mm,
        construction=construction,
    )
    return sk


def _open_slot(sk):
    sk.polyline(
        [(10 * mm, 10 * mm), (30 * mm, 10 * mm)],
        closed=False, name='slot',
    )
    return sk


def _open_slot_and_letter(sk):
    _open_slot(sk)
    return _letter_cut(sk)


def _closed_rect(sk):
    sk.polyline(
        [(10 * mm, 5 * mm), (30 * mm, 5 * mm),
         (30 * mm, 15 * mm), (10 * mm, 15 * mm)],
        name='outline',
    )
    return sk


def _closed_circle(sk):
    sk.circle(sk.point(20 * mm, 10 * mm), 5 * mm, name='hole')
    return sk


def _line_arc_slot(sk, *, x0=15.0, x1=25.0, y=10.0, radius=4.0):
    r = radius
    a = sk.point(x0 * mm, (y - r) * mm)
    b = sk.point(x1 * mm, (y - r) * mm)
    c = sk.point(x1 * mm, (y + r) * mm)
    d = sk.point(x0 * mm, (y + r) * mm)
    sk.line(a, b)
    sk.arc(sk.point(x1 * mm, y * mm), r * mm,
           -90 * deg, 180 * deg, name='slot_r')
    sk.line(c, d)
    sk.arc(sk.point(x0 * mm, y * mm), r * mm,
           90 * deg, 180 * deg, name='slot_l')
    return sk


class TestClosedTextAccepted:
    def test_letter_a_is_a_closed_no_thin_cut(self):
        sk = _text_sketch('A')
        assert sketch_is_closed_cut_profile(sk) is True
        refuse_open_profile_without_thin(sk, None)
        faces = classify_sketch_profile(sk, feature='CutA')
        assert len(faces) == 1
        assert len(faces[0].holes) == 1
        part = _slab_with_cut(_letter_cut)
        assert 'thin' not in part.get_feature('CutA').params
        entity = next(iter(_cut_sketch(part)._texts.values()))
        assert entity.construction is False
        assert len(entity.profile_loops) == 2

    def test_letter_o_preserves_the_counter(self):
        sk = _text_sketch('O')
        assert sketch_is_closed_cut_profile(sk) is True
        refuse_open_profile_without_thin(sk, None)
        faces = classify_sketch_profile(sk, feature='CutO')
        assert len(faces) == 1
        assert len(faces[0].holes) == 1
        part = _slab_with_cut(
            lambda sk: _letter_cut(sk, 'O'), name='CutO')
        entity = next(iter(_cut_sketch(part)._texts.values()))
        assert len(entity.profile_loops) == 2


class TestNotFalselyClosed:
    def test_construction_text_is_not_a_closed_cut(self):
        sk = _text_sketch('A', construction=True)
        assert sketch_is_closed_cut_profile(sk) is False
        with pytest.raises(ValueError) as caught:
            refuse_open_profile_without_thin(sk, None)
        assert str(caught.value) == _OPEN_WITHOUT_THIN
        with pytest.raises(ValueError) as caught:
            _slab_with_cut(
                lambda sk: _letter_cut(sk, construction=True))
        assert str(caught.value) == _NO_PROFILE_TO_SWEEP

    def test_whitespace_text_is_not_a_closed_cut(self):
        sk = _text_sketch(' ')
        assert next(iter(sk._texts.values())).profile_loops == []
        assert sketch_is_closed_cut_profile(sk) is False
        with pytest.raises(ValueError) as caught:
            refuse_open_profile_without_thin(sk, None)
        assert str(caught.value) == _OPEN_WITHOUT_THIN
        with pytest.raises(ValueError) as caught:
            _slab_with_cut(lambda sk: _letter_cut(sk, ' '))
        assert str(caught.value) == _NO_PROFILE_TO_SWEEP

    def test_open_path_without_thin_keeps_the_exact_refusal(self):
        with pytest.raises(ValueError) as caught:
            _slab_with_cut(_open_slot)
        assert str(caught.value) == (
            'Part.cut_extrude refuses an open profile without thin.')

    def test_open_path_is_not_closed_by_a_text_entity(self):
        def extra(sk):
            sk.polyline(
                [(10 * mm, 10 * mm), (30 * mm, 10 * mm)],
                closed=False, name='slot',
            )

        sk = _text_sketch('A', extra=extra)
        assert sketch_is_closed_cut_profile(sk) is False
        with pytest.raises(ValueError) as caught:
            refuse_open_profile_without_thin(sk, None)
        assert str(caught.value) == (
            'Part.cut_extrude refuses an open profile without thin.')
        with pytest.raises(ValueError) as caught:
            _slab_with_cut(_open_slot_and_letter)
        assert str(caught.value) == (
            'Part.cut_extrude refuses an open profile without thin.')

    def test_open_path_with_thin_is_still_accepted(self):
        part = _slab_with_cut(_open_slot, thin=2 * mm, name='Slot')
        assert part.get_feature('Slot').params['thin'] is True

    def test_text_thin_still_needs_a_closed_circle_ellipse_or_polyline(self):
        with pytest.raises(ValueError) as caught:
            _slab_with_cut(_letter_cut, thin=1 * mm)
        assert str(caught.value) == _THIN_DRAFT_NEEDS_CLOSED


def _dict_value_type_name(annotation):
    """``dict[str, Type]`` value type name, or None."""
    if not isinstance(annotation, ast.Subscript):
        return None
    if not (isinstance(annotation.value, ast.Name)
            and annotation.value.id == 'dict'):
        return None
    sl = annotation.slice
    if not (isinstance(sl, ast.Tuple) and len(sl.elts) == 2):
        return None
    val = sl.elts[1]
    if isinstance(val, ast.Name):
        return val.id
    if isinstance(val, ast.Constant) and isinstance(val.value, str):
        return val.value
    return None


def _sketch_init_profile_stores():
    """Profile-bearing ``self._*`` dicts annotated on ``Sketch.__init__``.

    A new ``dict[str, SketchEntity]`` store that is not a point,
    construction wrapper, infinite line, picture, or text must show
    up here — and therefore in the cut-text guard — or this fails.
    """
    sketch_mod = inspect.getmodule(Sketch)
    tree = ast.parse(textwrap.dedent(inspect.getsource(Sketch.__init__)))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AnnAssign):
            continue
        if not isinstance(node.target, ast.Attribute):
            continue
        name = node.target.attr
        typename = _dict_value_type_name(node.annotation)
        if typename is None:
            continue
        cls = getattr(sketch_mod, typename, None)
        if not isinstance(cls, type) or not issubclass(cls, SketchEntity):
            continue
        if typename in _NOT_A_CUT_SECTION:
            continue
        found.append(name)
    return found


class TestGuardCollectionList:
    def test_other_collections_come_from_the_sketch_model(self):
        from kenforma.sketch._spline_loop import _BOUNDARY_COLLECTIONS

        derived = _other_cut_boundary_collections()
        assert derived == tuple(
            name for name in _BOUNDARY_COLLECTIONS if name != '_texts')
        assert '_texts' not in derived
        assert set(derived) == set(_sketch_init_profile_stores())


class TestExistingClosedControls:
    def test_closed_polyline_still_cuts_without_thin(self):
        part = _slab_with_cut(_closed_rect, name='Rect')
        assert 'thin' not in part.get_feature('Rect').params
        assert sketch_is_closed_cut_profile(_cut_sketch(part)) is True

    def test_closed_circle_still_cuts_without_thin(self):
        part = _slab_with_cut(_closed_circle, name='Hole')
        assert 'thin' not in part.get_feature('Hole').params
        assert sketch_is_closed_cut_profile(_cut_sketch(part)) is True

    def test_closed_line_arc_slot_still_cuts_without_thin(self):
        part = _slab_with_cut(_line_arc_slot, name='Slot')
        assert 'thin' not in part.get_feature('Slot').params
        assert sketch_is_closed_cut_profile(_cut_sketch(part)) is True


def _glyph_cut_volume_mm3(part, *, thickness_mm, feature, sketch_name='cut'):
    """Removed volume of a through cut of classified glyph loops.

    The tool is deeper than the plate, so only ``thickness_mm`` of
    material is taken. Area is the even-odd classified face (outer
    minus holes) from the same sampled contours the OCC builder
    extrudes; ``rel=1e-3`` is that Python shoelace against the B-rep
    mass, not a 50 mm3 window.
    """
    faces = classify_sketch_profile(
        _cut_sketch(part, sketch_name), feature=feature)
    area_m2 = 0.0
    for face in faces:
        area_m2 += loop_abs_area_m2(face.outer)
        for hole in face.holes:
            area_m2 -= loop_abs_area_m2(hole)
    return area_m2 * 1e6 * float(thickness_mm)


def _measure(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass())


def _evaluate(part):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    compound, solids = FeatureEvaluator(part).evaluate()
    assert BRepCheck_Analyzer(compound).IsValid()
    return compound, solids


@pytest.mark.occ
class TestCutLetterVolume:
    def test_cut_a_removes_volume_and_stays_valid(self):
        part = _slab_with_cut(_letter_cut)
        compound, _solids = _evaluate(part)
        slab = 40.0 * 20.0 * 4.0
        expected = slab - _glyph_cut_volume_mm3(
            part, thickness_mm=4.0, feature='CutA')
        vol = _measure(compound)
        assert vol == pytest.approx(expected, rel=1e-3)

    def test_cut_o_removes_volume_and_stays_valid(self):
        part = _slab_with_cut(
            lambda sk: _letter_cut(sk, 'O'), name='CutO')
        compound, _solids = _evaluate(part)
        slab = 40.0 * 20.0 * 4.0
        expected = slab - _glyph_cut_volume_mm3(
            part, thickness_mm=4.0, feature='CutO')
        vol = _measure(compound)
        assert vol == pytest.approx(expected, rel=1e-3)
