"""
tests/test_feature_plugins.py
=============================
Tests for the self-registering feature plugin architecture
(``kenforma.features``) and the ``rib`` pilot vertical slice.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.features import (
    FeatureSpec,
    all_features,
    discover_features,
    get_feature,
    register_feature,
    resolve_hook,
    unregister_feature,
)
from kenforma.geometry._propagation import (
    _PROPAGATORS,
    propagate_all,
    registered_kinds,
)
from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS
from kenforma.part import FeatureNode, Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, mm


REPO_ROOT = Path(__file__).resolve().parent.parent


def _l_bracket_with_rib() -> Part:
    """Minimal L-bracket with a mid-plane parallel gusset rib."""
    part = Part(name='rib_plugin_probe', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
             (40 * mm, 40 * mm), (0 * mm, 40 * mm)],
            name='base',
        )
        return sk

    part.extrude(base_sk, depth=8 * mm, name='Base')

    @part.sketch(part.XY_plane, name='wall_sk')
    def wall_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (8 * mm, 0 * mm),
             (8 * mm, 40 * mm), (0 * mm, 40 * mm)],
            name='wall',
        )
        return sk

    part.extrude(wall_sk, depth=40 * mm, name='Wall')

    rib_plane = part.offset_plane(part.XZ_plane, offset=20 * mm, name='rib_pl')

    @part.sketch(rib_plane, name='rib_sk')
    def rib_sk(sk):
        p0 = sk.point(20 * mm, 8 * mm)
        p1 = sk.point(8 * mm, 20 * mm)
        sk.line(p0, p1, name='gusset')
        return sk

    part.rib(rib_sk, thickness=4 * mm, name='Gusset')
    return part


class TestFeatureRegistryContract:
    """Registry invariants: discovery, duplicate refusal, hook resolution."""

    def test_rib_pilot_is_discovered_and_wired(self):
        discovered = discover_features()
        assert 'rib' in discovered
        spec = get_feature('rib')
        assert spec is not None
        assert spec.kind == 'rib'
        assert spec.part_method == 'rib'
        assert callable(spec.part_builder)
        assert callable(spec.propagate)
        assert spec.occ_eval == 'kenforma.export._step.rib:eval_rib'
        assert spec.sdf_emit == 'kenforma.ui.gl.compiler:_emit_rib_feature'
        assert spec.format_spec_shipped is True
        assert 'rib' in all_features()
        assert 'rib' in SHIPPED_FEATURE_KINDS
        assert 'rib' in _PUBLIC_PART_METHODS
        assert 'rib' in _PROPAGATORS
        assert 'rib' in registered_kinds()
        assert hasattr(Part, 'rib')
        assert Part.rib.__name__ == 'rib'

    def test_duplicate_kind_is_refused(self):
        discover_features()
        with pytest.raises(ValueError, match='already registered'):
            register_feature(FeatureSpec(kind='rib'))

        synthetic = '__test_dup_plugin__'
        try:
            register_feature(FeatureSpec(kind=synthetic))
            with pytest.raises(ValueError, match='already registered'):
                register_feature(FeatureSpec(kind=synthetic))
        finally:
            unregister_feature(synthetic)

    def test_invalid_spec_and_hook_paths_are_refused(self):
        with pytest.raises(TypeError):
            register_feature('not_a_spec')  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            register_feature(FeatureSpec(kind=''))
        with pytest.raises(ValueError):
            resolve_hook('no_colon_here')
        with pytest.raises(ValueError):
            resolve_hook('kenforma.features.registry:')
        with pytest.raises(TypeError):
            resolve_hook('kenforma.features.registry:_DISCOVERED')

    def test_decorator_usage_and_dynamic_propagation(self):
        synthetic = '__test_dyn_plugin__'
        seen = []

        def _prop(reg, node, part):
            seen.append(node.name)

        try:
            @register_feature(FeatureSpec(
                kind=synthetic,
                propagate=_prop,
                format_spec_shipped=False,
            ))
            def _builder(self, name='Dyn1'):
                return self._register_feature(
                    FeatureNode(name=name, kind=synthetic, params={}))

            spec = get_feature(synthetic)
            assert spec is not None
            assert spec.part_builder is _builder
            assert synthetic in registered_kinds()

            part = Part(name='dyn_part', units=UnitSystem('mm', 'degree'))
            part._features.append(
                FeatureNode(name='Dyn1', kind=synthetic, params={}))
            propagate_all(part)
            assert seen == ['Dyn1']
        finally:
            unregister_feature(synthetic)

    def test_fresh_subprocess_has_zero_occ_qt_opengl_imports(self):
        script = (
            'import sys\n'
            'import kenforma.features\n'
            'import kenforma.part\n'
            'import kenforma.geometry.format_spec as fs\n'
            'import kenforma.geometry._propagation as prop\n'
            'assert hasattr(kenforma.part.Part, "rib")\n'
            'assert "rib" in kenforma.part._PUBLIC_PART_METHODS\n'
            'assert "rib" in fs.SHIPPED_FEATURE_KINDS\n'
            'assert "rib" in prop.registered_kinds()\n'
            'forbidden = [m for m in sys.modules '
            'if m == "OCC" or m.startswith("OCC.") '
            'or m == "PyQt6" or m.startswith("PyQt6.") '
            'or m == "OpenGL" or m.startswith("OpenGL.")]\n'
            'assert not forbidden, f"Unexpected heavy imports: {forbidden}"\n'
            'print("PROBE OK")\n'
        )
        env = dict(os.environ)
        env['PYTHONPATH'] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        assert 'PROBE OK' in proc.stdout


class TestRibPluginPlainRoundTrip:
    """Plain-tier end-to-end check for the migrated rib plugin."""

    def test_rib_builds_propagates_and_emits_glsl(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = _l_bracket_with_rib()
        node = part.get_feature('Gusset')
        assert node is not None
        assert node.kind == 'rib'

        face_ids = {f.identifier for f in part.named_faces()}
        assert {'Gusset.top', 'Gusset.bottom', 'Gusset.side_0'} <= face_ids

        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert isinstance(glsl, str) and len(glsl) > 0
        assert not [u for u in compiler.last_undrawn if u[0] == 'Gusset']


@pytest.mark.occ
class TestRibPluginOccRoundTrip:
    """OCC-tier end-to-end check for the lazy ``occ_eval`` rib hook."""

    def test_rib_evaluates_valid_solid_via_plugin_hook(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export.step import FeatureEvaluator

        part = _l_bracket_with_rib()
        ev = FeatureEvaluator(part)
        solid, _ = ev.evaluate(use_cache=False)
        assert solid is not None
        assert not ev.warnings
        assert BRepCheck_Analyzer(solid).IsValid()

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # Base (40*40*8 = 12800) + Wall above base (8*40*32 = 10240) + Gusset (72*4 = 288)
        assert props.Mass() == pytest.approx(23328.0, rel=1e-3)
