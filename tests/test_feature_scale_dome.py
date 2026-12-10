"""
tests/test_feature_scale_dome.py
================================
Tests for the first two new SolidWorks/NX parity features built purely as
self-registering ``@register_feature`` plugins (ZERO edits to
``part/__init__.py``, ``evaluator.py``, ``format_spec.py``,
``_propagation.py``, or ``ui/gl/compiler.py``):

- ``Part.scale(factor, *, fx=None, fy=None, fz=None, origin=None, name=...)``
- ``Part.dome(face, height, *, elliptical=False, name=...)``
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from kenforma.features import all_features, get_feature
from kenforma.geometry import FaceStatus
from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_box_part(name: str = 'box', w: float = 40.0, d: float = 30.0, h: float = 20.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    wm = w * mm
    dm = d * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(zero, zero), (wm, zero), (wm, dm), (zero, dm)], name='outline')
        return sk

    part.extrude(base_sk, depth=h * mm, name='Box')
    return part


def _make_cylinder_part(name: str = 'cyl', r: float = 20.0, h: float = 15.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
    )

    @part.sketch(part.XY_plane)
    def disc_sk(sk):
        sk.circle(sk.point(0.0 * mm, 0.0 * mm), r * mm, name='od')
        return sk

    part.extrude(disc_sk, depth=h * mm, name='Cyl')
    return part


# ── Plain-tier plugin registration & validation ──────────────────────────────

class TestScaleDomePluginRegistration:

    def test_plugins_registered_and_exposed_on_part(self):
        feats = all_features()
        assert 'scale' in feats
        assert 'dome' in feats
        assert get_feature('scale').part_method == 'scale'
        assert get_feature('dome').part_method == 'dome'
        assert 'scale' in SHIPPED_FEATURE_KINDS
        assert 'dome' in SHIPPED_FEATURE_KINDS
        assert hasattr(Part, 'scale')
        assert hasattr(Part, 'dome')

    def test_zero_occ_import_on_fresh_subprocess(self):
        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        code = (
            'import sys; '
            'from kenforma.part import Part; '
            'assert hasattr(Part, "scale") and hasattr(Part, "dome"); '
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


class TestScalePlainValidation:

    def test_uniform_and_non_uniform_feature_nodes(self):
        p = _make_box_part()
        n1 = p.scale(1.5, name='Grow')
        assert n1.kind == 'scale'
        assert n1.params['sx'] == pytest.approx(1.5)
        assert n1.params['sy'] == pytest.approx(1.5)
        assert n1.params['sz'] == pytest.approx(1.5)
        assert n1.params['uniform'] is True
        assert p.has_named_face('Box.top')

        n2 = p.scale(fx=2.0, fz=0.5, origin=(10.0 * mm, 0.0 * mm, 0.0 * mm), name='Stretch')
        assert n2.kind == 'scale'
        assert n2.params['sx'] == pytest.approx(2.0)
        assert n2.params['sy'] == pytest.approx(1.0)
        assert n2.params['sz'] == pytest.approx(0.5)
        assert n2.params['uniform'] is False
        assert n2.params['origin_si'] == pytest.approx((0.01, 0.0, 0.0))

    def test_scale_refuses_bad_arguments_and_bare_origin_floats(self):
        p = _make_box_part()
        with pytest.raises(ValueError):
            p.scale()
        with pytest.raises(ValueError):
            p.scale(2.0, fx=1.5)
        with pytest.raises(ValueError):
            p.scale(0.0)
        with pytest.raises(ValueError):
            p.scale(-1.0)
        with pytest.raises(TypeError):
            p.scale(True)
        with pytest.raises(TypeError):
            # Bare floats in origin must fail strict Pint units boundary
            p.scale(2.0, origin=(10.0, 0.0, 0.0))


class TestDomePlainValidation:

    def test_dome_registers_and_propagates_faces(self):
        p = _make_box_part()
        node = p.dome(p.named_face('Box.top'), 6.0 * mm, name='TopDome')
        assert node.kind == 'dome'
        assert node.params['face'] == 'Box.top'
        assert node.params['height_si'] == pytest.approx(0.006)
        assert node.params['elliptical'] is False
        assert p.has_named_face('TopDome.cap')
        old_top = p.face_registry.find('Box.top')
        assert old_top is not None
        assert old_top.status is FaceStatus.REMOVED

    def test_dome_refuses_bare_height_and_nonpositive_height(self):
        p = _make_box_part()
        with pytest.raises(TypeError):
            p.dome('Box.top', 5.0)
        with pytest.raises(ValueError):
            p.dome('Box.top', 0.0 * mm)
        with pytest.raises(ValueError):
            p.dome('Box.top', -3.0 * mm)


# ── OCC B-Rep evaluation tests ───────────────────────────────────────────────

def _eval_and_check_watertight(part: Part):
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
    return shape, float(props.Mass())


@pytest.mark.occ
class TestScaleDomeOCC:

    def test_uniform_scale_volume_and_watertightness(self):
        # Base box: 40 x 30 x 20 mm = 24,000 mm^3
        # Uniform scale by 1.5 -> 24,000 * 1.5^3 = 81,000 mm^3
        p = _make_box_part()
        p.scale(1.5, origin=(20.0 * mm, 15.0 * mm, 10.0 * mm), name='UniformScale')
        _, vol = _eval_and_check_watertight(p)
        assert vol == pytest.approx(24000.0 * (1.5 ** 3), rel=1e-4)

    def test_non_uniform_scale_volume_sx_sy_sz(self):
        # Base box: 24,000 mm^3; scale (2.0, 0.5, 1.5) -> 24,000 * 1.5 = 36,000 mm^3
        p = _make_box_part()
        p.scale(fx=2.0, fy=0.5, fz=1.5, name='AnisoScale')
        _, vol = _eval_and_check_watertight(p)
        assert vol == pytest.approx(24000.0 * 2.0 * 0.5 * 1.5, rel=1e-4)

    def test_spherical_dome_on_cylinder_increases_volume_watertight(self):
        base = _make_cylinder_part(r=20.0, h=15.0)
        _, base_vol = _eval_and_check_watertight(base)

        domed = _make_cylinder_part(r=20.0, h=15.0)
        domed.dome(domed.named_face('Cyl.top'), 8.0 * mm, elliptical=False, name='SphDome')
        _, domed_vol = _eval_and_check_watertight(domed)
        assert domed_vol > base_vol + 1000.0

    def test_elliptical_dome_on_rectangular_box_watertight(self):
        base = _make_box_part(w=40.0, d=30.0, h=20.0)
        _, base_vol = _eval_and_check_watertight(base)

        domed = _make_box_part(w=40.0, d=30.0, h=20.0)
        domed.dome('Box.top', 6.0 * mm, elliptical=True, name='EllipDome')
        _, domed_vol = _eval_and_check_watertight(domed)
        assert domed_vol > base_vol + 500.0

    def test_scale_after_dome_composes_cleanly(self):
        p = _make_cylinder_part(r=15.0, h=10.0)
        p.dome('Cyl.top', 5.0 * mm, name='Cap')
        _, vol_before = _eval_and_check_watertight(p)

        p2 = _make_cylinder_part(r=15.0, h=10.0)
        p2.dome('Cyl.top', 5.0 * mm, name='Cap')
        p2.scale(2.0, name='Double')
        _, vol_after = _eval_and_check_watertight(p2)
        assert vol_after == pytest.approx(vol_before * 8.0, rel=1e-3)
