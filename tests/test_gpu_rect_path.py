"""
tests/test_gpu_rect_path.py
===========================
The ``sdf_box`` fast path, and the two restrictions #396 left on it.

#396 routed a **closed line chain on an XY sketch** to ``sdf_box``,
because that was the case that already reached the box through the
sketch's bounding box and so could be proved to change no emitted
shader. Two restrictions came with it: a single ``sk.polyline`` is the
same profile spelled differently and did not get the box, and an XZ or
YZ sketch is the same box with its axes permuted and did not either.

``set_rect_path('all')`` lifts both. The field is identical — an
axis-aligned box is ``sdf_box`` exactly, which is the whole reason the
branch exists — so what changes is cost, not fidelity, and that is a
question for the card. **The default is unchanged and these tests pin
that first**, because a fast path that quietly moves the shipped frame
is the one thing this must not be.

*What is actually at stake, measured.* Seven extrude profiles in
``examples/`` are axis-aligned rectangle polylines, on six parts:
``coffee_mug.Handle`` (YZ), ``gusset_weldment.Base`` (XY) and ``.Web``
(XZ), ``sae_manifold.Block`` (XY), ``starfighter_fuselage.RootPad``
(XZ), ``transparency_inner.Vane0`` (XY), ``hole_plate.plate_profile``
(XY). That is the whole of it — the other 28 axis-aligned rectangle
polylines in ``examples/`` are consumed by a **revolve**, where a
rectangle sweeps a cylinder or an annulus and the box path would be
wrong rather than faster.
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
    RECT_PATH_MODES,
    GlslSdfCompiler,
    rect_path,
    set_rect_path,
)
from kenforma.units import UnitSystem, mm

RECTANGLE = [(0, 0), (30, 0), (30, 20), (0, 20)]
L_SHAPE = [(0, 0), (30, 0), (30, 10), (10, 10), (10, 20), (0, 20)]

#: The shipped parts whose GLSL the wide path changes, and the one
#: profile on each that it changes. Named rather than counted so a
#: regression says *which* part moved. ``hole_plate`` is the seventh
#: axis-aligned polyline rectangle (#650). The seat-E tutorials
#: (``chamfered_block``, ``cut_plate``, ``filleted_block``,
#: ``gdt_pad``, ``patterned_plate``, ``shelled_block``) are further
#: XY polyline rectangles and join the set for the same reason.
#: ``lifting_eye`` used to be here when Flange and Platform were
#: axis-aligned four-point rectangles. They are rounded-rects now
#: (corner radii), so the wide rect path no longer changes the
#: field. ``first_hour`` is the hour-path pad + boss: both
#: axis-aligned polyline rectangles (the boss sits on ``Pad.top``).
#: ``castle_dice_tower`` joins for the tray (XY) plus the
#: axis-aligned exit reveals and the four cardinal crenels.
#: ``drilled_block`` is the Difference tutorial: one XY
#: polyline rectangle (the host block) plus a circular pin.
#: ``variable_radius_fillet`` is the G3/G8 20 mm XY polyline cube.
PARTS_THE_WIDE_PATH_CHANGES = {
    'castle_dice_tower',
    'chamfered_block',
    'coffee_mug',
    'cut_plate',
    'drilled_block',
    'filleted_block',
    'first_hour',
    'gdt_pad',
    'gusset_weldment',
    'hole_plate',
    'open_box',
    'patterned_plate',
    'sae_manifold',
    'shelled_block',
    'starfighter_fuselage',
    'transparency_inner',
    'variable_radius_fillet',
}


@pytest.fixture(autouse=True)
def _restore_rect_path():
    """No test may leak the knob into the next one.

    The emitter reads it at emit time, so a leaked ``'all'`` would move
    another file's byte-identity assertion and read as that file's bug.
    """
    previous = rect_path()
    yield
    set_rect_path(previous)


def _part(corners, *, plane='XY', spelling='polyline', depth_mm=5.0):
    """One extruded profile on the named plane."""
    part = Part(name='rect_probe', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())
    plane_obj = {'XY': part.XY_plane, 'XZ': part.XZ_plane,
                 'YZ': part.YZ_plane}[plane]

    @part.sketch(plane_obj)
    def profile(sk):
        if spelling == 'polyline':
            sk.polyline([(x * mm, y * mm) for x, y in corners])
            return sk
        pts = [sk.point(x * mm, y * mm) for x, y in corners]
        for i in range(len(pts)):
            sk.line(pts[i], pts[(i + 1) % len(pts)])
        return sk

    part.extrude(profile, depth=depth_mm * mm, name='E')
    return part


def _fields_agree(a_glsl, b_glsl, *, seed=20260909, n=4000):
    """Do two shaders describe the same field, to float noise?

    Sampled over a box comfortably larger than the profile so that
    inside, outside and the surface are all covered — an agreement
    measured only outside would not notice a sign error.
    """
    rng = np.random.default_rng(seed)
    pts = np.column_stack([rng.uniform(-0.02, 0.05, n),
                           rng.uniform(-0.02, 0.05, n),
                           rng.uniform(-0.02, 0.05, n)])
    a = compile_field(a_glsl)(pts)
    b = compile_field(b_glsl)(pts)
    return np.abs(a - b).max(), bool((np.sign(a) != np.sign(b)).any())


# ── the default does not move ────────────────────────────────────────────────

class TestTheDefaultIsWhatShips:

    def test_the_default_mode_is_the_narrow_one(self):
        assert rect_path() == 'chain-xy'
        assert RECT_PATH_MODES == ('chain-xy', 'all')

    def test_the_shipped_parts_are_byte_identical_under_the_default(self):
        """The knob exists; it changes nothing until it is set.

        Compiles every part definition in ``examples/`` twice — once
        with the knob untouched, once with it explicitly set to its own
        default — and requires the two to be the same string. That is
        the cheap half of "nothing shipped moves"; the other half is
        that the default *is* the pre-#396-follow-up behaviour, which
        `tests/test_gl_compiler_line_chain.py` already pins by
        requiring a polyline rectangle to keep its polygon walk.
        """
        for name, part in _shipped_parts():
            untouched = GlslSdfCompiler().compile(part)
            set_rect_path('chain-xy')
            explicit = GlslSdfCompiler().compile(part)
            assert untouched == explicit, name

    def test_an_unknown_mode_is_refused_by_name(self):
        with pytest.raises(ValueError) as caught:
            set_rect_path('box')
        assert 'box' in str(caught.value)
        assert rect_path() == 'chain-xy', 'a refusal must not change it'

    def test_setting_it_returns_the_previous_value(self):
        assert set_rect_path('all') == 'chain-xy'
        assert set_rect_path('chain-xy') == 'all'


# ── the wide arm: same field, different form ─────────────────────────────────

class TestAPolylineRectangleReachesTheBox:

    def test_the_narrow_arm_keeps_the_polygon_walk(self):
        glsl = GlslSdfCompiler().compile(_part(RECTANGLE))
        assert '_sdPolygonEdge' in glsl
        assert 'sdf_box(' not in glsl

    def test_the_wide_arm_emits_one_box_instead_of_four_edges(self):
        set_rect_path('all')
        glsl = GlslSdfCompiler().compile(_part(RECTANGLE))
        assert 'sdf_box(' in glsl
        assert '_sdPolygonEdge' not in glsl

    def test_the_two_arms_describe_the_same_field(self):
        """The claim the whole change rests on. ``sdf_box`` is exact for
        an axis-aligned box and so is the polygon walk, so they must
        agree to float noise everywhere — not merely outside, and not
        merely in sign."""
        narrow = GlslSdfCompiler().compile(_part(RECTANGLE))
        set_rect_path('all')
        wide = GlslSdfCompiler().compile(_part(RECTANGLE))
        assert narrow != wide

        worst, sign_flip = _fields_agree(narrow, wide)
        assert not sign_flip
        assert worst < 1e-9, worst

    def test_a_non_rectangle_is_untouched_by_the_wide_arm(self):
        """The widening must not widen anything else. An L is not a box
        and both arms must draw it the same way, textually."""
        narrow = GlslSdfCompiler().compile(_part(L_SHAPE))
        set_rect_path('all')
        assert GlslSdfCompiler().compile(_part(L_SHAPE)) == narrow


class TestTheOtherTwoPlanes:
    """XZ and YZ, which is where the starfighter's one profile lives.

    The general polygon branch already swizzles ``p.xz`` / ``p.yz`` and
    extrudes along y / x. The box has to permute the same way, and
    getting that permutation wrong produces a box that is the right size
    in the wrong place — which a text assertion catches and an
    eyeball does not.
    """

    @pytest.mark.parametrize('plane,expect_centre_order', [
        ('XY', 'profile axes x and y, depth along z'),
        ('XZ', 'profile axes x and z, depth along y'),
        ('YZ', 'profile axes y and z, depth along x'),
    ])
    def test_each_plane_agrees_with_its_own_polygon_walk(
            self, plane, expect_centre_order):
        narrow = GlslSdfCompiler().compile(_part(RECTANGLE, plane=plane))
        assert '_sdPolygonEdge' in narrow, expect_centre_order

        set_rect_path('all')
        wide = GlslSdfCompiler().compile(_part(RECTANGLE, plane=plane))
        assert 'sdf_box(' in wide and '_sdPolygonEdge' not in wide

        worst, sign_flip = _fields_agree(narrow, wide)
        assert not sign_flip, plane
        assert worst < 1e-9, (plane, worst)

    def test_a_line_chain_on_xz_also_reaches_the_box_in_the_wide_arm(self):
        """#396's own case, minus the XY restriction. It went through the
        polygon walk before; in the wide arm it is a box, and the field
        is the same one."""
        narrow = GlslSdfCompiler().compile(
            _part(RECTANGLE, plane='XZ', spelling='lines'))
        assert '_sdPolygonEdge' in narrow

        set_rect_path('all')
        wide = GlslSdfCompiler().compile(
            _part(RECTANGLE, plane='XZ', spelling='lines'))
        assert 'sdf_box(' in wide

        worst, sign_flip = _fields_agree(narrow, wide)
        assert not sign_flip
        assert worst < 1e-9, worst


# ── what it is worth on the shipped set ──────────────────────────────────────

@functools.lru_cache(maxsize=1)
def _shipped_parts():
    """Every distinct part definition in ``examples/``, built once.

    Cached across the whole module. Building all 32 examples takes a few
    seconds, four tests here want them, and this file shares a worker
    with the Qt suite whose crash register says its crashes are
    "intermittent under load, never alone" — so the cheapest thing this
    file can do for the run it is part of is to not do the same work
    four times.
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
            name = candidate.name or path.stem
            seen.setdefault(name, candidate)
    assert len(seen) > 20, seen.keys()
    return tuple(sorted(seen.items()))


class TestWhatItIsWorthOnTheShippedSet:

    def test_exactly_the_named_shipped_parts_change(self):
        """A characterisation, and it is the point of the PR.

        If this list grows, the widening has caught something it was not
        measured on and the A/B number no longer covers the change. If
        it shrinks, an example lost a rectangle. Either way the number
        Andrew is asked to run stops matching the code, which is the
        failure this exists to make loud. ``open_box`` is a new
        polyline rectangle on XY — the sixth, after the five #396
        measured. ``hole_plate`` is the seventh. The three seat-E
        tutorials add three more XY rectangles.
        """
        narrow = {name: GlslSdfCompiler().compile(part)
                  for name, part in _shipped_parts()}
        set_rect_path('all')
        wide = {name: GlslSdfCompiler().compile(part)
                for name, part in _shipped_parts()}

        moved = {name for name in narrow if narrow[name] != wide[name]}
        assert moved == PARTS_THE_WIDE_PATH_CHANGES, (
            f'moved={sorted(moved)} '
            f'expected={sorted(PARTS_THE_WIDE_PATH_CHANGES)}')

    def test_every_part_that_changes_keeps_its_field(self):
        """The widening is a cost change on the shipped set too, not
            only on the probes above. Each named part is sampled over its
        own bounding box rather than a fixed one, because they range
        from a 30 mm handle to a 300 mm fuselage."""
        for name, part in _shipped_parts():
            if name not in PARTS_THE_WIDE_PATH_CHANGES:
                continue
            set_rect_path('chain-xy')
            narrow = GlslSdfCompiler().compile(part)
            set_rect_path('all')
            wide = GlslSdfCompiler().compile(part)
            assert narrow != wide, name

            lo, hi = _part_extent(part)
            rng = np.random.default_rng(hash(name) % (2 ** 32))
            pts = rng.uniform(lo, hi, size=(3000, 3))
            a = compile_field(narrow)(pts)
            b = compile_field(wide)(pts)
            assert np.abs(a - b).max() < 1e-9, name
            assert not (np.sign(a) != np.sign(b)).any(), name


def _part_extent(part, pad=0.02):
    """A generous world box around a part, in metres.

    Read off the sketch geometry rather than from a build, so it needs
    no OCC. Padded well past the profile so the sample covers outside,
    surface and inside.
    """
    values = []
    for feature in part.features:
        if feature.kind != 'sketch':
            continue
        sketch = (feature.params or {}).get('sketch')
        for polyline in (getattr(sketch, '_polylines', None) or {}).values():
            for x, y in polyline.points_si:
                values += [abs(x), abs(y)]
        for circle in (getattr(sketch, '_circles', None) or {}).values():
            values.append(abs(circle.center.x) + circle.radius)
            values.append(abs(circle.center.y) + circle.radius)
    reach = (max(values) if values else 0.05) + pad
    return -reach, reach
