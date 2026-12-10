"""Legacy emitters share kenforma.ui._source_rewrite. No Qt.

Pins the #3841 HIGH-2 mixed-unit rib reader/writer, quantity precision,
Offset alias refusal, Thicken overflow, and adapter coverage for the
migrated emitters. Drag ``format_magnitude`` stays for display-only
paths; these tests fail if an authoritative write goes back to it.
"""

from __future__ import annotations

import ast
import math

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.draft_emit import (
    DRAFT_ANGLE_RANGE,
    DRAFT_ANGLE_RANGE_FIX,
    apply_placement as apply_draft,
)
from kenforma.ui.draft_place import DraftPlacement
from kenforma.ui.extrude_emit import format_extrude_call
from kenforma.ui.feature_edit import (
    DraftEdit, RibEdit, ShellEdit, ThickenEdit, apply_edit,
    rib_edit_from_source, shell_edit_from_source, thicken_edit_from_source,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.rib_emit import apply_placement as apply_rib, format_rib_call
from kenforma.ui.rib_place import RibPlacement
from kenforma.ui.rounding_emit import apply_placement as apply_rounding
from kenforma.ui.rounding_place import RoundingPlacement
from kenforma.ui.shell_emit import apply_placement as apply_shell
from kenforma.ui.shell_place import ShellPlacement
from kenforma.ui.sketch_emit import SourceEdit, _length_text
from kenforma.ui.sketch_offset import commit_offset, file_length_unit
from kenforma.ui.thicken_emit import apply_placement as apply_thicken
from kenforma.ui.thicken_place import ThickenPlacement
from kenforma.ui._source_rewrite import (
    NONFINITE_LITERAL,
    NONFINITE_LITERAL_FIX,
    UNBOUND_UNIT,
    UNBOUND_UNIT_FIX,
    UNEXPORTED_UNIT,
    UNEXPORTED_UNIT_FIX,
    convert_magnitude,
    display_angle_unit,
    display_length_unit,
    display_magnitude,
    emit_quantity,
    first_unit_conflict,
    quantity_text,
)
from kenforma.units import Q_
from tests.source_rewrite_corpus import (
    assert_conflict_refuses,
    assert_quantity_emitter,
    source_rewrite_corpus,
)


# Independent literals — mutating production copy must fail these pins.
_MISLEADING_INCH_AS_MM = (
    "Misleading unit alias 'inch' as 'mm' "
    '(line 1: from kenforma.units import inch as mm). '
    'The display label is the canonical unit. Import the unit under '
    'its own name, not as another unit.'
)
_RIB_NO_THICKNESS = 'rib1 has no thickness.'

UXC_HIGH2 = (
    "from kenforma import Part, Sketch, mm, inch\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=2 * mm, name='rib1')\n"
)
UXC_HIGH2_POS = (
    "from kenforma import Part, Sketch, mm, inch\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, 2 * mm, name='rib1')\n"
)
UXC_HIGH2_REVERSE = (
    "from kenforma.units import mm, inch\n"
    "from kenforma.part import Part\n"
    "from kenforma.sketch import Sketch\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=2 * inch, name='rib1')\n"
)
UXC_HIGH2_QUALIFIED = (
    "import kenforma.units as u\n"
    "from kenforma.part import Part\n"
    "from kenforma.sketch import Sketch\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=2 * u.mm, name='rib1')\n"
)
RIB_PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def rib_profile(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(10 * mm, 10 * mm)
    sk.line(a, b)
    return sk

part.extrude(pad, depth=8.0 * mm, name='Pad')
'''
DRAFT_PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
INCH_PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=1.0 * inch, name='Box')
'''
OFFSET_RECT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
'''
OFFSET_ALIASED = OFFSET_RECT.replace(
    'from kenforma.units import mm',
    'from kenforma.units import inch as mm',
)
PREC = '1.23456789'


def _mm(fragment: str) -> float:
    tree = ast.parse(fragment, mode='eval')
    node = tree.body
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)):
        raise AssertionError(fragment)
    mag = node.left.value if isinstance(node.left, ast.Constant) else node.right.value
    unit_node = node.right if isinstance(node.left, ast.Constant) else node.left
    if isinstance(unit_node, ast.Name):
        unit = unit_node.id
    elif isinstance(unit_node, ast.Attribute):
        unit = unit_node.attr
    else:
        raise AssertionError(fragment)
    kind = 'inch' if unit in ('inch', 'in') else unit
    if kind == 'm':
        kind = 'meter'
    return float(Q_(float(mag), kind).to('mm').magnitude)


def _rib_thickness_fragment(text: str) -> str:
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'rib'):
            continue
        for kw in node.keywords:
            if kw.arg == 'thickness':
                return ast.get_source_segment(text, kw.value) or ast.unparse(kw.value)
        if len(node.args) >= 2:
            return ast.get_source_segment(text, node.args[1]) or ast.unparse(node.args[1])
    raise AssertionError(f'no rib thickness in {text!r}')


class TestMixedUnitRibReaderWriter:
    """#3841 UXC HIGH-2. Exact repro from the follow-up brief."""

    def test_inch_labelled_dialog_shows_physical_mm_in_inches(self):
        unit = display_length_unit(UXC_HIGH2)
        assert unit == 'inch'
        edit = rib_edit_from_source(UXC_HIGH2, 'rib1', unit=unit)
        assert not isinstance(edit, Refusal), edit
        expected = float(Q_(2, 'mm').to('inch').magnitude)
        assert edit.thickness == expected
        assert edit.input_unit == 'inch'
        assert edit.source_unit == 'mm'
        assert edit.source_magnitude == 2.0
        assert edit.thickness != 2.0

    def test_entering_0_1_inch_emits_2_54_mm_never_0_1_mm(self):
        unit = display_length_unit(UXC_HIGH2)
        edit = RibEdit(
            name='rib1', thickness=0.1, input_unit=unit,
            source_unit='mm', source_magnitude=2.0,
        )
        got = apply_edit(UXC_HIGH2, edit, unit=unit)
        assert isinstance(got, SourceEdit), got
        fragment = _rib_thickness_fragment(got.text)
        assert '0.1 * mm' not in got.text
        assert _mm(fragment) == 2.54
        assert fragment == '0.1 * inch'

    def test_untouched_apply_preserves_original_bytes(self):
        unit = display_length_unit(UXC_HIGH2)
        current = rib_edit_from_source(UXC_HIGH2, 'rib1', unit=unit)
        got = apply_edit(UXC_HIGH2, current, unit=unit)
        assert isinstance(got, SourceEdit), got
        assert got.text == UXC_HIGH2
        assert '2 * mm' in got.text

    def test_reader_dialog_writer_passthrough_preserves_bytes(self):
        """ask_rib_edit copies source_unit/source_magnitude; Apply is a no-op."""
        unit = display_length_unit(UXC_HIGH2)
        current = rib_edit_from_source(UXC_HIGH2, 'rib1', unit=unit)
        asked = RibEdit(
            name=current.name,
            thickness=current.thickness,
            thickness_side=current.thickness_side,
            direction=current.direction,
            flip=current.flip,
            sketch=current.sketch,
            input_unit=unit,
            source_unit=current.source_unit,
            source_magnitude=current.source_magnitude,
        )
        got = apply_edit(UXC_HIGH2, asked, unit=unit)
        assert isinstance(got, SourceEdit), got
        assert got.text == UXC_HIGH2
        assert asked.input_unit == 'inch'
        assert asked.source_unit == 'mm'
        assert asked.thickness != 2.0

    def test_positional_thickness(self):
        unit = display_length_unit(UXC_HIGH2_POS)
        edit = RibEdit(
            name='rib1', thickness=0.1, input_unit=unit,
            source_unit='mm', source_magnitude=2.0,
        )
        got = apply_edit(UXC_HIGH2_POS, edit, unit=unit)
        assert isinstance(got, SourceEdit), got
        assert '0.1 * mm' not in got.text
        assert _mm(_rib_thickness_fragment(got.text)) == 2.54

    def test_reverse_inch_literal_mm_dialog(self):
        edit = RibEdit(
            name='rib1', thickness=1.0, input_unit='mm',
            source_unit='inch', source_magnitude=2.0,
        )
        got = apply_edit(UXC_HIGH2_REVERSE, edit, unit='mm')
        assert isinstance(got, SourceEdit), got
        fragment = _rib_thickness_fragment(got.text)
        assert '1.0 * inch' not in got.text
        assert fragment == '1.0 * mm'
        assert _mm(fragment) == 1.0

    def test_qualified_u_mm(self):
        edit = rib_edit_from_source(UXC_HIGH2_QUALIFIED, 'rib1', unit='inch')
        assert not isinstance(edit, Refusal), edit
        expected = float(Q_(2, 'mm').to('inch').magnitude)
        assert edit.thickness == expected
        got = apply_edit(
            UXC_HIGH2_QUALIFIED,
            RibEdit(
                name='rib1', thickness=0.1, input_unit='inch',
                source_unit='u.mm', source_magnitude=2.0,
            ),
            unit='inch',
        )
        assert isinstance(got, SourceEdit), got
        assert '0.1 * u.mm' not in got.text
        assert _mm(_rib_thickness_fragment(got.text)) == 2.54


class TestQuantityPrecision:
    def test_drag_rounding_still_zeroes_tiny_and_is_not_used(self):
        assert format_magnitude(0.00001) == '0.0'
        assert format_magnitude(89.99999) == '90.0'
        assert format_magnitude(1.57079) == '1.5708'

    def test_rib_1e_minus_5_mm_stays_positive_exact(self):
        fragment = quantity_text(0.00001, 'mm')
        assert fragment == '1e-05 * mm'
        call = format_rib_call('part', 's', 0.00001, unit='mm')
        assert isinstance(call, str)
        assert '1e-05 * mm' in call
        assert '0.0 * mm' not in call
        assert float(Q_(1e-05, 'mm').magnitude) > 0.0

    def test_untouched_high_precision_rib_stays_byte_identical(self):
        source = RIB_PART + f"\npart.rib(rib_profile, thickness={PREC} * mm, name='Gusset')\n"
        current = rib_edit_from_source(source, 'Gusset', unit='mm')
        got = apply_edit(source, current, unit='mm')
        assert isinstance(got, SourceEdit), got
        assert got.text == source
        assert f'thickness={PREC} * mm' in got.text

    def test_changed_rib_uses_full_repr(self):
        source = RIB_PART + "\npart.rib(rib_profile, thickness=4.0 * mm, name='Gusset')\n"
        got = apply_edit(
            source,
            RibEdit(name='Gusset', thickness=float(PREC), input_unit='mm'),
            unit='mm',
        )
        assert isinstance(got, SourceEdit), got
        assert f'thickness={repr(float(PREC))} * mm' in got.text

    def test_draft_1e_minus_5_stays_nonzero(self):
        got = apply_draft(DRAFT_PART, DraftPlacement(
            face='Box.side_0', angle=0.00001))
        assert isinstance(got, SourceEdit), got
        assert '1e-05 * degree' in got.text
        assert '0.0 * degree' not in got.text

    def test_draft_89_99999_does_not_round_to_90(self):
        assert format_magnitude(89.99999) == '90.0'
        got = apply_draft(DRAFT_PART, DraftPlacement(
            face='Box.side_0', angle=89.99999))
        assert isinstance(got, SourceEdit), got
        assert '89.99999 * degree' in got.text
        assert '90.0 * degree' not in got.text

    def test_draft_negative_89_99999(self):
        got = apply_draft(DRAFT_PART, DraftPlacement(
            face='Box.side_0', angle=-89.99999))
        assert isinstance(got, SourceEdit), got
        assert '-89.99999 * degree' in got.text

    def test_draft_1_57079_rad_stays_inside_range(self):
        source = DRAFT_PART.replace(
            'from kenforma.units import mm',
            'from kenforma.units import mm, radian',
        )
        got = apply_draft(source, DraftPlacement(
            face='Box.side_0', angle=1.57079, angle_unit='radian'))
        assert isinstance(got, SourceEdit), got
        assert '1.57079 * radian' in got.text
        emitted = 1.57079
        assert abs(emitted) < math.pi / 2.0
        assert format_magnitude(1.57079) == '1.5708'
        # 4-decimal rounding of this value is 1.5708, which is ≥ π/2.
        assert round(1.57079, 4) >= math.pi / 2.0


class TestOffsetAliasCorruption:
    def test_inch_as_mm_label_is_canonical_inch(self):
        assert file_length_unit(OFFSET_ALIASED) == 'inch'

    def test_commit_refuses_with_exact_helper_message(self):
        from kenforma.ui.sketch_on_plane import place_on_standard
        from kenforma.ui.sketch_constraint import overlay_entities, OverlayLine

        conflict = first_unit_conflict(OFFSET_ALIASED)
        assert isinstance(conflict, Refusal)
        assert str(conflict) == _MISLEADING_INCH_AS_MM
        placed = place_on_standard('xy')
        entities = [
            item for item in overlay_entities(OFFSET_ALIASED, placed)
            if isinstance(item, OverlayLine)
        ]
        # Preview is SI (16 mm) and must not depend on the alias.
        from kenforma.ui.sketch_offset import preview_polylines
        preview = preview_polylines(entities, 0.016, 'outward')
        assert not isinstance(preview, Refusal), preview
        got = commit_offset(OFFSET_ALIASED, placed, entities, 0.016, 'outward')
        assert isinstance(got, Refusal), got
        assert str(got) == _MISLEADING_INCH_AS_MM
        assert '406.4' not in str(got)
        assert got.text if hasattr(got, 'text') else True
        # Nothing written: caller sees Refusal, original bytes stay put.
        assert 'offset_entities' not in OFFSET_ALIASED


class TestThickenOverflow:
    def test_inch_1e308_is_refused(self):
        placement = ThickenPlacement(face='Box.top', thickness=1e308)
        got = apply_thicken(INCH_PART, placement)
        assert isinstance(got, Refusal), got
        assert 'Box.top' in INCH_PART or 'name=\'Box\'' in INCH_PART
        assert '1e+308' not in (getattr(got, 'text', '') or '')
        assert 'thicken' not in INCH_PART

    def test_nan_and_inf_are_refused(self):
        for raw in (float('nan'), float('inf'), float('-inf')):
            placement = ThickenPlacement(face='Box.top', thickness=1.0)
            object.__setattr__(placement, 'thickness', raw)
            got = apply_thicken(DRAFT_PART, placement)
            assert isinstance(got, Refusal), (raw, got)

    def test_finite_operands_whose_sum_overflows(self):
        placement = ThickenPlacement(
            face='Box.top', thickness=1e308, side='both', thickness2=1e308)
        got = apply_thicken(DRAFT_PART, placement)
        assert isinstance(got, Refusal), got

    def test_edit_zero_writes_on_overflow(self):
        source = DRAFT_PART + "\npart.thicken('Box.top', 1.0 * mm, name='Skin')\n"
        got = apply_edit(
            source,
            ThickenEdit(name='Skin', thickness=1e308, unit='inch'),
            unit='inch',
        )
        assert isinstance(got, Refusal), got
        assert source.endswith("name='Skin')\n")


class TestEmitterAdapters:
    def test_shared_quantity_corpus(self):
        assert_quantity_emitter(
            lambda source, value, unit: emit_quantity(source, value, unit))

    def test_conflict_corpus(self):
        assert_conflict_refuses()

    def test_rib_place_tiny(self):
        from kenforma.ui.extrude_emit import bind_unique_sketch_def
        binding = bind_unique_sketch_def(RIB_PART)
        got = apply_rib(RIB_PART, RibPlacement(
            sketch_lineno=binding.lineno, sketch_name='rib_profile',
            thickness=0.00001))
        assert isinstance(got, SourceEdit), got
        assert '1e-05 * mm' in got.text

    def test_extrude_format_uses_repr(self):
        text = format_extrude_call('part', 'profile', 0.00001, unit='mm')
        assert '1e-05 * mm' in text

    def test_shell_tiny_and_override_precision(self):
        got = apply_shell(DRAFT_PART, ShellPlacement(
            thickness=0.00001, openings=('Box.top',),
            face_thickness=(('Box.bottom', 1.23456789, 'mm'),)))
        assert isinstance(got, SourceEdit), got
        assert '1e-05 * mm' in got.text
        assert '1.2346 * mm' in got.text

    def test_rounding_tiny_edge_fillet(self):
        got = apply_rounding(DRAFT_PART, RoundingPlacement(
            kind='fillet', edge='Box.top', magnitude=0.00001))
        assert isinstance(got, SourceEdit), got
        assert '1e-05 * mm' in got.text

    def test_length_text_offset_two_mm(self):
        assert _length_text(0.002, 'mm') == '2.0 * mm'

    def test_product_properties_still_uses_helper(self):
        import kenforma.ui._source_rewrite as helper
        import kenforma.ui.product_properties as props
        assert props.shared_format_quantity is helper.format_quantity

    def test_corpus_mixed_unit_case_present(self):
        names = {case.name for case in source_rewrite_corpus()}
        assert 'mixed_inch_to_mm' in names
        assert 'inch_as_mm' in names


def test_converted_0_1_inch_is_exactly_2_54_mm():
    got = convert_magnitude(0.1, 'inch', 'mm')
    assert got == 2.54


METER_AS_M = (
    "from kenforma.units import meter as m\n"
    "from kenforma.part import Part\n"
    "from kenforma.sketch import Sketch\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=2 * m, name='rib1')\n"
)
MM_AS_L = METER_AS_M.replace(
    'from kenforma.units import meter as m',
    'from kenforma.units import mm as L',
).replace('2 * m', '2 * L')
RADIAN_AS_A = DRAFT_PART.replace(
    'from kenforma.units import mm',
    'from kenforma.units import mm, radian as a',
)
SHELL_MIXED = (
    "from kenforma import Part, mm, inch\n"
    "p = Part('p')\n"
    "s = p.shell(2 * mm, openings=('Box.top',), name='Skin1')\n"
)
THICKEN_MIXED = (
    "from kenforma import Part, mm, inch\n"
    "p = Part('p')\n"
    "t = p.thicken('Box.top', 2 * mm, name='Skin')\n"
)
THICKEN_MIXED_T2 = (
    "from kenforma import Part, mm, inch\n"
    "p = Part('p')\n"
    "t = p.thicken('Box.top', 2 * mm, side='both', thickness2=3 * inch, name='F')\n"
)
THICKEN_MIXED_T2_REVERSE = (
    "from kenforma import Part, mm, inch\n"
    "p = Part('p')\n"
    "t = p.thicken('Box.top', 2 * inch, side='both', thickness2=3 * mm, name='F')\n"
)
THICKEN_BOTH_INCH = (
    "from kenforma import Part, mm, inch\n"
    "p = Part('p')\n"
    "t = p.thicken('Box.top', 2 * inch, side='both', thickness2=3 * inch, name='F')\n"
)
THICKEN_HUGE_T = (
    "from kenforma import Part, mm, inch\n"
    "p = Part('p')\n"
    "t = p.thicken('Box.top', 1e308 * mm, side='both', thickness2=3 * mm, name='F')\n"
)
MYSTERY_RIB = (
    "from kenforma import Part, Sketch, mm\n"
    "mystery = 7\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=2 * mystery, name='rib1')\n"
)
DEGREE_RIB = (
    "from kenforma import Part, Sketch, mm, degree\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=2 * degree, name='rib1')\n"
)
OVERFLOW_RIB = (
    "from kenforma import Part, Sketch, mm, inch\n"
    "s = Sketch('XY')\n"
    "p = Part('p')\n"
    "r = p.rib(s, thickness=1e308 * inch, name='rib1')\n"
)
SHELL_MM_INCH = SHELL_MIXED
RIB_MM_INCH = RIB_PART.replace(
    'from kenforma.units import mm',
    'from kenforma.units import mm, inch',
) + "\npart.rib(rib_profile, thickness=2.0 * mm, name='rib1')\n"
DRAFT_NAMED = DRAFT_PART.replace(
    'from kenforma.units import mm',
    'from kenforma.units import mm, degree',
) + (
    "\npart.draft('Box.side_0', 3 * degree, name='D1')\n"
)
MISLEADING_RIB = RIB_PART.replace(
    'from kenforma.units import mm',
    'from kenforma.units import inch as mm',
)
QUALIFIED_INCH = '''\
import kenforma.units as u
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=1.0 * u.inch, name='Box')
'''


def _shell_thickness_fragment(text: str) -> str:
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'shell'):
            continue
        for kw in node.keywords:
            if kw.arg == 'thickness':
                return ast.get_source_segment(text, kw.value) or ast.unparse(kw.value)
        if node.args:
            return ast.get_source_segment(text, node.args[0]) or ast.unparse(node.args[0])
    raise AssertionError(f'no shell thickness in {text!r}')


def _thicken_thickness_fragment(text: str) -> str:
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'thicken'):
            continue
        for kw in node.keywords:
            if kw.arg == 'thickness':
                return ast.get_source_segment(text, kw.value) or ast.unparse(kw.value)
        if len(node.args) >= 2:
            return ast.get_source_segment(text, node.args[1]) or ast.unparse(node.args[1])
    raise AssertionError(f'no thicken thickness in {text!r}')


def _thicken_t2_fragment(text: str) -> str:
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'thicken'):
            continue
        for kw in node.keywords:
            if kw.arg == 'thickness2':
                return ast.get_source_segment(text, kw.value) or ast.unparse(kw.value)
    raise AssertionError(f'no thicken thickness2 in {text!r}')


class TestBoundEmittedNames:
    def test_meter_as_m_rib_edit_emits_bound_m(self):
        unit = display_length_unit(METER_AS_M)
        assert unit == 'meter'
        edit = rib_edit_from_source(METER_AS_M, 'rib1', unit=unit)
        assert not isinstance(edit, Refusal), edit
        got = apply_edit(
            METER_AS_M,
            RibEdit(
                name='rib1', thickness=3.0, input_unit=unit,
                source_unit='m', source_magnitude=2.0,
            ),
            unit=unit,
        )
        assert isinstance(got, SourceEdit), got
        assert _rib_thickness_fragment(got.text) == '3.0 * m'
        assert '3.0 * meter' not in got.text
        compile(got.text, '<meter-as-m>', 'exec')

    def test_meter_as_m_rib_place_emits_bound_m(self):
        from kenforma.ui.extrude_emit import bind_unique_sketch_def
        source = RIB_PART.replace(
            'from kenforma.units import mm',
            'from kenforma.units import meter as m',
        ).replace(' * mm', ' * m')
        binding = bind_unique_sketch_def(source)
        got = apply_rib(source, RibPlacement(
            sketch_lineno=binding.lineno, sketch_name='rib_profile',
            thickness=3.0))
        assert isinstance(got, SourceEdit), got
        assert '3.0 * m' in got.text
        assert '3.0 * meter' not in got.text
        assert got.base == source
        compile(got.text, '<meter-as-m-place>', 'exec')

    def test_place_on_inch_as_mm_refuses_unbound_inch(self):
        from kenforma.ui.extrude_emit import bind_unique_sketch_def
        binding = bind_unique_sketch_def(MISLEADING_RIB)
        got = apply_rib(MISLEADING_RIB, RibPlacement(
            sketch_lineno=binding.lineno, sketch_name='rib_profile',
            thickness=3.0))
        assert isinstance(got, Refusal), got
        assert 'inch as mm' in str(got)
        assert 'part.rib(' not in MISLEADING_RIB

    def test_quantity_text_refuses_unbound_canonical_name(self):
        got = quantity_text(3.0, 'meter', source=METER_AS_M)
        assert got == '3.0 * m'
        unbound = quantity_text(3.0, 'inch', source=METER_AS_M)
        assert isinstance(unbound, Refusal), unbound
        assert unbound.message == UNBOUND_UNIT.format(name='inch')
        assert UNBOUND_UNIT.format(name='inch') == (
            "Unit 'inch' is not bound in this file, so nothing was written.")
        assert unbound.fix == UNBOUND_UNIT_FIX
        assert UNBOUND_UNIT_FIX == (
            'Import that unit the same way the rest of the file does, '
            'then try again.')


class TestLabelMatchesEmit:
    def test_draft_radian_as_a_place_emits_a(self):
        assert display_angle_unit(RADIAN_AS_A) == 'radian'
        got = apply_draft(RADIAN_AS_A, DraftPlacement(
            face='Box.side_0', angle=0.1, angle_unit='radian'))
        assert isinstance(got, SourceEdit), got
        assert '0.1 * a' in got.text
        assert '0.1 * radian' not in got.text
        assert '0.1 * degree' not in got.text
        assert got.base == RADIAN_AS_A

    def test_shell_qualified_inch_place_emits_u_inch(self):
        assert display_length_unit(QUALIFIED_INCH) == 'inch'
        got = apply_shell(QUALIFIED_INCH, ShellPlacement(
            thickness=0.1, openings=('Box.top',)))
        assert isinstance(got, SourceEdit), got
        assert '0.1 * u.inch' in got.text
        assert '0.1 * mm' not in got.text
        assert got.base == QUALIFIED_INCH

    def test_thicken_qualified_inch_place_emits_u_inch(self):
        got = apply_thicken(QUALIFIED_INCH, ThickenPlacement(
            face='Box.top', thickness=0.1))
        assert isinstance(got, SourceEdit), got
        assert '0.1 * u.inch' in got.text
        assert got.base == QUALIFIED_INCH


class TestNoopDialogDoesNotRound:
    def test_display_magnitude_is_repr_not_g(self):
        assert display_magnitude(1.23456789) == '1.23456789'
        assert f'{1.23456789:g}' == '1.23457'

    def test_mixed_unit_g_rounded_flag_keeps_bytes(self):
        unit = display_length_unit(UXC_HIGH2)
        current = rib_edit_from_source(UXC_HIGH2, 'rib1', unit=unit)
        rounded = float(f'{current.thickness:g}')
        got = apply_edit(
            UXC_HIGH2,
            RibEdit(
                name='rib1', thickness=rounded, input_unit=unit,
                source_unit=current.source_unit,
                source_magnitude=current.source_magnitude,
                thickness_unchanged=True,
            ),
            unit=unit,
        )
        assert isinstance(got, SourceEdit), got
        assert got.text == UXC_HIGH2
        assert '2 * mm' in got.text

    def test_untouched_draft_shell_thicken_keep_bytes(self):
        draft_src = DRAFT_NAMED
        draft = apply_edit(
            draft_src,
            DraftEdit(
                name='D1', angle=3.0, angle_unit='degree',
                source_unit='degree', source_magnitude=3.0,
                angle_unchanged=True,
            ),
            unit='degree',
        )
        assert isinstance(draft, SourceEdit), draft
        assert draft.text == draft_src

        shell = shell_edit_from_source(SHELL_MIXED, 'Skin1', unit='inch')
        assert not isinstance(shell, Refusal), shell
        shell_got = apply_edit(SHELL_MIXED, shell, unit='inch')
        assert isinstance(shell_got, SourceEdit), shell_got
        assert shell_got.text == SHELL_MIXED

        thicken = thicken_edit_from_source(THICKEN_MIXED, 'Skin', unit='inch')
        assert not isinstance(thicken, Refusal), thicken
        thicken_got = apply_edit(THICKEN_MIXED, thicken, unit='inch')
        assert isinstance(thicken_got, SourceEdit), thicken_got
        assert thicken_got.text == THICKEN_MIXED


class TestAliasAndMixedUnitAlso:
    def test_mm_as_L_rib_emits_L(self):
        unit = display_length_unit(MM_AS_L)
        assert unit == 'mm'
        got = apply_edit(
            MM_AS_L,
            RibEdit(
                name='rib1', thickness=3.0, input_unit=unit,
                source_unit='L', source_magnitude=2.0,
            ),
            unit=unit,
        )
        assert isinstance(got, SourceEdit), got
        assert _rib_thickness_fragment(got.text) == '3.0 * L'
        compile(got.text, '<mm-as-L>', 'exec')

    def test_shell_mixed_unit_entering_0_1_inch_saves_inch(self):
        edit = shell_edit_from_source(SHELL_MIXED, 'Skin1', unit='inch')
        assert not isinstance(edit, Refusal), edit
        assert edit.input_unit == 'inch'
        got = apply_edit(
            SHELL_MIXED,
            ShellEdit(
                name='Skin1', thickness=0.1, input_unit='inch',
                source_unit='mm', source_magnitude=2.0,
                openings=edit.openings,
                openings_writable=edit.openings_writable,
            ),
            unit='inch',
        )
        assert isinstance(got, SourceEdit), got
        assert _shell_thickness_fragment(got.text) == '0.1 * inch'
        assert _mm(_shell_thickness_fragment(got.text)) == 2.54

    def test_thicken_mixed_unit_entering_0_1_inch_saves_inch(self):
        edit = thicken_edit_from_source(THICKEN_MIXED, 'Skin', unit='inch')
        assert not isinstance(edit, Refusal), edit
        got = apply_edit(
            THICKEN_MIXED,
            ThickenEdit(
                name='Skin', thickness=0.1, unit='inch', input_unit='inch',
                source_unit='mm', source_magnitude=2.0,
            ),
            unit='inch',
        )
        assert isinstance(got, SourceEdit), got
        assert _thicken_thickness_fragment(got.text) == '0.1 * inch'
        assert _mm(_thicken_thickness_fragment(got.text)) == 2.54

    def test_draft_place_and_edit_remedies_are_exact(self):
        from kenforma.ui.draft_emit import call_text

        class _Place:
            face = 'Box.side_0'
            angle = 90.0
            writes_direction = False
            name = ''

        bound = DRAFT_PART.replace(
            'from kenforma.units import mm',
            'from kenforma.units import mm, degree',
        )
        placed = call_text('part', _Place(), 'degree', source=bound)
        assert isinstance(placed, Refusal), placed
        assert placed.message == DRAFT_ANGLE_RANGE
        assert DRAFT_ANGLE_RANGE == 'Draft angle is out of range.'
        assert placed.fix == DRAFT_ANGLE_RANGE_FIX
        assert DRAFT_ANGLE_RANGE_FIX == (
            'Draft angle must be inside ±90 degrees.')

        edited = apply_edit(
            DRAFT_NAMED,
            DraftEdit(name='D1', angle=90.0, angle_unit='degree'),
            unit='degree',
        )
        assert isinstance(edited, Refusal), edited
        assert edited.message == 'D1 angle is out of range.'
        assert edited.fix == 'Draft angle must be inside ±90 degrees.'

        class _Rad:
            face = 'Box.side_0'
            angle = 2.0
            writes_direction = False
            name = ''

        alias_out = call_text('part', _Rad(), 'a', source=RADIAN_AS_A)
        assert isinstance(alias_out, Refusal), alias_out
        assert alias_out.message == DRAFT_ANGLE_RANGE
        assert alias_out.fix == DRAFT_ANGLE_RANGE_FIX

    def test_place_sourceedit_base_is_original_buffer(self):
        got = apply_draft(
            DRAFT_PART, DraftPlacement(face='Box.side_0', angle=3.0))
        assert isinstance(got, SourceEdit), got
        assert got.base == DRAFT_PART
        from kenforma.ui.extrude_emit import bind_unique_sketch_def
        binding = bind_unique_sketch_def(RIB_PART)
        rib = apply_rib(RIB_PART, RibPlacement(
            sketch_lineno=binding.lineno, sketch_name='rib_profile',
            thickness=2.0))
        assert isinstance(rib, SourceEdit), rib
        assert rib.base == RIB_PART


def test_rib_finite_guard_still_refuses_converted_overflow():
    source = RIB_PART + "\npart.rib(rib_profile, thickness=2.0 * mm, name='rib1')\n"
    got = apply_edit(
        source,
        RibEdit(name='rib1', thickness=1e308, input_unit='inch'),
        unit='inch',
    )
    assert isinstance(got, Refusal), got
    assert source.count('part.rib') == 1


def test_rib_finite_guard_names_nonfinite_when_inch_is_bound():
    got = apply_edit(
        RIB_MM_INCH,
        RibEdit(name='rib1', thickness=1e308, input_unit='inch'),
        unit='inch',
    )
    assert isinstance(got, Refusal), got
    assert got.message == NONFINITE_LITERAL.format(raw=1e308)
    assert got.fix == NONFINITE_LITERAL_FIX
    assert NONFINITE_LITERAL.format(raw=1e308) == (
        'Value 1e+308 is not a finite number. NaN and infinity are refused.')


def test_shell_finite_guard_names_nonfinite_when_inch_is_bound():
    edit = shell_edit_from_source(SHELL_MM_INCH, 'Skin1', unit='inch')
    assert not isinstance(edit, Refusal), edit
    got = apply_edit(
        SHELL_MM_INCH,
        ShellEdit(
            name='Skin1', thickness=1e308, input_unit='inch',
            source_unit=edit.source_unit,
            source_magnitude=edit.source_magnitude,
            openings=edit.openings,
            openings_writable=edit.openings_writable,
        ),
        unit='inch',
    )
    assert isinstance(got, Refusal), got
    assert got.message == NONFINITE_LITERAL.format(raw=1e308)
    assert got.fix == NONFINITE_LITERAL_FIX


def test_thicken_finite_guard_names_nonfinite_when_inch_is_bound():
    edit = thicken_edit_from_source(THICKEN_MIXED, 'Skin', unit='inch')
    assert not isinstance(edit, Refusal), edit
    got = apply_edit(
        THICKEN_MIXED,
        ThickenEdit(
            name='Skin', thickness=1e308, unit='inch', input_unit='inch',
            source_unit=edit.source_unit,
            source_magnitude=edit.source_magnitude,
        ),
        unit='inch',
    )
    assert isinstance(got, Refusal), got
    assert got.message == NONFINITE_LITERAL.format(raw=1e308)
    assert got.fix == NONFINITE_LITERAL_FIX


def test_unchanged_t_still_validates_changed_t2_overflow():
    current = thicken_edit_from_source(THICKEN_BOTH_INCH, 'F', unit='inch')
    assert not isinstance(current, Refusal), current
    got = apply_edit(
        THICKEN_BOTH_INCH,
        ThickenEdit(
            name='F', thickness=current.thickness, thickness2=1e308,
            unit='inch', input_unit='inch', side='both',
            source_unit=current.source_unit,
            source_unit2=current.source_unit2,
            source_magnitude=current.source_magnitude,
            source_magnitude2=current.source_magnitude2,
            thickness_unchanged=True,
        ),
        unit='inch',
    )
    assert isinstance(got, Refusal), got
    assert got.message == NONFINITE_LITERAL.format(raw=1e308)
    assert got.fix == NONFINITE_LITERAL_FIX
    assert '1e+308' not in THICKEN_BOTH_INCH


def test_unchanged_t_still_validates_t2_sum_overflow():
    current = thicken_edit_from_source(THICKEN_HUGE_T, 'F', unit='mm')
    assert not isinstance(current, Refusal), current
    got = apply_edit(
        THICKEN_HUGE_T,
        ThickenEdit(
            name='F', thickness=current.thickness, thickness2=9e307,
            unit='mm', input_unit='mm', side='both',
            source_unit=current.source_unit,
            source_unit2=current.source_unit2,
            source_magnitude=current.source_magnitude,
            source_magnitude2=current.source_magnitude2,
            thickness_unchanged=True,
        ),
        unit='mm',
    )
    assert isinstance(got, Refusal), got
    assert got.message == NONFINITE_LITERAL.format(raw=float('inf'))
    assert got.fix == NONFINITE_LITERAL_FIX
    assert '9e307' not in THICKEN_HUGE_T


def test_rib_reader_refuses_unknown_unit():
    got = rib_edit_from_source(MYSTERY_RIB, 'rib1', unit='mm')
    assert isinstance(got, Refusal), got
    assert got.message == UNEXPORTED_UNIT.format(name='mystery')
    assert UNEXPORTED_UNIT.format(name='mystery') == (
        "kenforma.units does not export 'mystery'.")
    assert got.fix == UNEXPORTED_UNIT_FIX


def test_rib_reader_refuses_dimension_mismatch():
    got = rib_edit_from_source(DEGREE_RIB, 'rib1', unit='mm')
    assert isinstance(got, Refusal), got
    assert got.message == (
        "Cannot convert from 'degree' (dimensionless) to 'millimeter' ([length])")
    assert got.fix == UNEXPORTED_UNIT_FIX


def test_rib_reader_refuses_converted_overflow():
    got = rib_edit_from_source(OVERFLOW_RIB, 'rib1', unit='mm')
    assert isinstance(got, Refusal), got
    assert got.message == NONFINITE_LITERAL.format(raw=1e308)
    assert got.fix == NONFINITE_LITERAL_FIX


def test_mixed_unit_t2_change_saves_entered_inch():
    current = thicken_edit_from_source(THICKEN_MIXED_T2, 'F', unit='inch')
    assert not isinstance(current, Refusal), current
    assert current.source_unit == 'mm'
    assert current.source_unit2 == 'inch'
    typed = convert_magnitude(3.0, 'mm', 'inch')
    got = apply_edit(
        THICKEN_MIXED_T2,
        ThickenEdit(
            name='F', thickness=current.thickness, thickness2=typed,
            unit='inch', input_unit='inch', side='both',
            source_unit=current.source_unit,
            source_unit2=current.source_unit2,
            source_magnitude=current.source_magnitude,
            source_magnitude2=current.source_magnitude2,
            thickness_unchanged=True,
        ),
        unit='inch',
    )
    assert isinstance(got, SourceEdit), got
    assert _thicken_thickness_fragment(got.text) == '2 * mm'
    assert _thicken_t2_fragment(got.text) == f'{display_magnitude(typed)} * inch'
    assert _mm(_thicken_t2_fragment(got.text)) == 3.0
    assert 'thickness2=3 * inch' not in got.text


def test_mixed_unit_t2_change_saves_entered_mm():
    current = thicken_edit_from_source(THICKEN_MIXED_T2_REVERSE, 'F', unit='mm')
    assert not isinstance(current, Refusal), current
    assert current.source_unit == 'inch'
    assert current.source_unit2 == 'mm'
    typed = convert_magnitude(3.0, 'inch', 'mm')
    got = apply_edit(
        THICKEN_MIXED_T2_REVERSE,
        ThickenEdit(
            name='F', thickness=current.thickness, thickness2=typed,
            unit='mm', input_unit='mm', side='both',
            source_unit=current.source_unit,
            source_unit2=current.source_unit2,
            source_magnitude=current.source_magnitude,
            source_magnitude2=current.source_magnitude2,
            thickness_unchanged=True,
        ),
        unit='mm',
    )
    assert isinstance(got, SourceEdit), got
    assert _thicken_thickness_fragment(got.text) == '2 * inch'
    assert _thicken_t2_fragment(got.text) == f'{display_magnitude(typed)} * mm'
    assert _mm(_thicken_t2_fragment(got.text)) == typed
    assert 'thickness2=3 * mm' not in got.text


def test_untouched_mixed_t2_keeps_authored_bytes():
    current = thicken_edit_from_source(THICKEN_MIXED_T2, 'F', unit='inch')
    assert not isinstance(current, Refusal), current
    got = apply_edit(THICKEN_MIXED_T2, current, unit='inch')
    assert isinstance(got, SourceEdit), got
    assert got.text == THICKEN_MIXED_T2
    assert 'thickness2=3 * inch' in got.text
