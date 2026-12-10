"""
tests/test_ui_extrude_conditions_caption_and_copy.py
===================================================
End Conditions schematic caption and Decision 5 refusal copy.

Pure functions — no QApplication, no theme, no OpenCASCADE.
Caption literals and refusal sentences are written here, never
imported from the product module.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    END_BLIND,
    END_MIDPLANE,
    END_TWO_DIRECTION,
    END_UP_TO_FACE,
    END_UP_TO_VERTEX,
    END_UP_TO_BODY,
    KIND_BOSS,
    KIND_CUT,
    ConditionsSpec,
    apply_conditions,
    apply_conditions_to_window,
    list_sketches,
    schematic_description,
    validate_spec,
)


TREE_UNCHANGED = 'The feature was not added. The feature tree is unchanged.'

_BOSS_BLIND_NO_DEPTH = (
    'Schematic — not a B-rep preview. Live geometry is not mutated. '
    '(Boss, Blind, +Z)')


def _spec(**kwargs) -> ConditionsSpec:
    values = dict(
        kind=KIND_BOSS,
        sketch_token='profile',
        sketch_lineno=10,
        end=END_BLIND,
        direction='+Z',
        length_unit='mm',
    )
    values.update(kwargs)
    return ConditionsSpec(**values)


def _part_with_face(ident='Pad.top'):
    return SimpleNamespace(
        named_faces=lambda: (SimpleNamespace(identifier=ident),),
        reference_points=(),
        features=(),
    )


def _assert_refusal(got, message: str) -> None:
    assert isinstance(got, Refusal), got
    assert got.message == message
    assert got.fix == TREE_UNCHANGED


def test_schematic_blind_depth_caption():
    spec = _spec(depth=10.0)
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Boss, Blind, +Z, 10.0 mm)')


def test_schematic_omits_nan_depth():
    spec = _spec(depth=float('nan'))
    assert schematic_description(spec) == _BOSS_BLIND_NO_DEPTH


def test_schematic_omits_inf_depth():
    spec = _spec(depth=float('inf'))
    assert schematic_description(spec) == _BOSS_BLIND_NO_DEPTH


def test_schematic_omits_zero_depth():
    spec = _spec(depth=0.0)
    assert schematic_description(spec) == _BOSS_BLIND_NO_DEPTH


def test_schematic_omits_negative_depth():
    spec = _spec(depth=-2.0)
    assert schematic_description(spec) == _BOSS_BLIND_NO_DEPTH


def test_schematic_cut_midplane_thin_draft():
    spec = _spec(
        kind=KIND_CUT,
        end=END_MIDPLANE,
        direction='-Z',
        depth=5.0,
        thin=True,
        draft=3.0,
        draft_dir='outward',
    )
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Cut, Mid-plane, -Z, 5.0 mm, thin, draft outward)')


def test_schematic_negative_draft_outward_reads_inward():
    spec = _spec(
        kind=KIND_CUT,
        end=END_MIDPLANE,
        direction='-Z',
        depth=5.0,
        thin=True,
        draft=-3.0,
        draft_dir='outward',
    )
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Cut, Mid-plane, -Z, 5.0 mm, thin, draft inward)')


def test_schematic_negative_draft_inward_reads_outward():
    spec = _spec(
        kind=KIND_CUT,
        end=END_MIDPLANE,
        direction='-Z',
        depth=5.0,
        thin=True,
        draft=-3.0,
        draft_dir='inward',
    )
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Cut, Mid-plane, -Z, 5.0 mm, thin, draft outward)')


def test_schematic_omits_zero_draft():
    spec = _spec(
        kind=KIND_CUT,
        end=END_MIDPLANE,
        direction='-Z',
        depth=5.0,
        thin=True,
        draft=0.0,
        draft_dir='outward',
    )
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Cut, Mid-plane, -Z, 5.0 mm, thin)')


def test_schematic_omits_nan_draft():
    spec = _spec(
        kind=KIND_CUT,
        end=END_MIDPLANE,
        direction='-Z',
        depth=5.0,
        thin=True,
        draft=float('nan'),
        draft_dir='outward',
    )
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Cut, Mid-plane, -Z, 5.0 mm, thin)')


def test_schematic_positive_inward_draft_keeps_shipped_caption():
    spec = _spec(direction='-Z', depth=10.0, draft=3.0, draft_dir='inward')
    assert schematic_description(spec) == (
        'Schematic — not a B-rep preview. Live geometry is not mutated. '
        '(Boss, Blind, -Z, 10.0 mm, draft inward)')


def test_refusal_need_sketch():
    got = validate_spec(_spec(sketch_token='', sketch_lineno=10, depth=10.0))
    _assert_refusal(
        got, 'Select a sketch, then apply the end-condition feature.')


def test_refusal_need_vertex():
    got = validate_spec(_spec(end=END_UP_TO_VERTEX, up_to_vertex=''))
    _assert_refusal(
        got, 'Select a reference point that belongs to this part.')


def test_refusal_need_body():
    got = validate_spec(_spec(end=END_UP_TO_BODY, up_to_body=''))
    _assert_refusal(
        got, 'Select a solid body that belongs to this part.')


def test_refusal_need_finite_offset():
    got = validate_spec(
        _spec(end=END_UP_TO_FACE, up_to_face='Pad.top', offset=float('nan')),
        part=_part_with_face(),
    )
    _assert_refusal(got, 'Enter a finite number in the document unit.')


def test_refusal_need_finite_draft_nan():
    got = validate_spec(_spec(depth=10.0, draft=float('nan')))
    _assert_refusal(
        got, 'Draft must be a finite angle inside ±90 degrees.')


def test_refusal_need_finite_draft_ninety_degree():
    got = validate_spec(_spec(depth=10.0, draft=90.0, angle_unit='degree'))
    _assert_refusal(
        got, 'Draft must be a finite angle inside ±90 degrees.')


def test_refusal_need_finite_draft_pi_over_two_radian():
    got = validate_spec(
        _spec(depth=10.0, draft=math.pi / 2, angle_unit='radian'))
    _assert_refusal(
        got, 'Draft must be a finite angle inside ±90 degrees.')


def test_refusal_two_direction_cut():
    got = validate_spec(_spec(kind=KIND_CUT, end=END_TWO_DIRECTION))
    _assert_refusal(
        got,
        'Two-direction extrusion is Part.extrude only — Cut uses Blind or Mid-plane.',
    )


def test_refusal_thin_cut_with_up_to():
    got = validate_spec(
        _spec(
            kind=KIND_CUT,
            end=END_UP_TO_FACE,
            up_to_face='Pad.top',
            thin=True,
            thickness=1.0,
        ),
        part=_part_with_face(),
    )
    _assert_refusal(got, 'A thin cut cannot combine with an up-to target.')


def test_refusal_choose_boss_or_cut():
    got = validate_spec(_spec(kind='join', depth=10.0))
    _assert_refusal(got, 'Choose Boss or Cut.')


def test_refusal_invalid_direction():
    got = validate_spec(_spec(direction='+W', depth=10.0))
    _assert_refusal(
        got, 'Direction must be one of +Z, -Z, +X, -X, +Y, -Y.')


def test_refusal_invalid_thin_direction():
    got = validate_spec(_spec(depth=10.0, thin_dir='sideways'))
    _assert_refusal(
        got, "Thin direction must be 'both', 'inward', or 'outward'.")


def test_refusal_invalid_draft_direction():
    got = validate_spec(_spec(depth=10.0, draft_dir='up'))
    _assert_refusal(
        got, "Draft direction must be 'outward' or 'inward'.")


def test_refusal_no_part():
    got = apply_conditions('', _spec(depth=10.0))
    _assert_refusal(
        got,
        'This file has no Part to add an extrude to. '
        'End-condition extrudes belong in the part file.',
    )


_STAR_PLAIN = """\
from kenforma.units import *
from kenforma.part import Material, Part

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk
"""
_STAR_REBIND = _STAR_PLAIN.rstrip() + '\nmm = inch\n'
_STAR_REFUSAL_MSG = (
    'Star-import of kenforma.units is refused '
    '(line 1: from kenforma.units import *).'
)
_STAR_REFUSAL_FIX = 'Import each unit under its own name.'


def _star_window(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    held = {'text': source, 'undo': []}

    def replace(after, *, label):
        held['undo'].append(held['text'])
        held['text'] = after
        return True

    window = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: held['text']),
        _last_part=result.part,
        _mate_result=None,
        _statusbar=SimpleNamespace(show_error=lambda *_a, **_k: None),
        _replace_feature_source=replace,
    )
    return held, window, result.part


def _star_spec(source: str, part) -> ConditionsSpec:
    lineno = next(
        option.lineno for option in list_sketches(source, part)
        if option.token == 'profile')
    return ConditionsSpec(
        kind=KIND_BOSS,
        sketch_token='profile',
        sketch_lineno=lineno,
        end=END_BLIND,
        depth=5.0,
        name='Boss',
        length_unit='mm',
        angle_unit='degree',
    )


def test_star_import_refused_like_offset_face():
    for source in (_STAR_PLAIN, _STAR_REBIND):
        original = source
        held, window, part = _star_window(source)
        spec = _star_spec(source, part)
        got = apply_conditions(source, spec, part=part)
        assert isinstance(got, Refusal), got
        assert got.message == _STAR_REFUSAL_MSG
        assert got.fix == _STAR_REFUSAL_FIX
        assert source == original
        assert held['text'] == original
        assert held['undo'] == []
        window_got = apply_conditions_to_window(window, spec)
        assert isinstance(window_got, Refusal), window_got
        assert window_got.message == _STAR_REFUSAL_MSG
        assert window_got.fix == _STAR_REFUSAL_FIX
        assert held['text'] == original
        assert len(held['undo']) == 0
        assert source == original
