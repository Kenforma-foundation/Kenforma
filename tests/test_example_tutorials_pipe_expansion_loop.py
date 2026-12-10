"""
tests/test_example_tutorials_pipe_expansion_loop.py
===================================================
Examples-seat tutorial part: ``pipe_expansion_loop``.

The examples sweep already asserts the file builds. This sibling pins
that the file actually teaches one constant-wall rectangular expansion
loop — inlet stub → 4 × 90° LR elbows → outlet stub on the same run
axis — and exposes the BC-oriented names both later FEM paths bind to
— Path A (2D shell mid-surface) and Path B (3D wall conduction +
pressure + convection) — so a rewrite that drops the bore, collapses
the spine back to a lone 180° U-bend, or drops the anchor / bore / OD
aliases cannot stay green.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.pipe import pipe_size
from kenforma.runner import KenformaRunner
from kenforma.ui.gl.compiler import GlslSdfCompiler


EXAMPLES = Path(__file__).parent.parent / 'examples'


def _run(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result.part


def _kinds(part):
    return [n.kind for n in part._features if n.kind != 'sketch']


class TestPipeExpansionLoopTeachesARectangularLoop:

    def test_the_taught_tree_is_outer_sweep_then_bore(self):
        part = _run('pipe_expansion_loop.kenforma')
        assert _kinds(part) == ['sweep', 'sweep']
        loop = part.get_feature('Loop')
        bore = part.get_feature('Bore')
        assert loop.kind == 'sweep'
        assert bore.kind == 'sweep'
        assert loop.params.get('hollow') is False
        assert bore.params.get('hollow') is True

    #: Path entities are named for the process pieces. A 180°
    #: U-bend renamed "expansion loop" cannot keep these.
    STUBS = ('inlet_stub', 'outlet_stub')
    LEGS = ('outbound_leg', 'cross_leg', 'return_leg')
    ELBOWS = ('elbow_1', 'elbow_2', 'elbow_3', 'elbow_4')

    def test_both_features_follow_the_rectangular_centerline(self):
        part = _run('pipe_expansion_loop.kenforma')
        loop = part.get_feature('Loop')
        bore = part.get_feature('Bore')
        assert loop.params.get('spine') == 'centerline'
        assert bore.params.get('spine') == 'centerline'
        spine = part.get_feature('centerline').params['sketch']
        arcs = list(spine._arcs.values())
        lines = list(spine._lines.values())
        assert len(arcs) == 4
        assert len(lines) == 5
        for arc in arcs:
            assert abs(abs(float(arc.sweep_angle)) - math.pi / 2) < 1e-9
        # Not a lone 180° U-bend.
        assert not (len(arcs) == 1 and not lines)

    def test_the_centerline_names_stubs_elbows_and_legs(self):
        part = _run('pipe_expansion_loop.kenforma')
        spine = part.get_feature('centerline').params['sketch']
        line_names = {ln.name for ln in spine._lines.values()}
        arc_names = {arc.name for arc in spine._arcs.values()}
        assert line_names == set(self.STUBS + self.LEGS)
        assert arc_names == set(self.ELBOWS)
        source = (EXAMPLES / 'pipe_expansion_loop.kenforma').read_text(
            encoding='utf-8')
        assert 'RECTANGULAR EXPANSION LOOP' in source
        assert 'U-BEND EXPANSION LOOP' not in source
        assert "name='path'" not in source

    def test_the_wall_is_constant_nps2_sch40(self):
        part = _run('pipe_expansion_loop.kenforma')
        spec = pipe_size(2, 40)
        loop = part.get_feature('Loop')
        bore = part.get_feature('Bore')
        assert loop.params['r_start'] == loop.params['r_end']
        assert bore.params['r_start'] == bore.params['r_end']
        od_r = spec.OD / 2 * 0.0254
        id_r = spec.ID / 2 * 0.0254
        assert loop.params['r_start'] == pytest.approx(od_r)
        assert bore.params['r_start'] == pytest.approx(id_r)
        wall = loop.params['r_start'] - bore.params['r_start']
        assert wall == pytest.approx(spec.wall * 0.0254)


class TestPipeExpansionLoopNamesTheFemBindFaces:

    #: BC-oriented aliases both FEM paths consume directly.
    #: Path A (shell): anchors are the mid-surface end circles;
    #: inner_bore / outer_od are the two sides of the wall.
    #: Path B (solid): anchors are the annular flange planes;
    #: inner_bore is the ID (pressure); outer_od is the OD
    #: (convection). Generated ids stay valid.
    FEM_ALIASES = {
        'anchor_inlet':  'Loop.bottom',
        'anchor_outlet': 'Loop.top',
        'inner_bore':    'Bore.lateral',
        'outer_od':      'Loop.lateral',
    }

    def test_the_taught_faces_exist_under_both_spellings(self):
        part = _run('pipe_expansion_loop.kenforma')
        for alias, identifier in self.FEM_ALIASES.items():
            assert part.named_face(identifier), identifier
            assert part.named_face(alias), alias
            assert part.named_face(alias).identifier == identifier

    def test_anchors_bore_and_od_are_four_distinct_faces(self):
        part = _run('pipe_expansion_loop.kenforma')
        ids = {part.named_face(a).identifier for a in self.FEM_ALIASES}
        assert ids == set(self.FEM_ALIASES.values())

    def test_path_a_mid_surface_is_the_same_centerline_at_mean_radius(self):
        """Path A is derived, not a second solid: MID_R = (OD+ID)/2."""
        part = _run('pipe_expansion_loop.kenforma')
        spec = pipe_size(2, 40)
        loop = part.get_feature('Loop')
        bore = part.get_feature('Bore')
        od_r = loop.params['r_start']
        id_r = bore.params['r_start']
        mid_r = (od_r + id_r) / 2
        wall = od_r - id_r
        assert mid_r == pytest.approx((spec.OD + spec.ID) / 4 * 0.0254)
        assert wall == pytest.approx(spec.wall * 0.0254)
        spine = part.get_feature('centerline').params['sketch']
        radii = {float(arc.radius) for arc in spine._arcs.values()}
        assert radii == {1.5 * spec.nominal * 0.0254}
        assert next(iter(radii)) > od_r


class TestPipeExpansionLoopIsAVisibleRectangularLoop:

    def test_the_viewport_emits_elbows_and_straight_legs(self):
        part = _run('pipe_expansion_loop.kenforma')
        emitted = GlslSdfCompiler().compile(part)
        assert 'sdf_torus' in emitted
        assert 'sdf_frustum' in emitted
        assert 'sdf_subtract' in emitted
        assert emitted.count('sdf_torus') == 8  # 4 elbows × Loop + Bore
        assert emitted.count('sdf_frustum(') == 10  # 5 legs × Loop + Bore
