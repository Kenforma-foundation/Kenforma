"""
tests/test_feature_curves.py
============================
Plain-tier and OCC-tier tests for the three industrial curve & face-split
``@register_feature`` plugins:
- ``Part.projected_curve`` (sketch-on-face + two-sketch bi-projection)
- ``Part.split_line`` (sketch or datum plane splitting a named face)
- ``Part.variable_helix`` (multi-segment variable-pitch 3D helix + flat spiral)
"""

from __future__ import annotations

import math
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.features import discover_features, get_feature
from kenforma.features.variable_helix import sample_variable_helix_points
from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS
from kenforma.part import Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
_UNITS = UnitSystem('mm', 'degree')


def _box_part() -> Part:
    part = Part(name='box_curves', units=_UNITS)

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline(
            [(-20 * mm, -20 * mm), (20 * mm, -20 * mm),
             (20 * mm, 20 * mm), (-20 * mm, 20 * mm)],
            name='rect',
        )
        return sk

    part.extrude(box_sk, depth=20 * mm, name='Box')
    return part


def _cylinder_part() -> Part:
    part = Part(name='cyl_curves', units=_UNITS)

    @part.sketch(part.XY_plane, name='cyl_sk')
    def cyl_sk(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.circle(c, radius=15 * mm, name='rim')
        return sk

    part.extrude(cyl_sk, depth=40 * mm, name='Cyl')
    return part


class TestCurvePluginsPlain:
    """Plugin discovery, zero-OCC probe, Pint refusals, and curve math."""

    def test_plugins_discovered_and_registered(self):
        found = discover_features()
        for kind in ('projected_curve', 'split_line', 'variable_helix'):
            assert kind in found
            assert get_feature(kind) is not None
            assert kind in SHIPPED_FEATURE_KINDS
            assert kind in _PUBLIC_PART_METHODS
            assert hasattr(Part, kind)

    def test_fresh_subprocess_zero_occ_import_probe(self):
        script = (
            'import sys\n'
            'sys.modules["OCC"] = None\n'
            'import kenforma.part as kp\n'
            'from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS\n'
            'for name in ("projected_curve", "split_line", "variable_helix"):\n'
            '    assert hasattr(kp.Part, name), name\n'
            '    assert name in kp._PUBLIC_PART_METHODS, name\n'
            '    assert name in SHIPPED_FEATURE_KINDS, name\n'
            'occ = [m for m in sys.modules if m.startswith("OCC.")]\n'
            'assert not occ, occ\n'
            'print("PROBE OK")\n'
        )
        env = dict(os.environ)
        env['PYTHONPATH'] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=60,
        )
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        assert 'PROBE OK' in proc.stdout

    def test_variable_helix_and_flat_spiral_math_and_refusals(self):
        part = Part(name='helix_math', units=_UNITS)
        # Constant-pitch 1-turn helix: L = sqrt((2*pi*R)^2 + P^2)
        h1 = part.variable_helix(
            [(1.0, 10 * mm, 20 * mm)], samples_per_turn=128, name='H1')
        expected_len = math.hypot(2.0 * math.pi * 0.020, 0.010)
        assert h1.params['arc_length_si'] == pytest.approx(expected_len, rel=1e-3)

        # Flat Archimedean spiral stays planar (z == 0) with growing radius
        sp = part.variable_helix(
            [(2.0, 5 * mm, 10 * mm)], flat_spiral=True, name='Spiral1')
        pts = sample_variable_helix_points(sp.params)
        assert np.allclose(pts[:, 2], 0.0, atol=1e-12)
        radii = np.hypot(pts[:, 0], pts[:, 1])
        assert radii[0] == pytest.approx(0.010, abs=1e-6)
        assert radii[-1] == pytest.approx(0.020, abs=1e-6)

        # Strict Pint TypeError refusals
        with pytest.raises(TypeError):
            part.variable_helix([(1.0, 10.0, 20 * mm)])  # bare float pitch
        with pytest.raises(TypeError):
            part.variable_helix([(1.0, 10 * mm, 20.0)])  # bare float radius
        with pytest.raises(TypeError):
            part.variable_helix([(1.0, 10 * mm, 20 * mm)], origin=(0.0, 0.0, 0.0))
        with pytest.raises(ValueError):
            part.variable_helix([])

    def test_split_line_propagates_split_child_faces(self):
        part = _box_part()
        node = part.split_line(part.XZ_plane, 'Box.top', name='TopSplit')
        assert node.kind == 'split_line'
        ids = {f.identifier for f in part.named_faces()}
        assert {'TopSplit.split_0', 'TopSplit.split_1'} <= ids


@pytest.mark.occ
class TestCurvePluginsOcc:
    """OCC-tier geometric verification for all 3 curve/split plugins."""

    def test_projected_curve_on_cylinder_and_plane_and_biprojection(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from kenforma.export.step import FeatureEvaluator

        def _count_edges(shape) -> int:
            exp = TopExp_Explorer(shape, TopAbs_EDGE)
            c = 0
            while exp.More():
                c += 1
                exp.Next()
            return c

        # 1. Sketch projected onto cylinder lateral face
        cyl = _cylinder_part()
        pl_front = cyl.offset_plane(cyl.XZ_plane, offset=25 * mm, name='front_pl')

        @cyl.sketch(pl_front, name='proj_sk')
        def proj_sk(sk):
            a = sk.point(-8 * mm, 10 * mm)
            b = sk.point(8 * mm, 30 * mm)
            sk.line(a, b, name='diag')
            return sk

        cyl.projected_curve(proj_sk, 'Cyl.lateral', direction=(0, -1, 0), name='CylProj')
        ev_cyl = FeatureEvaluator(cyl)
        solid_cyl, _ = ev_cyl.evaluate(use_cache=False)
        assert solid_cyl is not None
        assert _count_edges(ev_cyl._curve_shapes['CylProj']) >= 1

        # 2. Sketch projected onto planar top face
        box = _box_part()
        pl_above = box.offset_plane(box.XY_plane, offset=30 * mm, name='above_pl')

        @box.sketch(pl_above, name='line_sk')
        def line_sk(sk):
            a = sk.point(-10 * mm, -5 * mm)
            b = sk.point(10 * mm, 5 * mm)
            sk.line(a, b, name='seg')
            return sk

        box.projected_curve(line_sk, 'Box.top', direction=(0, 0, -1), name='PlaneProj')
        ev_box = FeatureEvaluator(box)
        ev_box.evaluate(use_cache=False)
        assert _count_edges(ev_box._curve_shapes['PlaneProj']) >= 1

        # 3. Two-sketch bi-projection (XY line x XZ line -> 3D curve)
        bi = Part(name='biproj', units=_UNITS)

        @bi.sketch(bi.XY_plane, name='sk_xy')
        def sk_xy(sk):
            sk.line(sk.point(0 * mm, 0 * mm), sk.point(20 * mm, 10 * mm))
            return sk

        @bi.sketch(bi.XZ_plane, name='sk_xz')
        def sk_xz(sk):
            sk.line(sk.point(0 * mm, 0 * mm), sk.point(20 * mm, 15 * mm))
            return sk

        bi.projected_curve(sk_xy, sk_xz, name='BiProj')
        ev_bi = FeatureEvaluator(bi)
        ev_bi.evaluate(use_cache=False)
        assert _count_edges(ev_bi._curve_shapes['BiProj']) >= 1

    def test_split_line_increases_face_count_on_box(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from kenforma.export.step import FeatureEvaluator

        def _count_faces(shape) -> int:
            exp = TopExp_Explorer(shape, TopAbs_FACE)
            c = 0
            while exp.More():
                c += 1
                exp.Next()
            return c

        # Plane split of Box.top: 6 faces -> 7 faces
        box_pl = _box_part()
        before, _ = FeatureEvaluator(box_pl).evaluate(use_cache=False)
        assert _count_faces(before) == 6
        box_pl.split_line(box_pl.XZ_plane, 'Box.top', name='PlaneSplit')
        after, _ = FeatureEvaluator(box_pl).evaluate(use_cache=False)
        assert BRepCheck_Analyzer(after).IsValid()
        assert _count_faces(after) == 7

        # Sketch split of Box.top: 6 faces -> 7 faces
        box_sk = _box_part()
        pl_above = box_sk.offset_plane(box_sk.XY_plane, offset=30 * mm, name='above')

        @box_sk.sketch(pl_above, name='cut_line')
        def cut_line(sk):
            sk.line(sk.point(-25 * mm, 0 * mm), sk.point(25 * mm, 0 * mm))
            return sk

        box_sk.split_line(cut_line, 'Box.top', direction=(0, 0, -1), name='SketchSplit')
        after_sk, _ = FeatureEvaluator(box_sk).evaluate(use_cache=False)
        assert BRepCheck_Analyzer(after_sk).IsValid()
        assert _count_faces(after_sk) == 7

    def test_variable_helix_and_spiral_build_valid_occ_wires(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from kenforma.export.step import FeatureEvaluator

        part = Part(name='vh_occ', units=_UNITS)
        h = part.variable_helix(
            [(1.0, 8 * mm, 15 * mm), (1.0, 16 * mm, 20 * mm)],
            name='VarHelix',
        )
        sp = part.variable_helix(
            [(2.0, 4 * mm, 10 * mm)],
            flat_spiral=True,
            name='FlatSpiral',
        )
        ev = FeatureEvaluator(part)
        ev.evaluate(use_cache=False)

        for node in (h, sp):
            wire = ev._curve_shapes[node.name]
            props = GProp_GProps()
            brepgprop.LinearProperties(wire, props)
            length_mm = float(props.Mass())
            assert length_mm == pytest.approx(node.params['arc_length_si'] * 1000.0, rel=1e-2)
