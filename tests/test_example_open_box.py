"""
tests/test_example_open_box.py
==============================
The shipped Model-pillar example for shell openings and named-edge
fillet — ``examples/open_box.kenforma``.

A 40 mm cube, 3 mm wall, top opened, then two opposite bottom edges
filleted at 2 mm. The two features share the existing feature tree
(``kind='shell'`` / ``kind='fillet'``); this file pins that the
example actually uses both, and that both tiers can read it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry import FaceStatus
from kenforma.runner import KenformaRunner

EXAMPLE = Path(__file__).parent.parent / 'examples' / 'open_box.kenforma'

#: 40 mm cube, 3 mm wall, top open: 40³ − 34²×37 = 21228 mm³
#: before the two bottom-edge fillets.
_OPEN_SHELL_MM3 = (40.0 ** 3) - (34.0 ** 2) * 37.0
_EDGE_MM = 2.0


@pytest.fixture(scope='module')
def part():
    result = KenformaRunner().run(str(EXAMPLE))
    assert result.success, result.errors
    return result.part


class TestTheExampleCarriesBothFeatures:

    def test_it_builds_without_errors(self, part):
        assert part.get_feature('Skin').kind == 'shell'
        assert part.get_feature('Feet').kind == 'fillet'

    def test_the_shell_opens_the_top(self, part):
        node = part.get_feature('Skin')
        assert node.params['openings'] == ['Box.top']
        assert part._face_registry.get('Box.top').status is FaceStatus.REMOVED
        assert part.named_face('Skin.inner').status is FaceStatus.ACTIVE
        assert part.named_face('Skin.outer').status is FaceStatus.ACTIVE

    def test_the_fillet_is_named_edges_not_whole_face(self, part):
        node = part.get_feature('Feet')
        assert node.params['whole_face'] is False
        assert node.params['selectors'] == [
            'Box.bottom.edge_0', 'Box.bottom.edge_2']
        named = [f.identifier for f in part.named_faces()
                 if f.identifier.endswith('.fillet')]
        assert len(named) == 2
        assert all(n.startswith('Box.bottom.side_') for n in named)

    def test_the_evaluator_can_bind_the_opening_this_shell_removed(self, part):
        """The OCC path must not go through ACTIVE-only named_face."""
        from kenforma.export.step import FeatureEvaluator

        node = part.get_feature('Skin')
        named = FeatureEvaluator(part)._shell_opening_face(node, 'Box.top')
        assert named.identifier == 'Box.top'
        assert named.status is FaceStatus.REMOVED

    def test_the_rounding_is_last(self, part):
        from kenforma.build_order import check_build_order

        assert check_build_order(part) == []
        kinds = [n.kind for n in part._features if n.kind != 'sketch']
        assert kinds[-1] == 'fillet'


class TestBothTiersBuildIt:

    def test_the_viewport_emits_an_open_cavity_and_a_rounded_seam(self, part):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        glsl = GlslSdfCompiler().compile(part)
        assert 'sdf_subtract' in glsl
        assert 'sdf_round_intersect' in glsl

    @pytest.mark.occ
    def test_the_brep_is_an_open_tray_with_two_rounds(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        shape, _solids = FeatureEvaluator(part).evaluate()
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)

        def count(kind):
            seen, walk = TopTools_IndexedMapOfShape(), \
                TopExp_Explorer(shape, kind)
            while walk.More():
                seen.Add(walk.Current())
                walk.Next()
            return seen.Size()

        # Open shell is one shell (not a void); two fillets add faces
        # and remove a sliver from the 21228 mm³ tray.
        assert count(TopAbs_SHELL) == 1
        assert count(TopAbs_FACE) >= 10
        assert props.Mass() < _OPEN_SHELL_MM3
        assert props.Mass() > _OPEN_SHELL_MM3 - 200.0
        # Two 40 mm edges lose about (1 - pi/4) r² L each.
        sliver = 2 * 40.0 * (1.0 - 3.14159265 / 4.0) * _EDGE_MM ** 2
        assert props.Mass() == pytest.approx(
            _OPEN_SHELL_MM3 - sliver, rel=0.15)

    @pytest.mark.occ
    def test_the_rounding_reaches_the_step_file(self, part, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs STEP export')
        import re

        from kenforma.export.step import export_step

        path = tmp_path / 'open_box.step'
        result = export_step(part, path)
        assert result.success, result.errors
        text = path.read_text(errors='replace', encoding='utf-8')
        assert len(re.findall(r'=\s*CYLINDRICAL_SURFACE\s*\(', text)) >= 2
