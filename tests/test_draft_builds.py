"""
tests/test_draft_builds.py
==========================
A draft tilts named faces, keeps their names, and exports.

``draft`` is a new built kind — it was never in
``UNBUILT_FEATURE_KINDS``. The evaluator runs
``BRepOffsetAPI_DraftAngle`` on the stored face identifiers; the
propagator creates no names (host faces survive); the GLSL compiler
intersects each predicted planar half-space so a box's sides taper
in the viewport.

What is in this slice
---------------------
* ``Part.draft(faces, angle, direction=…, neutral=…)`` on the
  current solid. Identifiers stored, resolved late.
* Host names stay (``Boss.side_0`` is still ``Boss.side_0``).
* Viewport tilts planar faces it can predict.

What is not
-----------
* Loft / sweep / DualBrep / CADFS.
* Decision 9 boolean-build / warn-and-write changes.
* A cylinder lateral in the viewport — STEP still drafts it.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler

REPO_ROOT = Path(__file__).resolve().parent.parent

#: 10 mm cube, 5° on all four sides, pull +Z, hinge at z=0.
#: Top shrinks by 2 * 10 * tan(5°) → frustum
#: V = h/3 * (A1 + A2 + sqrt(A1*A2)).
_BOX_MM = 10.0
_ANGLE_DEG = 5.0
_TOP_MM = _BOX_MM - 2.0 * _BOX_MM * math.tan(math.radians(_ANGLE_DEG))
_DRAFTED_MM3 = (
    _BOX_MM / 3.0 * (
        _BOX_MM ** 2 + _TOP_MM ** 2 + _BOX_MM * _TOP_MM
    )
)


def box(*, drafted: bool) -> Part:
    """A 10 mm cube on XY, optionally drafted on all four sides."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='draft_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if drafted:
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            _ANGLE_DEG * degree,
            direction='+Z',
            neutral='Boss.bottom',
            name='Taper',
        )
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:

    def test_draft_is_not_in_it(self):
        assert 'draft' not in UNBUILT_FEATURE_KINDS

    def test_shell_stays_out_of_it(self):
        """Shipping a draft must not put shell back."""
        assert 'shell' not in UNBUILT_FEATURE_KINDS

    def test_smooth_union_stays_in_it(self):
        """Union / difference / intersection now build."""
        assert {'smooth_union'} <= UNBUILT_FEATURE_KINDS
        assert not ({'union', 'difference', 'intersection'}
                    & UNBUILT_FEATURE_KINDS)

    def test_the_evaluator_handles_draft_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('draft').occ_eval == 'kenforma.features.draft:eval_draft'
        assert 'def _draft(' in source
        assert 'BRepOffsetAPI_DraftAngle' in source

    def test_every_kind_in_it_is_one_the_evaluator_skips(self):
        handled_earlier = {
            'extrude', 'cut_extrude', 'revolve', 'sweep',
            'pattern_linear', 'pattern_circular', 'mirror',
            'fillet', 'chamfer', 'loft', 'shell', 'draft', 'rib',
            'thicken', 'offset_face', 'delete_face',
        }
        assert not (UNBUILT_FEATURE_KINDS & handled_earlier)


# ── API, no OpenCASCADE ──────────────────────────────────────────────────────


class TestPartDraft:

    def test_it_registers_the_feature(self):
        part = box(drafted=True)
        node = part._feature_index['Taper']
        assert node.kind == 'draft'
        assert node.params['faces'] == [
            'Boss.side_0', 'Boss.side_1', 'Boss.side_2', 'Boss.side_3',
        ]
        assert node.params['angle_si'] == pytest.approx(
            math.radians(_ANGLE_DEG), rel=1e-9)
        assert node.params['direction'] == '+Z'
        assert node.params['neutral'] == 'Boss.bottom'

    def test_a_bare_float_is_refused(self):
        part = box(drafted=False)
        with pytest.raises(TypeError, match='Quantity'):
            part.draft('Boss.side_0', 5.0, name='Nope')

    def test_a_zero_angle_is_refused(self):
        part = box(drafted=False)
        with pytest.raises(ValueError, match='non-zero'):
            part.draft('Boss.side_0', 0 * degree, name='Nope')

    def test_a_right_angle_is_refused(self):
        part = box(drafted=False)
        with pytest.raises(ValueError, match='90'):
            part.draft('Boss.side_0', 90 * degree, name='Nope')

    def test_an_unknown_face_raises_now(self):
        part = box(drafted=False)
        with pytest.raises(KeyError):
            part.draft('NoSuch.side_0', 5 * degree, name='Nope')

    def test_an_unknown_direction_is_refused(self):
        part = box(drafted=False)
        with pytest.raises(ValueError, match='direction'):
            part.draft('Boss.side_0', 5 * degree, direction='up', name='Nope')

    def test_a_single_face_is_stored_as_a_list(self):
        part = box(drafted=False)
        node = part.draft('Boss.side_0', 2 * degree, name='One')
        assert node.params['faces'] == ['Boss.side_0']

    def test_identifiers_are_deduplicated(self):
        part = box(drafted=False)
        node = part.draft(
            ['Boss.side_0', 'Boss.side_0'], 2 * degree, name='Dup')
        assert node.params['faces'] == ['Boss.side_0']

    def test_a_named_face_handle_works(self):
        part = box(drafted=False)
        node = part.draft(
            part.named_face('Boss.side_1'), 2 * degree, name='Handle')
        assert node.params['faces'] == ['Boss.side_1']

    def test_a_reference_plane_neutral_is_stored(self):
        part = box(drafted=False)
        node = part.draft(
            'Boss.side_0', 2 * degree,
            neutral=part.XY_plane, name='Plane')
        assert node.params['neutral_kind'] == 'XY'
        assert node.params['neutral_offset_si'] == pytest.approx(0.0)


# ── Naming, no OpenCASCADE ───────────────────────────────────────────────────


class TestADraftKeepsHostNames:

    def test_the_host_faces_survive(self):
        got = names(box(drafted=True))
        assert 'Boss.top' in got
        assert 'Boss.bottom' in got
        for i in range(4):
            assert f'Boss.side_{i}' in got

    def test_the_draft_invents_no_new_name(self):
        solid = set(names(box(drafted=False)))
        drafted = set(names(box(drafted=True)))
        assert drafted == solid

    def test_the_host_names_still_resolve(self):
        part = box(drafted=True)
        assert part.named_face('Boss.side_0').identifier == 'Boss.side_0'
        assert part.named_face('Boss.top').identifier == 'Boss.top'


# ── Viewport ─────────────────────────────────────────────────────────────────


class TestTheViewportDrawsTheTaper:

    def test_a_box_draft_changes_the_emitted_scene(self):
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(box(drafted=False))
        emitted = compiler.compile(box(drafted=True))
        assert emitted != baseline
        assert 'sdf_intersect' in emitted

    def test_the_field_cuts_the_free_end_and_keeps_the_hinge(self):
        """Mid-height centre stays inside; a point under the original
        +X face at the top is outside the taper."""
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        field = compile_part_field(box(drafted=True))
        centre = field(np.array([[0.005, 0.005, 0.005]]))
        hinge = field(np.array([[0.0095, 0.005, 0.0005]]))
        cut = field(np.array([[0.0095, 0.005, 0.0095]]))
        outside = field(np.array([[0.05, 0.05, 0.05]]))
        assert centre[0] < 0.0
        assert hinge[0] < 0.0
        assert cut[0] > 0.0
        assert outside[0] > 0.0

    def test_a_box_without_a_draft_stays_prismatic(self):
        from kenforma.gpu.glsl_eval import compile_part_field
        import numpy as np

        emitted = GlslSdfCompiler().compile(box(drafted=False))
        assert 'sdf_intersect' not in emitted
        field = compile_part_field(box(drafted=False))
        near_top_wall = field(np.array([[0.0095, 0.005, 0.0095]]))
        assert near_top_wall[0] < 0.0

    def test_a_draft_with_no_body_does_not_invent_one(self):
        empty = Part(units=UnitSystem(length=mm, angle=degree),
                     name='empty_draft', material=Material.aluminum())
        # No features: File → New's empty field, not a solid.
        baseline = GlslSdfCompiler().compile(empty)
        assert 'float d1 = 1e9;' in baseline
        # No faces to name — authoring refuses an unknown face.
        # A raw node still must not grow a taper the B-rep will not
        # have. The node is a feature that emitted no SDF, so the
        # skipped-seed placeholder stays; that is not a drafted body.
        from kenforma.part import FeatureNode
        empty._register_feature(FeatureNode(
            name='Taper', kind='draft',
            params={'faces': ['Ghost.side_0'],
                    'angle_si': math.radians(5.0),
                    'direction': '+Z'},
        ))
        emitted = GlslSdfCompiler().compile(empty)
        assert 'sdf_intersect' not in emitted
        assert 'sdf_box' in emitted
        assert emitted != baseline

    def test_draft_is_listed_as_emitted(self):
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        emit = after.split('Feature kinds this compiler skips', 1)[0]
        assert 'draft' in emit


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheDraftMatchesTheSolid:
    """The assertion that cannot drift.

    A hardcoded volume would go on passing if the evaluator stopped
    tapering. What is pinned is that the registry and the B-rep
    agree a drafted box exists — measured on both, not assumed on
    either.
    """

    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        return evaluator.evaluate()[1][0], evaluator.warnings

    def _measure(self, solid):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)

        def count(kind):
            seen, walk = TopTools_IndexedMapOfShape(), \
                TopExp_Explorer(solid, kind)
            while walk.More():
                seen.Add(walk.Current())
                walk.Next()
            return seen.Size()

        return props.Mass(), count(TopAbs_FACE), count(TopAbs_SOLID)

    def test_the_draft_exports(self):
        solid, warnings = self._solid(box(drafted=True))
        volume, faces, solids = self._measure(solid)
        assert volume == pytest.approx(_DRAFTED_MM3, rel=1e-3)
        assert volume < 1000.0
        assert faces == 6
        assert solids == 1
        assert not any('draft' in w.lower() for w in warnings)

    def test_the_box_alone_is_prismatic(self):
        solid, warnings = self._solid(box(drafted=False))
        volume, faces, solids = self._measure(solid)
        assert volume == pytest.approx(1000.0, rel=1e-6)
        assert faces == 6
        assert solids == 1
        assert warnings == []

    def test_the_host_names_survive_on_the_solid(self):
        part = box(drafted=True)
        _volume, faces, _solids = self._measure(self._solid(part)[0])
        got = names(part)
        assert 'Boss.side_0' in got
        assert 'Boss.top' in got
        assert faces == 6

    def test_a_draft_with_no_solid_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.part import FeatureNode

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='empty_draft', material=Material.aluminum())
        part._register_feature(FeatureNode(
            name='Taper', kind='draft',
            params={'faces': ['Ghost.side_0'],
                    'angle_si': math.radians(5.0),
                    'direction': '+Z'},
        ))
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert "'Taper'" in str(caught.value)
        assert 'solid' in str(caught.value)

    def test_export_writes_the_file(self, tmp_path):
        from kenforma.export.step import export_step

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        path = tmp_path / 'drafted.step'
        result = export_step(box(drafted=True), path)
        assert result.success, result.errors
        assert path.exists() and path.stat().st_size > 0
        assert not any('draft' in w.lower() for w in result.warnings)
        text = path.read_text(encoding='utf-8', errors='replace')
        assert 'MANIFOLD_SOLID_BREP' in text or 'CLOSED_SHELL' in text
