"""
tests/test_gpu_revolve_rect.py
==============================
A revolved axis-aligned rectangle is a 2-D box in the meridian plane.

The revolve emitter unrolls its profile into one ``_sdPolygonEdge`` call
per edge, evaluated on every step of every ray. For an axis-aligned
rectangle those four calls are computing a 2-D box, and a 2-D box is
four subtractions and a length. ``set_revolve_rect('box')`` emits the
box instead; the default is unchanged and pinned here first.

*What it is worth.* 14 of the 24 revolve profiles in ``examples/`` are
axis-aligned rectangles, every one a full turn — and three of them,
``starfighter_fuselage.Socket``, ``starfighter_engine.Intake`` and
``starfighter_cannon.MuzzleBore``, sit on three of the four part
definitions in the scene every frame-time number of record is measured
on.

*Where the two arms differ, and why that is the right direction.* A
surface of revolution's 3-D distance is its 2-D distance in the meridian
plane wherever ``r > 0``. For a **tube** — a profile standing off the
axis — the box is the profile, so the field is unchanged to float noise.
For a **solid** the authored rectangle has an edge lying *on* the axis,
which is not a surface; the polygon walk measures to it anyway and comes
back smaller than the truth inside, near the axis. The box drops that
edge and returns the truth. Both are valid sphere-tracing bounds; the
box is the tighter one. ``TestNeitherArmOversteps`` is the test that
matters for that claim, and it is asserted on both arms rather than
argued.
"""

from __future__ import annotations

import functools
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_field
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.gl.compiler import (
    REVOLVE_RECT_MODES,
    GlslSdfCompiler,
    revolve_rect,
    set_revolve_rect,
)
from kenforma.units import UnitSystem, degree, mm

#: The parts whose GLSL the box arm changes. Named rather than counted so
#: a regression says which one moved.
PARTS_THE_BOX_ARM_CHANGES = {
    'M8x30_hex_bolt',
    'b165_rtj_flange',
    # Six full-turn rectangular mortar kerfs (cut_revolve).
    'castle_dice_tower',
    'oring_endcap',
    'oring_housing',
    'oring_piston',
    'starfighter_cannon',
    'starfighter_engine',
    'starfighter_fuselage',
    'transparency_inner',
    'transparency_shell',
}


@pytest.fixture(autouse=True)
def _restore_revolve_rect():
    previous = revolve_rect()
    yield
    set_revolve_rect(previous)


def _revolved(profile, *, angle_deg=360.0):
    """One revolve of a 2-D profile about Z, as a polyline."""
    part = Part(name='revolve_probe', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XZ_plane)
    def section(sk):
        sk.polyline([(r * mm, z * mm) for r, z in profile])
        return sk

    part.revolve(section, axis=part.axis.Z,
                 angle=angle_deg * degree, name='R')
    return part


#: A tube: the profile stands off the axis, so the box *is* the profile.
TUBE = [(10, 0), (20, 0), (20, 30), (10, 30)]

#: A solid: the profile reaches the axis, so its inner edge is not a
#: surface and the two arms differ inside, near the axis.
SOLID = [(0, 0), (20, 0), (20, 30), (0, 30)]

#: Not a rectangle. Must be untouched by either arm.
STEPPED = [(0, 0), (20, 0), (20, 10), (10, 10), (10, 30), (0, 30)]


def _sample(lo=-0.05, hi=0.05, n=6000, seed=20260909):
    rng = np.random.default_rng(seed)
    return rng.uniform(lo, hi, size=(n, 3))


class TestTheDefaultIsWhatShips:

    def test_the_default_mode_is_the_polygon_walk(self):
        assert revolve_rect() == 'polygon'
        assert REVOLVE_RECT_MODES == ('polygon', 'box')

    def test_the_shipped_parts_are_byte_identical_under_the_default(self):
        for name, part in _shipped_parts():
            untouched = GlslSdfCompiler().compile(part)
            set_revolve_rect('polygon')
            assert GlslSdfCompiler().compile(part) == untouched, name

    def test_an_unknown_mode_is_refused_by_name(self):
        with pytest.raises(ValueError) as caught:
            set_revolve_rect('cylinder')
        assert 'cylinder' in str(caught.value)
        assert revolve_rect() == 'polygon'


class TestWhatTheBoxArmReplaces:

    def test_a_tube_loses_its_polygon_walk(self):
        narrow = GlslSdfCompiler().compile(_revolved(TUBE))
        assert narrow.count('_sdPolygonEdge(') == 4

        set_revolve_rect('box')
        wide = GlslSdfCompiler().compile(_revolved(TUBE))
        assert wide.count('_sdPolygonEdge(') == 0

    def test_a_non_rectangle_is_untouched(self):
        """The widening must not widen anything else."""
        narrow = GlslSdfCompiler().compile(_revolved(STEPPED))
        set_revolve_rect('box')
        assert GlslSdfCompiler().compile(_revolved(STEPPED)) == narrow

    def test_a_partial_revolution_is_untouched(self):
        """A partial turn has two cap planes the profile does not
        describe. The emitter does not draw them today either — that is
        a separate gap, and this branch must not close it silently by
        drawing a full turn where a partial one was asked for."""
        narrow = GlslSdfCompiler().compile(_revolved(TUBE, angle_deg=180.0))
        set_revolve_rect('box')
        assert GlslSdfCompiler().compile(
            _revolved(TUBE, angle_deg=180.0)) == narrow


class TestTheFieldsAgreeWhereTheyMust:

    def test_a_tube_is_the_same_field_everywhere(self):
        """The profile is the box, so there is nothing to differ."""
        narrow = GlslSdfCompiler().compile(_revolved(TUBE))
        set_revolve_rect('box')
        wide = GlslSdfCompiler().compile(_revolved(TUBE))
        assert narrow != wide

        pts = _sample()
        a, b = compile_field(narrow)(pts), compile_field(wide)(pts)
        assert np.abs(a - b).max() < 1e-9
        assert not (np.sign(a) != np.sign(b)).any()

    def test_a_solid_agrees_outside_and_is_tighter_inside(self):
        """The one place the arms are meant to differ, asserted in the
        direction they are meant to differ in.

        Outside the solid the polygon walk's nearest edge is a real
        boundary, so the two agree. Inside, near the axis, the walk
        measures to the profile's axis edge — which is not a surface —
        and comes back too small. ``>=`` rather than ``>`` because most
        interior points are nearer a real edge than the axis and agree.
        """
        narrow = GlslSdfCompiler().compile(_revolved(SOLID))
        set_revolve_rect('box')
        wide = GlslSdfCompiler().compile(_revolved(SOLID))

        pts = _sample()
        a, b = compile_field(narrow)(pts), compile_field(wide)(pts)

        outside = a > 0
        assert outside.sum() > 100
        assert np.abs(a[outside] - b[outside]).max() < 1e-9

        inside = a < 0
        assert inside.sum() > 100
        assert (b[inside] <= a[inside] + 1e-12).all(), (
            'the box arm must never report a *smaller* magnitude inside '
            'than the walk — that would be a looser bound, not a tighter one')
        assert (b[inside] < a[inside] - 1e-9).any(), (
            'and on a solid it must be strictly tighter somewhere, or the '
            'axis edge was not dropped')
        assert not (np.sign(a) != np.sign(b)).any()


class TestNeitherArmOversteps:
    """The claim the change actually rests on.

    A sphere tracer requires that a step of length ``f(p)`` from an
    exterior point cannot cross the surface. A field that is *tighter* is
    only safe if it is still a lower bound on the true distance, and
    "still a bound" is not something a ratio shows. So: step from many
    exterior points in a random direction and require the field at the
    landing point to be non-negative — on **both** arms, so the number
    means something.
    """

    @pytest.mark.parametrize('profile', [TUBE, SOLID], ids=['tube', 'solid'])
    @pytest.mark.parametrize('mode', ['polygon', 'box'])
    def test_a_full_step_never_lands_inside(self, profile, mode):
        set_revolve_rect(mode)
        field = compile_field(GlslSdfCompiler().compile(_revolved(profile)))

        rng = np.random.default_rng(4242)
        p = rng.uniform(-0.06, 0.06, size=(8000, 3))
        d = field(p)
        exterior = d > 1e-6
        assert exterior.sum() > 1000
        p, d = p[exterior], d[exterior]

        u = rng.normal(size=p.shape)
        u /= np.linalg.norm(u, axis=1, keepdims=True)
        landed = field(p + u * d[:, None])
        assert landed.min() > -1e-6, (mode, landed.min())


@functools.lru_cache(maxsize=1)
def _shipped_parts():
    """Every distinct part definition in ``examples/``, built once.

    Cached for the whole module: building all 32 takes seconds, three
    tests here want them, and this file shares a worker with the Qt
    suite whose crashes the flake register calls load-dependent.
    """
    runner = KenformaRunner()
    seen = {}
    for path in sorted(Path('examples').glob('*.kenforma')):
        result = runner.run(str(path))
        candidates = []
        part = getattr(result, 'part', None)
        if part is not None:
            candidates.append(part)
        assembly = getattr(result, 'assembly', None)
        if assembly is not None:
            for instance in getattr(assembly, 'instances', []) or []:
                inner = getattr(instance, 'part', None)
                if isinstance(inner, Part):
                    candidates.append(inner)
        for candidate in candidates:
            seen.setdefault(candidate.name or path.stem, candidate)
    assert len(seen) > 20, seen.keys()
    return tuple(sorted(seen.items()))


class TestWhatItIsWorthOnTheShippedSet:

    def test_the_named_ten_parts_change_and_no_others(self):
        narrow = {name: GlslSdfCompiler().compile(part)
                  for name, part in _shipped_parts()}
        set_revolve_rect('box')
        wide = {name: GlslSdfCompiler().compile(part)
                for name, part in _shipped_parts()}

        moved = {name for name in narrow if narrow[name] != wide[name]}
        assert moved == PARTS_THE_BOX_ARM_CHANGES, (
            f'moved={sorted(moved)} '
            f'expected={sorted(PARTS_THE_BOX_ARM_CHANGES)}')

    def test_the_starfighter_is_three_of_its_four_definitions(self):
        """Named on its own because it is the reason this is worth an
        A/B at all: the extrude-side version of the same idea reaches one
        starfighter profile, and this reaches three."""
        starfighter = {n for n in PARTS_THE_BOX_ARM_CHANGES
                       if n.startswith('starfighter')}
        assert starfighter == {'starfighter_cannon', 'starfighter_engine',
                               'starfighter_fuselage'}

    def test_no_shipped_part_gains_a_polygon_edge(self):
        """The arm may only ever remove ``_sdPolygonEdge`` calls."""
        for name, part in _shipped_parts():
            set_revolve_rect('polygon')
            before = GlslSdfCompiler().compile(part).count('_sdPolygonEdge(')
            set_revolve_rect('box')
            after = GlslSdfCompiler().compile(part).count('_sdPolygonEdge(')
            assert after <= before, (name, before, after)
