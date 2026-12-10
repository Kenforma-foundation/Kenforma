"""
tests/test_draft_analysis.py
============================
``Part.draft_analysis`` classifies named faces, and the compiler
can emit a read-only colour overlay from that report.

Classification (no OpenCASCADE)
-------------------------------
* An undrafted box on +Z: top is positive, bottom is negative,
  the four walls require draft at 1°.
* The same box with a 5° side draft: those walls are positive
  at 1° and still require draft at 10°.
* Without OCC a curved face is ``unknown`` — never a guessed
  straddle from the analytic type. OCC samples live in
  ``tests/test_draft_analysis_occ.py``.

Overlay (headless)
------------------
A compile with no overlay is byte-identical to the pre-PR
10 mm box scene (sha256 pin). The fragment template is not:
it always declares the stub and the two ``draftTint`` lines.
Stripping those hooks restores the pre-PR template hash.
Arming ``compiler.draft_overlay`` appends
``draft_overlay_albedo`` and the four class colours in
linear light (sRGB authored constants through
``kenforma.color.srgb_to_linear``).
"""

from __future__ import annotations

import hashlib
import math

import pytest

from kenforma.analysis.draft import (
    COLOR_NEGATIVE,
    COLOR_POSITIVE,
    COLOR_REQUIRES_DRAFT,
    COLOR_STRADDLE,
    COLOR_UNKNOWN,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    KIND_REQUIRES_DRAFT,
    KIND_STRADDLE,
    KIND_UNKNOWN,
    OVERLAY_FACE_TOLERANCE_M,
    ZERO_DRAFT_RAD,
    DraftFace,
    DraftReport,
    _occ_available,
    classify_span,
    draft_of_normal,
    overlay_glsl,
    unit_or_none,
)
from kenforma.color import Color, srgb_to_linear
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
from kenforma.units import UnitSystem, deg, degree, mm

# Pre-PR main 6dd7d29a: overlay-off compile of this 10 mm box.
PRE_PR_OVERLAY_OFF_SHA256 = (
    '99a4add583e9ec04945fa294fe7e162cc157a449128a74e08687d24bd3553600'
)

# Pre-PR ``_FRAG_TEMPLATE`` body (68057 chars) at main 6dd7d29a.
PRE_PR_FRAG_TEMPLATE_SHA256 = (
    'b34f10a5d06f82cb5be5a996252940262415e2775182e2bdc799cc53410af6a7'
)

_OVERLAY_STUB = (
    '// Draft-analysis colour overlay. The compiler appends a real\n'
    '// draft_overlay_albedo and #define KF_HAS_DRAFT_OVERLAY when the\n'
    '// overlay is armed. Off, this stub returns a negative sentinel so\n'
    '// shadeHit keeps the part albedo. Always compiled: a function that\n'
    '// sometimes exists is a link error on the scene that was not tested.\n'
    '#ifndef KF_HAS_DRAFT_OVERLAY\n'
    'vec3 draft_overlay_albedo(vec3 p, vec3 n) { return vec3(-1.0); }\n'
    '#endif\n'
    '\n'
)

_OVERLAY_TINT = (
    '    vec3 draftTint = draft_overlay_albedo(p, n);\n'
    '    if (draftTint.x >= 0.0) albedo = draftTint;\n'
)

# l39_260 hover re-apply on a lit feature face set: a later, separate
# change to the same template, stripped so this pin still proves the
# #3661 diff is only the overlay stub and tint.
_HOVER_REAPPLY = (
    '    // Level 3 again, on top of a feature\'s face set (l39_260, UXC\n'
    '    // condition on l39_252): a feature pick lights up to 16 faces at\n'
    '    // selection strength, which buries the hover applied above on every\n'
    '    // one of them. Re-apply it on a lit set face so pre-selection still\n'
    '    // says which face a click would pick. A single picked face keeps the\n'
    '    // order above: its hover reads as the selected face, as it always has.\n'
    '    // Rim-weighted (l39_262, #4274 UXC F1): the selected face\'s own rim\n'
    '    // add (uSelFaceColor * rim * 1.6) saturates the silhouette, so the\n'
    '    // plain mix alone fell to ~0.2 of unselected hover there after\n'
    '    // ACES + gamma. Only the selected instance (GPU L1): a flush face of\n'
    '    // another instance within uHighlightTol of the set is not re-mixed.\n'
    '    if (uHighlightSetCount > 0 && onSelected\n'
    '            && onHoveredFace(p1) && onHighlightedFace(p1)) {\n'
    '        col += uHoverFaceColor * rim * 2.0;\n'
    '        col = mix(col, col * 1.08 + uHoverFaceColor * 0.08, 0.30);\n'
    '    }\n'
    '\n'
)


def _box(*, drafted: bool, angle=5.0) -> Part:
    """A 10 mm cube on XY, optionally drafted on all four sides."""
    part = Part(
        name='draft_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if drafted:
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            angle * degree,
            direction='+Z',
            neutral='Boss.bottom',
            name='Taper',
        )
    return part


def _cylinder() -> Part:
    """A 10 mm-tall, 5 mm-radius cylinder on XY."""
    part = Part(
        name='cyl_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='disk')
    def disk(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), radius=5 * mm, name='rim')
        return sk

    part.extrude(disk, depth=10 * mm, name='Boss')
    return part


class TestUndraftedBox:
    def test_caps_and_walls_at_one_degree(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        assert isinstance(report, DraftReport)
        assert report.pull == pytest.approx((0.0, 0.0, 1.0))
        assert report.angle_rad == pytest.approx(math.radians(1.0))
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE
        for i in range(4):
            assert report.kind_of(f'Boss.side_{i}') == KIND_REQUIRES_DRAFT
        assert {face.identifier for face in report.positive} == {'Boss.top'}
        assert {face.identifier for face in report.negative} == {'Boss.bottom'}
        assert {face.identifier for face in report.requires_draft} == {
            f'Boss.side_{i}' for i in range(4)
        }
        assert report.straddle == ()

    def test_zero_required_angle_accepts_vertical_walls(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull='+Z', angle=0 * deg)
        for i in range(4):
            assert report.kind_of(f'Boss.side_{i}') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE

    def test_axis_handle_is_the_same_pull(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull=part.axis.Z, angle=1 * deg)
        assert report.kind_of('Boss.top') == KIND_POSITIVE


class TestPullDirections:
    def test_minus_z_swaps_the_caps(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull='-Z', angle=1 * deg)
        assert report.pull == pytest.approx((0.0, 0.0, -1.0))
        assert report.kind_of('Boss.top') == KIND_NEGATIVE
        assert report.kind_of('Boss.bottom') == KIND_POSITIVE
        for i in range(4):
            assert report.kind_of(f'Boss.side_{i}') == KIND_REQUIRES_DRAFT

    def test_an_oblique_pull_tilts_the_caps(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull=(1.0, 0.0, 1.0), angle=1 * deg)
        mag = math.sqrt(2.0)
        assert report.pull == pytest.approx((1.0 / mag, 0.0, 1.0 / mag))
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE
        # The +X wall now faces the pull; the -X wall is against it.
        kinds = {f'Boss.side_{i}': report.kind_of(f'Boss.side_{i}') for i in range(4)}
        assert KIND_POSITIVE in kinds.values()
        assert KIND_NEGATIVE in kinds.values()

    def test_a_posed_part_keeps_part_local_pull(self):
        part = _box(drafted=False)
        part.set_pose(0 * mm, 0 * mm, 0 * mm, rx=90 * degree)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        assert report.pull == pytest.approx((0.0, 0.0, 1.0))
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE
        for i in range(4):
            assert report.kind_of(f'Boss.side_{i}') == KIND_REQUIRES_DRAFT


class TestDraftedBox:
    def test_five_degree_walls_pass_a_one_degree_check(self):
        part = _box(drafted=True, angle=5.0)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE
        for i in range(4):
            row = next(f for f in report.faces if f.identifier == f'Boss.side_{i}')
            assert row.kind == KIND_POSITIVE
            assert row.draft_rad == pytest.approx(math.radians(5.0), abs=2e-3)

    def test_five_degree_walls_fail_a_ten_degree_check(self):
        part = _box(drafted=True, angle=5.0)
        report = part.draft_analysis(pull='Z', angle=10 * deg)
        for i in range(4):
            assert report.kind_of(f'Boss.side_{i}') == KIND_REQUIRES_DRAFT


class TestNoGuessedStraddle:
    @pytest.mark.skipif(_occ_available(), reason='OCC samples the cylinder')
    def test_without_occ_a_cylinder_is_unknown(self):
        part = _cylinder()
        report = part.draft_analysis(pull='X', angle=1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_UNKNOWN
        assert report.kind_of('Boss.top') == KIND_REQUIRES_DRAFT
        assert report.kind_of('Boss.bottom') == KIND_REQUIRES_DRAFT
        assert report.unknown
        assert report.straddle == ()

    @pytest.mark.skipif(_occ_available(), reason='OCC samples the cylinder')
    def test_without_occ_a_lateral_along_its_axis_is_unknown(self):
        part = _cylinder()
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_UNKNOWN
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE


class TestNormalsAndZeroBand:
    def test_a_zero_length_normal_is_skipped(self):
        assert unit_or_none((0.0, 0.0, 0.0)) is None
        assert unit_or_none((0, 0, 0)) is None
        assert draft_of_normal((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)) is None
        assert draft_of_normal((1e-18, 0.0, 0.0), (0.0, 0.0, 1.0)) is None

    def test_a_non_unit_normal_is_normalised(self):
        assert draft_of_normal((0.0, 0.0, 2.0), (0.0, 0.0, 1.0)) == pytest.approx(
            math.pi / 2
        )
        assert draft_of_normal((3.0, 0.0, 0.0), (0.0, 0.0, 1.0)) == pytest.approx(0.0)

    def test_vertical_walls_inside_the_zero_band_are_not_undercut(self):
        assert classify_span(-1e-7, 1e-7, 0.0) == KIND_POSITIVE
        assert classify_span(-1e-7, 1e-7, math.radians(1.0)) == KIND_REQUIRES_DRAFT
        assert classify_span(0.0, 0.0, 0.0) == KIND_POSITIVE
        assert classify_span(-math.radians(5.0), -math.radians(5.0), 0.0) == KIND_NEGATIVE
        assert classify_span(-math.radians(5.0), math.radians(5.0), math.radians(1.0)) == (
            KIND_STRADDLE
        )

    def test_zero_draft_band_is_one_microradian(self):
        assert ZERO_DRAFT_RAD == 1e-6


class TestRefusals:
    def test_a_bare_float_is_refused(self):
        part = _box(drafted=False)
        with pytest.raises(TypeError, match='Quantity'):
            part.draft_analysis(pull='Z', angle=1.0)

    def test_a_missing_angle_is_refused(self):
        part = _box(drafted=False)
        with pytest.raises(TypeError, match='angle'):
            part.draft_analysis(pull='Z')

    def test_a_negative_angle_is_refused(self):
        part = _box(drafted=False)
        with pytest.raises(ValueError, match='non-negative'):
            part.draft_analysis(pull='Z', angle=-1 * deg)

    def test_an_unknown_pull_is_refused(self):
        part = _box(drafted=False)
        with pytest.raises(ValueError, match='pull'):
            part.draft_analysis(pull='up', angle=1 * deg)

    def test_it_is_not_a_feature(self):
        part = _box(drafted=False)
        before = part.n_features
        part.draft_analysis(pull='Z', angle=1 * deg)
        assert part.n_features == before
        assert all(node.kind != 'draft_analysis' for node in part.features)


class TestPublicApi:
    def test_package_exports_the_draft_names(self):
        import kenforma.analysis as analysis

        assert analysis.DraftReport is DraftReport
        assert analysis.KIND_STRADDLE == KIND_STRADDLE
        assert analysis.KIND_UNKNOWN == KIND_UNKNOWN
        assert analysis.analyze_draft is not None

    def test_deg_is_degree(self):
        assert (1 * deg).to(degree).magnitude == pytest.approx(1.0)

    def test_class_colours_are_okabe_ito(self):
        assert Color(*COLOR_POSITIVE).to_hex() == '#0072b2'
        assert Color(*COLOR_NEGATIVE).to_hex() == '#d55e00'
        assert Color(*COLOR_REQUIRES_DRAFT).to_hex() == '#f0e442'
        assert Color(*COLOR_STRADDLE).to_hex() == '#cc79a7'
        assert Color(*COLOR_UNKNOWN).to_hex() == '#595959'

    def test_overlay_colors_are_linear(self):
        report = DraftReport(
            pull=(0.0, 0.0, 1.0),
            angle_rad=math.radians(1.0),
            faces=(
                DraftFace('Boss.top', KIND_POSITIVE, n_samples=1,
                          draft_rad=math.pi / 2,
                          draft_min_rad=math.pi / 2,
                          draft_max_rad=math.pi / 2),
                DraftFace('Boss.mystery', KIND_UNKNOWN, n_samples=0),
            ),
        )
        colors = report.overlay_colors()
        assert 'Boss.mystery' not in colors
        assert colors['Boss.top'] == pytest.approx(srgb_to_linear(COLOR_POSITIVE))


class TestHeadlessOverlay:
    def test_off_matches_the_pre_pr_golden(self):
        part = _box(drafted=False)
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(part)
        assert 'KF_HAS_DRAFT_OVERLAY' not in baseline
        assert 'draft_overlay_albedo' not in baseline
        assert compiler.last_draft_overlay is None
        digest = hashlib.sha256(baseline.encode()).hexdigest()
        assert digest == PRE_PR_OVERLAY_OFF_SHA256
        again = GlslSdfCompiler().compile(part)
        assert again == baseline

    def test_fragment_template_diff_restores_the_pre_pr_hash(self):
        assert _OVERLAY_STUB in _FRAG_TEMPLATE
        assert _OVERLAY_TINT in _FRAG_TEMPLATE
        assert _HOVER_REAPPLY in _FRAG_TEMPLATE
        stripped = (
            _FRAG_TEMPLATE.replace(_OVERLAY_STUB, '', 1)
            .replace(_OVERLAY_TINT, '', 1)
            .replace(_HOVER_REAPPLY, '', 1)
        )
        assert hashlib.sha256(stripped.encode()).hexdigest() == (
            PRE_PR_FRAG_TEMPLATE_SHA256
        )
        assert hashlib.sha256(_FRAG_TEMPLATE.encode()).hexdigest() != (
            PRE_PR_FRAG_TEMPLATE_SHA256
        )

    def test_armed_overlay_emits_linear_class_colours(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        compiler = GlslSdfCompiler()
        compiler.draft_overlay = report
        glsl = compiler.compile(part)
        assert compiler.last_draft_overlay is report
        assert '#define KF_HAS_DRAFT_OVERLAY 1' in glsl
        assert 'vec3 draft_overlay_albedo(vec3 p, vec3 n)' in glsl
        assert 'KF_DRAFT_POS' in glsl
        assert 'KF_DRAFT_NEG' in glsl
        assert 'KF_DRAFT_REQ' in glsl
        assert 'KF_DRAFT_STR' in glsl
        assert 'KF_DRAFT_ZERO' in glsl
        assert 'metres (SI scene)' in glsl
        assert f'{OVERLAY_FACE_TOLERANCE_M:.8f}' in glsl
        assert '// Boss.top positive' in glsl
        assert '// Boss.bottom negative' in glsl
        assert '// Boss.side_0 requires-draft' in glsl
        for rgb in (
            COLOR_POSITIVE, COLOR_NEGATIVE, COLOR_REQUIRES_DRAFT, COLOR_STRADDLE,
        ):
            lin = srgb_to_linear(rgb)
            assert f'vec3({lin[0]:.6f}, {lin[1]:.6f}, {lin[2]:.6f})' in glsl
        assert 'float sdf_scene(vec3 p)' in glsl

    def test_overlay_glsl_skips_a_zero_length_normal(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        emitted = overlay_glsl(report, part)
        assert 'if (nlen < 1e-12) return vec3(-1.0);' in emitted
        assert 'vec3 nn = n / nlen;' in emitted

    def test_unknown_faces_get_the_neutral_colour(self):
        part = _cylinder()
        report = DraftReport(
            pull=(0.0, 0.0, 1.0),
            angle_rad=math.radians(1.0),
            faces=(
                DraftFace('Boss.lateral', KIND_UNKNOWN, n_samples=0),
                DraftFace(
                    'Boss.top', KIND_POSITIVE, n_samples=1,
                    draft_rad=math.pi / 2,
                    draft_min_rad=math.pi / 2,
                    draft_max_rad=math.pi / 2,
                ),
            ),
        )
        emitted = overlay_glsl(report, part)
        lin = srgb_to_linear(COLOR_UNKNOWN)
        unk = f'vec3({lin[0]:.6f}, {lin[1]:.6f}, {lin[2]:.6f})'
        assert f'const vec3 KF_DRAFT_UNK = {unk};' in emitted
        assert '// Boss.lateral unknown' in emitted
        assert 'return KF_DRAFT_UNK;' in emitted
        lateral, _, rest = emitted.partition('// Boss.lateral unknown')
        assert 'return KF_DRAFT_UNK;' in rest
        assert 'return KF_DRAFT_POS;' not in rest.split('// Boss.top', 1)[0]
        assert 'float delta = asin(s);' not in emitted
        body = emitted.split('vec3 draft_overlay_albedo', 1)[1]
        assert body.strip().endswith('return KF_DRAFT_UNK;\n}')

    def test_an_unknown_kind_is_refused(self):
        part = _box(drafted=False)
        report = DraftReport(
            pull=(0.0, 0.0, 1.0),
            angle_rad=math.radians(1.0),
            faces=(DraftFace('Boss.top', 'not-a-kind', n_samples=1),),
        )
        with pytest.raises(ValueError, match='unknown draft kind'):
            overlay_glsl(report, part)

    def test_a_consumed_face_rebuilds_as_unknown_grey(self, caplog):
        import logging

        part = _box(drafted=False)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        compiler = GlslSdfCompiler()
        compiler.draft_overlay = report
        compiler.compile(part)

        tool_plane = part.offset_plane(part.XY_plane, offset=5 * mm)
        @part.sketch(tool_plane, name='chop')
        def chop(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
                name='chop_outline',
            )
            return sk

        tool = part.extrude(chop, depth=10 * mm, name='Tool')
        part.difference(part.get_feature('Boss'), tool, name='Cut1')
        assert part._face_registry.get('Boss.top').status.name == 'REMOVED'

        with caplog.at_level(logging.WARNING, logger='kenforma.analysis.draft'):
            glsl = compiler.compile(part)
        assert compiler.last_draft_overlay is report
        assert '// Boss.top unknown (not ACTIVE)' in glsl
        lin = srgb_to_linear(COLOR_UNKNOWN)
        assert f'const vec3 KF_DRAFT_UNK = vec3({lin[0]:.6f}, {lin[1]:.6f}, {lin[2]:.6f});' in glsl
        top_block = glsl.split('// Boss.top unknown (not ACTIVE)', 1)[1]
        next_face = top_block.split('//', 1)[0]
        assert 'return KF_DRAFT_POS;' not in next_face
        assert 'return KF_DRAFT_UNK;' in glsl
        assert "face 'Boss.top' is not ACTIVE" in caplog.text
        assert 'treating it as unknown' in caplog.text

    def test_unknown_non_plane_non_cylinder_is_neutral(self):
        report = DraftReport(
            pull=(0.0, 0.0, 1.0),
            angle_rad=math.radians(1.0),
            faces=(DraftFace('Mystery.blob', KIND_UNKNOWN, n_samples=0),),
        )
        emitted = overlay_glsl(report, part=None)
        lin = srgb_to_linear(COLOR_UNKNOWN)
        assert f'vec3({lin[0]:.6f}, {lin[1]:.6f}, {lin[2]:.6f})' in emitted
        assert '// Mystery.blob unknown' in emitted
        assert 'return KF_DRAFT_UNK;' in emitted
        assert 'float delta = asin(s);' not in emitted
        assert 'return KF_DRAFT_POS;' not in emitted.split(
            'vec3 draft_overlay_albedo', 1
        )[1]
        assert 'return KF_DRAFT_NEG;' not in emitted.split(
            'vec3 draft_overlay_albedo', 1
        )[1]

    def test_straddle_has_its_own_overlay_colour(self):
        part = _cylinder()
        report = DraftReport(
            pull=(1.0, 0.0, 0.0),
            angle_rad=math.radians(1.0),
            faces=(
                DraftFace(
                    'Boss.lateral', KIND_STRADDLE, n_samples=8,
                    draft_min_rad=-math.pi / 2,
                    draft_max_rad=math.pi / 2,
                ),
            ),
        )
        emitted = overlay_glsl(report, part)
        assert 'KF_DRAFT_STR' in emitted
        assert '// Boss.lateral straddle' in emitted
        assert 'return KF_DRAFT_STR;' in emitted
        lin = srgb_to_linear(COLOR_STRADDLE)
        assert f'vec3({lin[0]:.6f}, {lin[1]:.6f}, {lin[2]:.6f})' in emitted
        # A single pixel cannot be straddle; the fallback never returns STR.
        fallback = emitted.split('float delta = asin(s);', 1)[1]
        assert 'KF_DRAFT_STR' not in fallback

    def test_overlay_glsl_helper_matches_the_compiler(self):
        part = _box(drafted=True)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        emitted = overlay_glsl(report, part)
        compiler = GlslSdfCompiler()
        compiler.draft_overlay = report
        glsl = compiler.compile(part)
        assert emitted in glsl

    def test_the_fragment_template_always_has_the_stub(self):
        assert 'draft_overlay_albedo' in _FRAG_TEMPLATE
        assert 'KF_HAS_DRAFT_OVERLAY' in _FRAG_TEMPLATE
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        frag = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE':            'float sdf_scene(vec3 p) { return 0.0; }',
            'SDF_INSTANCE_ID_STUB': '',
            'BRICK_FETCH':          BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT':       face_highlight_glsl(),
            'MATERIAL_FETCH':       material_fetch_glsl(),
        })
        assert 'vec3 draft_overlay_albedo(vec3 p, vec3 n)' in frag
        assert 'draftTint' in frag

    def test_assembly_partdefs_disarm_the_overlay(self):
        import numpy as np
        from types import SimpleNamespace

        part = _box(drafted=False)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        compiler = GlslSdfCompiler()
        compiler.draft_overlay = report
        inst = SimpleNamespace(
            part=part, transform=np.eye(4), _initial_transform=None,
        )
        glsl = compiler.compile_assembly(
            SimpleNamespace(instances=[inst], name='draft_asm'),
        )
        assert compiler.draft_overlay is report
        assert 'KF_HAS_DRAFT_OVERLAY' not in glsl
        single = compiler.compile(part)
        assert '#define KF_HAS_DRAFT_OVERLAY 1' in single

    def test_an_armed_scene_overrides_the_stub(self):
        part = _box(drafted=False)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        compiler = GlslSdfCompiler()
        compiler.draft_overlay = report
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        frag = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE':            compiler.compile(part),
            'SDF_INSTANCE_ID_STUB': '',
            'BRICK_FETCH':          BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT':       face_highlight_glsl(),
            'MATERIAL_FETCH':       material_fetch_glsl(),
        })
        assert frag.count('#define KF_HAS_DRAFT_OVERLAY 1') == 1
        assert 'KF_DRAFT_POS' in frag
        define_at = frag.index('#define KF_HAS_DRAFT_OVERLAY 1')
        stub_at = frag.index('return vec3(-1.0);')
        assert define_at < stub_at
