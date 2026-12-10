"""
tests/test_mirror_builds.py
===========================
A mirror builds a second body, names its faces, and exports.

This replaces ``test_mirror_names_nothing_it_cannot_build.py``. That
file pinned the honest answer while nothing evaluated a mirror: same
solid, same names, with and without the feature. The evaluator now
reflects the seed through a principal plane, ``mirror`` has left
``UNBUILT_FEATURE_KINDS``, and ``propagate_mirror``'s clone loop is
live. The assertions invert for the same reason they inverted the
other way in #374 — naming and building have to agree, and a
hardcoded zero would have kept passing under a real implementation.

What is in this slice
---------------------
* A feature (extrude / revolve / sweep, or a flattened pattern of
  one) mirrored about ``XY`` / ``XZ`` / ``YZ``, including an
  ``offset_plane`` of those.
* Faces named ``<Mir>.<source>…``, including the seed of a mirrored
  pattern.
* The GLSL compiler emits a reflected extrude so the viewport and
  the STEP solid agree on the common case.

What is not
-----------
* A face used as a plane — refused by name, not guessed.
* The four booleans. Decision 9 (booleans export with a warning)
  is untouched; those kinds stay in ``UNBUILT_FEATURE_KINDS``.
  ``loft`` and ``shell`` now build (``tests/test_loft_builds.py``,
  ``tests/test_shell_builds.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry._propagation import (
    UNBUILT_FEATURE_KINDS,
    mirror_plane_spec,
    reflect_point,
    reflect_vector,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

REPO_ROOT = Path(__file__).resolve().parent.parent


def plate(*, mirrored: bool) -> Part:
    """A plate with a boss on it, optionally mirrored about YZ.

    The boss sits away from the mirror plane on purpose: a mirror of a
    body straddling YZ could plausibly return the same solid, and then
    "the solid changed" would be a fact about the fixture rather than
    about the mirror. At x = 1..2 in, a real mirror puts a second boss
    at x = -2..-1 in and the volume moves.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='mirror_probe', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * inch, 0 * inch), (6 * inch, 0 * inch),
                     (6 * inch, 4 * inch), (0 * inch, 4 * inch)])
        return sk

    part.extrude(outline, depth=0.5 * inch, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=0.5 * inch)

    @part.sketch(top, name='boss_sk')
    def boss_sk(sk):
        sk.polyline([(1 * inch, 1 * inch), (2 * inch, 1 * inch),
                     (2 * inch, 2 * inch), (1 * inch, 2 * inch)])
        return sk

    boss = part.extrude(boss_sk, depth=0.5 * inch, name='Boss')
    if mirrored:
        part.mirror(boss, plane=part.YZ_plane, name='Mir')
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


# ── The set is one definition, read by both sides ────────────────────────────


class TestTheUnbuiltKindsAreOneDefinition:
    """The fourth of these, after `linear_pattern_extent`,
    `circular_pattern_skips` and `circular_pattern_step`."""

    def test_mirror_is_not_in_it(self):
        assert 'mirror' not in UNBUILT_FEATURE_KINDS

    def test_smooth_union_stays_in_it(self):
        """Union / difference / intersection now build. Shipping a
        mirror must not drop ``smooth_union`` as a side-effect."""
        assert {'smooth_union'} <= UNBUILT_FEATURE_KINDS
        assert not ({'union', 'difference', 'intersection'}
                    & UNBUILT_FEATURE_KINDS)

    def test_the_evaluator_tests_the_same_set(self):
        """The grep, and it is the point of the change.

        `_apply_feature`'s stub branch used to carry its own tuple
        literal. If somebody puts one back, the propagator and the
        evaluator can disagree again about what gets built.
        """
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'UNBUILT_FEATURE_KINDS' in source
        assert "'mirror', 'shell', 'loft'" not in source

    def test_every_kind_in_it_is_one_the_evaluator_skips(self):
        """Each entry has to reach the refuse-or-warn branch. A kind
        handled earlier in `_apply_feature` would never get there, and
        listing it here would silence naming for a feature that does
        build — the mirror image of the defect."""
        handled_earlier = {
            'extrude', 'cut_extrude', 'revolve', 'sweep',
            'pattern_linear', 'pattern_circular', 'mirror',
            'fillet', 'chamfer', 'loft', 'shell', 'draft', 'rib',
            'thicken', 'offset_face', 'delete_face',
        }
        assert not (UNBUILT_FEATURE_KINDS & handled_earlier)


# ── Plane helpers ────────────────────────────────────────────────────────────


class TestMirrorPlaneSpec:
    def test_structured_keys_win(self):
        assert mirror_plane_spec({
            'plane_kind': 'YZ', 'plane_offset_si': 0.01,
            'plane': 'something else',
        }) == ('YZ', 0.01)

    def test_legacy_string_still_parses(self):
        assert mirror_plane_spec({'plane': "ReferencePlane('YZ_plane', YZ)"}
                                 ) == ('YZ', 0.0)

    def test_yz_is_not_read_as_xy(self):
        kind, _ = mirror_plane_spec({'plane': 'YZ_plane'})
        assert kind == 'YZ'

    def test_a_face_as_plane_is_refused(self):
        with pytest.raises(ValueError):
            mirror_plane_spec({'plane': "FeatureNode('Boss.top')"})

    def test_reflect_point_yz(self):
        assert reflect_point((2.0, 1.0, 0.5), 'YZ', 0.0) == (-2.0, 1.0, 0.5)

    def test_reflect_point_offset(self):
        assert reflect_point((3.0, 0.0, 0.0), 'YZ', 1.0) == (-1.0, 0.0, 0.0)

    def test_reflect_vector_flips_the_normal(self):
        assert reflect_vector((1.0, 0.0, 0.0), 'YZ') == (-1.0, 0.0, 0.0)


# ── Naming, no OpenCASCADE ───────────────────────────────────────────────────


class TestAMirrorNamesItsCopy:

    def test_the_mirrored_faces_are_namespaced(self):
        got = [n for n in names(plate(mirrored=True)) if n.startswith('Mir.')]
        assert 'Mir.Boss.top' in got
        assert 'Mir.Boss.bottom' in got
        assert any(n.startswith('Mir.Boss.side_') for n in got)

    def test_the_source_feature_s_faces_still_resolve(self):
        part = plate(mirrored=True)
        assert part.named_face('Boss.top').identifier == 'Boss.top'
        assert part.named_face('Mir.Boss.top').identifier == 'Mir.Boss.top'

    def test_the_feature_is_in_the_tree(self):
        part = plate(mirrored=True)
        node = part._feature_index['Mir']
        assert node.kind == 'mirror'
        assert node.params['feature'] == 'Boss'
        assert node.params['plane_kind'] == 'YZ'

    def test_an_ordinary_typo_still_gets_the_plain_message(self):
        with pytest.raises(KeyError) as caught:
            plate(mirrored=True).named_face('Boss.tpo')
        assert str(caught.value) == "'Boss.tpo'"

    def test_a_boolean_still_says_why_it_does_not_resolve(self):
        """Unbuilt kinds other than mirror keep the honest miss."""
        part = plate(mirrored=False)
        a = part._feature_index['Plate']
        b = part._feature_index['Boss']
        part.smooth_union(a, b, blend_radius=0.1 * inch, name='Join')
        with pytest.raises(KeyError) as caught:
            part.named_face('Join.anything')
        message = str(caught.value)
        assert 'smooth_union' in message
        assert 'does not build' in message


# ── Drawings binder ──────────────────────────────────────────────────────────


class TestExpectedAttrsReflect:

    def test_the_mirrored_cap_is_the_source_reflected(self):
        from kenforma.drawing.binding.expected import expected_attrs

        part = plate(mirrored=True)
        src = expected_attrs(part.named_face('Boss.top'), part)
        mir = expected_attrs(part.named_face('Mir.Boss.top'), part)
        assert src.get('kind') == 'plane'
        assert mir.get('kind') == 'plane'
        assert mir['point'] == reflect_point(src['point'], 'YZ', 0.0)
        assert mir['normal'] == reflect_vector(src['normal'], 'YZ')


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheNamesMatchTheSolid:
    """The assertion that cannot drift.

    A hardcoded volume would go on passing if the evaluator stopped
    reflecting. What is pinned is that the registry and the B-rep
    agree a second boss exists — measured on both, not assumed on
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
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        return props.Mass(), seen.Size()

    def test_the_mirror_exports(self):
        solid, warnings = self._solid(plate(mirrored=True))
        volume, faces = self._measure(solid)
        assert volume == pytest.approx(213031.832, rel=1e-6)
        # 11 faces on the fused plate+boss, plus 6 on the free mirrored
        # boss. See test_one_name_per_body_on_the_solid.
        assert faces == 17
        assert not any('mirror' in w.lower() for w in warnings)

    def test_the_same_part_without_the_mirror_is_smaller(self):
        plain = self._measure(self._solid(plate(mirrored=False))[0])
        mirrored = self._measure(self._solid(plate(mirrored=True))[0])
        assert plain[0] == pytest.approx(204838.3, rel=1e-5)
        assert mirrored[0] > plain[0]
        assert mirrored[1] > plain[1]

    def test_one_name_per_body_on_the_solid(self):
        """The count assertion, in the shape the pattern files use.

        The plate contributes six names and the boss six; the mirror
        clones the boss's six. The un-mirrored part is 12 names
        against 11 faces: the boss underside fuses into the plate
        top. The mirrored boss does not. The plate spans x = 0..6 in
        and the copy lands at x = -2..-1 in, clear of the plate, which
        is why the volume grows by exactly one boss
        (213031.832 - 204838.3 = 8193.532 mm^3 = 1 x 1 x 0.5 in^3) and
        the result is two solids. OCC keeps all six faces of that free
        boss, underside included. 18 names, 17 faces. Counting 16
        assumed a second fusion the fixture's placement makes
        impossible; measured on pythonocc-core 7.9.0, including at
        cac90354, the commit that first built the mirror.
        """
        part = plate(mirrored=True)
        _volume, built = self._measure(self._solid(part)[0])
        assert (len(names(part)), built) == (18, 17)

    def test_a_face_used_as_a_plane_is_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = plate(mirrored=False)
        boss = part._feature_index['Boss']
        part.mirror(boss, plane=boss, name='BadPlane')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert "'BadPlane'" in str(caught.value)

    def test_no_shipped_example_calls_mirror(self):
        """Why this was latent, still pinned. An example that starts
        mirroring is now a real solid, and this file is what tells
        whoever added it to check the names against the B-rep."""
        hits = [p.name for p in
                list((REPO_ROOT / 'examples').glob('*.kenforma'))
                + [p for p in (REPO_ROOT / 'drawings').glob('*.kendraw')
                   if not p.name.startswith('.')]
                if '.mirror(' in p.read_text(encoding='utf-8')]
        assert hits == [], (
            f'{hits} call .mirror( — check names against the solid '
            f'in this file before shipping')
