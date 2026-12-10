"""
tests/test_feature_surface_indent.py
====================================
Tests for Sprint 4 SolidWorks/NX Surfacing & Part Parity plugins built
purely as self-registering ``@register_feature`` plugins (ZERO edits to
``part/__init__.py``, ``evaluator.py``, ``format_spec.py``,
``_propagation.py``, or ``ui/gl/compiler.py``):

- ``Part.filled_surface(boundary, *, continuity='G0', guide_points=None, name=...)``
  (in ``kenforma/features/surface_fill.py``; keeps legacy static
  ``Part.surface_fill`` untouched)
- ``Part.indent(tool, *, thickness, clearance=None, cut=False, name=...)``
  (in ``kenforma/features/indent.py``)
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from kenforma.features import all_features, get_feature
from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_plate_part(name: str = 'plate') -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def plate_sk(sk):
        sk.polyline(
            [(zero, zero), (60.0 * mm, zero), (60.0 * mm, 40.0 * mm), (zero, 40.0 * mm)],
            name='outline',
        )
        return sk

    part.extrude(plate_sk, depth=10.0 * mm, name='Plate')
    return part


def _make_tool_part(name: str = 'punch') -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
    )

    @part.sketch(part.offset_plane(part.XY_plane, 4.0 * mm))
    def punch_sk(sk):
        sk.polyline(
            [
                (20.0 * mm, 10.0 * mm),
                (40.0 * mm, 10.0 * mm),
                (40.0 * mm, 30.0 * mm),
                (20.0 * mm, 30.0 * mm),
            ],
            name='punch_outline',
        )
        return sk

    part.extrude(punch_sk, depth=16.0 * mm, name='Punch')
    return part


# ── Plain-tier plugin registration & validation ──────────────────────────────

class TestSurfaceIndentRegistration:

    def test_plugins_registered_and_exposed_on_part(self):
        feats = all_features()
        assert 'filled_surface' in feats
        assert 'indent' in feats
        assert get_feature('filled_surface').part_method == 'filled_surface'
        assert get_feature('indent').part_method == 'indent'
        assert 'filled_surface' in SHIPPED_FEATURE_KINDS
        assert 'indent' in SHIPPED_FEATURE_KINDS
        assert hasattr(Part, 'filled_surface')
        assert hasattr(Part, 'indent')
        # Legacy static helper stays intact
        assert hasattr(Part, 'surface_fill')

    def test_zero_occ_import_on_fresh_subprocess(self):
        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        code = (
            'import sys; '
            'from kenforma.part import Part; '
            'assert hasattr(Part, "filled_surface") and hasattr(Part, "indent"); '
            'assert not any(m == "OCC" or m.startswith("OCC.") for m in sys.modules); '
            'print("OK")'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'OK' in proc.stdout


class TestFilledSurfacePlainValidation:

    def test_filled_surface_accepts_3d_points_sketch_and_face(self):
        p = _make_plate_part()
        n1 = p.filled_surface(
            [
                (0.0 * mm, 0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm, 0.0 * mm),
                (40.0 * mm, 30.0 * mm, 0.0 * mm),
                (0.0 * mm, 30.0 * mm, 0.0 * mm),
            ],
            continuity='G0',
            guide_points=[(20.0 * mm, 15.0 * mm, 6.0 * mm)],
            name='Patch3D',
        )
        assert n1.kind == 'filled_surface'
        assert n1.params['boundary_kind'] == 'points3d'
        assert p.has_named_face('Patch3D.surface')

        n2 = p.filled_surface(p.named_face('Plate.top'), continuity='G1', name='TopPatch')
        assert n2.params['boundary_kind'] == 'face'
        assert n2.params['continuity'] == 'G1'
        assert p.has_named_face('TopPatch.surface')

    def test_filled_surface_refuses_bad_continuity_and_bare_floats(self):
        p = _make_plate_part()
        with pytest.raises(ValueError):
            p.filled_surface('Plate.top', continuity='G2')
        with pytest.raises(TypeError):
            p.filled_surface('Plate.top', guide_points=[(20.0, 15.0, 6.0)])
        with pytest.raises(ValueError):
            p.filled_surface([(0.0 * mm, 0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm, 0.0 * mm)])


class TestIndentPlainValidation:

    def test_indent_registers_and_propagates_faces(self):
        p = _make_plate_part()
        tool = _make_tool_part()
        n1 = p.indent(tool, thickness=2.5 * mm, clearance=0.5 * mm, name='Pocket')
        assert n1.kind == 'indent'
        assert n1.params['thickness_si'] == pytest.approx(0.0025)
        assert n1.params['clearance_si'] == pytest.approx(0.0005)
        assert n1.params['cut'] is False
        assert p.has_named_face('Pocket.inner')
        assert p.has_named_face('Pocket.outer')

        p2 = _make_plate_part()
        n2 = p2.indent(tool, thickness=2.0 * mm, cut=True, name='CutPocket')
        assert n2.params['cut'] is True
        assert p2.has_named_face('CutPocket.inner')
        assert not p2.has_named_face('CutPocket.outer')

    def test_indent_refuses_bare_floats_and_invalid_tool(self):
        p = _make_plate_part()
        tool = _make_tool_part()
        with pytest.raises(TypeError):
            p.indent(tool, thickness=2.5)
        with pytest.raises(TypeError):
            p.indent(tool, thickness=2.5 * mm, clearance=0.5)
        with pytest.raises(ValueError):
            p.indent(tool, thickness=0.0 * mm)
        with pytest.raises(ValueError):
            p.indent(tool, thickness=2.0 * mm, clearance=-1.0 * mm)
        with pytest.raises(ValueError):
            p.indent('NoSuchFeature', thickness=2.0 * mm)


# ── OCC B-Rep evaluation tests ───────────────────────────────────────────────

def _check_watertight_volume(part: Part) -> float:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    from kenforma.export._step.evaluator import FeatureEvaluator

    shape, _ = FeatureEvaluator(part).evaluate()
    assert BRepCheck_Analyzer(shape).IsValid()
    fb = ShapeAnalysis_FreeBounds(shape)
    free_edges = 0
    exp = TopExp_Explorer(fb.GetOpenWires(), TopAbs_EDGE)
    while exp.More():
        free_edges += 1
        exp.Next()
    assert free_edges == 0, f'Expected watertight solid, found {free_edges} free edges'

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


@pytest.mark.occ
class TestSurfaceFillAndIndentOCC:

    def test_filled_surface_3d_with_guide_point_builds_valid_patch(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        from kenforma.export._step.evaluator import FeatureEvaluator

        p = Part(name='patch_part', units=UnitSystem('mm', 'degree'), material=Material.aluminum())
        p.filled_surface(
            [
                (0.0 * mm, 0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm, 0.0 * mm),
                (40.0 * mm, 30.0 * mm, 0.0 * mm),
                (0.0 * mm, 30.0 * mm, 0.0 * mm),
            ],
            continuity='G0',
            guide_points=[(20.0 * mm, 15.0 * mm, 6.0 * mm)],
            name='DomedPatch',
        )
        ev = FeatureEvaluator(p)
        shape, _ = ev.evaluate()
        assert BRepCheck_Analyzer(shape).IsValid()

        n_faces = 0
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            n_faces += 1
            exp.Next()
        assert n_faces >= 1

        # Curved patch passing through z=6 mm has strictly larger area than flat 40x30 = 1200 mm^2
        area_props = GProp_GProps()
        brepgprop.SurfaceProperties(shape, area_props)
        assert float(area_props.Mass()) > 1200.0

    def test_filled_surface_g1_on_host_face(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from kenforma.export._step.evaluator import FeatureEvaluator

        p = _make_plate_part()
        p.filled_surface('Plate.top', continuity='G1', name='G1Cap')
        ev = FeatureEvaluator(p)
        shape, _ = ev.evaluate()
        assert BRepCheck_Analyzer(shape).IsValid()
        assert 'G1Cap' in getattr(ev, '_surface_bodies', {})

    def test_indent_keep_wall_and_cut_indent_watertight(self):
        # Base plate: 60 x 40 x 10 = 24,000 mm^3
        base_vol = _check_watertight_volume(_make_plate_part())
        assert base_vol == pytest.approx(24000.0, rel=1e-4)

        # Keep-wall indent with separate tool Part
        p_keep = _make_plate_part()
        p_keep.indent(
            _make_tool_part(),
            thickness=2.5 * mm,
            clearance=0.5 * mm,
            cut=False,
            name='KeepIndent',
        )
        vol_keep = _check_watertight_volume(p_keep)
        assert vol_keep > 0.0
        assert vol_keep != pytest.approx(base_vol, rel=1e-3)

        # Cut-indent removes the punch overlap from the plate -> strictly less volume
        p_cut = _make_plate_part()
        p_cut.indent(
            _make_tool_part(),
            thickness=2.0 * mm,
            clearance=0.5 * mm,
            cut=True,
            name='CutIndent',
        )
        vol_cut = _check_watertight_volume(p_cut)
        assert 0.0 < vol_cut < base_vol - 1000.0

    def test_indent_using_same_part_feature_tool(self):
        p = _make_plate_part()

        @p.sketch(p.offset_plane(p.XY_plane, 4.0 * mm))
        def tool_sk(sk):
            sk.polyline(
                [
                    (20.0 * mm, 10.0 * mm),
                    (40.0 * mm, 10.0 * mm),
                    (40.0 * mm, 30.0 * mm),
                    (20.0 * mm, 30.0 * mm),
                ],
                name='t_outline',
            )
            return sk

        p.extrude(tool_sk, depth=16.0 * mm, name='ToolFeature')
        p.indent('ToolFeature', thickness=2.0 * mm, cut=False, name='SelfIndent')
        vol = _check_watertight_volume(p)
        assert vol > 0.0
