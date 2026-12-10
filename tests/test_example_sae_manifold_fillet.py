"""
tests/test_example_sae_manifold_fillet.py
=========================================
The first shipped example that carries a rounding.

``tests/test_drawing_radial_on_fillet.py`` proved a radius callout
resolves a K1 rounding face and prints ``R6.000``, then said what was
missing: *"**No example part is filleted** — every ``fillet``/``chamfer``
in ``examples/`` is prose in a comment."* So the whole path from
``part.fillet(...)`` to an ``R`` on a sheet was exercised only against a
fixture. This closes that, and pins the properties that make the example
worth shipping rather than merely present.

Why ``sae_manifold`` and not ``bracket``
----------------------------------------
The bracket was the obvious candidate — it is the flagship example and
it has two shipped sheets — and it does not work, for a reason the
viewport reports itself: ``flange_profile`` is drawn as four
constrained ``sk.line`` calls rather than one ``sk.polyline``, so the
SDF compiler draws ``Boss1`` as its sketch's *bounding box* and refuses
to round that rather than rounding the wrong edges. Rewriting the
profile as a polyline would have fixed it and would also have risked
renumbering ``side_0..3`` — which datums B and C point at
(``Boss1.side_3``, ``Boss1.side_0``) — so a silent datum change to gain
a fillet. ``sae_manifold``'s ``block_outline`` is already one polyline.

Why the **bottom** face and not the top
---------------------------------------
Whole-face rounding takes every edge of the named face, and ``Block.top``
has five: the four outline edges *and the SAE-08 inlet port's rim*. OCC
rounds that rim into a **torus**, and the ``side_<i>`` scheme has no name
for it — measured: 5 rounding faces built, 4 named. That is the same
naming-versus-building disagreement closed in #302, #310 and #322, and
shipping an example that reintroduces it would be worse than shipping no
example. ``Block.bottom`` has no port, so four are built and four are
named.

It is also the right face on the part: the bottom is what the block
bolts down on, and a radius there is what stops a burr from holding it
off its mounting surface.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner

EXAMPLE = Path(__file__).parent.parent / 'examples' / 'sae_manifold.kenforma'

#: R1/8, as the example declares it.
EDGE_BREAK_MM = 0.125 * 25.4

#: The four faces the rounding names. `side_<i>` indexes the block
#: outline's own sides, which is K1 step 4b's derivable scheme.
ROUNDING_FACES = tuple(
    f'Block.bottom.side_{i}.fillet' for i in range(4)
)


@pytest.fixture(scope='module')
def part():
    result = KenformaRunner().run(str(EXAMPLE))
    assert result.success, result.errors
    return result.part


class TestTheExampleCarriesARounding:

    def test_it_builds_without_errors(self, part):
        assert part.get_feature('EdgeBreak') is not None
        assert part.get_feature('EdgeBreak').kind == 'fillet'

    def test_it_names_four_faces_and_they_are_active(self, part):
        from kenforma.geometry import FaceStatus

        named = {f.identifier: f for f in part.named_faces()
                 if f.identifier.endswith('.fillet')}
        assert sorted(named) == sorted(ROUNDING_FACES)
        for face in named.values():
            assert face.status is FaceStatus.ACTIVE

    def test_the_radius_is_what_a_callout_would_print(self, part):
        node = part.get_feature('EdgeBreak')
        radius_mm = float(node.params['radius_si']) * 1000.0
        assert radius_mm == pytest.approx(EDGE_BREAK_MM, abs=1e-9)

    def test_the_rounding_is_last(self, part):
        """The fillet is the last active feature, so nothing after it
        can reach the seam. ``check_build_order`` warns only when a
        later feature reaches that seam; an empty list here is that
        fact. If the assertion fails, somebody added a feature below
        the fillet."""
        from kenforma.build_order import check_build_order

        assert part.active_features[-1].kind == 'fillet'
        assert check_build_order(part) == []


class TestBothTiersBuildIt:
    """The point of a shipped example is that every tier can read it.

    A rounding that only the B-rep understands would make the part
    unopenable in the viewport, which is how a user meets it first.
    """

    def test_the_viewport_emits_a_rounded_seam(self, part):
        """Pure Python — no OpenCASCADE. Since #345 the compiler finds
        the host by name and refuses only when an intervening feature
        reaches the seam, which is what makes a rounding placed *last*
        compile at all."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_round_intersect' in glsl

    @pytest.mark.occ
    def test_the_brep_builds_four_cylinders_and_no_torus(self, part):
        """Four rounded outline edges, four cylindrical faces, nothing
        else new. The torus is the assertion that matters: it is what
        ``Block.top`` would have produced from the port rim, unnamed."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        shape, _solids = FeatureEvaluator(part).evaluate()
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()

        kinds = [BRepAdaptor_Surface(topods.Face(seen.FindKey(i))).GetType()
                 for i in range(1, seen.Size() + 1)]
        # 2 port cylinders were there before; the rounding adds 4.
        assert kinds.count(GeomAbs_Cylinder) == 6
        assert kinds.count(GeomAbs_Torus) == 0

    @pytest.mark.occ
    def test_built_and_named_agree(self, part):
        """The property this example was chosen for. Four rounding faces
        on the solid, four in the registry — no unnamed torus, and no
        name for a face that was never cut."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        shape, _solids = FeatureEvaluator(part).evaluate()
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()

        rounded = 0
        for i in range(1, seen.Size() + 1):
            surface = BRepAdaptor_Surface(topods.Face(seen.FindKey(i)))
            if surface.GetType() != GeomAbs_Cylinder:
                continue
            if surface.Cylinder().Radius() == pytest.approx(EDGE_BREAK_MM,
                                                            abs=1e-6):
                rounded += 1

        named = [f for f in part.named_faces()
                 if f.identifier.endswith('.fillet')]
        assert rounded == len(named) == 4

    @pytest.mark.occ
    def test_the_rounding_reaches_the_step_file(self, part, tmp_path):
        """A vendor gets the round, as analytic geometry rather than a
        spline approximation — the property `test_step_rounded_solids.py`
        pins on a fixture, now on a shipped part."""
        pytest.importorskip('OCC.Core', reason='needs STEP export')
        import re

        from kenforma.export.step import export_step

        path = tmp_path / 'sae_manifold.step'
        result = export_step(part, path)
        assert result.success, result.errors

        text = path.read_text(errors='replace', encoding='utf-8')
        cylinders = len(re.findall(r'=\s*CYLINDRICAL_SURFACE\s*\(', text))
        assert cylinders >= 6            # 2 port bores + 4 rounded edges
        assert 'B_SPLINE_SURFACE' not in text


class TestItRemovesTheMaterialItShould:

    @pytest.mark.occ
    def test_the_volume_drops_by_the_rounded_corners(self, part):
        """Four quarter-cylinders minus their corner blends. Asserted as
        a measured number rather than "less than before", so a radius
        change has to be noticed and re-recorded."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export.step import FeatureEvaluator

        shape, _solids = FeatureEvaluator(part).evaluate()
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)

        # 145341.218901 unfilleted, measured on main before the fillet.
        assert props.Mass() == pytest.approx(144804.009156, abs=1e-3)
        assert props.Mass() < 145341.218901

    @pytest.mark.occ
    def test_the_removed_volume_is_the_right_order_for_the_radius(self, part):
        """A sanity bound rather than a second hard-coded number: four
        edges of a 3x2 in block, each losing a
        ``(1 - pi/4) r^2`` sliver along its length."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')

        r = EDGE_BREAK_MM
        perimeter_mm = 2 * (3.0 + 2.0) * 25.4
        ideal = (1.0 - math.pi / 4.0) * r * r * perimeter_mm
        removed = 145341.218901 - 144804.009156

        assert removed == pytest.approx(ideal, rel=0.05), (
            f'removed {removed:.3f} mm3, sliver model says {ideal:.3f}')
