"""
tests/test_entry_plane_flip.py
==============================
``thread_hole`` / ``hole`` / ``oring_groove`` / ``sae_port`` must be
able to enter a face whose normal points away from the body.

The helpers cut along the plane's *negative* normal (``cut_extrude``
``'-Z'``). On a slab extruded +Z from the XY plane, that face's normal
points *out of* the bottom and the tool travels away from the material —
a silent no-op. ``offset_plane(..., flip=True)`` and an explicit
``direction='+Z'`` aim the tool the other way so the cut enters.

These tests fail before the API exists (unexpected kwargs) and pin the
cut sense after: the stamped direction, the measured through-depth, and
the o-ring trough's Z extent. The OCC companion in
``tests/test_entry_plane_required_occ.py`` checks volume on a real solid.

Run with:
    pytest tests/test_entry_plane_flip.py -v
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm


def _part(units_str: str = 'mm') -> Part:
    return Part(name='entry_flip', units=UnitSystem(units_str, 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())


def _slab(thickness_mm: float = 10.0) -> Part:
    part = _part('mm')

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


# Each entry: helper name, kwargs valid apart from plane / direction.
CUTTING_HELPERS = [
    ('thread_hole',
     dict(center=(0 * mm, 0 * mm), spec='M6', depth=6 * mm,
          chamfer=False)),
    ('oring_groove',
     dict(spec='AS568-214', seal_type='static_axial')),
    ('sae_port',
     dict(center=(0 * mm, 0 * mm), spec='SAE-04')),
    ('hole',
     dict(center=(0 * mm, 0 * mm), kind='simple', size='M6',
          through=False, depth=6 * mm)),
]


class TestOffsetPlaneFlip:

    def test_default_is_not_flipped(self):
        part = _part()
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        assert top.flipped is False
        assert part.XY_plane.flipped is False

    def test_flip_true_sets_the_flag(self):
        part = _part()
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        assert bottom.flipped is True
        assert bottom.offset == pytest.approx(0.0, abs=1e-12)
        assert 'flip' in repr(bottom)

    def test_flip_is_inherited_and_xor(self):
        part = _part()
        flipped = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        assert part.offset_plane(flipped, offset=0 * mm).flipped is True
        assert part.offset_plane(flipped, offset=0 * mm, flip=True).flipped is False

    def test_flip_is_keyword_only(self):
        part = _part()
        with pytest.raises(TypeError):
            part.offset_plane(part.XY_plane, 0 * mm, True)


class TestAwayFacingDefaultIsStillNegative:

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_xy_plane_stamps_minus_z(self, method, kwargs):
        """The away-facing bottom face still defaults to '-Z'.

        That is the silent no-op the required-plane check documents.
        The new API has to opt in; it must not silently reverse every
        existing ``plane=part.XY_plane`` call.
        """
        part = _slab()
        node = getattr(part, method)(plane=part.XY_plane, **kwargs)
        if method == 'oring_groove':
            assert node.params['entry_direction'] == '-Z'
        else:
            assert node.params['direction'] == '-Z'


class TestDirectionEntersTheAwayFace:

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_explicit_plus_z_stamps_plus_z(self, method, kwargs):
        part = _slab()
        node = getattr(part, method)(
            plane=part.XY_plane, direction='+Z', **kwargs)
        if method == 'oring_groove':
            assert node.params['entry_direction'] == '+Z'
        else:
            assert node.params['direction'] == '+Z'

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_flipped_offset_plane_stamps_plus_z(self, method, kwargs):
        part = _slab()
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        node = getattr(part, method)(plane=bottom, **kwargs)
        if method == 'oring_groove':
            assert node.params['entry_direction'] == '+Z'
        else:
            assert node.params['direction'] == '+Z'

    def test_explicit_direction_wins_over_flip(self):
        part = _slab()
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        node = part.thread_hole(
            plane=bottom, center=(0 * mm, 0 * mm), spec='M6',
            depth=6 * mm, chamfer=False, direction='-Z', name='Tap')
        assert node.params['direction'] == '-Z'

    def test_empty_direction_is_refused(self):
        part = _slab()
        with pytest.raises(TypeError, match='direction='):
            part.thread_hole(
                plane=part.XY_plane, center=(0 * mm, 0 * mm), spec='M6',
                depth=6 * mm, chamfer=False, direction='')


class TestThroughDepthLooksTheWayTheToolTravels:
    """``hole(through=True)`` used to measure only along -normal.

    On the bottom face that reads 0 mm of material, so a through hole
    from below could not even name the slab thickness. After the fix
    the measured travel is the 10 mm plate.
    """

    def test_default_from_the_bottom_sees_no_material(self):
        part = _slab(10.0)
        node = part.hole(
            plane=part.XY_plane, kind='simple', size='M8', through=True)
        assert node.params['hole_depth_si'] == pytest.approx(0.0, abs=1e-9)
        assert node.params['direction'] == '-Z'

    def test_direction_from_the_bottom_sees_the_slab(self):
        part = _slab(10.0)
        node = part.hole(
            plane=part.XY_plane, kind='simple', size='M8',
            through=True, direction='+Z')
        assert node.params['hole_depth_si'] == pytest.approx(0.010, abs=1e-6)
        assert node.params['direction'] == '+Z'
        # Modelled cut is the slab plus the shared 1 mm through-clearance.
        assert node.params['depth_si'] == pytest.approx(0.011, abs=1e-6)

    def test_flip_from_the_bottom_sees_the_slab(self):
        part = _slab(10.0)
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        node = part.hole(
            plane=bottom, kind='simple', size='M8', through=True)
        assert node.params['hole_depth_si'] == pytest.approx(0.010, abs=1e-6)
        assert node.params['direction'] == '+Z'


class TestOringGrooveCutsTheNamedWay:
    """The trough is a revolved rectangle; Z extent is the cut sense."""

    def _z_extent(self, part, node):
        sk = part._feature_index[f'{node.name}_sk'].params['sketch']
        pl = next(iter(sk._polylines.values()))
        return [float(pt[1]) for pt in pl.points_si]

    def test_default_cuts_down_from_the_face(self):
        part = _slab(10.0)
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        node = part.oring_groove(plane=top, spec='AS568-214', name='Groove')
        zs = self._z_extent(part, node)
        assert max(zs) == pytest.approx(0.010, abs=1e-9)
        assert min(zs) < 0.010 - 1e-6

    def test_direction_from_the_bottom_cuts_up(self):
        part = _slab(10.0)
        node = part.oring_groove(
            plane=part.XY_plane, spec='AS568-214',
            direction='+Z', name='Groove')
        zs = self._z_extent(part, node)
        assert min(zs) == pytest.approx(0.0, abs=1e-9)
        assert max(zs) > 1e-6

    def test_flip_from_the_bottom_cuts_up(self):
        part = _slab(10.0)
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        node = part.oring_groove(plane=bottom, spec='AS568-214', name='Groove')
        zs = self._z_extent(part, node)
        assert min(zs) == pytest.approx(0.0, abs=1e-9)
        assert max(zs) > 1e-6


class TestSaePortFollowsTheCut:
    def test_flip_places_the_bore_above_the_entry(self):
        part = _slab(20.0)
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        bore = part.sae_port(
            plane=bottom, center=(0 * mm, 0 * mm), spec='SAE-04',
            name='Port')
        assert bore.params['direction'] == '+Z'
        cb = next(f for f in part._features
                  if f.params.get('port_role') == 'counterbore')
        assert cb.params['direction'] == '+Z'
        bore_sk = part._feature_index['Port_bore_sk']
        # Counterbore depth is positive; the bore sketch must sit *above*
        # the entry face so a +Z cut continues into the slab.
        assert bore_sk.params['plane_offset'] > 0.0


class TestBlindFitLooksTheWayTheToolTravels:
    def test_flip_from_the_bottom_of_a_thin_plate_warns(self):
        """M6 blind allowance is 9 mm; a 6 mm thread in 8 mm of plate
        cannot be blind, whether you enter from the top or the bottom."""
        part = _slab(8.0)
        bottom = part.offset_plane(part.XY_plane, offset=0 * mm, flip=True)
        node = part.thread_hole(
            plane=bottom, center=(0 * mm, 0 * mm), spec='M6',
            depth=6 * mm, blind=True, chamfer=False, name='Tap')
        warnings = list((node.params or {}).get('_blind_fit_warnings', ()))
        assert warnings

    def test_default_from_the_bottom_does_not_see_the_plate(self):
        """Looking -Z from z=0 there is no material, so the same bore
        is a through-cut of empty space — still warned, because the
        available thickness is 0."""
        part = _slab(8.0)
        node = part.thread_hole(
            plane=part.XY_plane, center=(0 * mm, 0 * mm), spec='M6',
            depth=6 * mm, blind=True, chamfer=False, name='Tap')
        warnings = list((node.params or {}).get('_blind_fit_warnings', ()))
        assert warnings


class TestTappedHoleComposesDirection:
    def test_hole_tapped_forwards_direction(self):
        part = _slab(20.0)
        node = part.hole(
            plane=part.XY_plane, kind='tapped', size='M8',
            through=False, depth=12 * mm, direction='+Z')
        assert node.params['direction'] == '+Z'
        assert node.params['hole_composed'] == 'thread_hole'
