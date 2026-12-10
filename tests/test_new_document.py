"""
tests/test_new_document.py
==========================
File → New contract, without Qt.

A blank part has the origin, the three datum planes, and the
default template (millimetres, degrees, ``Material.default()``).
Compiling that part is an empty distance field. A simple extrude
still compiles to a solid.
"""

from pathlib import Path

import numpy as np

from kenforma.gpu.glsl_eval import compile_field
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.new_document import (
    BLANK_PART_SOURCE,
    DATUM_PLANE_KEYS,
    EMPTY_FIELD_DISTANCE,
    EMPTY_FIELD_GLSL,
    NEW_PART_NAME,
    PLACEHOLDER_SOLID,
    VIEWPORT_GROUND_GRID_M,
    blank_part,
    blank_part_source,
    is_blank_part_source,
    part_is_featureless,
    part_paints_a_solid,
    scene_distance_at,
    scene_glsl_for_part,
    scene_is_empty_field,
    template_units_match,
)
from kenforma.units import UnitSystem, mm

REPO = Path(__file__).resolve().parents[1]


def _extrude():
    """A 20 × 10 × 5 mm pad. Not the 100 mm placeholder."""
    part = Part(
        name='pad',
        units=UnitSystem('mm', 'degree'),
        material=Material.default(),
    )

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (0.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Pad')
    return part


class TestTheDefaultTemplate:

    def test_blank_part_has_origin_and_three_planes(self):
        part = blank_part()
        assert part.name == NEW_PART_NAME
        assert part.origin == (0.0, 0.0, 0.0)
        assert part.n_features == 0
        assert part_is_featureless(part)
        for key in DATUM_PLANE_KEYS:
            plane = getattr(part, key)
            assert plane is not None
            assert plane.name == key

    def test_blank_part_uses_the_default_template_values(self):
        part = blank_part()
        assert template_units_match(part)
        assert part.material.name == Material.default().name
        assert is_blank_part_source(BLANK_PART_SOURCE)
        assert 'part.extrude' not in BLANK_PART_SOURCE
        named = blank_part_source('cover')
        assert "name     = 'cover'" in named
        assert '# Classification: UNCONTROLLED' in named
        assert is_blank_part_source(BLANK_PART_SOURCE)

    def test_the_ground_grid_is_the_shader_pitch_in_millimetres(self):
        """No per-document grid. The viewport pitch is 0.02 m = 20 mm,
        which is the template length unit."""
        shader = (REPO / 'kenforma' / 'ui' / 'gl' / 'shaders.py').read_text(
            encoding='utf-8')
        assert 'fract(gp.xz / 0.02)' in shader
        assert VIEWPORT_GROUND_GRID_M == 0.02
        twenty_mm = float((20.0 * mm).to('meter').magnitude)
        assert abs(VIEWPORT_GROUND_GRID_M - twenty_mm) < 1e-12

    def test_the_runner_accepts_the_source(self):
        result = KenformaRunner().run_source(BLANK_PART_SOURCE)
        assert result.success, result.errors
        part = result.part
        assert part is not None
        assert part.name == NEW_PART_NAME
        assert part.n_features == 0
        assert part.origin == (0.0, 0.0, 0.0)
        assert template_units_match(part)
        assert part.material.name == Material.default().name
        for key in DATUM_PLANE_KEYS:
            assert getattr(part, key).name == key


class TestEmptyPartDoesNotCompileACube:

    def test_a_featureless_part_is_empty_distance(self):
        glsl = GlslSdfCompiler().compile(blank_part())
        assert PLACEHOLDER_SOLID not in glsl
        assert 'sdf_box' not in glsl
        assert scene_is_empty_field(glsl)
        distance = scene_distance_at(glsl, (0.0, 0.0, 0.0))
        assert distance >= EMPTY_FIELD_DISTANCE * 0.5
        assert distance > 0.0

    def test_a_simple_extrude_still_compiles(self):
        part = _extrude()
        assert not part_is_featureless(part)
        glsl = GlslSdfCompiler().compile(part)
        assert PLACEHOLDER_SOLID not in glsl
        assert 'sdf_' in glsl
        field = compile_field(glsl)
        # Inside the 20 × 10 × 5 mm pad, and a point a metre away.
        samples = field(np.array([
            [0.010, 0.005, 0.002],
            [1.0, 1.0, 1.0],
        ]))
        assert float(samples[0]) < 0.0
        assert float(samples[1]) > 0.0


class TestFeaturelessChecksAgree:
    """The compiler reads ``part.features``. New reads ``n_features``.

    ``Part.n_features`` is ``len(part.features)``. These two checks
    have to say the same thing or File → New and the shader diverge.
    """

    def test_a_blank_document_is_featureless_for_both(self):
        part = blank_part()
        assert part.n_features == len(part.features) == 0
        assert not part.features
        assert part_is_featureless(part)
        assert not part_paints_a_solid(part)

    def test_one_feature_is_not_featureless_for_both(self):
        part = blank_part()

        @part.sketch(part.XY_plane, name='mark')
        def mark(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (1.0 * mm, 0.0 * mm),
                (1.0 * mm, 1.0 * mm),
            ])
            return sk

        mark()
        assert part.n_features == len(part.features) == 1
        assert part.features
        assert not part_is_featureless(part)
        assert part_paints_a_solid(part)


class TestFeaturelessNewIsAnEmptyField:
    """N1 — read the SDF. FakeGL.cleared is not this pin."""

    def test_the_uploaded_scene_is_infinite_distance(self):
        part = blank_part()
        assert not part_paints_a_solid(part)
        glsl = scene_glsl_for_part(part)
        assert PLACEHOLDER_SOLID not in glsl
        assert scene_is_empty_field(glsl)
        d = scene_distance_at(glsl, (0.0, 0.0, 0.0))
        assert d >= EMPTY_FIELD_DISTANCE * 0.5
        # A 100 mm box is inside (negative) at the origin.
        assert d > 0.0

    def test_the_compiler_no_longer_emits_the_placeholder_box(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        glsl = GlslSdfCompiler().compile(blank_part())
        assert PLACEHOLDER_SOLID not in glsl
        assert scene_is_empty_field(glsl)
        assert scene_distance_at(glsl) >= EMPTY_FIELD_DISTANCE * 0.5

    def test_a_placeholder_box_is_not_an_empty_field(self):
        box = (
            'float sdf_scene(vec3 p) {\n'
            '    float d1 = sdf_box(p, vec3(0.05, 0.05, 0.05));\n'
            '    return d1;\n'
            '}\n'
        )
        assert PLACEHOLDER_SOLID in box
        assert not scene_is_empty_field(box)
        assert scene_distance_at(box) < 0.0

    def test_empty_field_glsl_evaluates(self):
        assert scene_is_empty_field(EMPTY_FIELD_GLSL)
        assert scene_distance_at(EMPTY_FIELD_GLSL) >= EMPTY_FIELD_DISTANCE * 0.5

    def test_a_pose_wrapped_empty_field_is_still_empty(self):
        from kenforma.ui.gl.compiler import wrap_sdf_scene_with_part_pose
        wrapped = wrap_sdf_scene_with_part_pose(EMPTY_FIELD_GLSL)
        assert 'uPartPoseInv' in wrapped
        assert 'sdf_scene_unposed' in wrapped
        assert scene_is_empty_field(wrapped)
        assert scene_distance_at(wrapped) >= EMPTY_FIELD_DISTANCE * 0.5

    def test_a_pose_wrapped_solid_is_not_an_empty_field(self):
        from kenforma.ui.gl.compiler import wrap_sdf_scene_with_part_pose
        box = (
            'float sdf_scene(vec3 p) {\n'
            '    float d1 = sdf_box(p, vec3(0.05, 0.05, 0.05));\n'
            '    return d1;\n'
            '}\n'
        )
        wrapped = wrap_sdf_scene_with_part_pose(box)
        assert 'uPartPoseInv' in wrapped
        assert PLACEHOLDER_SOLID in wrapped
        assert not scene_is_empty_field(wrapped)
        assert scene_distance_at(wrapped) < 0.0
