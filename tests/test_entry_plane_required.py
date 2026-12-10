"""
tests/test_entry_plane_required.py
==================================
``plane=`` is required on every standards helper that cuts into a face.

The three helpers below used to default it to ``part.XY_plane``, which
silently produced a feature that removed no material on any part built
up from that plane. The default is gone and the omission is now a
TypeError that names the trap.

The companion file ``tests/test_entry_plane_required_occ.py`` measures
the no-op against real solids; this one is pure Python and covers the
error itself, plus the helpers that were checked and left alone.

Run with:
    pytest tests/test_entry_plane_required.py -v
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Part, Material
from kenforma.units import UnitSystem, inch, mm


def _part(units_str: str = 'inch') -> Part:
    return Part(name='entry_plane', units=UnitSystem(units_str, 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())


# Each entry: helper name, kwargs that are valid apart from the plane.
CUTTING_HELPERS = [
    ('thread_hole',
     dict(center=(0 * inch, 0 * inch), spec='M6', depth=0.2 * inch,
          chamfer=False)),
    ('oring_groove',
     dict(spec='AS568-214', seal_type='static_axial')),
    ('sae_port',
     dict(center=(0 * inch, 0 * inch), spec='SAE-04')),
    ('hole',
     dict(center=(0 * inch, 0 * inch), kind='simple', size='M6',
          through=True, depth=0.2 * inch)),
]


class TestPlaneIsRequired:

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_omitting_plane_raises_type_error(self, method, kwargs):
        part = _part()
        with pytest.raises(TypeError) as excinfo:
            getattr(part, method)(**kwargs)
        assert f'Part.{method}(plane=...) is required' in str(excinfo.value)

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_the_message_names_the_trap(self, method, kwargs):
        """A message that only says 'required' would teach nothing.

        It has to say which way the tool travels and what to pass, or the
        next author reaches for part.XY_plane and gets the silent no-op
        the default used to hand them.
        """
        part = _part()
        with pytest.raises(TypeError) as excinfo:
            getattr(part, method)(**kwargs)
        message = str(excinfo.value)
        assert 'negative normal' in message
        assert 'offset_plane' in message
        assert 'removes nothing' in message

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_explicit_none_is_the_same_as_omitting(self, method, kwargs):
        part = _part()
        with pytest.raises(TypeError, match='is required'):
            getattr(part, method)(plane=None, **kwargs)

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_naming_the_xy_plane_is_still_allowed(self, method, kwargs):
        """Removing the default does not ban the plane.

        A part built *downward* from the XY plane wants exactly that face,
        and the caller is entitled to say so. What is gone is having it
        chosen silently.
        """
        part = _part()
        node = getattr(part, method)(plane=part.XY_plane, **kwargs)
        assert node is not None

    @pytest.mark.parametrize('method,kwargs', CUTTING_HELPERS,
                             ids=[m for m, _ in CUTTING_HELPERS])
    def test_an_offset_plane_is_accepted(self, method, kwargs):
        part = _part()
        top = part.offset_plane(part.XY_plane, offset=0.5 * inch)
        node = getattr(part, method)(plane=top, **kwargs)
        assert node is not None

    def test_the_check_fires_before_other_argument_validation(self):
        """A caller who omits the plane hears about the plane first."""
        part = _part('mm')
        with pytest.raises(TypeError, match=r'Part\.thread_hole\(plane'):
            part.thread_hole(spec='M8', center=(0 * mm, 0 * mm))   # no depth


class TestHelpersThatKeepTheirDefaults:
    """Not every helper had the trap; these were checked and left alone.

    ``thread_bolt`` adds material rather than removing it, and
    ``oring_groove_radial`` and ``flange`` never took a ``plane`` at all —
    they locate their geometry from ``z_center`` or build their own offset
    planes internally. Pinned here so a later sweep does not "fix" them
    into requiring an argument they do not have.
    """

    def test_thread_bolt_needs_no_plane(self):
        part = _part('mm')
        node = part.thread_bolt(spec='M8x1.25', length=30.0 * mm,
                                thread_length=20.0 * mm, head='hex')
        assert node is not None

    def test_oring_groove_radial_needs_no_plane(self):
        part = _part()
        node = part.oring_groove_radial(spec='AS568-214',
                                        seal_dia=1.5 * inch,
                                        z_center=0.25 * inch,
                                        gland_type='male')
        assert node is not None

    def test_flange_needs_no_plane(self):
        part = _part()
        node = part.flange(nps=2, pressure_class=150, face_type='RF')
        assert node is not None


# ── Empty sketches ────────────────────────────────────────────────────────────

class TestEmptySketchIsRefused:
    """A sketch with no boundary has nothing to sweep.

    examples/spur_gear.kenforma shipped with a `key_profile` that placed
    and constrained four corner points and never joined them, so `KeyCut`
    built no geometry while still naming `KeyCut.wall` and
    `KeyCut.bottom` — two names in the registry that no solid could ever
    match (docs/face-binding-status.md section 4, "Empty sketches").
    """

    def _points_only(self, part):
        @part.sketch(part.XY_plane, name='points_only')
        def points_only(sk):
            sk.point(0 * inch, 0 * inch, name='A')
            sk.point(1 * inch, 0 * inch, name='B')
            return sk
        return points_only

    def _square(self, part):
        @part.sketch(part.XY_plane, name='square')
        def square(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch), (0 * inch, 1 * inch)],
                        name='outline')
            return sk
        return square

    def test_extrude_refuses_a_points_only_sketch(self):
        part = _part()
        with pytest.raises(ValueError, match='no profile to sweep'):
            part.extrude(self._points_only(part), depth=0.25 * inch,
                         name='Boss')

    def test_cut_extrude_refuses_a_points_only_sketch(self):
        part = _part()
        part.extrude(self._square(part), depth=0.5 * inch, name='Body')
        with pytest.raises(ValueError, match='no profile to sweep'):
            part.cut_extrude(self._points_only(part), depth=0.25 * inch,
                             name='Cut')

    def test_the_error_names_the_sketch(self):
        part = _part()
        with pytest.raises(ValueError) as excinfo:
            part.extrude(self._points_only(part), depth=0.25 * inch)
        assert "'points_only'" in str(excinfo.value)

    def test_the_error_says_what_is_missing(self):
        """Naming the sketch is half of it; the author needs the fix too."""
        part = _part()
        with pytest.raises(ValueError) as excinfo:
            part.extrude(self._points_only(part), depth=0.25 * inch)
        message = str(excinfo.value)
        # The count is whatever the sketch holds — the decorator seeds an
        # origin point, so it is not simply the two placed here.
        assert 'point(s) and no line' in message
        assert 'polyline' in message

    def test_a_sketch_with_only_its_origin_point(self):
        """A Sketch built directly still carries an origin and no more."""
        from kenforma.sketch import Sketch
        from kenforma.sketch._base import SketchPlane

        part = _part()
        blank = Sketch(plane=SketchPlane.XY, units=part.units,
                       registry=ColorRegistry(), name='blank')
        with pytest.raises(ValueError, match='no profile to sweep'):
            part.extrude(blank, depth=0.25 * inch)

    def test_no_feature_is_registered_when_it_refuses(self):
        """The whole point: no feature means no faces named for nothing."""
        part = _part()
        with pytest.raises(ValueError):
            part.extrude(self._points_only(part), depth=0.25 * inch,
                         name='Boss')
        assert 'Boss' not in part._feature_index
        assert not [f for f in part.all_named_faces()
                    if f.identifier.startswith('Boss.')]

    def test_a_real_profile_is_accepted(self):
        part = _part()
        node = part.extrude(self._square(part), depth=0.25 * inch, name='Body')
        assert node is not None

    def test_a_circle_profile_is_accepted(self):
        part = _part()

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(0 * inch, 0 * inch, name='O'), 1 * inch,
                      name='c')
            return sk

        assert part.extrude(disc, depth=0.25 * inch, name='Disc') is not None


class TestSpurGearKeyway:
    """The example the guard was written for."""

    def _spur_gear(self):
        from pathlib import Path
        from kenforma.runner import KenformaRunner

        examples = Path(__file__).parent.parent / 'examples'
        return KenformaRunner().run(str(examples / 'spur_gear.kenforma'))

    def test_it_builds(self):
        assert self._spur_gear().errors == []

    def test_the_keyway_has_four_walls(self):
        """A closed four-line profile, so indexed walls rather than one."""
        result = self._spur_gear()
        walls = sorted(f.identifier
                       for f in result.part._face_registry.all_faces()
                       if f.identifier.startswith('KeyCut.wall'))
        assert walls == ['KeyCut.wall_0', 'KeyCut.wall_1',
                         'KeyCut.wall_2', 'KeyCut.wall_3']
