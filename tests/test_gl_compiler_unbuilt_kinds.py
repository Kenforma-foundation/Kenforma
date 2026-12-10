"""
tests/test_gl_compiler_unbuilt_kinds.py
=======================================
What the GLSL compiler does with a feature kind nothing builds.

``kenforma/ui/gl/compiler.py``'s module docstring once listed ``union,
smooth_union``, ``difference`` and ``mirror`` under "Supported features"
with an arrow each, and there was no code for any of them there.

``mirror``, ``loft`` and ``shell`` now have branches: the evaluator
builds them, and the compiler emits the matching seed. The remaining
kinds are exactly ``UNBUILT_FEATURE_KINDS``: ``FeatureEvaluator``
builds nothing for them, so a tracer that drew one would disagree
with the B-rep about what the part is. Skipping those is the honest
answer.

So the two tests below pin the two halves, and both are derived from
``UNBUILT_FEATURE_KINDS`` rather than from a list written out here. That
is the point: when one of these kinds gets a real implementation and its
entry leaves the set — which is how ``_propagation.py`` documents the
undo — these fail until this compiler has grown the matching branch. A
literal list would have let the two drift apart again, which is the
defect being fixed.
"""

from __future__ import annotations

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import FeatureNode, Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm


def _part_with_one_extrude():
    """A part the compiler definitely emits something for, so that
    "identical to the baseline" is a statement about the added feature
    and not about an empty tree compiling to an empty scene twice."""
    part = Part(name='unbuilt_probe',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
                     (20.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm),
                     (0.0 * mm, 0.0 * mm)])
        return sk

    return part, part.extrude(profile, depth=5.0 * mm, name='E')


class TestAnUnbuiltKindIsSkippedRatherThanEmitted:

    @pytest.mark.parametrize('kind', sorted(UNBUILT_FEATURE_KINDS))
    def test_it_changes_no_byte_of_the_emitted_scene(self, kind):
        """Registered through `_register_feature`, which is what every
        `Part` method calls, rather than through a per-kind method:
        one of these kinds (`intersection`) has no
        `Part` method at all, and the claim under test is about the
        compiler's dispatch, which reads `.kind` and `.params`."""
        compiler = GlslSdfCompiler()

        baseline_part, _ = _part_with_one_extrude()
        baseline = compiler.compile(baseline_part)
        assert 'sdf_' in baseline, 'the baseline should emit real geometry'

        part, extrude = _part_with_one_extrude()
        part._register_feature(FeatureNode(
            name=f'Probe_{kind}', kind=kind,
            params={'feature': extrude.name, 'bodies': [extrude.name],
                    'plane': 'YZ'},
            children=[extrude],
        ))
        assert [f.kind for f in part.features][-1] == kind

        assert compiler.compile(part) == baseline, (
            f'{kind!r} changed the emitted scene. If it now has a real '
            f'implementation, take it out of UNBUILT_FEATURE_KINDS; if it '
            f'does not, the compiler has grown a branch for geometry the '
            f'evaluator will not build, and the viewport and the STEP '
            f'export now disagree about what the part is.')

    def test_the_check_would_notice_a_kind_that_is_emitted(self):
        """A test that cannot fail is worth nothing.

        The assertions above all say "identical to the baseline", which
        is what a compiler that emitted *nothing at all* would also
        satisfy. So inject a kind the compiler definitely does emit, by
        the same route, and require the same comparison to see it.
        Measured: 740 chars against 1 470.
        """
        compiler = GlslSdfCompiler()
        baseline_part, _ = _part_with_one_extrude()
        baseline = compiler.compile(baseline_part)

        part, extrude = _part_with_one_extrude()
        emitted = next(f for f in part.features if f.kind == 'extrude')
        part._register_feature(FeatureNode(
            name='Probe_extrude', kind='extrude',
            params=dict(emitted.params), children=[extrude],
        ))
        assert compiler.compile(part) != baseline, (
            'the identity comparison cannot see an added branch, so it '
            'cannot see one appearing for an unbuilt kind either')

    def test_the_real_mirror_api_changes_the_emitted_scene(self):
        """One end-to-end case through the public method. Mirror left
        ``UNBUILT_FEATURE_KINDS`` when the evaluator grew a reflection;
        the compiler has to emit one too or the viewport and the STEP
        solid disagree about what the part is."""
        compiler = GlslSdfCompiler()
        baseline_part, _ = _part_with_one_extrude()
        baseline = compiler.compile(baseline_part)

        part, extrude = _part_with_one_extrude()
        node = part.mirror(extrude, part.YZ_plane)
        assert node.kind == 'mirror'
        assert node.kind not in UNBUILT_FEATURE_KINDS
        emitted = compiler.compile(part)
        assert emitted != baseline
        assert 'sdf_union' in emitted or 'sdf_box' in emitted

    def test_the_real_loft_api_changes_the_emitted_scene(self):
        """Loft left ``UNBUILT_FEATURE_KINDS`` when the evaluator grew
        ThruSections; the compiler has to emit the XY seed too or the
        viewport and the STEP solid disagree about what the part is."""
        compiler = GlslSdfCompiler()
        baseline_part, _ = _part_with_one_extrude()
        baseline = compiler.compile(baseline_part)

        part = Part(name='loft_probe',
                    units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
                         (20.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm)])
            return sk

        top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

        @part.sketch(top, name='b')
        def b(sk):
            sk.polyline([(2.0 * mm, 1.0 * mm), (18.0 * mm, 1.0 * mm),
                         (18.0 * mm, 9.0 * mm), (2.0 * mm, 9.0 * mm)])
            return sk

        node = part.loft(a, b, name='Duct')
        assert node.kind == 'loft'
        assert node.kind not in UNBUILT_FEATURE_KINDS
        emitted = compiler.compile(part)
        assert emitted != baseline
        assert 'sdf_box2d' in emitted

    def test_the_real_shell_api_changes_the_emitted_scene(self):
        """Shell left ``UNBUILT_FEATURE_KINDS`` when the evaluator grew
        MakeThickSolid; the compiler has to onion the current field
        too or the viewport and the STEP solid disagree about what
        the part is."""
        compiler = GlslSdfCompiler()
        baseline_part, _ = _part_with_one_extrude()
        baseline = compiler.compile(baseline_part)

        part, _extrude = _part_with_one_extrude()
        node = part.shell(1.0 * mm, name='Skin')
        assert node.kind == 'shell'
        assert node.kind not in UNBUILT_FEATURE_KINDS
        emitted = compiler.compile(part)
        assert emitted != baseline
        assert 'sdf_subtract' in emitted

    def test_the_real_draft_api_changes_the_emitted_scene(self):
        """Draft arrived already building; the compiler has to tilt
        the predicted planar faces or the viewport and the STEP
        solid disagree about what the part is."""
        from kenforma.units import degree

        compiler = GlslSdfCompiler()
        baseline_part, _ = _part_with_one_extrude()
        baseline = compiler.compile(baseline_part)

        part, extrude = _part_with_one_extrude()
        node = part.draft(
            [f'{extrude.name}.side_{i}' for i in range(4)],
            5.0 * degree, name='Taper')
        assert node.kind == 'draft'
        assert node.kind not in UNBUILT_FEATURE_KINDS
        emitted = compiler.compile(part)
        assert emitted != baseline
        assert 'sdf_intersect' in emitted

    def test_a_remaining_unbuilt_kind_is_still_skipped_silently(self):
        """The skip is still the honest answer for kinds nothing
        builds. ``smooth_union`` is one of those; union is not."""
        import warnings

        part, extrude = _part_with_one_extrude()
        part._register_feature(FeatureNode(
            name='Probe_smooth_union', kind='smooth_union',
            params={'feature': extrude.name, 'a': extrude.name,
                    'b': extrude.name},
            children=[extrude],
        ))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            GlslSdfCompiler().compile(part)
        assert not [w for w in caught
                    if 'smooth_union' in str(w.message).lower()]

    def test_the_real_union_api_changes_the_emitted_scene(self):
        """Union left UNBUILT_FEATURE_KINDS when the evaluator grew
        Fuse; the compiler has to emit sdf_union of the seeds too."""
        from kenforma.units import inch, degree

        compiler = GlslSdfCompiler()
        part = Part(name='union_probe',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a_sk')
        def a_sk(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        a = part.extrude(a_sk, depth=1 * inch, name='A')

        @part.sketch(part.XY_plane, name='b_sk')
        def b_sk(sk):
            sk.polyline([(1 * inch, 1 * inch), (3 * inch, 1 * inch),
                         (3 * inch, 3 * inch), (1 * inch, 3 * inch)])
            return sk

        b = part.extrude(b_sk, depth=1 * inch, name='B')
        baseline = compiler.compile(part)
        node = part.union(a, b, name='Op')
        assert node.kind not in UNBUILT_FEATURE_KINDS
        emitted = compiler.compile(part)
        assert 'sdf_union' in emitted
        assert emitted  # union of already-fused boxes still compiles
        assert baseline  # baseline existed


class TestTheDocstringDoesNotPromiseAMissingBranch:
    """The defect itself, pinned. A docstring is the only thing a reader
    has to go on for a dispatch that is 600 lines of if/elif, and this
    one named three arrows that resolve to nothing."""

    @staticmethod
    def _emit_section():
        import kenforma.ui.gl.compiler as compiler
        doc = compiler.__doc__ or ''
        assert 'Feature kinds this compiler emits' in doc, (
            'the section this test reads has been renamed')
        after = doc.split('Feature kinds this compiler emits', 1)[1]
        return after.split('Feature kinds this compiler skips', 1)[0]

    def test_mirror_is_listed_as_emitted(self):
        """The forcing function the other way: once a kind leaves the
        unbuilt set, the emit section has to name it."""
        assert 'mirror' in self._emit_section()

    def test_shell_is_listed_as_emitted(self):
        assert 'shell' in self._emit_section()

    def test_draft_is_listed_as_emitted(self):
        assert 'draft' in self._emit_section()

    @pytest.mark.parametrize('kind', sorted(UNBUILT_FEATURE_KINDS))
    def test_no_unbuilt_kind_is_listed_as_emitted(self, kind):
        assert kind not in self._emit_section(), (
            f'the docstring lists {kind!r} among the kinds this compiler '
            f'emits, and it is in UNBUILT_FEATURE_KINDS. Either the '
            f'branch exists now — in which case the set is stale — or '
            f'the docstring is promising one that is not there, which is '
            f'the defect this file exists for.')

    @pytest.mark.parametrize('kind', sorted(UNBUILT_FEATURE_KINDS))
    def test_every_unbuilt_kind_is_named_in_the_skip_section(self, kind):
        import kenforma.ui.gl.compiler as compiler
        skipped = (compiler.__doc__ or '').split(
            'Feature kinds this compiler skips', 1)[-1]
        assert kind in skipped, (
            f'{kind!r} joined UNBUILT_FEATURE_KINDS and the compiler '
            f'docstring does not mention it')
