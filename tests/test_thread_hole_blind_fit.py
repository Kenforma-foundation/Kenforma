"""
tests/test_thread_hole_blind_fit.py
===================================
A hole recorded as blind has to be blind.

``examples/tapped_flange.kenforma`` shipped for months asking for four
blind M6 holes in an 8 mm plate. It could not have them: ``thread_hole``
bores a blind hole to the thread depth plus 1.5 x major diameter so a
tap can reach the depth, and for M6 that allowance is 9 mm on its own.
The cut came out 15 mm, went straight through, and the feature still
carried ``thread_blind=True`` for STEP export to read — an export would
have described blind holes in a part that has none.

PR #100 fixed the example. Nothing had told its author, and nothing
would tell the next one, so this is the warning (Andrew's decision,
round eleven).

**It under-warns on purpose.** The measurement is a bounding-box bound
on how far the part reaches below the entry face. A hole near the thin
edge of a curved part has less material under it than the box suggests
and will not be caught. That is the right way round: a false alarm on
every non-prismatic part teaches people to ignore the warning, and this
one is worth reading.

A warning and not an error, also deliberate — the geometry is still a
usable through-hole, and the author may want it.

Pure Python: this reads feature parameters and the runner's warning
list. No OpenCASCADE.

Run with:
    pytest tests/test_thread_hole_blind_fit.py -v
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'

#: M6 major diameter, and so a 9 mm blind allowance.
M6_ALLOWANCE_MM = 1.5 * 6.0


def _plate(thickness_mm: float, name: str = 'plate') -> Part:
    """A disc of the given thickness, built from the XY plane upward."""
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


def _tap(part: Part, *, thickness_mm: float, depth_mm: float,
         spec: str = 'M6', **kwargs):
    return part.thread_hole(
        plane=part.offset_plane(part.XY_plane, offset=thickness_mm * mm),
        center=(0 * mm, 0 * mm), spec=spec, depth=depth_mm * mm,
        name='Tap', **kwargs)


def _warnings_of(node) -> list:
    return list((node.params or {}).get('_blind_fit_warnings', ()))


# ── It fires where it should ─────────────────────────────────────────────────

class TestABlindHoleThatCannotBeBlind:

    def test_it_warns(self):
        part = _plate(8.0)
        assert _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=6.0,
                                 blind=True))

    def test_the_message_carries_both_numbers(self):
        part = _plate(8.0)
        message = _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=6.0,
                                    blind=True))[0]
        assert '15.000 mm' in message        # the bore
        assert '8.000 mm' in message         # the material

    def test_it_says_the_metadata_disagrees_with_the_solid(self):
        """The consequence is the point — a reader who only sees 'this
        is deeper than the plate' may shrug."""
        part = _plate(8.0)
        message = _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=6.0,
                                    blind=True))[0]
        assert 'metadata says blind' in message
        assert 'STEP' in message

    def test_it_offers_the_three_ways_out(self):
        part = _plate(8.0)
        message = _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=6.0,
                                    blind=True))[0]
        assert 'thicken' in message
        assert 'depth=' in message
        assert 'through=True' in message

    def test_it_says_so_when_no_depth_would_have_worked(self):
        """The tapped_flange case. 9 mm of allowance in an 8 mm plate is
        not a number to tune, and the message says which kind of problem
        the reader has."""
        part = _plate(8.0)
        message = _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=6.0,
                                    blind=True))[0]
        assert 'no thread depth would make this hole blind' in message
        assert M6_ALLOWANCE_MM > 8.0

    def test_it_does_not_say_so_when_a_shallower_hole_would_fit(self):
        """A 12 mm plate holds the 9 mm allowance, so the depth really is
        the thing to reduce and the extra sentence would be wrong."""
        part = _plate(12.0)
        message = _warnings_of(_tap(part, thickness_mm=12.0, depth_mm=6.0,
                                    blind=True))[0]
        assert 'no thread depth' not in message

    def test_the_feature_is_still_built(self):
        """A warning, not an error: the solid is a usable through-hole
        and the author may want it."""
        part = _plate(8.0)
        node = _tap(part, thickness_mm=8.0, depth_mm=6.0, blind=True)
        assert node.kind == 'cut_extrude'
        assert node.params['thread_blind'] is True


# ── And stays quiet where it should ──────────────────────────────────────────

class TestItIsQuietWhenTheHoleFits:

    def test_a_blind_hole_with_room_to_spare(self):
        part = _plate(40.0)
        assert _warnings_of(_tap(part, thickness_mm=40.0, depth_mm=6.0,
                                 blind=True)) == []

    def test_exactly_enough_material_is_enough(self):
        """15 mm of bore in 15 mm of plate. The floor is zero-thickness,
        which is a different complaint from this one."""
        part = _plate(15.0)
        assert _warnings_of(_tap(part, thickness_mm=15.0, depth_mm=6.0,
                                 blind=True)) == []

    def test_one_hundredth_short_does_warn(self):
        """The boundary from the other side, so 'exactly enough' above is
        a real edge and not a wide tolerance."""
        part = _plate(14.99)
        assert _warnings_of(_tap(part, thickness_mm=14.99, depth_mm=6.0,
                                 blind=True))

    def test_a_through_hole_never_warns(self):
        part = _plate(8.0)
        assert _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=8.0,
                                 through=True)) == []

    def test_blind_false_never_warns(self):
        part = _plate(8.0)
        assert _warnings_of(_tap(part, thickness_mm=8.0, depth_mm=20.0,
                                 blind=False)) == []

    def test_a_hole_in_a_part_with_no_geometry_yet_does_not_warn(self):
        """Nothing to measure against. Tapping air is somebody else's
        complaint — this warning must not become the one that fires on
        every part built in an unusual order."""
        part = Part(name='empty', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())
        node = part.thread_hole(
            plane=part.offset_plane(part.XY_plane, offset=8 * mm),
            center=(0 * mm, 0 * mm), spec='M6', depth=6 * mm,
            blind=True, name='Tap')
        assert _warnings_of(node) == []


# ── Through the runner ───────────────────────────────────────────────────────

class TestTheRunnerSurfacesIt:

    #: tapped_flange as it was before PR #100 — blind M6 holes, 6 mm
    #: deep, in an 8 mm plate.
    @staticmethod
    def _as_it_was() -> str:
        source = (EXAMPLES / 'tapped_flange.kenforma').read_text(
            encoding='utf-8')
        source = source.replace(
            'DEPTH   = THICK             # tapped through: the cut travels '
            'the plate', 'DEPTH   = 6.0 * mm')
        source = source.replace('        through = True,',
                                '        blind   = True,')
        return source

    def test_the_shipped_example_is_silent(self):
        """It taps through since #100, so there is nothing to warn about
        — and a warning here would mean the fix had regressed."""
        result = KenformaRunner().run(str(EXAMPLES / 'tapped_flange.kenforma'))
        assert [w for w in result.warnings if 'blind' in w] == []

    def test_but_its_earlier_form_warns_four_times(self):
        """One per hole, and the reason this warning exists."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'old_tapped_flange.kenforma'
            path.write_text(self._as_it_was(), encoding='utf-8')
            result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        blind = [w for w in result.warnings if 'metadata says blind' in w]
        assert len(blind) == 4

    def test_the_warning_names_the_feature(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'old_tapped_flange.kenforma'
            path.write_text(self._as_it_was(), encoding='utf-8')
            result = KenformaRunner().run(str(path))
        assert any(w.startswith("Feature 'M6_hole_1':")
                   for w in result.warnings)

    @pytest.mark.parametrize('stem', ['tapped_flange', 'sae_manifold'])
    def test_no_shipped_example_warns(self, stem):
        """The two examples that tap holes. A warning nobody can act on
        is worse than none."""
        result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
        assert [w for w in result.warnings if 'blind' in w] == []


# ── The bound, and what it deliberately misses ───────────────────────────────

class TestTheMeasurementIsABoundingBoxBound:

    def test_a_hole_entering_from_below_is_measured_the_other_way(self):
        """The tool travels along the plane's negative normal, so the
        material that counts is on the far side. A slab hanging below
        z=0, tapped from its underside, has to measure downward."""
        part = Part(name='under', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='wall')
        def wall(sk):
            sk.polyline([(-20 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 30 * mm), (-20 * mm, 30 * mm)],
                        name='p')
            return sk

        part.extrude(wall, depth=10 * mm, name='Wall')
        node = part.thread_hole(
            plane=part.offset_plane(part.XZ_plane, offset=10 * mm),
            center=(0 * mm, 15 * mm), spec='M6', depth=6 * mm,
            blind=True, name='Tap')
        # 10 mm of wall against a 15 mm bore.
        assert _warnings_of(node)

    def test_it_under_warns_rather_than_over_warns(self):
        """Stated as a test because it is a design choice, not a bug: a
        hole near the thin edge of a tapered part has less material under
        it than the bounding box says, and this stays quiet. The
        alternative — a false alarm on every non-prismatic part — is
        worse."""
        part = Part(name='wedge', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='taper')
        def taper(sk):
            # A wedge 40 mm tall at x=-30 and 1 mm tall at x=+30.
            sk.polyline([(-30 * mm, 0 * mm), (30 * mm, 0 * mm),
                         (30 * mm, 1 * mm), (-30 * mm, 40 * mm)],
                        name='p')
            return sk

        part.extrude(taper, depth=20 * mm, name='Wedge')
        node = part.thread_hole(
            plane=part.offset_plane(part.XZ_plane, offset=20 * mm),
            center=(25 * mm, 0.5 * mm), spec='M6', depth=6 * mm,
            blind=True, name='Tap')
        # The box is 20 mm deep in Y, the bore is 15 mm, so no warning —
        # even though the wedge is 1 mm thick where the hole actually is.
        assert _warnings_of(node) == []
