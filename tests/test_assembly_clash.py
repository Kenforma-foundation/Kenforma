"""
tests/test_assembly_clash.py
============================
Volume interference between two PartInstances.

ROADMAP Assemble / Interference asked for an in-the-loop clash check.
This is the smallest honest one: a point strictly inside both solids.
Not a boolean common, not ``Part.bbox_si``, not a solver rewrite.

What the cloud tier can pin
---------------------------
The refusals. A part-less instance, the same instance twice, an empty
assembly, a missing pythonocc — each has an answer that does not need
a solid. The overlap-box / millimetre-scale helpers too. Those run
anywhere Python does.

What only OCC can pin
---------------------
The two pairs the card named: a known intersecting pair (two boxes on
top of each other) and a clear pair (the same boxes a gap apart). A
few honesty cases sit next to them so an AABB-only or
distance-zero-is-clash implementation cannot pass:

* Flush faces (distance 0, no shared volume) are not a clash.
* One box nested inside another is a clash.
* Two L-shapes whose boxes overlap but whose material does not are
  not a clash — the reason ``bbox_si`` refuses to call itself
  collision detection.

Run with:
    pytest tests/test_assembly_clash.py -v
    pytest tests/test_assembly_clash.py -v -m occ
"""

from __future__ import annotations

from pathlib import Path

import pytest

import numpy as np

from kenforma.assembly import (
    Assembly, Clash, ClashUnavailableError, PartInstance, clash,
)
from kenforma.assembly.clash import _overlap, _overlap_grid, _transform_mm
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm, radian


# ── Fixtures ──────────────────────────────────────────────────────────────────


def _units():
    return UnitSystem(length=inch, angle=degree)


def _box(name: str = 'box', *, size=2.0) -> Part:
    """An axis-aligned cube ``size`` inches on a side, from the origin."""
    part = Part(units=_units(), name=name, material=Material.aluminum())
    s = size * inch

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([(0 * inch, 0 * inch), (s, 0 * inch),
                     (s, s), (0 * inch, s)])
        return sk

    part.extrude(outline, depth=s, name=name.title())
    return part


def _ell(name: str = 'ell') -> Part:
    """An L in the XY plane, 3×3 in extent, 1 in thick, 1 in tall.

    Foot [0,3]×[0,1] and stem [0,1]×[0,3]. The empty corner [1,3]×[1,3]
    is the region a translated copy can sit in without sharing volume
    while still overlapping the AABB.
    """
    part = Part(units=_units(), name=name, material=Material.aluminum())

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (3 * inch, 0 * inch),
            (3 * inch, 1 * inch), (1 * inch, 1 * inch),
            (1 * inch, 3 * inch), (0 * inch, 3 * inch),
        ])
        return sk

    part.extrude(outline, depth=1 * inch, name=name.title())
    return part


def _instance(name: str, part, *, tx=0.0, ty=0.0, tz=0.0) -> PartInstance:
    inst = PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=part,
        units=_units(),
    )
    if tx or ty or tz:
        inst.translate(tx * inch, ty * inch, tz * inch)
    return inst


def _assembly(*instances: PartInstance) -> Assembly:
    asm = Assembly(name='clash_probe', units=_units())
    asm._instances.extend(instances)
    return asm


# ── Cloud tier: refusals that do not need a solid ─────────────────────────────


class TestT8Phase2Contract:
    """Keyword defaults and the record-only hook. No solid required."""

    def test_find_clashes_multithread_defaults_on(self):
        import inspect

        from kenforma.assembly.clash import find_clashes

        parameter = inspect.signature(find_clashes).parameters['multithread']
        assert parameter.default is True

    def test_clash_placed_solids_multithread_defaults_off(self):
        import inspect

        from kenforma.assembly.clash import clash_placed_solids

        parameter = inspect.signature(clash_placed_solids).parameters[
            'multithread']
        assert parameter.default is False

    def test_the_outcome_hook_defaults_off(self):
        import inspect

        from kenforma.assembly.clash import clash_placed_solids, find_clashes

        assert inspect.signature(clash_placed_solids).parameters[
            'outcomes'].default is None
        assert inspect.signature(find_clashes).parameters[
            'outcomes'].default is None

    def test_assembly_clashes_passes_multithread(self, monkeypatch):
        import importlib

        seen = {}

        def fake(assembly, **kwargs):
            seen.update(kwargs)
            return []

        mod = importlib.import_module('kenforma.assembly.clash')
        monkeypatch.setattr(mod, 'find_clashes', fake)
        assert _assembly(_instance('only', _box())).clashes() == []
        assert seen['multithread'] is True
        assert seen['thin'] is True


class TestClashRefusals:

    def test_the_same_instance_is_not_a_pair(self):
        inst = _instance('only', _box())
        with pytest.raises(ValueError, match='both'):
            clash(inst, inst)

    def test_a_partless_instance_is_refused_by_name(self):
        units = _units()
        bare = PartInstance(
            name='ghost', source_path=Path('ghost.kenforma'),
            part=None, units=units,
        )
        other = _instance('solid', _box())
        with pytest.raises(ValueError, match='ghost'):
            clash(bare, other)
        with pytest.raises(ValueError, match='ghost'):
            clash(other, bare)

    def test_an_empty_assembly_has_no_clashes(self):
        assert Assembly(name='empty', units=_units()).clashes() == []

    def test_one_instance_is_not_a_pair(self):
        asm = _assembly(_instance('only', _box()))
        assert asm.clashes() == []

    def test_clash_names_the_missing_kernel_when_occ_is_absent(self):
        try:
            import OCC.Core  # noqa: F401
        except ImportError:
            pass
        else:
            pytest.skip('OCC is present; this pins the absent-kernel message')
        a = _instance('a', _box())
        b = _instance('b', _box())
        with pytest.raises(ClashUnavailableError, match='pythonocc-core'):
            clash(a, b)
        with pytest.raises(ClashUnavailableError, match='pythonocc-core'):
            _assembly(a, b).clashes()


class TestClashHelpers:
    """The contact-band and unit-scale arithmetic, without a solid."""

    def test_disjoint_boxes_have_no_overlap(self):
        assert _overlap((0, 0, 0, 1, 1, 1), (2, 0, 0, 3, 1, 1)) is None

    def test_flush_boxes_make_a_degenerate_overlap(self):
        hit = _overlap((0, 0, 0, 1, 1, 1), (1, 0, 0, 2, 1, 1))
        assert hit == (1, 0, 0, 1, 1, 1)
        assert list(_overlap_grid(hit)) == []

    def test_a_volume_overlap_is_sampled_inside_the_box(self):
        samples = list(_overlap_grid((0, 0, 0, 10, 10, 10)))
        assert len(samples) == 125
        assert all(0 < p[0] < 10 and 0 < p[1] < 10 and 0 < p[2] < 10
                   for p in samples)

    def test_instance_translation_is_scaled_to_millimetres(self):
        T = np.eye(4)
        T[0, 3] = 0.0254          # 1 inch, SI metres
        scaled = _transform_mm(T)
        assert scaled[0][3] == pytest.approx(25.4)
        assert scaled[1][3] == 0.0
        assert scaled[3][3] == 1.0

    def test_shell_gap_is_the_hypotenuse_of_the_two_gaps(self):
        from kenforma.assembly.clash_bounds import interval_gap, shell_gap

        assert interval_gap(0.0, 1.0, 1.0, 2.0) == 0.0
        assert interval_gap(0.0, 1.0, 3.0, 5.0) == pytest.approx(2.0)
        assert shell_gap((0, 1, 0, 1), (4, 5, 5, 6)) == pytest.approx(5.0)
        assert shell_gap((0, 2, 0, 2), (1, 3, 1, 3)) == 0.0

    def test_a_microradian_tilt_is_not_the_same_axis(self):
        import math

        from kenforma.assembly.clash_bounds import Axis, _on_axis

        axis = Axis((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        tilt = (math.sin(4.5e-6), 0.0, math.cos(4.5e-6))
        assert _on_axis((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), axis) is True
        assert _on_axis((0.0, 0.0, 0.0), tilt, axis) is False

    def test_minimum_interference_is_the_contact_band(self):
        from kenforma.assembly.clash import (
            _DEGENERATE_MM, _MIN_INTERFERENCE_MM,
        )

        # Half the band is the first normal offset. A thinner sliver
        # can sit past that offset, so the claim stops here.
        assert _MIN_INTERFERENCE_MM == 1e-4
        assert _MIN_INTERFERENCE_MM == _DEGENERATE_MM

    def test_precheck_env_zero_is_off(self, monkeypatch):
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        assert mod._precheck_requested(True) is True
        monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '0')
        assert mod._precheck_requested(True) is False
        monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '1')
        assert mod._precheck_requested(True) is True


# ── Against the solids OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestClashOnTheSolid:
    """The two pairs the card named, plus the honesty cases."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_two_boxes_on_top_of_each_other_clash(self):
        a = _instance('a', _box('a'))
        b = _instance('b', _box('b'))
        hit = clash(a, b)
        assert hit is not None
        assert hit == Clash(a='a', b='b', distance_si=hit.distance_si)
        assert hit.distance_si == pytest.approx(0.0, abs=1e-9)

    def test_two_boxes_a_gap_apart_are_clear(self):
        a = _instance('a', _box('a'))
        b = _instance('b', _box('b'), tx=4.0)
        assert clash(a, b) is None
        assert clash(b, a) is None

    def test_two_boxes_that_cross_in_the_middle_clash(self):
        """Partial overlap, not coincident centroids.

        A 2 in cube at the origin and one shifted 1 in in X share
        [1,2]×[0,2]×[0,2]. The intersecting-pair test above could be
        answered from centroids alone; this one cannot.
        """
        a = _instance('a', _box('a'))
        b = _instance('b', _box('b'), tx=1.0)
        hit = clash(a, b)
        assert hit is not None
        assert {hit.a, hit.b} == {'a', 'b'}

    def test_assembly_clashes_reports_the_intersecting_pair_only(self):
        left = _instance('left', _box('left'))
        mid = _instance('mid', _box('mid'), tx=1.0)   # overlaps left
        far = _instance('far', _box('far'), tx=10.0)
        hits = _assembly(left, mid, far).clashes()
        assert [(c.a, c.b) for c in hits] == [('left', 'mid')]

    def test_flush_faces_are_not_a_clash(self):
        """Coincident mates sit here. Distance 0 is not interference."""
        a = _instance('a', _box('a'))
        b = _instance('b', _box('b'), tx=2.0)
        assert clash(a, b) is None

    def test_a_box_nested_inside_another_clashes(self):
        outer = _instance('outer', _box('outer', size=3.0))
        inner = _instance('inner', _box('inner', size=1.0), tx=1.0, ty=1.0, tz=1.0)
        hit = clash(outer, inner)
        assert hit is not None
        assert {hit.a, hit.b} == {'inner', 'outer'}

    def test_overlapping_aabbs_without_shared_volume_are_clear(self):
        """The case ``bbox_si`` would get wrong, on purpose.

        Two L's, the second shifted (2, 2, 0) in. Their boxes share
        [2,3]×[2,3]×[0,1]; their material does not.
        """
        a = _instance('a', _ell('a'))
        b = _instance('b', _ell('b'), tx=2.0, ty=2.0)
        assert clash(a, b) is None


# ── Precheck must not change a reported clash ────────────────────────────────


def _mm_part(name: str) -> Part:
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _revolve(name: str, corners) -> Part:
    """Full turn of a closed (r, z) rectangle, coordinates in millimetres."""
    part = _mm_part(name)

    @part.sketch(part.XZ_plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline([(r * mm, z * mm) for r, z in corners])
        return sk

    part.revolve(profile, name=name)
    return part


def _tube(name: str, r_in: float, r_out: float, z0: float, z1: float) -> Part:
    return _revolve(name, (
        (r_in, z0), (r_out, z0), (r_out, z1), (r_in, z1),
    ))


def _cylinder(name: str, radius: float, z0: float, z1: float) -> Part:
    return _revolve(name, (
        (0.0, z0), (radius, z0), (radius, z1), (0.0, z1),
    ))


def _at_origin(name: str, part: Part) -> PartInstance:
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=part,
        units=UnitSystem(length=mm, angle=degree),
    )


def _assert_precheck_matches(a, b):
    """``precheck`` may skip a pair. It may not change the clash."""
    forward = clash(a, b, precheck=False)
    assert clash(a, b, precheck=True) == forward
    backward = clash(b, a, precheck=False)
    assert clash(b, a, precheck=True) == backward
    return forward


def _shells(shape):
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    found = []
    while walk.More():
        found.append(topods.Shell(walk.Current()))
        walk.Next()
    return found


def _shell_span(shape) -> float:
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    x0, y0, z0, x1, y1, z1 = box.Get()
    return (x1 - x0) + (y1 - y0) + (z1 - z0)


def _holed_box(outer, void, *, void_first: bool):
    """A box minus a box, shells ordered with ``BRep_Builder``.

    ``BRepAlgoAPI_Cut`` lists the outer shell first. Rebuilding the
    solid is what puts the void shell in front.
    """
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Solid
    from OCC.Core.gp import gp_Pnt

    def block(corners):
        return BRepPrimAPI_MakeBox(
            gp_Pnt(*corners[0]), gp_Pnt(*corners[1]),
        ).Solid()

    cut = BRepAlgoAPI_Cut(block(outer), block(void)).Shape()
    found = _shells(cut)
    found.sort(key=_shell_span)
    if not void_first:
        found.reverse()
    builder = BRep_Builder()
    solid = TopoDS_Solid()
    builder.MakeSolid(solid)
    for shell in found:
        builder.Add(solid, shell)
    return solid


def _example_assembly_names() -> list[str]:
    """Every example whose source builds an ``Assembly``.

    ``micro_turbojet.kenforma`` is not on main. When that file lands
    in ``examples/`` it is picked up here without a copy of the
    draft branch.
    """
    root = Path(__file__).resolve().parents[1] / 'examples'
    names = []
    for path in sorted(root.glob('*.kenforma')):
        text = path.read_text(encoding='utf-8', errors='replace')
        if 'Assembly(' in text:
            names.append(path.name)
    return names


@pytest.mark.occ
class TestPrecheckAgreesWithTheDistanceQuery:
    """The bound skips a pair only when it can prove the pair is clear."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_an_embedded_sleeve_is_still_a_clash(self):
        tube = _at_origin('tube', _tube('tube', 10, 20, 0, 100))
        sleeve = _at_origin('sleeve', _tube('sleeve', 14, 16, 20, 80))
        hit = _assert_precheck_matches(tube, sleeve)
        assert hit == Clash(a='sleeve', b='tube', distance_si=0.0)

    def test_a_race_inside_an_uncut_housing_is_still_a_clash(self):
        housing = _at_origin('housing', _cylinder('housing', 45, 0, 90))
        race = _at_origin('race', _tube('race', 25, 30, 20, 70))
        hit = _assert_precheck_matches(housing, race)
        assert hit == Clash(a='housing', b='race', distance_si=0.0)

    def test_a_nested_coaxial_shaft_keeps_distance_zero(self):
        """The shaft ends sit 10 mm inside the bore. They do not touch.

        One solid contains the other, so the distance query's inner
        solution is 0 and the sample finds shared volume. The radial
        gap is 5 mm. Reporting that gap is a different answer.
        """
        shaft = _at_origin('shaft', _cylinder('shaft', 5, 10, 30))
        bore = _at_origin('bore', _cylinder('bore', 10, 0, 40))
        hit = _assert_precheck_matches(shaft, bore)
        assert hit == Clash(a='bore', b='shaft', distance_si=0.0)

    def test_a_rotated_nested_shaft_keeps_distance_zero(self):
        """Same end clearance, turned together about Y."""
        shaft = _at_origin('shaft', _cylinder('shaft', 5, 10, 30))
        bore = _at_origin('bore', _cylinder('bore', 10, 0, 40))
        shaft.rotate_y(30 * degree)
        bore.rotate_y(30 * degree)
        hit = _assert_precheck_matches(shaft, bore)
        assert hit == Clash(a='bore', b='shaft', distance_si=0.0)

    def test_a_tilted_shaft_in_a_bore_is_still_a_clash(self):
        """4.5 µrad over 10 m enters a cylindrical bore of r = 10.01.

        The block is the wall outside that bore. Untilted, the shaft
        (r = 10) misses it. The tilt puts the far end through the
        wall. A near-parallel snap onto the bore axis calls the
        0.01 mm radial gap a separation.
        """
        wall = _mm_part('wall')

        @wall.sketch(wall.XY_plane, name='wall_sk')
        def outline(sk):
            sk.polyline([
                (10.005 * mm, -20 * mm), (40 * mm, -20 * mm),
                (40 * mm, 20 * mm), (10.005 * mm, 20 * mm),
            ])
            return sk

        box = wall.extrude(outline, depth=10000 * mm, name='box')

        @wall.sketch(wall.XZ_plane, name='bore_sk')
        def profile(sk):
            sk.polyline([
                (0 * mm, -1 * mm), (10.01 * mm, -1 * mm),
                (10.01 * mm, 10001 * mm), (0 * mm, 10001 * mm),
            ])
            return sk

        tool = wall.revolve(profile, name='bore_tool')
        wall.difference(box, tool, name='wall')
        block = _at_origin('wall', wall)
        shaft = _at_origin('shaft', _cylinder('shaft', 10, -250, 10250))
        shaft.rotate_y(4.5e-6 * radian)
        hit = _assert_precheck_matches(block, shaft)
        assert hit == Clash(a='shaft', b='wall', distance_si=0.0)

    def test_a_void_shell_listed_first_is_still_a_clash(self, monkeypatch):
        """B's void shell is the first shell. Its vertex is not the outer one.

        A is [0, 100]³ minus [40, 60]³, outer shell first. B is
        [30, 70]³ minus [45, 55]³, void shell first. The material
        overlaps. A classifier that only sees B's first vertex
        finds that point inside A's void and skips the pair.
        """
        import importlib

        solid_a = _holed_box(
            ((0, 0, 0), (100, 100, 100)),
            ((40, 40, 40), (60, 60, 60)),
            void_first=False,
        )
        solid_b = _holed_box(
            ((30, 30, 30), (70, 70, 70)),
            ((45, 45, 45), (55, 55, 55)),
            void_first=True,
        )
        spans_b = [_shell_span(shell) for shell in _shells(solid_b)]
        assert spans_b[0] < spans_b[1]
        spans_a = [_shell_span(shell) for shell in _shells(solid_a)]
        assert spans_a[0] > spans_a[1]

        mod = importlib.import_module('kenforma.assembly.clash')

        def placed(inst, _local):
            return solid_a if inst.name == 'a' else solid_b

        monkeypatch.setattr(mod, '_placed_solid', placed)
        a = _at_origin('a', _mm_part('a'))
        b = _at_origin('b', _mm_part('b'))
        hit = _assert_precheck_matches(a, b)
        assert hit == Clash(a='a', b='b', distance_si=0.0)

    def test_a_convex_edge_graze_is_not_a_clash(self):
        """Ray parity counts one hit on a convex edge and reports IN.

        That path is not used. Both flags stay on ``BRepClass3d``,
        and an edge-only touch is not a clash.
        """
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        assert not hasattr(mod, '_ray_inside')
        assert not hasattr(mod, '_fast_inside')
        a = _instance('a', _box('a', size=2.0))
        b = _instance('b', _box('b', size=2.0), tx=2.0, ty=-2.0)
        assert _assert_precheck_matches(a, b) is None

    def test_zero_disables_precheck_on_the_assembly_path(self, monkeypatch):
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        calls = []
        real = mod._proven_clear

        def wrapped(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(mod, '_proven_clear', wrapped)
        monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '0')
        a = _instance('a', _box('a'))
        b = _instance('b', _box('b'))
        hits = _assembly(a, b).clashes()
        assert calls == []
        assert hits == [clash(a, b, precheck=False)]

    def test_the_default_still_runs_the_precheck(self, monkeypatch):
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        calls = []
        real = mod._proven_clear

        def wrapped(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(mod, '_proven_clear', wrapped)
        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        a = _instance('a', _box('a'))
        b = _instance('b', _box('b'))
        hits = _assembly(a, b).clashes()
        assert calls
        assert hits == [clash(a, b, precheck=False)]

    def test_nested_coaxial_stack_with_coincident_mates(self):
        """Casing, liner, shaft, nozzle ring. Flush faces are mates.

        The real micro-turbojet example is not on this branch. This
        stack is the coaxial shape that example is made of. A tube
        around the shaft is not a clash.
        """
        import importlib

        casing = _at_origin('casing', _tube('casing', 40, 50, 0, 80))
        liner = _at_origin('liner', _tube('liner', 30, 40, 0, 80))
        shaft = _at_origin('shaft', _cylinder('shaft', 10, 0, 80))
        nozzle = _at_origin('nozzle_ring', _tube('nozzle_ring', 10, 30, 40, 70))
        assembly = _assembly(casing, liner, shaft, nozzle)
        find_clashes = importlib.import_module(
            'kenforma.assembly.clash').find_clashes
        on = {(c.a, c.b): c.distance_si
              for c in find_clashes(assembly, precheck=True)}
        off = {(c.a, c.b): c.distance_si
               for c in find_clashes(assembly, precheck=False)}
        assert set(on) == set(off)
        for key in off:
            assert on[key] == pytest.approx(off[key], abs=1e-9)
        # Flush at r=40, r=30 and r=10: those are mates, not clashes.
        # A tube around the shaft is clear however deep the nesting.
        # The axial centroid used to sit inside the shaft and report
        # the radial gap (casing 0.030, liner 0.020). That is not a
        # volume overlap.
        assert set(off) == set()

    @pytest.mark.parametrize('name', _example_assembly_names())
    def test_example_assembly(self, name):
        import importlib

        from kenforma.runner import KenformaRunner

        path = Path(__file__).resolve().parents[1] / 'examples' / name
        result = KenformaRunner(verbose=False).run(str(path))
        assembly = result.assembly
        if assembly is None:
            pytest.skip(f'{name} is not an assembly')
        classifiable = [
            inst for inst in assembly.instances if inst.part is not None
        ]
        if len(classifiable) < 2:
            pytest.skip(f'{name} has fewer than two classifiable instances')
        find_clashes = importlib.import_module(
            'kenforma.assembly.clash').find_clashes
        on = {(c.a, c.b): c.distance_si
              for c in find_clashes(assembly, precheck=True)}
        off = {(c.a, c.b): c.distance_si
               for c in find_clashes(assembly, precheck=False)}
        assert set(on) == set(off)
        for key in off:
            assert on[key] == pytest.approx(off[key], abs=1e-9)
        if 'turbojet' in name:
            assert off == {}, [
                (a, b, dist) for (a, b), dist in sorted(off.items())
            ]


def _mm_block(name, x0, y0, z0, x1, y1, z1):
    """Axis-aligned box in millimetres, as a placed instance."""
    part = _mm_part(name)

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([
            (x0 * mm, y0 * mm), (x1 * mm, y0 * mm),
            (x1 * mm, y1 * mm), (x0 * mm, y1 * mm),
        ])
        return sk

    part.extrude(outline, depth=(z1 - z0) * mm, name=name)
    inst = _at_origin(name, part)
    if z0 != 0.0:
        inst.translate(0 * mm, 0 * mm, z0 * mm)
    return inst


def _cube_about(name, center_mm, rotation_deg):
    """A 10 mm cube whose centre is ``center_mm``, turned about Z."""
    import math

    inst = _mm_block(name, 0, 0, 0, 10, 10, 10)
    angle = math.radians(rotation_deg)
    c, s = math.cos(angle), math.sin(angle)
    turn = np.eye(4)
    turn[0, 0], turn[0, 1] = c, -s
    turn[1, 0], turn[1, 1] = s, c
    to_origin = np.eye(4)
    to_origin[:3, 3] = (-0.005, -0.005, -0.005)
    to_center = np.eye(4)
    to_center[:3, 3] = tuple(float(v) / 1000.0 for v in center_mm)
    inst.set_transform(to_center @ turn @ to_origin)
    return inst


@pytest.mark.occ
class TestShellContainment:
    """Past the contact band, a shell sample decides. The centroid does not.

    Each case is both argument orders, with the pre-check on and off.
    ``_assert_precheck_matches`` is that pair of checks for parts.
    Raw solids go through :func:`clash_placed_solids`, which is the
    function the worker calls.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_a_tube_around_a_shaft_is_not_a_clash(self):
        """ri 10.2, ro 15, z 0..40 around a shaft r 10, z -10..50.

        The radial gap is 0.2 mm. The old centroid test reported that
        gap. The shaft is in the bore, not in the tube's material.
        """
        tube = _at_origin('tube', _tube('tube', 10.2, 15, 0, 40))
        shaft = _at_origin('shaft', _cylinder('shaft', 10, -10, 50))
        assert _assert_precheck_matches(tube, shaft) is None

    def test_a_tilted_shaft_in_a_larger_bore_is_not_a_clash(self):
        """Same shaft, turned 5 degrees, inside a bore that still clears it.

        Five degrees over the shaft's length reaches about 14.4 mm
        from the axis. The bore's inner radius is 22 mm.
        """
        tube = _at_origin('tube', _tube('tube', 22, 30, -20, 70))
        shaft = _at_origin('shaft', _cylinder('shaft', 10, -10, 50))
        shaft.rotate_y(5 * degree)
        assert _assert_precheck_matches(tube, shaft) is None

    def test_a_cube_inside_a_solid_block_is_a_clash(self):
        """10 mm cube inside a 50 mm block. The nearest face is 20 mm away."""
        block = _mm_block('block', 0, 0, 0, 50, 50, 50)
        cube = _mm_block('cube', 20, 20, 20, 30, 30, 30)
        hit = _assert_precheck_matches(block, cube)
        assert hit == Clash(a='block', b='cube', distance_si=0.0)

    def test_a_rotated_cube_inside_a_solid_block_is_a_clash(self):
        """Same cube, turned 30 degrees about its own centre.

        The half-diagonal is about 8.7 mm and the centre is 25 mm
        from each face, so the boundaries stay more than 5 mm apart.
        """
        block = _mm_block('block', 0, 0, 0, 50, 50, 50)
        cube = _cube_about('cube', (25, 25, 25), 30)
        hit = _assert_precheck_matches(block, cube)
        assert hit == Clash(a='block', b='cube', distance_si=0.0)

    def test_precheck_off_in_the_environment_keeps_the_shell_rule(self, monkeypatch):
        monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '0')
        tube = _at_origin('tube', _tube('tube', 10.2, 15, 0, 40))
        shaft = _at_origin('shaft', _cylinder('shaft', 10, -10, 50))
        assert clash(tube, shaft, precheck=True) is None
        assert clash(shaft, tube, precheck=True) is None

    def test_a_clear_nesting_logs_every_shell_out(self, caplog):
        import logging

        caplog.set_level(logging.INFO, logger='kenforma.assembly.clash')
        tube = _at_origin('tube', _tube('tube', 10.2, 15, 0, 40))
        shaft = _at_origin('shaft', _cylinder('shaft', 10, -10, 50))
        assert clash(tube, shaft, precheck=False) is None
        assert 'clash_shell' in caplog.text
        assert 'state=IN' not in caplog.text
        assert 'clash_shell_in' not in caplog.text

    def test_a_real_containment_logs_the_inner_shell(self):
        """10 mm cube inside a 50 mm block is a clash on either OCC.

        On OCC 7.9 and on 8.0.1, ``BRepExtrema`` returns distance 0
        for this bare pair, so the shell logger does not run and the
        volume-overlap branch answers. The ``state=IN`` log is pinned
        on the compound-wrapped solids, which do report a gap.
        """
        block = _mm_block('block', 0, 0, 0, 50, 50, 50)
        cube = _mm_block('cube', 20, 20, 20, 30, 30, 30)
        hit = clash(cube, block, precheck=False)
        assert hit == Clash(a='block', b='cube', distance_si=0.0)

    def test_a_sphere_shell_is_sampled_without_a_vertex(self):
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere

        from kenforma.assembly.clash import _shell_points

        points = _shell_points(BRepPrimAPI_MakeSphere(12.0).Shape())
        assert points is not None
        assert len(points) >= 1

    def test_a_cube_in_a_cavity_is_clear_and_in_the_wall_is_not(self):
        """10 mm cube in the void of a 60 mm box with a 5 mm wall.

        A 10 mm cube cannot sit entirely inside a 5 mm wall. The
        "in the wall" case places that cube so it occupies wall
        material: the solids intersect, and the distance is 0.
        Both shell orders are built, so a void shell listed first
        cannot hide the outer one.
        """
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        from kenforma.assembly.clash import clash_placed_solids

        def box(corners):
            return BRepPrimAPI_MakeBox(
                gp_Pnt(*corners[0]), gp_Pnt(*corners[1]),
            ).Solid()

        cavity = box(((25, 25, 25), (35, 35, 35)))
        # x = 0..10 crosses the outer wall (0..5) and the void.
        buried = box(((0, 25, 25), (10, 35, 35)))
        for void_first in (False, True):
            hollow = _holed_box(
                ((0, 0, 0), (60, 60, 60)),
                ((5, 5, 5), (55, 55, 55)),
                void_first=void_first,
            )
            for precheck in (True, False):
                for left, right, na, nb in (
                    (hollow, cavity, 'box', 'cube'),
                    (cavity, hollow, 'cube', 'box'),
                ):
                    hit = clash_placed_solids(
                        left, right, na, nb, precheck=precheck)
                    assert hit is None, (void_first, precheck, na, nb)
                for left, right, na, nb in (
                    (hollow, buried, 'box', 'cube'),
                    (buried, hollow, 'cube', 'box'),
                ):
                    hit = clash_placed_solids(
                        left, right, na, nb, precheck=precheck)
                    assert hit is not None, (void_first, precheck, na, nb)
                    assert hit.distance_si == 0.0


class TestTheCentroidRuleIsGone:
    """Cloud tier. The old helper must not come back under another name."""

    def test_centroid_buried_is_deleted(self):
        import importlib

        # ``kenforma.assembly.clash`` is the function on the package.
        # The module is what the worker imports.
        clash_mod = importlib.import_module('kenforma.assembly.clash')

        assert not hasattr(clash_mod, '_centroid_buried')
        assert not hasattr(clash_mod, '_centroids_inside')
        assert hasattr(clash_mod, '_shell_contained')
        assert hasattr(clash_mod, 'clash_placed_solids')

    @pytest.mark.occ
    def test_micro_turbojet_is_pinned_when_the_example_is_present(self):
        """Lead's target is ``find_clashes(micro_turbojet) == []``.

        The clash pin still loads ``tests/fixtures/micro_turbojet/``.
        ``examples/micro_turbojet/`` is a no-drift copy. The 15
        rotor_shaft false hits were centroid artefacts at gaps 0.2
        to 30.5 mm.
        """
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required to clash the fixture')
        import importlib

        from tests.clash_pins import TURBOJET_CLASHES
        from tests.turbojet_fixture import TURBOJET_ASSEMBLY, load_turbojet

        assert TURBOJET_ASSEMBLY.is_file()
        result = load_turbojet()
        find_clashes = importlib.import_module(
            'kenforma.assembly.clash').find_clashes
        hits = find_clashes(result.assembly)
        assert hits == [], [
            (hit.a, hit.b, hit.distance_si) for hit in hits
        ]
        assert {
            frozenset((hit.a, hit.b)) for hit in hits
        } == TURBOJET_CLASHES


def _as_compound(shape):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, shape)
    return compound


@pytest.mark.occ
class TestACompoundReachesTheShellRule:
    """BRepExtrema reports the real gap for a compound-wrapped solid.

    A bare cube inside a block is distance 0 on OCC 7.9 and on 8.0.1,
    so it never enters ``_shell_contained``. Wrapping both solids
    forces that branch: the pair is a clash at distance 0 only because
    ``_shell_contained`` returned True, and the log says ``state=IN``.
    A shell test that logs and then returns False fails here.
    """

    def test_a_wrapped_cube_and_sphere_inside_a_block_are_in(self, caplog):
        import logging

        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the shell rule')
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeSphere
        from OCC.Core.gp import gp_Pnt

        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        cube = _as_compound(BRepPrimAPI_MakeBox(
            gp_Pnt(20, 20, 20), gp_Pnt(30, 30, 30)).Solid())
        block = _as_compound(BRepPrimAPI_MakeBox(
            gp_Pnt(0, 0, 0), gp_Pnt(50, 50, 50)).Solid())
        sphere = _as_compound(BRepPrimAPI_MakeSphere(gp_Pnt(25, 25, 25), 5).Shape())
        caplog.set_level(logging.INFO, logger='kenforma.assembly.clash')
        caplog.clear()
        assert clash_mod._shell_contained(
            cube, block, name_a='cube', name_b='block',
        ) is True
        assert 'state=IN' in caplog.text
        assert 'clash_shell_in' in caplog.text
        cases = (
            (cube, block, 'cube', 'block'),
            (sphere, block, 'sphere', 'block'),
        )
        for solid_a, solid_b, name_a, name_b in cases:
            for precheck in (True, False):
                for swap in (False, True):
                    left, right = (solid_a, solid_b)
                    na, nb = name_a, name_b
                    if swap:
                        left, right = right, left
                        na, nb = nb, na
                    caplog.clear()
                    hit = clash_mod.clash_placed_solids(
                        left, right, na, nb, precheck=precheck)
                    assert hit == Clash(
                        a='block', b=name_a, distance_si=0.0,
                    ), (name_a, precheck, swap, hit)
                    assert 'state=IN' in caplog.text
                    assert 'clash_shell_in' in caplog.text
# ── Thin crossings the 5×5×5 grid does not see ───────────────────────────────


def _mm_box(name, x0, y0, _z0, x1, y1, z1) -> Part:
    """Axis-aligned box, millimetres, built by :func:`_mm_block`.

    The sketch sits on z = 0. ``_z0`` only shortens the extrude, which
    is how every caller has used it (they pass 0).
    """
    return _mm_block(name, x0, y0, 0.0, x1, y1, z1 - _z0).part


def _placed_pair(a, b):
    """World solids for ``a`` and ``b``, in millimetres."""
    from kenforma.assembly.clash import _placed_solid

    return _placed_solid(a, {}), _placed_solid(b, {})


def _assert_vertex_pass_confirms(solid_a, solid_b, overlap, clf_a, clf_b):
    """The strict-inside samples miss. The vertex pass is the hit.

    ``_boundary_vertex_overlap`` is true: a vertex lies on its own
    solid and inside the other, deeper than the contact band. With
    that pass forced off, ``_coarse_overlap`` is false, so the grid,
    the centroids, and a strict inside-both vertex are not what
    confirms the pair. With the pass left on, ``_coarse_overlap``
    is true.
    """
    import importlib

    clash_mod = importlib.import_module('kenforma.assembly.clash')

    assert clash_mod._boundary_vertex_overlap(
        solid_a, solid_b, overlap, clf_a, clf_b,
    ) is True

    def _vertex_off(*_args, **_kwargs):
        return False

    real = clash_mod._boundary_vertex_overlap
    clash_mod._boundary_vertex_overlap = _vertex_off
    try:
        missed = clash_mod._coarse_overlap(
            solid_a, solid_b, overlap, clf_a, clf_b,
        )
    finally:
        clash_mod._boundary_vertex_overlap = real
    assert missed is False
    assert clash_mod._coarse_overlap(
        solid_a, solid_b, overlap, clf_a, clf_b,
    ) is True


def _assert_pair(monkeypatch, a, b, expected):
    """Both orders, precheck on and off, and the env switch.

    ``KENFORMA_CLASH_PRECHECK=0`` is read by ``find_clashes``, which
    is what ``Assembly.clashes`` calls. ``clash`` itself takes the flag.
    """
    import importlib

    mod = importlib.import_module('kenforma.assembly.clash')
    forward = clash(a, b, precheck=False)
    assert clash(a, b, precheck=True) == forward
    backward = clash(b, a, precheck=False)
    assert clash(b, a, precheck=True) == backward
    assert forward == backward
    assert forward == expected

    assembly = _assembly(a, b)
    monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
    assert mod.find_clashes(assembly) == (
        [] if expected is None else [expected])
    monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '0')
    assert mod.find_clashes(assembly, precheck=True) == (
        [] if expected is None else [expected])
    return forward


def _bored_block(name='block') -> Part:
    """80 mm square, 20 mm thick, through-bore of r = 5 mm on Z."""
    part = _mm_part(name)

    @part.sketch(part.XY_plane, name='block_sk')
    def outline(sk):
        sk.polyline([
            (-40 * mm, -40 * mm), (40 * mm, -40 * mm),
            (40 * mm, 40 * mm), (-40 * mm, 40 * mm),
        ])
        return sk

    box = part.extrude(outline, depth=20 * mm, name='box')

    @part.sketch(part.XZ_plane, name='bore_sk')
    def profile(sk):
        sk.polyline([
            (0 * mm, -1 * mm), (5 * mm, -1 * mm),
            (5 * mm, 21 * mm), (0 * mm, 21 * mm),
        ])
        return sk

    tool = part.revolve(profile, name='bore_tool')
    part.difference(box, tool, name=name)
    return part


@pytest.mark.occ
class TestThinCrossings:
    """Overlaps thinner than the 5×5×5 grid, and the mates next to them."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_a_pin_a_twentieth_of_a_millimetre_over_size_clashes(
            self, monkeypatch):
        """r = 5.05 in a bore of r = 5, coaxial, 20 mm of axial overlap.

        The interference is a 0.05 mm ring. Vertices lie on the
        boundary, centroids lie in the hole, and the grid is coarser
        than the ring.
        """
        pin = _at_origin('pin', _cylinder('pin', 5.05, 0, 20))
        bore = _at_origin('bore', _tube('bore', 5.0, 12, 0, 20))
        _assert_pair(
            monkeypatch, pin, bore,
            Clash(a='bore', b='pin', distance_si=0.0),
        )

    def test_the_same_pin_in_a_block_the_grid_does_not_sample(
            self, monkeypatch):
        """The overlap box is the pin's box. Its grid planes miss the ring.

        Samples sit at ±4.04, ±2.02 and 0. The ring is
        5.00 < r < 5.05, which none of those radii land in, and the
        block's own AABB is what makes the overlap that wide in Z
        while the radial samples stay inside the hole or outside the pin.
        The pin face's mid-UV sample (r = 5.05, z = 10) is 0.05 mm
        inside the block, so the coarse pass still confirms the pair.
        """
        from kenforma.assembly.clash import (
            _bnd, _classifier, _coarse_overlap, _overlap,
        )

        pin = _at_origin('pin', _cylinder('pin', 5.05, 0, 20))
        block = _at_origin('block', _bored_block('block'))
        solid_pin, solid_block = _placed_pair(pin, block)
        overlap = _overlap(_bnd(solid_pin), _bnd(solid_block))
        assert overlap is not None
        assert _coarse_overlap(
            solid_pin, solid_block, overlap,
            _classifier(solid_pin), _classifier(solid_block),
        ) is True
        _assert_pair(
            monkeypatch, pin, block,
            Clash(a='block', b='pin', distance_si=0.0),
        )

    def test_an_oblique_plate_the_grid_misses_clashes(self, monkeypatch):
        """0.2 mm plate through a 50 mm block, 12° about Y.

        The grid and the centroids miss. A plate corner lies on the
        plate and inside the block, past the contact band, so the
        vertex pass is what confirms the pair.
        """
        from kenforma.assembly.clash import (
            _bnd, _classifier, _overlap,
        )

        part = _mm_part('plate')

        @part.sketch(part.XY_plane, name='plate_sk')
        def outline(sk):
            sk.polyline([
                (-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                (40 * mm, 40 * mm), (-40 * mm, 40 * mm),
            ])
            return sk

        part.extrude(outline, depth=0.2 * mm, name='plate')
        plate = _at_origin('plate', part)
        plate.rotate_y(12 * degree)
        plate.translate(-20 * mm, 0 * mm, 10 * mm)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 50, 50, 50))

        solid_plate, solid_block = _placed_pair(plate, block)
        overlap = _overlap(_bnd(solid_plate), _bnd(solid_block))
        assert overlap is not None
        _assert_vertex_pass_confirms(
            solid_plate, solid_block, overlap,
            _classifier(solid_plate), _classifier(solid_block),
        )
        _assert_pair(
            monkeypatch, plate, block,
            Clash(a='block', b='plate', distance_si=0.0),
        )

    def test_the_contact_band_is_still_a_detected_interference(
            self, monkeypatch):
        """A radial overlap of exactly ``_MIN_INTERFERENCE_MM``."""
        from kenforma.assembly.clash import _MIN_INTERFERENCE_MM

        radius = 5.0 + _MIN_INTERFERENCE_MM
        pin = _at_origin('pin', _cylinder('pin', radius, 0, 20))
        bore = _at_origin('bore', _tube('bore', 5.0, 12, 0, 20))
        _assert_pair(
            monkeypatch, pin, bore,
            Clash(a='bore', b='pin', distance_si=0.0),
        )

    def test_flush_blocks_are_not_a_clash(self, monkeypatch):
        a = _at_origin('a', _mm_box('a', 0, 0, 0, 20, 20, 20))
        b = _at_origin('b', _mm_box('b', 0, 0, 0, 20, 20, 20))
        b.translate(20 * mm, 0 * mm, 0 * mm)
        _assert_pair(monkeypatch, a, b, None)

    def test_an_equal_radius_shaft_in_a_bore_is_not_a_clash(
            self, monkeypatch):
        shaft = _at_origin('shaft', _cylinder('shaft', 8, 0, 30))
        bore = _at_origin('bore', _tube('bore', 8, 14, 0, 30))
        _assert_pair(monkeypatch, shaft, bore, None)

    def test_a_cylinder_tangent_to_a_plane_is_not_a_clash(
            self, monkeypatch):
        """Axis parallel to Z, radius 8, sitting on the plane x = 0."""
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 30, 40, 40))
        cyl = _at_origin('cyl', _cylinder('cyl', 8, 0, 40))
        cyl.translate(-8 * mm, 20 * mm, 0 * mm)
        _assert_pair(monkeypatch, cyl, block, None)

    @pytest.mark.parametrize('gap', [0.001, 0.01])
    def test_a_near_miss_stays_on_the_positive_distance_path(
            self, monkeypatch, gap):
        """A cylinder misses a block's corner by ``gap`` millimetres.

        The boxes still overlap, so the pair is not rejected early.
        The gap is wider than the contact band, which keeps it on
        the shell-containment path. A shaft in a tube is the wrong
        picture here: that pair is already a nested clash at the
        radial gap.
        """
        import math
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        # Axis in the third quadrant, radius 5. The corner at the
        # origin is ``gap`` mm outside the cylinder.
        offset = -(5.0 + gap) / math.sqrt(2.0)
        a = _at_origin('block', _mm_box('block', 0, 0, 0, 20, 20, 20))
        b = _at_origin('cyl', _cylinder('cyl', 5.0, 0, 20))
        b.translate(offset * mm, offset * mm, 0 * mm)

        distances = []
        real_query = mod._boundary_extrema

        def _distance(solid_a, solid_b):
            value, extrema = real_query(solid_a, solid_b)
            distances.append(value)
            return value, extrema

        shells = []
        real_shell = mod._shell_contained

        def _shell(*args, **kwargs):
            shells.append(1)
            return real_shell(*args, **kwargs)

        def _volume(*_args, **_kwargs):
            raise AssertionError(
                'a near miss entered the zero-distance probe')

        monkeypatch.setattr(mod, '_boundary_extrema', _distance)
        monkeypatch.setattr(mod, '_shell_contained', _shell)
        monkeypatch.setattr(mod, '_volume_overlap', _volume)

        assert clash(a, b, precheck=False) is None
        assert clash(b, a, precheck=False) is None
        assert distances
        assert min(distances) > mod._DEGENERATE_MM
        assert distances[0] == pytest.approx(gap, abs=5e-5)
        assert shells

        # The bound may skip the pair. It may not call it a clash.
        assert clash(a, b, precheck=True) is None
        assert clash(b, a, precheck=True) is None
        monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '0')
        assert _assembly(a, b).clashes() == []
        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        assert _assembly(a, b).clashes() == []

    @pytest.mark.parametrize('gap', [2e-4, 1e-4, 5e-5, 0.0])
    def test_a_rotated_diamond_edge_keeps_the_measured_gap(
            self, monkeypatch, gap):
        """Non-axis-aligned near miss. AABBs overlap; extrema is the gap.

        Kernel's rotated diamond-edge probe: a cylinder against a
        box corner. The boxes still meet. ``_proven_clear`` does not
        skip the pair. Extrema returns exactly the gap. 0 mm is
        contact, not a volume clash.
        """
        import importlib
        import math

        from kenforma.assembly.clash import (
            _bnd, _overlap, _placed_solid, _proven_clear, main_clash_path,
        )

        offset = -(5.0 + gap) / math.sqrt(2.0)
        a = _at_origin('block', _mm_box('block', 0, 0, 0, 20, 20, 20))
        b = _at_origin('cyl', _cylinder('cyl', 5.0, 0, 20))
        b.translate(offset * mm, offset * mm, 0 * mm)

        solid_a, solid_b = _placed_solid(a, {}), _placed_solid(b, {})
        overlap = _overlap(_bnd(solid_a), _bnd(solid_b))
        assert overlap is not None
        assert _proven_clear(solid_a, solid_b, None) is False

        mod = importlib.import_module('kenforma.assembly.clash')
        distance, extrema = mod._boundary_extrema(solid_a, solid_b)
        assert extrema.IsDone()
        assert distance == pytest.approx(gap, abs=5e-5)
        with main_clash_path():
            base_distance, base_extrema = mod._boundary_extrema(
                solid_a, solid_b)
        assert base_extrema.IsDone()
        assert base_distance == pytest.approx(distance, abs=1e-9)

        _assert_pair(monkeypatch, a, b, None)

    def test_the_outcome_hook_records_pair_names(self):
        from kenforma.assembly.clash import clash_placed_solids

        a = _at_origin('left', _mm_box('left', 0, 0, 0, 10, 10, 10))
        b = _at_origin('right', _mm_box('right', 0, 0, 0, 10, 10, 10))
        b.translate(30 * mm, 0 * mm, 0 * mm)
        solid_a, solid_b = _placed_pair(a, b)
        silent = clash_placed_solids(solid_a, solid_b, 'left', 'right')
        assert silent is None
        rows = []
        hit = clash_placed_solids(
            solid_a, solid_b, 'left', 'right', outcomes=rows)
        assert hit is None
        assert rows == [('left', 'right', 'aabb')]

        c = _at_origin('inside', _mm_box('inside', 2, 2, 2, 6, 6, 6))
        host = _at_origin('host', _mm_box('host', 0, 0, 0, 10, 10, 10))
        solid_c, solid_host = _placed_pair(c, host)
        clash_rows = []
        clash_hit = clash_placed_solids(
            solid_c, solid_host, 'inside', 'host', outcomes=clash_rows)
        assert clash_hit is not None
        assert clash_rows[0][0] == 'inside'
        assert clash_rows[0][1] == 'host'
        assert clash_rows[0][2] in {'shell', 'clash'}

    def test_main_clash_path_restores_the_depth_constructor(self, monkeypatch):
        """The base switch also reverts ``_boundary_depth_mm``."""
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

        from kenforma.assembly.clash import (
            _boundary_depth_mm, _placed_solid, main_clash_path,
        )

        calls = []

        class _Spy:
            def __init__(self, *args, **kwargs):
                calls.append(('init', len(args), kwargs))
                self._real = BRepExtrema_DistShapeShape(*args, **kwargs)

            def LoadS1(self, shape):
                calls.append(('LoadS1',))
                return self._real.LoadS1(shape)

            def LoadS2(self, shape):
                calls.append(('LoadS2',))
                return self._real.LoadS2(shape)

            def Perform(self):
                calls.append(('Perform',))
                return self._real.Perform()

            def SetMultiThread(self, value):
                calls.append(('SetMultiThread', bool(value)))
                setter = getattr(self._real, 'SetMultiThread', None)
                if setter is not None:
                    return setter(value)
                return None

            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(
            'OCC.Core.BRepExtrema.BRepExtrema_DistShapeShape', _Spy)
        box = _at_origin('box', _mm_box('box', 0, 0, 0, 20, 20, 20))
        solid = _placed_solid(box, {})
        calls.clear()
        depth = _boundary_depth_mm(solid, (10.0, 10.0, 10.0))
        assert depth == pytest.approx(10.0, abs=1e-3)
        assert ('LoadS1',) in calls
        assert ('Perform',) in calls
        assert any(item[0] == 'init' and item[1] == 0 for item in calls)

        calls.clear()
        with main_clash_path():
            base_depth = _boundary_depth_mm(solid, (10.0, 10.0, 10.0))
        assert base_depth == pytest.approx(depth, abs=1e-9)
        assert any(item[0] == 'init' and item[1] == 2 for item in calls)
        assert ('Perform',) in calls
        assert ('LoadS1',) not in calls


def _centred_slab(name, length, width, thickness):
    """Plate centred on the origin. ``thickness`` is along Z."""
    part = _mm_part(name)
    hx = length / 2.0
    hy = width / 2.0

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([
            (-hx * mm, -hy * mm), (hx * mm, -hy * mm),
            (hx * mm, hy * mm), (-hx * mm, hy * mm),
        ])
        return sk

    part.extrude(outline, depth=thickness * mm, name=name)
    inst = _at_origin(name, part)
    inst.translate(0 * mm, 0 * mm, (-0.5 * thickness) * mm)
    return inst


def _shallow_plate(tx, tz, angle=15.0):
    """0.25 mm plate, rotated ``angle`` degrees about Y."""
    part = _mm_part('plate')

    @part.sketch(part.XY_plane, name='plate_sk')
    def outline(sk):
        sk.polyline([
            (-30 * mm, -30 * mm), (30 * mm, -30 * mm),
            (30 * mm, 30 * mm), (-30 * mm, 30 * mm),
        ])
        return sk

    part.extrude(outline, depth=0.25 * mm, name='plate')
    plate = _at_origin('plate', part)
    plate.rotate_y(angle * degree)
    plate.translate(tx * mm, 10 * mm, tz * mm)
    return plate


def _fuse_distant_nugget(solid):
    """Boolean compound: ``solid`` plus a box that does not touch it."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    nugget = BRepPrimAPI_MakeBox(gp_Pnt(200, 200, 200), 3, 3, 3).Shape()
    fused = BRepAlgoAPI_Fuse(solid, nugget)
    fused.Build()
    return fused.Shape()


@pytest.mark.occ
class TestThinProbeReview:
    """Depth, tolerance, caps, and the crossings the first pass misses."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_depth_at_the_centre_of_a_plain_box_is_half_the_side(self):
        """A SOLID used to report depth 0 via InnerSolution."""
        from OCC.Core.TopAbs import TopAbs_SOLID

        from kenforma.assembly.clash import _boundary_depth_mm, _placed_solid

        box = _at_origin('box', _mm_box('box', 0, 0, 0, 20, 20, 20))
        solid = _placed_solid(box, {})
        assert int(solid.ShapeType()) == int(TopAbs_SOLID)
        assert _boundary_depth_mm(solid, (10.0, 10.0, 10.0)) == pytest.approx(
            10.0, abs=1e-3,
        )

    def test_depth_at_the_centre_of_a_compound_is_half_the_side(self):
        from OCC.Core.TopAbs import TopAbs_COMPOUND

        from kenforma.assembly.clash import _boundary_depth_mm, _placed_solid

        box = _at_origin('box', _mm_box('box', 0, 0, 0, 20, 20, 20))
        solid = _fuse_distant_nugget(_placed_solid(box, {}))
        assert int(solid.ShapeType()) == int(TopAbs_COMPOUND)
        assert _boundary_depth_mm(solid, (10.0, 10.0, 10.0)) == pytest.approx(
            10.0, abs=1e-3,
        )

    def test_a_fifteen_degree_wedge_the_grid_misses_clashes_on_a_solid(
            self, monkeypatch):
        """15° plate through the top of a block: normals past 120°.

        The strict-inside samples miss. A plate corner is inside the
        block, so the vertex pass confirms the pair. The same
        placement on a boolean compound of that block is the next test.
        """
        import math

        from kenforma.assembly.clash import (
            _bnd, _boundary_extrema, _boxed_face_pairs, _classifiers,
            _crossing_candidates, _overlap,
        )

        plate = _shallow_plate(20, 50)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 50, 50, 50))
        solid_plate, solid_block = _placed_pair(plate, block)
        overlap = _overlap(_bnd(solid_plate), _bnd(solid_block))
        assert overlap is not None
        _assert_vertex_pass_confirms(
            solid_plate, solid_block, overlap,
            _classifiers(solid_plate), _classifiers(solid_block),
        )
        _distance, extrema = _boundary_extrema(solid_plate, solid_block)
        angles = []
        for item in _crossing_candidates(
            _boxed_face_pairs(solid_plate, solid_block), overlap,
        ):
            normal_a, normal_b = item[2], item[3]
            dot = sum(a * b for a, b in zip(normal_a, normal_b))
            angles.append(math.degrees(math.acos(max(-1.0, min(1.0, dot)))))
        assert max(angles) > 120.0
        _assert_pair(
            monkeypatch, plate, block,
            Clash(a='block', b='plate', distance_si=0.0),
        )

    def test_the_same_wedge_clashes_when_the_block_is_a_compound(
            self, monkeypatch):
        """The block is a compound. The vertex pass still confirms it."""
        from OCC.Core.TopAbs import TopAbs_COMPOUND

        from kenforma.assembly.clash import (
            _bnd, _boundary_extrema, _classifiers, _overlap, _placed_solid,
            _volume_overlap,
        )

        plate = _shallow_plate(20, 50)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 50, 50, 50))
        solid_plate = _placed_solid(plate, {})
        compound = _fuse_distant_nugget(_placed_solid(block, {}))
        assert int(compound.ShapeType()) == int(TopAbs_COMPOUND)
        overlap = _overlap(_bnd(solid_plate), _bnd(compound))
        assert overlap is not None
        _assert_vertex_pass_confirms(
            solid_plate, compound, overlap,
            _classifiers(solid_plate), _classifiers(compound),
        )
        _distance, extrema = _boundary_extrema(solid_plate, compound)
        assert _volume_overlap(solid_plate, compound, overlap, extrema) is True

        def _placed(inst, _local):
            if inst.name == 'plate':
                return solid_plate
            return compound

        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        monkeypatch.setattr(clash_mod, '_placed_solid', _placed)
        _assert_pair(
            monkeypatch, plate, block,
            Clash(a='block', b='plate', distance_si=0.0),
        )

    def test_only_the_wide_wedge_needs_the_opened_sample(self, caplog):
        """Crossings past 120°, and no others.

        The 15° plate also makes right-angle crossings, and those
        clear the depth gate on the first sample. This asks only
        the wide ones. ``open_step`` equal to the offset removes
        the opened branch: that sample is the first one again, and
        it is not deep enough. The real step is. The same on the
        solid and on the compound.
        """
        import logging
        import math

        from kenforma.assembly.clash import (
            _bnd, _boxed_face_pairs, _classifiers, _crossing_candidates,
            _offset_in_both, _overlap, _placed_solid, _shell_compound,
        )

        caplog.set_level(logging.INFO, logger='kenforma.assembly.clash')
        plate = _shallow_plate(20, 50)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 50, 50, 50))
        solid_plate = _placed_solid(plate, {})
        shapes = (
            _placed_solid(block, {}),
            _fuse_distant_nugget(_placed_solid(block, {})),
        )
        for solid_block in shapes:
            _shell_compound.cache.clear()
            overlap = _overlap(_bnd(solid_plate), _bnd(solid_block))
            assert overlap is not None
            wide = []
            for item in _crossing_candidates(
                _boxed_face_pairs(solid_plate, solid_block), overlap,
            ):
                normal_a, normal_b = item[2], item[3]
                dot = sum(a * b for a, b in zip(normal_a, normal_b))
                angle = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
                if angle > 120.0:
                    wide.append(item)
            assert wide
            clf_a = _classifiers(solid_plate)
            clf_b = _classifiers(solid_block)
            opened = False
            for item in wide:
                _rank, point, normal_a, normal_b, scale, open_step, min_depth = item
                assert open_step > scale
                assert _offset_in_both(
                    solid_plate, solid_block, clf_a, clf_b, point,
                    normal_a, normal_b, scale, scale, min_depth,
                ) is False
                if _offset_in_both(
                    solid_plate, solid_block, clf_a, clf_b, point,
                    normal_a, normal_b, scale, open_step, min_depth,
                ):
                    opened = True
            assert opened
        assert 'clash thin hit' in caplog.text
        assert 'witness=' in caplog.text
        assert 'depth=' in caplog.text

    def test_a_gap_inside_the_band_enters_the_thin_probe_and_is_clear(
            self, monkeypatch):
        """0 < gap < ``_MIN_INTERFERENCE_MM`` is not a positive-path miss."""
        import math

        from kenforma.assembly.clash import _MIN_INTERFERENCE_MM

        mod = __import__('kenforma.assembly.clash', fromlist=['_thin_overlap'])
        gap = 0.5 * _MIN_INTERFERENCE_MM
        offset = -(5.0 + gap) / math.sqrt(2.0)
        block = _at_origin('block', _mm_box('block', 0, 0, 0, 20, 20, 20))
        cyl = _at_origin('cyl', _cylinder('cyl', 5.0, 0, 20))
        cyl.translate(offset * mm, offset * mm, 0 * mm)
        calls = []
        real = mod._thin_overlap

        def _thin(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(mod, '_thin_overlap', _thin)
        assert clash(block, cyl, precheck=False) is None
        assert clash(cyl, block, precheck=False) is None
        assert calls

    def test_the_depth_gate_is_what_rejects_a_classifier_graze(
            self, monkeypatch):
        """A flush mate the classifier calls inside is still not a clash.

        Turning the depth gate off makes that graze a clash, which is
        why the gate is there.
        """
        mod = __import__('kenforma.assembly.clash', fromlist=['_inside'])
        a = _at_origin('a', _mm_box('a', 0, 0, 0, 20, 20, 20))
        b = _at_origin('b', _mm_box('b', 0, 0, 0, 20, 20, 20))
        b.translate(20 * mm, 0 * mm, 0 * mm)
        monkeypatch.setattr(mod, '_coarse_overlap', lambda *_a, **_k: False)
        monkeypatch.setattr(mod, '_inside', lambda *_a, **_k: True)
        assert clash(a, b, precheck=False) is None
        monkeypatch.setattr(mod, '_thick_enough', lambda *_a, **_k: True)
        assert clash(a, b, precheck=False) is not None

    def test_a_partial_footprint_flush_mate_is_not_a_clash(self, monkeypatch):
        """The small face sits on part of the large one. Edges cross."""
        big = _at_origin('big', _mm_box('big', 0, 0, 0, 40, 40, 20))
        small = _at_origin('small', _mm_box('small', 10, 10, 0, 22, 18, 8))
        small.translate(0 * mm, 0 * mm, 20 * mm)
        _assert_pair(monkeypatch, big, small, None)

    def test_a_loose_face_tolerance_does_not_turn_a_flush_mate_into_a_clash(
            self):
        """Face tolerance 1e-3 mm, wider than the 5e-5 mm nominal offset."""
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        from kenforma.assembly.clash import (
            _PROBE_OFFSET_MM, _TOLERANCE_PROBE_FACTOR, _bnd,
            _boundary_extrema, _faces, _overlap, _sample_scales,
            _volume_overlap,
        )

        a = _at_origin('a', _mm_box('a', 0, 0, 0, 20, 20, 20))
        b = _at_origin('b', _mm_box('b', 0, 0, 0, 20, 20, 20))
        b.translate(20 * mm, 0 * mm, 0 * mm)
        solid_a, solid_b = _placed_pair(a, b)
        builder = BRep_Builder()
        for solid in (solid_a, solid_b):
            walk = TopExp_Explorer(solid, TopAbs_FACE)
            while walk.More():
                builder.UpdateFace(topods.Face(walk.Current()), 1.0e-3)
                walk.Next()
        face_a = _faces(solid_a)[0]
        face_b = _faces(solid_b)[0]
        overlap = _overlap(_bnd(solid_a), _bnd(solid_b))
        scale, _open_step, _min_depth = _sample_scales(face_a, face_b, overlap)
        assert scale == pytest.approx(_TOLERANCE_PROBE_FACTOR * 1.0e-3)
        assert scale > _PROBE_OFFSET_MM
        _distance, extrema = _boundary_extrema(solid_a, solid_b)
        assert _volume_overlap(solid_a, solid_b, overlap, extrema) is False

    def test_an_edge_tolerance_raises_the_probe_offset(self):
        """The loose tolerance sits on an edge, not on the face."""
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        from kenforma.assembly.clash import (
            _PROBE_OFFSET_MM, _TOLERANCE_PROBE_FACTOR, _bnd, _faces,
            _overlap, _sample_scales,
        )

        a = _at_origin('a', _mm_box('a', 0, 0, 0, 20, 20, 20))
        b = _at_origin('b', _mm_box('b', 0, 0, 0, 20, 20, 20))
        solid_a, solid_b = _placed_pair(a, b)
        face_a = _faces(solid_a)[0]
        edge = topods.Edge(TopExp_Explorer(face_a, TopAbs_EDGE).Current())
        BRep_Builder().UpdateEdge(edge, 1.0e-3)
        overlap = _overlap(_bnd(solid_a), _bnd(solid_b))
        scale, _open_step, _min_depth = _sample_scales(
            face_a, _faces(solid_b)[0], overlap,
        )
        assert scale == pytest.approx(_TOLERANCE_PROBE_FACTOR * 1.0e-3)
        assert scale > _PROBE_OFFSET_MM

    def test_a_flange_flush_on_a_block_does_not_hide_the_pin(
            self, monkeypatch):
        """Flush flange on the top face, and a 0.05 mm pin in the bore.

        The distance query can name the flange. The pin is still a clash.
        """
        part = _mm_part('flanged')

        @part.sketch(part.XZ_plane, name='pin_sk')
        def profile(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (5.05 * mm, 0 * mm),
                (5.05 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        pin = part.revolve(profile, name='pin')
        seat = part.offset_plane(part.XY_plane, offset=20 * mm)

        @part.sketch(seat, name='flange_sk')
        def outline(sk):
            sk.polyline([
                (-12 * mm, -12 * mm), (12 * mm, -12 * mm),
                (12 * mm, 12 * mm), (-12 * mm, 12 * mm),
            ])
            return sk

        flange = part.extrude(outline, depth=3 * mm, name='flange')
        part.union(pin, flange, name='flanged')
        flanged = _at_origin('pin', part)
        block = _at_origin('block', _bored_block('block'))
        _assert_pair(
            monkeypatch, flanged, block,
            Clash(a='block', b='pin', distance_si=0.0),
        )

    @pytest.mark.parametrize('thin', [True, False])
    def test_a_second_solid_in_a_compound_is_classified(self, thin):
        """The intruder misses the first solid and hits the second.

        ``thin=False`` still classifies every solid in the compound.
        Main classified only the first, so a hit on the second solid
        was missed with the crossing probe off.
        """
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.TopoDS import TopoDS_Compound

        from kenforma.assembly.clash import (
            _bnd, _boundary_extrema, _classifiers, _overlap, _volume_overlap,
        )

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        builder.Add(compound, BRepPrimAPI_MakeBox(10, 10, 10).Shape())
        builder.Add(
            compound,
            BRepPrimAPI_MakeBox(gp_Pnt(40, 0, 0), 10, 10, 10).Shape(),
        )
        intruder = BRepPrimAPI_MakeBox(gp_Pnt(42, 2, 2), 4, 4, 4).Shape()
        assert len(_classifiers(compound)) == 2
        overlap = _overlap(_bnd(compound), _bnd(intruder))
        assert overlap is not None
        _distance, extrema = _boundary_extrema(compound, intruder)
        assert _volume_overlap(
            compound, intruder, overlap, extrema, thin=thin,
        ) is True

    def test_overlapping_members_of_one_compound_still_clash(
            self, monkeypatch):
        """A vertex of one member can sit IN another member.

        Main's coarse pass still classifies that as IN/IN. The head
        path keeps the equivalent check. Two overlapping boxes share
        vertex (10, 10, 10); the intruder contains that point.
        Grid and centroids are cleared so only that vertex fires.
        """
        import importlib

        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.TopoDS import TopoDS_Compound

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        builder.Add(compound, BRepPrimAPI_MakeBox(10, 10, 10).Shape())
        builder.Add(
            compound,
            BRepPrimAPI_MakeBox(gp_Pnt(5, 5, 5), 10, 10, 10).Shape(),
        )
        # (9, 9, 9)–(11, 11, 11) contains the shared vertex.
        intruder = BRepPrimAPI_MakeBox(gp_Pnt(9, 9, 9), 2, 2, 2).Shape()
        clf_compound = clash_mod._classifiers(compound)
        clf_intruder = clash_mod._classifiers(intruder)
        assert len(clf_compound) == 2
        shared = (10.0, 10.0, 10.0)
        assert clash_mod._inside(clf_compound, shared) is True
        assert clash_mod._inside(clf_intruder, shared) is True
        overlap = clash_mod._overlap(
            clash_mod._bnd(compound), clash_mod._bnd(intruder),
        )
        assert overlap is not None
        monkeypatch.setattr(clash_mod, '_overlap_grid', lambda _box: ())
        monkeypatch.setattr(clash_mod, '_centroid_mm', lambda _solid: None)
        assert clash_mod._coarse_overlap(
            compound, intruder, overlap, clf_compound, clf_intruder,
        ) is True
        with clash_mod.main_clash_path():
            clf_a = clash_mod._classifiers(compound)
            clf_b = clash_mod._classifiers(intruder)
            assert clash_mod._coarse_overlap(
                compound, intruder, overlap, clf_a, clf_b,
            ) is True
        _distance, extrema = clash_mod._boundary_extrema(compound, intruder)
        assert clash_mod._volume_overlap(
            compound, intruder, overlap, extrema, thin=False,
        ) is True
        assert clash_mod.clash_placed_solids(
            compound, intruder, 'compound', 'intruder',
            precheck=False, thin=False,
        ) is not None

    def test_a_many_face_vertex_contact_stays_inside_the_pair_cap(
            self, caplog):
        """Sixty-four flush boxes must not intersect every face pair."""
        import logging

        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from OCC.Core.TopoDS import TopoDS_Compound

        from kenforma.assembly.clash import (
            _MAX_BOX_PAIRS, _bnd, _boundary_extrema, _crossing_candidates,
            _overlap, _volume_overlap,
        )

        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for i in range(8):
            for j in range(8):
                builder.Add(
                    compound,
                    BRepPrimAPI_MakeBox(
                        gp_Pnt(i * 3.0, j * 3.0, 10.0), 2, 2, 2,
                    ).Shape(),
                )
        base = BRepPrimAPI_MakeBox(gp_Pnt(-1, -1, 0), 30, 30, 10).Shape()
        overlap = _overlap(_bnd(compound), _bnd(base))
        assert overlap is not None
        _distance, extrema = _boundary_extrema(compound, base)
        seen = {'pairs': 0}
        real = _crossing_candidates

        def _count(pairs, box):
            seen['pairs'] += len(pairs)
            return real(pairs, box)

        mod = __import__(
            'kenforma.assembly.clash', fromlist=['_crossing_candidates'],
        )
        caplog.set_level(logging.INFO, logger='kenforma.assembly.clash')
        monkey_pairs = _count
        # Patch through the module the probe calls.
        original = mod._crossing_candidates
        mod._crossing_candidates = monkey_pairs
        try:
            assert _volume_overlap(compound, base, overlap, extrema) is False
        finally:
            mod._crossing_candidates = original
        assert seen['pairs'] <= 2 * _MAX_BOX_PAIRS + 12
        assert 'truncated' in caplog.text

    def test_depth_just_inside_a_cylinder_is_the_radial_distance(self):
        """Distance to the solid is 0 here. Distance to its shells is t."""
        from kenforma.assembly.clash import _boundary_depth_mm, _placed_solid

        solid = _placed_solid(
            _at_origin('cyl', _cylinder('cyl', 10, 0, 20)), {},
        )
        for depth in (1e-5, 2e-4, 1e-3, 1.0):
            point = (10.0 - depth, 0.0, 10.0)
            assert _boundary_depth_mm(solid, point) == pytest.approx(depth)

    @pytest.mark.parametrize('inner_r', [9.98, 9.9998])
    def test_a_sleeve_on_a_longer_shaft_clashes(self, monkeypatch, inner_r):
        """The shaft runs past both ends of the sleeve. Nothing is flush.

        Inner radius 9.98 mm is 0.02 mm of interference. 9.9998 mm is
        0.0002 mm. The sleeve rim lies on the sleeve and inside the
        shaft, so the vertex pass confirms the pair.
        """
        from kenforma.assembly.clash import (
            _bnd, _classifiers, _overlap, _placed_solid,
        )

        shaft = _at_origin('shaft', _cylinder('shaft', 10, -10, 50))
        sleeve = _at_origin('sleeve', _tube('sleeve', inner_r, 14, 0, 40))
        solid_shaft = _placed_solid(shaft, {})
        solid_sleeve = _placed_solid(sleeve, {})
        overlap = _overlap(_bnd(solid_shaft), _bnd(solid_sleeve))
        assert overlap is not None
        _assert_vertex_pass_confirms(
            solid_shaft, solid_sleeve, overlap,
            _classifiers(solid_shaft), _classifiers(solid_sleeve),
        )
        _assert_pair(
            monkeypatch, shaft, sleeve,
            Clash(a='shaft', b='sleeve', distance_si=0.0),
        )

    @pytest.mark.parametrize('axis_offset', [3.0, 6.0])
    def test_thin_tubes_crossing_at_right_angles_clash(
            self, monkeypatch, axis_offset):
        """Walls 0.1 mm thick. At 9 mm the grid already hits the walls."""
        from kenforma.assembly.clash import (
            _bnd, _classifiers, _coarse_overlap, _overlap, _placed_solid,
        )

        along_z = _at_origin('a', _tube('a', 4.9, 5.0, -20, 20))
        along_x = _at_origin('b', _tube('b', 4.9, 5.0, -20, 20))
        along_x.rotate_y(90 * degree)
        along_x.translate(0 * mm, axis_offset * mm, 0 * mm)
        solid_a = _placed_solid(along_z, {})
        solid_b = _placed_solid(along_x, {})
        overlap = _overlap(_bnd(solid_a), _bnd(solid_b))
        assert overlap is not None
        assert _coarse_overlap(
            solid_a, solid_b, overlap,
            _classifiers(solid_a), _classifiers(solid_b),
        ) is False
        _assert_pair(
            monkeypatch, along_z, along_x,
            Clash(a='a', b='b', distance_si=0.0),
        )

    def test_a_thin_blade_through_a_plate_is_only_the_thin_probe(
            self, monkeypatch):
        """120 × 5 × 0.2 mm blade, 25° about Y, through an 80 × 80 × 16 plate.

        Every corner of the blade is outside the plate, and every
        corner of the plate is outside the blade. The grid and the
        centroids miss the sliver, so ``_coarse_overlap`` is false.
        The crossing probe is what reports the pair. An axis-aligned
        plus of two bars puts a grid point in the shared box, so
        that plus is not this row.
        """
        from kenforma.assembly.clash import (
            _bnd, _boundary_extrema, _boundary_vertex_overlap, _classifiers,
            _coarse_overlap, _inside, _overlap, _thin_overlap, _vertices_mm,
        )

        plate = _mm_block('plate', 0, 0, 0, 80, 80, 16)
        blade = _centred_slab('blade', 120, 5, 0.2)
        blade.rotate_y(25 * degree)
        blade.translate(40 * mm, 24 * mm, 22 * mm)
        solid_blade, solid_plate = _placed_pair(blade, plate)
        overlap = _overlap(_bnd(solid_blade), _bnd(solid_plate))
        assert overlap is not None
        clf_blade = _classifiers(solid_blade)
        clf_plate = _classifiers(solid_plate)
        for vertex in _vertices_mm(solid_blade):
            assert _inside(clf_plate, vertex) is False
        for vertex in _vertices_mm(solid_plate):
            assert _inside(clf_blade, vertex) is False
        assert _boundary_vertex_overlap(
            solid_blade, solid_plate, overlap, clf_blade, clf_plate,
        ) is False
        assert _coarse_overlap(
            solid_blade, solid_plate, overlap, clf_blade, clf_plate,
        ) is False
        _distance, extrema = _boundary_extrema(solid_blade, solid_plate)
        assert _thin_overlap(
            solid_blade, solid_plate, clf_blade, clf_plate, overlap, extrema,
        ) is True
        _assert_pair(
            monkeypatch, blade, plate,
            Clash(a='blade', b='plate', distance_si=0.0),
        )

        def _probe_off(*_args, **_kwargs):
            return False

        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        monkeypatch.setattr(clash_mod, '_thin_overlap', _probe_off)
        assert clash(blade, plate, precheck=False) is None
        assert clash(plate, blade, precheck=False) is None

    def test_two_bars_offset_by_0_05_mm_stay_clear(self, monkeypatch):
        """Long bars in a plus, opened by 0.05 mm along Z.

        Each bar is 0.30 mm thick. One sits on z = -0.15..0.15 and
        the other on z = 0.20..0.50, so the facing faces are 0.05 mm
        apart. That gap is wider than the contact band.
        """
        from kenforma.assembly.clash import _boundary_distance_mm

        along_x = _mm_block('a', -40, -2, -0.15, 40, 2, 0.15)
        along_y = _mm_block('b', -2, -40, 0.20, 2, 40, 0.50)
        solid_a, solid_b = _placed_pair(along_x, along_y)
        assert _boundary_distance_mm(solid_a, solid_b) == pytest.approx(
            0.05, abs=1e-6,
        )
        _assert_pair(monkeypatch, along_x, along_y, None)

    @pytest.mark.parametrize('overlap_mm', [1e-5, 4e-5, 9e-5])
    def test_the_planar_overlap_floor_inside_the_contact_band(
            self, monkeypatch, overlap_mm):
        """1e-5 and 4e-5 mm stay clear. 9e-5 mm is a clash.

        Traced on pythonocc 7.9.0, both orders, pre-check on and
        off: clear through 4.95e-5 mm, clash from 5.00e-5 mm. That
        step is the probe offset, not a margin under it, so 5e-5 mm
        is not pinned. On paper the offset plus half a depth step
        is near 7.5e-5 mm. The classifier accepts the first sample,
        which sits on the offset, so the traced step is the floor
        that fires.
        """
        a = _at_origin('a', _mm_box('a', 0, 0, 0, 20, 20, 20))
        b = _at_origin('b', _mm_box('b', 0, 0, 0, 20, 20, 20))
        b.translate((20.0 - overlap_mm) * mm, 0 * mm, 0 * mm)
        expected = None
        if overlap_mm == 9e-5:
            expected = Clash(a='a', b='b', distance_si=0.0)
        _assert_pair(monkeypatch, a, b, expected)

    def test_a_reused_shape_id_does_not_keep_the_old_shells(
            self, monkeypatch):
        """Two shapes, one cache key. The second keeps its own shells.

        A freed solid's ``id`` can be handed to the next shape. OCC
        shapes do not do that reliably in this process, so the key
        is forced to collide. The entry holds the solid it was
        built for; a different shape under that key is not answered
        from those shells. ``(20, 20, 20)`` is the centre of the
        40 mm box and the corner of the 20 mm box, so the stale
        shells would report depth 0.
        """
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

        from kenforma.assembly.clash import (
            _boundary_depth_mm, _shell_compound,
        )

        mod = __import__(
            'kenforma.assembly.clash', fromlist=['_shell_cache_key'],
        )
        _shell_compound.cache.clear()
        monkeypatch.setattr(mod, '_shell_cache_key', lambda _solid: 1)
        old = BRepPrimAPI_MakeBox(20.0, 20.0, 20.0).Shape()
        new = BRepPrimAPI_MakeBox(40.0, 40.0, 40.0).Shape()
        assert _boundary_depth_mm(old, (10.0, 10.0, 10.0)) == pytest.approx(
            10.0, abs=1e-3,
        )
        held, _shells = _shell_compound.cache[1]
        assert held is old
        assert _boundary_depth_mm(new, (20.0, 20.0, 20.0)) == pytest.approx(
            20.0, abs=1e-3,
        )
        held, _shells = _shell_compound.cache[1]
        assert held is new


_PART_BUILD = """
part = Part(
    name='block',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='sk')
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk

part.extrude(outline, depth=20 * mm, name='box')
"""

_ASSEMBLY_BUILD = """
from pathlib import Path

from kenforma.assembly import PartInstance

units = UnitSystem(length=mm, angle=degree)
assembly = Assembly(name='pressed', units=units)


def turned(name, corners):
    part = Part(name=name, units=units, material=Material.aluminum())

    @part.sketch(part.XZ_plane, name=name + '_sk')
    def profile(sk):
        sk.polyline([(r * mm, z * mm) for r, z in corners])
        return sk

    part.revolve(profile, name=name)
    return part


shaft = PartInstance(
    name='shaft',
    source_path=Path('shaft.kenforma'),
    part=turned('shaft', [(0, -10), (10, -10), (10, 50), (0, 50)]),
    units=units,
)
sleeve = PartInstance(
    name='sleeve',
    source_path=Path('sleeve.kenforma'),
    part=turned('sleeve', [(9.98, 0), (14, 0), (14, 40), (9.98, 40)]),
    units=units,
)
assembly._instances.extend([shaft, sleeve])
"""


@pytest.mark.occ
class TestTheThinProbeStaysOffTheBuild:
    """A part build, an assembly build, and a viewport load do not probe.

    ``report_clashes`` leaves the probe on. ``thin=False`` is the opt-out.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_builds_skip_the_probe_and_report_clashes_defaults_it_on(
            self, monkeypatch):
        """Builds make no probe calls. The report leaves the probe on.

        The sleeve's r9.98 vertices are 0.02 mm inside the shaft, so
        ``report_clashes(assembly, thin=False)`` still returns that pair
        and does not call the probe. A flush-ended pin does too: its
        bore vertices sit on the pin's end caps, but the pin face's
        mid-UV sample is 0.05 mm inside the bore wall, so neither call
        probes. This half never imports Qt.
        """
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        calls = []
        real = mod._thin_overlap

        def _spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(mod, '_thin_overlap', _spy)

        from kenforma.runner import KenformaRunner
        from kenforma.ui.interference import report_clashes

        def _rows(report):
            assert report.unavailable is None
            return [
                (hit.a, hit.b, hit.distance_si) for hit in report.clashes
            ]

        runner = KenformaRunner(verbose=False)
        part_run = runner.run_source(_PART_BUILD)
        assert part_run.success, part_run.errors
        assert part_run.part is not None
        assert calls == []

        assembly_run = runner.run_source(_ASSEMBLY_BUILD)
        assert assembly_run.success, assembly_run.errors
        assembly = assembly_run.assembly
        assert assembly is not None
        assert len(assembly.instances) == 2
        assert calls == []

        report = report_clashes(assembly)
        assert _rows(report) == [('shaft', 'sleeve', 0.0)]
        before = len(calls)
        report_off = report_clashes(assembly, thin=False)
        assert _rows(report_off) == [('shaft', 'sleeve', 0.0)]
        assert len(calls) == before

        calls.clear()
        pressed = _assembly(
            _at_origin('bore', _tube('bore', 5.0, 12, 0, 20)),
            _at_origin('pin', _cylinder('pin', 5.05, 0, 20)),
        )
        assert _rows(report_clashes(pressed)) == [('bore', 'pin', 0.0)]
        assert _rows(report_clashes(pressed, thin=False)) == [
            ('bore', 'pin', 0.0)]
        assert calls == []

    @pytest.mark.timeout(120, method='thread')
    def test_a_viewport_load_does_not_probe(self, monkeypatch):
        """Loading the built sleeve into the viewport does not probe.

        Missing PyQt6 skips only this half. ``KENFORMA_REQUIRE_XVFB=1``
        turns that skip into a failure: a required display tier that
        cannot import Qt is a broken run.
        """
        import importlib
        import os

        # Before any Qt import. A widget on the default platform aborts
        # when there is no display; offscreen is the load path CI uses.
        monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
        try:
            importlib.import_module('PyQt6.QtWidgets')
        except ImportError as exc:
            message = (
                'PyQt6.QtWidgets is not usable in this environment: '
                f'{type(exc).__name__}: {exc}'
            )
            if os.environ.get('KENFORMA_REQUIRE_XVFB') == '1':
                pytest.fail(message)
            pytest.skip(message)

        mod = importlib.import_module('kenforma.assembly.clash')
        calls = []
        real = mod._thin_overlap

        def _spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(mod, '_thin_overlap', _spy)

        from kenforma.runner import KenformaRunner

        runner = KenformaRunner(verbose=False)
        part_run = runner.run_source(_PART_BUILD)
        assert part_run.success, part_run.errors
        assembly_run = runner.run_source(_ASSEMBLY_BUILD)
        assert assembly_run.success, assembly_run.errors
        assembly = assembly_run.assembly
        assert assembly is not None

        from PyQt6.QtWidgets import QApplication

        from tests._ui_window import without_gl
        from kenforma.ui.viewport import KenformaViewport

        # The application has to stay referenced. A temporary
        # ``QApplication`` is collected before the viewport is built,
        # and Qt then aborts.
        app = QApplication.instance() or QApplication([])
        with without_gl():
            viewport = KenformaViewport()
            viewport.load_part(part_run.part)
            viewport.load_assembly(assembly)
        del viewport, app
        assert calls == []


@pytest.mark.occ
class TestStarfighterClashHits:
    """The solved starfighter, pair for pair, from ``tests.clash_pins``.

    Four hull × wing roots. Re-pinned onto #2588 and #2607. The probe
    must not add an engine or a cannon. The pool pin is the same
    constant, in ``tests/test_clash_subprocess.py``.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_the_solved_starfighter_reports_exactly_the_marked_list(
            self, monkeypatch):
        import importlib

        from kenforma.runner import KenformaRunner

        from tests.clash_pins import STARFIGHTER_CLASHES

        source = (
            Path(__file__).resolve().parents[1]
            / 'examples' / 'starfighter.kenforma'
        )
        mod = importlib.import_module('kenforma.assembly.clash')
        result = KenformaRunner(verbose=False).run(str(source))
        assert result.success, result.errors
        assembly = result.assembly
        assert assembly is not None

        def pairs(hits):
            assert {hit.distance_si for hit in hits} == {0.0}
            return {frozenset((hit.a, hit.b)) for hit in hits}

        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        assert pairs(mod.find_clashes(assembly)) == STARFIGHTER_CLASHES
        assert pairs(mod.find_clashes(assembly, precheck=False)) == (
            STARFIGHTER_CLASHES
        )
        monkeypatch.setenv('KENFORMA_CLASH_PRECHECK', '0')
        assert pairs(mod.find_clashes(assembly, precheck=True)) == (
            STARFIGHTER_CLASHES
        )


# Buried vertices are ON the other solid's caps, so depth is 0. The
# edge mid-point and face mid-UV samples confirm these rows with the
# probe off (backlog: catch buried contact via edge/face samples).


def _diamond_pair(depth_mm, z_inset=0.0):
    """Box ``[0, 10]³`` and a square turned +45° about Z.

    The square is ``[-5, 5] × [-5, 5] × [0, 10]``. Its own centre, the
    local origin, moves to ``(10 + a, 10 + a, 0)`` with
    ``a = (5 - depth_mm) / sqrt(2)``. The box edge ``x = y = 10`` enters
    a diamond face by ``depth_mm``. A negative value is a gap. Z stays
    ``[0, 10]`` when ``z_inset`` is 0, so the edge's ends lie in the
    diamond's cap planes. A positive ``z_inset`` shrinks the box in z
    so those ends sit IN the diamond, shallower than the contact band.
    """
    import math

    box = _mm_block(
        'box', 0, 0, float(z_inset), 10, 10, 10.0 - float(z_inset),
    )
    diamond = _mm_block('diamond', -5, -5, 0, 5, 5, 10)
    a = (5.0 - float(depth_mm)) / math.sqrt(2.0)
    angle = math.radians(45.0)
    c, s = math.cos(angle), math.sin(angle)
    turn = np.eye(4)
    turn[0, 0], turn[0, 1] = c, -s
    turn[1, 0], turn[1, 1] = s, c
    place = np.eye(4)
    place[0, 3] = (10.0 + a) / 1000.0
    place[1, 3] = (10.0 + a) / 1000.0
    diamond.set_transform(place @ turn)
    return box, diamond


def _slab_100():
    """10 mm extrude of the 100 mm³ slab outline, sitting on z = 0."""
    part = _mm_part('slab')

    @part.sketch(part.XY_plane, name='slab_sk')
    def outline(sk):
        sk.polyline([
            (2.5 * mm, 0 * mm), (3.5 * mm, 0 * mm),
            (3.5 * mm, 10.5 * mm), (10.5 * mm, 10.5 * mm),
            (10.5 * mm, 11 * mm), (-0.5 * mm, 11 * mm),
            (-0.5 * mm, 10.5 * mm), (2.5 * mm, 10.5 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='slab')
    return _at_origin('slab', part)


def _pin_and_bore(radius):
    """Bore r = 5, z 0..20, and a pin of ``radius`` from z = -5 to 25."""
    bore = _at_origin('bore', _tube('bore', 5.0, 12, 0, 20))
    pin = _at_origin('pin', _cylinder('pin', radius, -5, 25))
    return bore, pin


def _clash_names(hits):
    """``(a, b)`` for each hit. Every hit is distance 0."""
    names = []
    for hit in hits:
        assert hit.distance_si == 0.0
        names.append((hit.a, hit.b))
    return names


def _both_orders(left, right, *, thin):
    """``find_clashes`` and ``report_clashes``, both instance orders."""
    import importlib

    find_clashes = importlib.import_module(
        'kenforma.assembly.clash').find_clashes
    report_clashes = importlib.import_module(
        'kenforma.ui.interference').report_clashes
    found = []
    for a, b in ((left, right), (right, left)):
        asm = _assembly(a, b)
        found.append(_clash_names(find_clashes(asm, thin=thin)))
        report = report_clashes(asm, thin=thin)
        assert report.unavailable is None
        found.append(_clash_names(report.clashes))
    return found


@pytest.mark.occ
class TestClashBoundaryVertices:
    """On-boundary vertices, and the probe-off rows edge/face samples confirm.

    Each row is both instance orders. Column T is ``thin=True`` and
    ``report_clashes``. Column F is ``thin=False``.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def _expect(self, left, right, expected, *, thin):
        hit = [list(expected)] * 4
        assert _both_orders(left, right, thin=thin) == hit

    def test_corner_buried_0p05(self):
        box, diamond = _diamond_pair(0.05)
        self._expect(box, diamond, [('box', 'diamond')], thin=True)

    def test_corner_buried_0p05_probe_off(self):
        box, diamond = _diamond_pair(0.05)
        self._expect(box, diamond, [('box', 'diamond')], thin=False)

    def test_corner_buried_0p5(self):
        box, diamond = _diamond_pair(0.5)
        self._expect(box, diamond, [('box', 'diamond')], thin=True)

    def test_corner_buried_0p5_probe_off(self):
        box, diamond = _diamond_pair(0.5)
        self._expect(box, diamond, [('box', 'diamond')], thin=False)

    @pytest.mark.parametrize('z_inset', [5e-5, 1e-5])
    def test_corner_buried_0p05_z_inset_probe_off(self, z_inset):
        """Box inset in z: vertices are IN, shallower than the band.

        Round 1 seeded samples only from ON vertices, so this pair
        was clear with the probe off. An IN vertex still seeds the
        buried edge.
        """
        box, diamond = _diamond_pair(0.05, z_inset=z_inset)
        self._expect(box, diamond, [('box', 'diamond')], thin=False)

    def test_corner_buried_0p5_z_inset_5e5_probe_off(self):
        box, diamond = _diamond_pair(0.5, z_inset=5e-5)
        self._expect(box, diamond, [('box', 'diamond')], thin=False)

    def test_pin_r505_in_bore_r500(self):
        """The bore's r5 vertices at z = 0 and 20 are 0.05 mm inside the pin."""
        bore, pin = _pin_and_bore(5.05)
        self._expect(bore, pin, [('bore', 'pin')], thin=True)
        self._expect(bore, pin, [('bore', 'pin')], thin=False)

    def test_slab_100mm3_grid3(self, monkeypatch):
        import importlib

        monkeypatch.setattr(
            importlib.import_module('kenforma.assembly.clash'), '_GRID', 3,
        )
        block = _mm_block('block', 0, 0, 0, 10, 10, 10)
        self._expect(block, _slab_100(), [('block', 'slab')], thin=True)

    def test_slab_100mm3_grid3_probe_off(self, monkeypatch):
        import importlib

        monkeypatch.setattr(
            importlib.import_module('kenforma.assembly.clash'), '_GRID', 3,
        )
        block = _mm_block('block', 0, 0, 0, 10, 10, 10)
        self._expect(block, _slab_100(), [('block', 'slab')], thin=False)

    def test_slab_100mm3_grid5(self, monkeypatch):
        import importlib

        monkeypatch.setattr(
            importlib.import_module('kenforma.assembly.clash'), '_GRID', 5,
        )
        block = _mm_block('block', 0, 0, 0, 10, 10, 10)
        slab = _slab_100()
        self._expect(block, slab, [('block', 'slab')], thin=True)
        self._expect(block, slab, [('block', 'slab')], thin=False)

    @pytest.mark.parametrize('gap', [1e-2, 1e-3, 2e-4, 1e-4, 5e-5, 0.0])
    def test_flush_and_gaps_clear(self, gap):
        a = _mm_block('a', 0, 0, 0, 10, 10, 10)
        b = _mm_block('b', 10.0 + gap, 0, 0, 20, 10, 10)
        self._expect(a, b, [], thin=True)
        self._expect(a, b, [], thin=False)

    def test_overlap_1e5_clear(self):
        a = _mm_block('a', 0, 0, 0, 10, 10, 10)
        b = _mm_block('b', 10.0 - 1e-5, 0, 0, 20, 10, 10)
        self._expect(a, b, [], thin=True)
        self._expect(a, b, [], thin=False)

    @pytest.mark.parametrize('depth', [0.0, -5e-5, -2e-4, -1e-3, -1e-2])
    def test_diamond_gap0_clear(self, depth):
        box, diamond = _diamond_pair(depth)
        self._expect(box, diamond, [], thin=True)
        self._expect(box, diamond, [], thin=False)

    def test_equal_radius_pin_clear(self):
        bore, pin = _pin_and_bore(5.00)
        self._expect(bore, pin, [], thin=True)
        self._expect(bore, pin, [], thin=False)

    def test_slack_pin_clear(self):
        """r = 4.90 pin, 0.1 mm slack, running past both bore ends.

        The bore end face's mid-UV point is the axis, which is off the
        annulus and 4.9 mm deep in the pin. It is not a face sample.
        """
        bore, pin = _pin_and_bore(4.90)
        self._expect(bore, pin, [], thin=True)
        self._expect(bore, pin, [], thin=False)

    def test_a_block_samples_every_edge_and_face_middle(self):
        """A 10 mm block gives 12 mid-edge points and 6 face centres.

        The explorer meets each shared edge once per face, so the
        points are compared as a set.
        """
        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        block = _mm_block('a', 0, 0, 0, 10, 10, 10)
        solid = clash_mod._placed_solid(block, {})
        got = sorted({
            tuple(round(float(c), 6) + 0.0 for c in p)
            for p in clash_mod._edge_face_samples_mm(solid)})
        edges = []
        for axis in range(3):
            for u in (0.0, 10.0):
                for v in (0.0, 10.0):
                    p = [u, v]
                    p.insert(axis, 5.0)
                    edges.append(tuple(p))
        faces = []
        for axis in range(3):
            for w in (0.0, 10.0):
                p = [5.0, 5.0]
                p.insert(axis, w)
                faces.append(tuple(p))
        assert got == sorted(edges + faces)

    def test_flush_samples_skip_the_depth_query(self, monkeypatch):
        """Edge and face samples ON a flush face never reach the depth query.

        Only a strict ``IN`` admits a sample, so a flush pair makes the
        same ``_boundary_depth_mm`` calls with and without samples.
        """
        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        real = clash_mod._boundary_depth_mm
        calls = []

        def _spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(clash_mod, '_boundary_depth_mm', _spy)
        a = _mm_block('a', 0, 0, 0, 10, 10, 10)
        b = _mm_block('b', 10.0, 0, 0, 20, 10, 10)
        self._expect(a, b, [], thin=False)
        with_samples = len(calls)
        calls.clear()
        monkeypatch.setattr(
            clash_mod, '_edge_face_samples_mm', lambda solid, *a, **k: [])
        self._expect(a, b, [], thin=False)
        assert with_samples == len(calls) > 0


def _worker_pair_row(monkeypatch, directory, left, right, expected):
    """Both path orders through ``_pair``. One fresh directory.

    ``_cached_shape`` keeps a solid by path, so each order gets its
    own B-rep files. The probe spy counts ``_thin_overlap`` calls
    for the row. ``_GRID`` is read in process, which is why a
    monkeypatch of it reaches this entry.
    """
    import importlib

    from kenforma.assembly.clash import _placed_solid
    from kenforma.tools.clash_subprocess import (
        _forget_parsed_shapes, _pair, _write_brep,
    )

    clash_mod = importlib.import_module('kenforma.assembly.clash')
    calls = []
    real = clash_mod._thin_overlap

    def _spy(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(clash_mod, '_thin_overlap', _spy)
    monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
    directory.mkdir()
    _forget_parsed_shapes()
    found = []
    for index, (a, b) in enumerate(((left, right), (right, left))):
        path_a = directory / f'{index}_a.brep'
        path_b = directory / f'{index}_b.brep'
        _write_brep(_placed_solid(a, {}), path_a)
        _write_brep(_placed_solid(b, {}), path_b)
        reply = _pair({
            'op': 'pair',
            'revision': 1,
            'label': f'{a.name} x {b.name}',
            'path_a': str(path_a),
            'path_b': str(path_b),
            'name_a': a.name,
            'name_b': b.name,
            'precheck': True,
        })
        assert reply['ok'] is True, reply
        assert reply['clash'] == {
            'a': expected[0], 'b': expected[1], 'distance_si': 0.0,
        }
        found.append((reply['clash']['a'], reply['clash']['b']))
    return found, len(calls)


@pytest.mark.occ
class TestThePoolPairConfirmsColumnT:
    """``_pair`` in process, no spawn. Column T, and who calls the probe.

    The buried corner and the grid-3 slab have vertices ON the other
    cap; an edge mid-point or a face mid-UV sample confirms them, so
    the probe does not run. The pin is deep enough that the vertex
    rule confirms it and the probe does not run either.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_corner_buried_0p05_through_the_worker_pair(
            self, monkeypatch, tmp_path):
        box, diamond = _diamond_pair(0.05)
        found, calls = _worker_pair_row(
            monkeypatch, tmp_path / 'corner', box, diamond,
            ('box', 'diamond'),
        )
        assert found == [('box', 'diamond'), ('box', 'diamond')]
        assert calls == 0

    def test_pin_r505_through_the_worker_pair(self, monkeypatch, tmp_path):
        """The bore's r5 vertices at z = 0 and 20 are 0.05 mm inside the pin.

        The vertex rule confirms the pair, so this row makes no
        ``_thin_overlap`` call. On the base checkout the same row
        still calls the probe.
        """
        bore, pin = _pin_and_bore(5.05)
        found, calls = _worker_pair_row(
            monkeypatch, tmp_path / 'pin', bore, pin, ('bore', 'pin'),
        )
        assert found == [('bore', 'pin'), ('bore', 'pin')]
        assert calls == 0

    def test_slab_100mm3_grid3_through_the_worker_pair(
            self, monkeypatch, tmp_path):
        import importlib

        monkeypatch.setattr(
            importlib.import_module('kenforma.assembly.clash'), '_GRID', 3,
        )
        block = _mm_block('block', 0, 0, 0, 10, 10, 10)
        found, calls = _worker_pair_row(
            monkeypatch, tmp_path / 'slab', block, _slab_100(),
            ('block', 'slab'),
        )
        assert found == [('block', 'slab'), ('block', 'slab')]
        assert calls == 0


def _extrema_contact_cases():
    """The six contact pairs from OCC review 5326575338 on #2647.

    Coplanar faces, a volume overlap, two gaps, tangent cylinders,
    and a torus against a cylinder. Distances are millimetres.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeTorus,
    )
    from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec

    def box(x0, y0, z0, x1, y1, z1):
        return BRepPrimAPI_MakeBox(
            gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1),
        ).Shape()

    def moved(shape, x, y, z):
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(x, y, z))
        return BRepBuilderAPI_Transform(shape, trsf, True).Shape()

    cylinder = BRepPrimAPI_MakeCylinder(5.0, 20.0).Shape()
    torus = BRepPrimAPI_MakeTorus(10.0, 3.0).Shape()
    return (
        ('coplanar_touch', box(0, 0, 0, 10, 10, 10), box(10, 0, 0, 20, 10, 10)),
        ('overlap', box(0, 0, 0, 10, 10, 10), box(9, 0, 0, 19, 10, 10)),
        ('gap_5e-5', box(0, 0, 0, 10, 10, 10), box(10.0 + 5e-5, 0, 0, 20, 10, 10)),
        ('gap_2e-4', box(0, 0, 0, 10, 10, 10), box(10.0 + 2e-4, 0, 0, 20, 10, 10)),
        ('tangent_cylinders', cylinder, moved(cylinder, 10.0, 0.0, 0.0)),
        (
            'torus_vs_cylinder',
            torus,
            moved(BRepPrimAPI_MakeCylinder(3.0, 20.0).Shape(), 16.0, 0.0, -10.0),
        ),
    )


def _extrema_snapshot(shape_a, shape_b, *, perform: bool):
    """``IsDone``, ``Value``, ``NbSolution``, and the solution points.

    ``perform`` is the second ``Perform`` the constructor already ran.
    """
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    extrema = BRepExtrema_DistShapeShape(shape_a, shape_b)
    if perform:
        extrema.Perform()
    done = bool(extrema.IsDone())
    count = int(extrema.NbSolution()) if done else 0
    points = []
    for index in range(1, count + 1):
        first = extrema.PointOnShape1(index)
        second = extrema.PointOnShape2(index)
        points.append((
            (first.X(), first.Y(), first.Z()),
            (second.X(), second.Y(), second.Z()),
        ))
    value = float(extrema.Value()) if done and count else None
    return done, value, count, tuple(points)


@pytest.mark.occ
class TestDistShapeShapeConstructorIsEnough:
    """Dropping the second ``Perform`` leaves distance and contact.

    OCC review 5326575338 on #2647: on these six pairs the constructor
    and the constructor plus ``Perform`` agree on ``IsDone``,
    ``Value``, ``NbSolution``, and the solution points in order.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    @pytest.mark.parametrize('name', [
        'coplanar_touch', 'overlap', 'gap_5e-5', 'gap_2e-4',
        'tangent_cylinders', 'torus_vs_cylinder',
    ])
    def test_a_second_perform_does_not_change_the_contact(self, name):
        from kenforma.assembly.clash import _boundary_extrema

        shapes = dict(
            (label, (left, right))
            for label, left, right in _extrema_contact_cases()
        )
        left, right = shapes[name]
        once = _extrema_snapshot(left, right, perform=False)
        twice = _extrema_snapshot(left, right, perform=True)
        assert once[0] is True
        assert once[2] >= 1
        assert twice == once
        distance, extrema = _boundary_extrema(left, right)
        assert bool(extrema.IsDone()) is once[0]
        assert int(extrema.NbSolution()) == once[2]
        assert distance == max(0.0, once[1])
        got = []
        for index in range(1, extrema.NbSolution() + 1):
            first = extrema.PointOnShape1(index)
            second = extrema.PointOnShape2(index)
            got.append((
                (first.X(), first.Y(), first.Z()),
                (second.X(), second.Y(), second.Z()),
            ))
        assert tuple(got) == once[3]





# #4556 follow-ups (KR-A N1/N2/N5, QA2 M3/M4/M6/M7/M9): the probe-off
# edge/face sample loop. The rows below drive _boundary_vertex_overlap
# on two real overlapping blocks (so the vertex pass seeds samples)
# with the sample points, the strict-IN test and the depth replaced
# by literals, so the order, the cap of three, the band and the
# edge-before-face rule are pinned directly.


def _sample_loop(monkeypatch, *, edges, faces, inside, depth):
    """Run the sample loop of block a [0,10]^3 against block b.

    b is [5,15] x [0,10] x [0,10], so a's samples are ranked by their
    margin inside b's box. ``edges`` / ``faces`` are a's sample points;
    ``inside`` is the set of them that classify IN b; ``depth`` maps a
    point to its depth in b. Vertices get depth 0 (a seed, never a
    hit). Returns (result, classified points, depth-queried points,
    face-sample calls).
    """
    import importlib

    clash_mod = importlib.import_module('kenforma.assembly.clash')
    a = clash_mod._placed_solid(_mm_block('a', 0, 0, 0, 10, 10, 10), {})
    b = clash_mod._placed_solid(_mm_block('b', 5, 0, 0, 15, 10, 10), {})
    overlap = clash_mod._overlap(clash_mod._bnd(a), clash_mod._bnd(b))
    clf_a = clash_mod._classifiers(a)
    clf_b = clash_mod._classifiers(b)
    classified, queried, face_calls = [], [], []

    def _fake_samples(solid, clip=None, on_vertices=None, **kwargs):
        if solid is not a:
            return []
        if kwargs.get('faces') is False:
            return list(edges)
        face_calls.append(1)
        return list(faces)

    real_in = clash_mod._in

    def _fake_in(clf, point):
        point = tuple(point)
        if point in set(edges) | set(faces):
            classified.append(point)
            return point in inside
        return real_in(clf, point)

    def _fake_depth(solid, point, clf=None):
        point = tuple(point)
        if point in depth:
            queried.append(point)
            return depth[point]
        return 0.0

    monkeypatch.setattr(clash_mod, '_edge_face_samples_mm', _fake_samples)
    monkeypatch.setattr(clash_mod, '_in', _fake_in)
    monkeypatch.setattr(clash_mod, '_boundary_depth_mm', _fake_depth)
    hit = clash_mod._boundary_vertex_overlap(a, b, overlap, clf_a, clf_b)
    return hit, classified, queried, len(face_calls)


# Points in a and strictly inside b's box [5,15]x[0,10]x[0,10]; the
# margin is the distance to the nearest box face.
_M1 = (6.0, 5.0, 5.0)   # margin 1
_M2 = (7.0, 5.0, 5.0)   # margin 2
_M3 = (8.0, 5.0, 5.0)   # margin 3
_M4 = (9.0, 5.0, 5.0)   # margin 4
_M5 = (9.9, 5.0, 5.0)   # margin 4.9
_DEEP = 1.0             # mm, far past the band


class TestClashSampleLoop:
    """The probe-off sample loop, with literal points and depths."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    @pytest.mark.parametrize('kind', ['edges', 'faces'])
    def test_deepest_margin_is_tried_first(self, monkeypatch, kind):
        # The only buried sample has the largest margin; three shallower
        # OUT samples would fill the cap of three if tried first.
        pts = [_M1, _M2, _M3, _M5]
        kw = dict(edges=pts, faces=[]) if kind == 'edges' else dict(
            edges=[], faces=pts)
        hit, classified, _q, _f = _sample_loop(
            monkeypatch, inside={_M5}, depth={_M5: _DEEP}, **kw)
        assert hit is True
        assert classified == [_M5]

    @pytest.mark.parametrize('kind', ['edges', 'faces'])
    def test_third_deepest_still_confirms(self, monkeypatch, kind):
        # Two deeper OUT samples hide the buried one (concave case);
        # the cap of three still reaches it.
        pts = [_M3, _M4, _M5]
        kw = dict(edges=pts, faces=[]) if kind == 'edges' else dict(
            edges=[], faces=pts)
        hit, classified, _q, _f = _sample_loop(
            monkeypatch, inside={_M3}, depth={_M3: _DEEP}, **kw)
        assert hit is True
        assert classified == [_M5, _M4, _M3]

    @pytest.mark.parametrize('kind', ['edges', 'faces'])
    def test_fourth_deepest_is_past_the_cap(self, monkeypatch, kind):
        pts = [_M2, _M3, _M4, _M5]
        kw = dict(edges=pts, faces=[]) if kind == 'edges' else dict(
            edges=[], faces=pts)
        hit, classified, _q, _f = _sample_loop(
            monkeypatch, inside={_M2}, depth={_M2: _DEEP}, **kw)
        assert hit is False
        assert classified == [_M5, _M4, _M3]

    def test_out_samples_never_reach_the_depth_query(self, monkeypatch):
        hit, classified, queried, _f = _sample_loop(
            monkeypatch, edges=[_M4, _M5], faces=[], inside=set(),
            depth={_M4: _DEEP, _M5: _DEEP})
        assert hit is False
        assert classified == [_M5, _M4]
        assert queried == []

    @pytest.mark.parametrize('depth, expected', [
        (0.0, False), (5e-5, False), (1e-4, False), (1.5e-4, True),
    ])
    def test_a_sample_must_be_past_the_band(self, monkeypatch, depth,
                                            expected):
        hit, _c, queried, _f = _sample_loop(
            monkeypatch, edges=[_M5], faces=[], inside={_M5},
            depth={_M5: depth})
        assert hit is expected
        assert queried == [_M5]

    def test_faces_wait_while_an_edge_sample_entered_the_box(
            self, monkeypatch):
        # An edge sample inside b's box that is OUT of b: the faces are
        # not sampled at all (flush many-edge mates stop here).
        hit, classified, _q, face_calls = _sample_loop(
            monkeypatch, edges=[_M5], faces=[_M4], inside={_M4},
            depth={_M4: _DEEP})
        assert hit is False
        assert classified == [_M5]
        assert face_calls == 0

    def test_faces_run_when_no_edge_sample_entered_the_box(
            self, monkeypatch):
        hit, classified, _q, face_calls = _sample_loop(
            monkeypatch, edges=[], faces=[_M4], inside={_M4},
            depth={_M4: _DEEP})
        assert hit is True
        assert classified == [_M4]
        assert face_calls == 1


@pytest.mark.occ
class TestClashFlushSamplesFollowUps:
    """Real-geometry rows for #4556 KR-A N1 and N2."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_flush_pin_below_band_clear(self):
        """A pin 0.05 um over the bore, flush at both ends, is clear.

        Its overlap (5e-5 mm) is inside the contact band, so a sample
        that only checks depth >= 0 would wrongly report it.
        """
        bore = _at_origin('bore', _tube('bore', 5.0, 12, 0, 20))
        pin = _at_origin('pin', _cylinder('pin', 5.00005, 0, 20))
        TestClashBoundaryVertices()._expect(bore, pin, [], thin=False)

    def test_flush_samples_are_never_classified(self, monkeypatch):
        """Samples ON a flush face sit on b's box, so none is classified.

        Counts strict-IN calls with and without edge/face samples; a
        loop that admitted samples on the box face would classify them.
        """
        import importlib

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        real = clash_mod._in
        calls = []

        def _spy(clf, point):
            calls.append(1)
            return real(clf, point)

        monkeypatch.setattr(clash_mod, '_in', _spy)
        a = _mm_block('a', 0, 0, 0, 10, 10, 10)
        b = _mm_block('b', 10.0, 0, 0, 20, 10, 10)
        TestClashBoundaryVertices()._expect(a, b, [], thin=False)
        with_samples = len(calls)
        calls.clear()
        monkeypatch.setattr(
            clash_mod, '_edge_face_samples_mm', lambda solid, *a, **k: [])
        TestClashBoundaryVertices()._expect(a, b, [], thin=False)
        assert with_samples == len(calls)
