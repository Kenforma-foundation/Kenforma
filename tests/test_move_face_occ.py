"""
tests/test_move_face_occ.py
===========================
B-rep for ``Part.move_face`` on a 20×20×10 mm box: closed valid
solids and analytic volumes.

Requires pythonocc-core.

Run with:
    pytest tests/test_move_face_occ.py -v
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for move-face B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.part.face_ops import (
    IN_PLANE_MOVE, MIN_THICKNESS_MM, MOVE_FACE_COLLAPSE,
    MOVE_FACE_SLIVER, NO_BODY_MOVE, NOT_PLANAR,
)
from kenforma.units import UnitSystem, degree, mm

from tests.test_face_ops_occ import (
    _bbox, _evaluate, _inject, _is_closed, _is_valid, _volume,
)


_BOX_XY_MM = 20.0
_BOX_Z_MM = 10.0
_BOX_MM3 = _BOX_XY_MM * _BOX_XY_MM * _BOX_Z_MM
_SLAB_MM = 2.0
_SLAB_MM3 = _BOX_XY_MM * _BOX_XY_MM * _SLAB_MM
_VOL_OUT_MM3 = _BOX_MM3 + _SLAB_MM3
_VOL_IN_MM3 = _BOX_MM3 - _SLAB_MM3
_VOL_SIDE_MM3 = _BOX_MM3 + _BOX_XY_MM * _BOX_Z_MM * _SLAB_MM
_VOL_TOL_MM3 = 1e-2


def _box20(*, translate=None, face='Boss.top', name='Slide'):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if translate is not None:
        part.move_face(face, translate, name=name)
    return part


class TestMoveFaceBrep:

    def test_box_without_move_has_the_analytic_volume(self):
        shape = _evaluate(_box20())
        assert _volume(shape) == pytest.approx(_BOX_MM3, abs=_VOL_TOL_MM3)

    def test_outward_two_mm_gives_4800(self):
        shape = _evaluate(_box20(
            translate=(0 * mm, 0 * mm, 2 * mm), name='Raise'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_OUT_MM3, abs=_VOL_TOL_MM3)
        assert _volume(shape) == pytest.approx(4800.0, abs=_VOL_TOL_MM3)

    def test_inward_two_mm_gives_3200(self):
        shape = _evaluate(_box20(
            translate=(0 * mm, 0 * mm, -2 * mm), name='Lower'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_IN_MM3, abs=_VOL_TOL_MM3)
        assert _volume(shape) == pytest.approx(3200.0, abs=_VOL_TOL_MM3)

    def test_oblique_outward_is_refused(self):
        part = _box20(
            translate=(1 * mm, 0 * mm, 2 * mm), name='Oblique')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == IN_PLANE_MOVE.format(
            name='Oblique', face='Boss.top')
        assert IN_PLANE_MOVE == (
            "'{name}': move_face of {face!r} only moves along the face "
            "normal for now. An oblique or in-plane translate is S5.")

    def test_oblique_inward_is_refused(self):
        part = _box20(
            translate=(1 * mm, 0 * mm, -2 * mm), name='Oblique')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == IN_PLANE_MOVE.format(
            name='Oblique', face='Boss.top')

    def test_an_in_plane_move_is_a_clear_error(self):
        part = _box20(
            translate=(2 * mm, 0 * mm, 0 * mm), name='Slide')
        with pytest.raises(FeatureBuildError, match='in-plane') as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == IN_PLANE_MOVE.format(
            name='Slide', face='Boss.top')

    def test_a_nonplanar_face_is_a_clear_error(self):
        part = Part(
            name='disc',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=5 * mm, name='outer')
            return sk

        part.extrude(disc, depth=10 * mm, name='Boss')
        part.move_face(
            'Boss.lateral', (1 * mm, 0 * mm, 0 * mm), name='Grow')
        with pytest.raises(FeatureBuildError, match='planar'):
            FeatureEvaluator(part).evaluate()
        assert 'planar' in NOT_PLANAR

    def test_a_collapse_of_minus_ten_is_a_clear_error(self):
        part = _box20(
            translate=(0 * mm, 0 * mm, -10 * mm), name='Collapse')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == MOVE_FACE_COLLAPSE.format(
            name='Collapse', face='Boss.top',
            inward=10.0, thickness=10.0)
        assert MOVE_FACE_COLLAPSE == (
            "'{name}': move_face of {face!r} would collapse the solid "
            "(inward {inward:.3f} mm, local thickness {thickness:.3f} mm). "
            "Shorten the translate or pick a different face.")

    def test_a_collapse_of_more_than_minus_ten_is_a_clear_error(self):
        part = _box20(
            translate=(0 * mm, 0 * mm, -12 * mm), name='Collapse')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == MOVE_FACE_COLLAPSE.format(
            name='Collapse', face='Boss.top',
            inward=12.0, thickness=10.0)

    def test_a_sliver_inward_is_a_clear_error(self):
        inward = _BOX_Z_MM - 1e-4
        part = _box20(
            translate=(0 * mm, 0 * mm, -inward * mm), name='Sliver')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        remaining = _BOX_Z_MM - inward
        assert remaining < MIN_THICKNESS_MM
        assert str(exc.value) == MOVE_FACE_SLIVER.format(
            name='Sliver', face='Boss.top',
            remaining=remaining, minimum=MIN_THICKNESS_MM)
        assert MOVE_FACE_SLIVER == (
            "'{name}': move_face of {face!r} would leave a sliver "
            "({remaining:.4f} mm, minimum {minimum:g} mm). "
            "Shorten the translate or pick a different face.")

    def test_bottom_outward_gives_4800(self):
        shape = _evaluate(_box20(
            face='Boss.bottom',
            translate=(0 * mm, 0 * mm, -2 * mm), name='Drop'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(4800.0, abs=_VOL_TOL_MM3)
        _xmin, _ymin, zmin, _xmax, _ymax, _zmax = _bbox(shape)
        assert zmin == pytest.approx(-2.0, abs=1e-2)

    def test_side_outward_two_mm_gives_4400(self):
        shape = _evaluate(_box20(
            face='Boss.side_1',
            translate=(2 * mm, 0 * mm, 0 * mm), name='Widen'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_VOL_SIDE_MM3, abs=_VOL_TOL_MM3)
        assert _volume(shape) == pytest.approx(4400.0, abs=_VOL_TOL_MM3)
        _xmin, _ymin, _zmin, xmax, _ymax, _zmax = _bbox(shape)
        assert xmax == pytest.approx(22.0, abs=1e-2)

    def test_multi_face_shift_keeps_4000(self):
        shape = _evaluate(_box20(
            face=['Boss.top', 'Boss.bottom'],
            translate=(0 * mm, 0 * mm, 2 * mm), name='Shift'))
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _volume(shape) == pytest.approx(_BOX_MM3, abs=_VOL_TOL_MM3)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(2.0, abs=1e-2)
        assert zmax == pytest.approx(12.0, abs=1e-2)

    def test_moved_top_plane_is_at_z_12(self):
        part = _box20(
            translate=(0 * mm, 0 * mm, 2 * mm), name='Raise')
        plane = part.plane_from_face('Boss.top')
        assert plane.offset == pytest.approx(0.012)
        assert plane.frame.origin[2] == pytest.approx(0.012)
        lowered = _box20(
            translate=(0 * mm, 0 * mm, -2 * mm), name='Lower')
        down = lowered.plane_from_face('Boss.top')
        assert down.offset == pytest.approx(0.008)

    def test_a_hole_on_the_moved_top_rebuilds_and_undoes(self):
        part = _box20(
            translate=(0 * mm, 0 * mm, 2 * mm), name='Raise')
        plane = part.plane_from_face('Boss.top')
        assert plane.source_face == 'Boss.top'
        assert plane.offset == pytest.approx(0.012)
        part.hole(
            plane=plane,
            center=(0 * mm, 0 * mm),
            kind='simple',
            size=4 * mm,
            through=True,
            depth=12 * mm,
            name='Bolt',
        )
        first = _evaluate(part)
        assert _is_valid(first)
        assert _is_closed(first)
        hole_mm3 = math.pi * (2.0 ** 2) * 12.0
        assert _volume(first) == pytest.approx(
            4800.0 - hole_mm3, abs=1.0)
        rebuilt = _evaluate(part)
        assert _volume(rebuilt) == pytest.approx(
            _volume(first), abs=_VOL_TOL_MM3)

        assert part.undo()  # Bolt cut
        assert part.undo()  # Bolt_sk
        assert part.get_feature('Bolt') is None
        after_hole = _evaluate(part)
        assert _volume(after_hole) == pytest.approx(4800.0, abs=_VOL_TOL_MM3)

        assert part.undo()  # Raise
        assert part.get_feature('Raise') is None
        after_move = _evaluate(part)
        assert _volume(after_move) == pytest.approx(4000.0, abs=_VOL_TOL_MM3)

        assert part.redo()  # Raise
        assert part.redo()  # Bolt_sk
        assert part.redo()  # Bolt
        restored = _evaluate(part)
        assert _volume(restored) == pytest.approx(
            _volume(first), abs=_VOL_TOL_MM3)

    def test_no_body_is_a_clear_error(self):
        part = Part(
            name='empty',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )
        _inject(part, name='Slide', kind='move_face', params={
            'faces': ['Ghost.top'],
            'translate_si': [0.0, 0.0, 0.002],
        })
        with pytest.raises(FeatureBuildError, match='existing solid') as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == NO_BODY_MOVE.format(name='Slide')
        assert NO_BODY_MOVE == (
            "'{name}': move_face needs an existing solid. Add a pad "
            "or imported body first.")
