"""
tests/test_step_import_s1_roundtrip.py
=====================================
S1 round-trip — export a shipped native solid, import it as a foreign
body, and refuse to pretend it is still a feature tree.

After #637 (``import_step`` node) and #653 (view-only tessellation +
drawings HLR identity). #653 left this suite out so visibility could
land first. ROADMAP pillar 4 and the competitive matrix both called
the gap out by name.

What is pinned, and why each one is a way this could go wrong without
anything failing:

- **Geometry survives STEP, within OCC/STEP tolerances.** A write then
  a read is not bit-identical B-rep. Volume, bbox, face count and the
  surface-kind histogram must still match. A cylinder that comes back
  as a BSpline would import, measure close, and machine wrong.
- **Hashes do not launder.** The import node's ``content_hash`` is the
  ``sha256:`` of the file bytes — the C1 pin digest — not a copy of
  the native ``part_geometry_hash``. Exporting a native part does not
  rewrite that part's hash. The imported part is a different tree.
- **Names do not launder.** CAF writes ``kenforma/face_name=Boss1.top``
  on the way out. S1 names by surface kind and the versioned
  geometric sort (v2 clustered ranks on new imports; v1 exact
  tuple on unstamped files), never by those labels, never by
  ``TopExp_Explorer`` order. Native role names (``.top``, ``.wall``)
  must not come back as registry identifiers.
- **S1 native-ops edit the import in place.**
  An imported body may be measured, dimensioned and drawn. A fillet,
  chamfer, cut, shell, draft, cut_revolve, or cut_sweep of a named
  imported face is the native-op exception (names survive by surface
  identity; see ``tests/test_step_import_s1_native_ops.py``). The
  evaluator compounds the import; it does not fuse it onto the
  native accumulator (outline §3). A public Union, Difference,
  or Intersection may name the import as an operand: the
  Fuse / Cut / Common writes that solid.

Representative set is the STEP Round 1 eight — the same picks
``scripts/generate_step_round1.py`` already uses for NX. That is
"representative shipped native solids", not every example (assemblies
and the starfighter family are a different export).

OCC-touching tests are marked ``occ`` and skip where pythonocc is
absent. The policy / set / hash-shape tests are pure Python so CI's
no-OCC tier still pins the contract.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.export.step import BOOLEAN_STEP_WARN_KINDS
from kenforma.geometry import (
    IMPORT_STEP_KIND,
    feature_geometry_hash,
    hash_step_bytes,
    part_geometry_hash,
)
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = REPO_ROOT / 'examples'
ROUND1_SCRIPT = REPO_ROOT / 'scripts' / 'generate_step_round1.py'

# Same eight as scripts/generate_step_round1.py. A test below asserts
# the lists stay one list.
REPRESENTATIVE = (
    'bracket.kenforma',
    'pipe_reducer.kenforma',
    'coffee_mug.kenforma',
    'b165_flange.kenforma',
    'b165_rtj_flange.kenforma',
    'tapped_flange.kenforma',
    'sae_manifold.kenforma',
    'oring_endcap.kenforma',
)

IMPORT_NAME = re.compile(
    r'^[A-Za-z_][A-Za-z0-9_]*\.'
    r'(plane|cylinder|cone|sphere|torus|bezier|bspline|'
    r'revolution|extrusion|offset|other)_\d+$'
)

# Native role / feature-tree suffixes that S1 must not resurrect.
# Kind-prefixed ``plane_0`` is the imported name; ``top`` is a native
# extrude role. A CAF label leaking through is the failure this guards.
NATIVE_ROLE_SUFFIXES = frozenset({
    'top', 'bottom', 'side', 'wall', 'bore', 'start', 'end',
    'inner', 'outer', 'lateral', 'shank', 'head_top', 'head_side',
    'raised_face_top', 'counterbore', 'bolt_hole',
})

# STEP write/read is not bit-identical. These are OCC/STEP-appropriate:
# face count and kind histogram stay exact (analytic must stay analytic);
# volume / bbox / per-face keys absorb unit and GProp noise.
VOLUME_ABS_MM3 = 1e-2
VOLUME_REL = 1e-6
BBOX_ABS_M = 5e-5            # 0.05 mm
CENTROID_ABS_MM = 0.05
AREA_ABS_MM2 = 1e-4
AREA_REL = 1e-6
FACE_CENTROID_ABS_MM = 1e-3


def _part(name='imported'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _box_part():
    """20×10×5 mm slab — the same fixture the S1 import tests use."""
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    return part


def _import_only(path, name='Imported'):
    part = _part(name.lower())
    node = part.import_step(path, name=name)
    return part, node


# ── Pure Python: the set, the name rule, Decision 9 ───────────────────────────

class TestRoundTripPolicyWithoutOcc:
    """Contracts that must hold even when the B-rep reader is absent."""

    def test_representative_set_is_the_step_round1_eight(self):
        script = ROUND1_SCRIPT.read_text(encoding='utf-8')
        for filename in REPRESENTATIVE:
            assert f"'{filename}'" in script, (
                f'{filename} is in the round-trip set but not in '
                f'scripts/generate_step_round1.py — keep one list'
            )
        assert script.count('.kenforma') >= len(REPRESENTATIVE)
        assert len(REPRESENTATIVE) == 8
        for filename in REPRESENTATIVE:
            assert (EXAMPLES_DIR / filename).is_file(), filename

    def test_imported_name_rule_rejects_native_roles(self):
        assert IMPORT_NAME.match('Housing.plane_0')
        assert IMPORT_NAME.match('Housing.cylinder_12')
        assert IMPORT_NAME.match('Pin.cone_0')
        assert not IMPORT_NAME.match('Boss1.top')
        assert not IMPORT_NAME.match('Cut1.wall')
        assert not IMPORT_NAME.match('Box.bottom')
        assert not IMPORT_NAME.match('Housing.plane')  # no index
        assert not IMPORT_NAME.match('plane_0')        # no feature

    def test_decision_9_warn_and_write_is_revoked(self):
        """This suite still does not fuse an import.

        Decision 9 warn-and-write is superseded. The three sharp
        booleans build on native seeds; ``smooth_union`` refuses.
        A round-trip test that started fusing an import is still
        the parked DualBrep/CADFS change, not this.
        """
        assert BOOLEAN_STEP_WARN_KINDS == frozenset()

    def test_dummy_import_hash_is_the_file_digest_not_a_native_hash(
            self, tmp_path):
        """Even without a B-rep, the node hash is the file's bytes."""
        step = tmp_path / 'vendor.step'
        payload = b'ISO-10303-21;not-a-brep'
        step.write_bytes(payload)
        part = _part()
        node = part._register_feature(FeatureNode(
            name='Housing',
            kind=IMPORT_STEP_KIND,
            params={
                'path': str(step),
                'content_hash': hash_step_bytes(payload),
            },
        ))
        digest = hash_step_bytes(payload)
        assert node.params['content_hash'] == digest
        assert digest.startswith('sha256:')
        # A native part_geometry_hash is a different string: versioned
        # tree, not a file digest. Planting it on the node would be
        # the launder this pins.
        native = _part('native')

        @native.sketch(native.XY_plane, name='sk')
        def sk_(sk):
            sk.polyline([(0 * mm, 0 * mm), (4 * mm, 0 * mm),
                         (4 * mm, 4 * mm), (0 * mm, 4 * mm)])
            return sk

        native.extrude(sk_, depth=2 * mm, name='Box')
        tree_hash = part_geometry_hash(native)
        assert node.params['content_hash'] != tree_hash
        assert feature_geometry_hash(node, part) != tree_hash

    def test_same_kind_same_area_faces_pair_by_centroid_not_sort_zip(self):
        """Laptop OCC on the Round 1 eight: zip of sorted keys lied.

        Face count / kinds / volume / body centroid already matched.
        Two same-kind faces with equal area swapped order when STEP
        nudged a centroid across the sort, so the zip compared a
        native face to its neighbour. Greedy nearest-centroid pairing
        of the same kind (area-tolerant) recovers the real mates and
        keeps ``FACE_CENTROID_ABS_MM`` tight.
        """
        def _m(keys):
            kinds: dict[str, int] = {}
            for key in keys:
                kinds[key[0]] = kinds.get(key[0], 0) + 1
            return {
                'n_faces': len(keys),
                'kinds': kinds,
                'volume_mm3': 1.0,
                'centroid_mm': (0.0, 0.0, 0.0),
                'keys': list(keys),
            }

        # b165_flange: sorted zip paired x=-67.35 with ~0.
        flange_native = (
            ('plane', 100.0, -67.35, 0.0, 0.0),
            ('plane', 100.0, 0.0, 0.0, 0.0),
        )
        flange_imported = (
            ('plane', 100.0, 0.0, 0.0, 0.0),
            ('plane', 100.0, -67.35, 0.0, 0.0),
        )
        # b165_rtj_flange: x=-70.76 zip-paired with -100.08.
        rtj_native = (
            ('plane', 80.0, -70.76, 0.0, 5.0),
            ('plane', 80.0, -100.08, 0.0, 5.0),
        )
        rtj_imported = (
            ('plane', 80.0, -100.08, 0.0, 5.0),
            ('plane', 80.0, -70.76, 0.0, 5.0),
        )
        # sae_manifold: y=49.67 zip-paired with 1.13.
        manifold_native = (
            ('plane', 12.0, 0.0, 1.13, 0.0),
            ('plane', 12.0, 0.0, 49.67, 0.0),
        )
        manifold_imported = (
            ('plane', 12.0, 0.0, 49.67, 0.0),
            ('plane', 12.0, 0.0, 1.13, 0.0),
        )

        for label, native, imported in (
            ('b165_flange', flange_native, flange_imported),
            ('b165_rtj_flange', rtj_native, rtj_imported),
            ('sae_manifold', manifold_native, manifold_imported),
        ):
            with pytest.raises(AssertionError):
                for want, got in zip(native, imported):
                    assert got[2:] == pytest.approx(
                        want[2:], abs=FACE_CENTROID_ABS_MM)
            _assert_geometry_close(_m(native), _m(imported), label=label)


# ── OCC helpers ───────────────────────────────────────────────────────────────

def _metrics(shape):
    """Face count, kind histogram, volume, centroid, per-face keys.

    Keys are ``(kind, area, cx, cy, cz)``. They are paired greedily
    by kind + nearest centroid, not zipped in sort order.
    """
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.geometry.step_import import (
        face_sort_key, iter_faces, surface_kind_name,
    )

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    centre = props.CentreOfMass()
    faces = iter_faces(shape)
    kinds: dict[str, int] = {}
    keys = []
    for face in faces:
        kind = surface_kind_name(face)
        kinds[kind] = kinds.get(kind, 0) + 1
        keys.append((kind,) + face_sort_key(face))
    keys.sort()
    return {
        'n_faces': len(faces),
        'kinds': kinds,
        'volume_mm3': props.Mass(),
        'centroid_mm': (centre.X(), centre.Y(), centre.Z()),
        'keys': keys,
    }


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator
    compound, shapes = FeatureEvaluator(part).evaluate()
    assert shapes, f'{part.name}: evaluator returned no solids'
    return compound, shapes


def _area_close(a, b) -> bool:
    scale = max(abs(a), abs(b), 1.0)
    return abs(a - b) <= max(AREA_ABS_MM2, AREA_REL * scale)


def _centroid_dist(left, right) -> float:
    return ((left[2] - right[2]) ** 2
            + (left[3] - right[3]) ** 2
            + (left[4] - right[4]) ** 2) ** 0.5


def _pair_face_keys(native_keys, imported_keys, *, label):
    """Greedy same-kind nearest-centroid pairing.

    A total-order zip of ``(kind, area, cx, cy, cz)`` reorders when
    STEP moves two same-kind / same-area centroids across each other
    (laptop OCC: ``b165_flange`` face 2 ``-67.35 → ~0``,
    ``b165_rtj_flange`` ``-70.76 → -100.08``, ``sae_manifold``
    ``y 49.67 → 1.13``). Face count, kinds, volume and the body
    centroid were already right; only the zip was wrong.

    Each native key takes the nearest unused imported key of the same
    kind whose area is within tolerance. ``FACE_CENTROID_ABS_MM`` then
    applies to the paired faces, not to a mis-sorted neighbour.
    """
    assert len(imported_keys) == len(native_keys), (
        f'{label}: face-key count {len(native_keys)} → {len(imported_keys)}'
    )
    leftover = set(range(len(imported_keys)))
    pairs = []
    for index, want in enumerate(native_keys):
        best = None  # (dist, imported_index, got)
        for j in leftover:
            got = imported_keys[j]
            if got[0] != want[0]:
                continue
            if not _area_close(want[1], got[1]):
                continue
            dist = _centroid_dist(want, got)
            if best is None or dist < best[0] or (
                    dist == best[0] and j < best[1]):
                best = (dist, j, got)
        assert best is not None, (
            f'{label}: no unused {want[0]} import face with area '
            f'~{want[1]} for native face {index} at '
            f'({want[2]:.4f}, {want[3]:.4f}, {want[4]:.4f})'
        )
        leftover.remove(best[1])
        pairs.append((want, best[2]))
    return pairs


def _assert_geometry_close(native_m, imported_m, *, label):
    """OCC/STEP-tolerant compare. Exact on count and kind; approx else."""
    assert imported_m['n_faces'] == native_m['n_faces'], (
        f'{label}: face count {native_m["n_faces"]} → '
        f'{imported_m["n_faces"]}; STEP must not drop or split faces'
    )
    assert imported_m['kinds'] == native_m['kinds'], (
        f'{label}: surface-kind histogram {native_m["kinds"]} → '
        f'{imported_m["kinds"]}; analytic faces must not become '
        f'splines (or the other way around)'
    )
    assert imported_m['volume_mm3'] == pytest.approx(
        native_m['volume_mm3'], rel=VOLUME_REL, abs=VOLUME_ABS_MM3), (
        f'{label}: volume {native_m["volume_mm3"]:.6f} → '
        f'{imported_m["volume_mm3"]:.6f} mm³'
    )
    for i, axis in enumerate('xyz'):
        assert imported_m['centroid_mm'][i] == pytest.approx(
            native_m['centroid_mm'][i], abs=CENTROID_ABS_MM), (
            f'{label}: centroid {axis} drifted past {CENTROID_ABS_MM} mm'
        )
    pairs = _pair_face_keys(native_m['keys'], imported_m['keys'],
                            label=label)
    for index, (want, got) in enumerate(pairs):
        assert got[0] == want[0], (
            f'{label}: face {index} kind {want[0]} → {got[0]}'
        )
        assert got[1] == pytest.approx(want[1], rel=AREA_REL,
                                       abs=AREA_ABS_MM2), (
            f'{label}: face {index} area {want[1]} → {got[1]}'
        )
        for axis, a, b in zip('xyz', want[2:], got[2:]):
            assert b == pytest.approx(a, abs=FACE_CENTROID_ABS_MM), (
                f'{label}: face {index} centroid {axis} {a} → {b}'
            )


def _assert_s1_names(part, feature_name):
    ids = [face.identifier for face in part.named_faces()]
    assert ids, f'{part.name}: import registered no faces'
    assert all(IMPORT_NAME.match(i) for i in ids), (
        f'{part.name}: imported identifiers are not S1 kind+index: {ids}'
    )
    assert all(i.startswith(f'{feature_name}.') for i in ids)
    suffixes = [i.split('.', 1)[1] for i in ids]
    for suffix in suffixes:
        role = suffix.rsplit('_', 1)[0]
        assert role not in NATIVE_ROLE_SUFFIXES, (
            f'{part.name}: native role {role!r} leaked onto {suffix}'
        )
    return ids


def _assert_names_not_laundered(native, imported, step_text, feature_name):
    native_ids = {face.identifier for face in native.named_faces()
                  if face.identifier}
    imported_ids = set(_assert_s1_names(imported, feature_name))
    leaked = native_ids & imported_ids
    assert not leaked, (
        f'native identifiers survived import unchanged — CAF labels '
        f'are decorative and must not become the registry: {sorted(leaked)}'
    )
    # The file is allowed (and after STEP 4e, expected) to *carry* the
    # native names as comments. That is not a launder. Using them as
    # imported identifiers would be.
    if native_ids:
        carried = [i for i in native_ids if i in step_text]
        if carried:
            for ident in carried:
                assert not imported.has_named_face(ident), ident


# ── OCC: in-test box (fast) ───────────────────────────────────────────────────

@pytest.mark.occ
class TestBoxRoundTrip:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP round-trip')

    def _export_and_import(self, tmp_path, name='Housing'):
        from kenforma.export.step import export_step

        native = _box_part()
        native_hash = part_geometry_hash(native)
        fixture = tmp_path / 'box.step'
        result = export_step(native, fixture)
        assert result.success, result.errors
        imported, node = _import_only(fixture, name=name)
        return native, native_hash, fixture, imported, node

    def test_geometry_survives_step(self, tmp_path):
        native, _h, _path, imported, _node = self._export_and_import(tmp_path)
        native_shape, _ = _evaluate(native)
        imported_shape, _ = _evaluate(imported)
        _assert_geometry_close(
            _metrics(native_shape), _metrics(imported_shape),
            label='box')
        n_lo, n_hi = native.bbox_si()
        i_lo, i_hi = imported.bbox_si()
        for a, b in zip(n_lo + n_hi, i_lo + i_hi):
            assert b == pytest.approx(a, abs=BBOX_ABS_M)

    def test_hash_is_the_file_digest_not_the_native_tree(self, tmp_path):
        native, native_hash, fixture, imported, node = (
            self._export_and_import(tmp_path))
        data = fixture.read_bytes()
        digest = hash_step_bytes(data)
        assert node.kind == IMPORT_STEP_KIND
        assert node.params['content_hash'] == digest
        assert node.params['content_hash'] != native_hash
        assert part_geometry_hash(native) == native_hash
        imported_hash = part_geometry_hash(imported)
        assert imported_hash != native_hash
        assert imported_hash.startswith('sha256:')
        # Same bytes, same stored path → same feature hash.
        again, again_node = _import_only(fixture, name='Housing')
        assert again_node.params['content_hash'] == digest
        assert feature_geometry_hash(again_node, again) == (
            feature_geometry_hash(node, imported))
        assert part_geometry_hash(again) == imported_hash

    def test_names_are_s1_not_box_top(self, tmp_path):
        native, _h, fixture, imported, _node = self._export_and_import(tmp_path)
        text = fixture.read_text(errors='replace', encoding='utf-8')
        _assert_names_not_laundered(native, imported, text, 'Housing')
        ids = [f.identifier for f in imported.named_faces()]
        assert ids == [f'Housing.plane_{i}' for i in range(6)]
        assert native.has_named_face('Box.top')
        assert not imported.has_named_face('Box.top')
        assert not imported.has_named_face('Box.bottom')

    def test_reread_of_identical_bytes_is_bit_identical_sort(self, tmp_path):
        """Outline §2: same bytes, same reader → exact keys, not rounded."""
        from kenforma.geometry.step_import import (
            face_sort_key, iter_faces, read_step_compound,
        )

        _native, _h, fixture, _imported, _node = self._export_and_import(
            tmp_path)
        first, _n = read_step_compound(fixture)
        second, _n = read_step_compound(fixture)
        keys_a = sorted(face_sort_key(f) for f in iter_faces(first))
        keys_b = sorted(face_sort_key(f) for f in iter_faces(second))
        assert keys_a == keys_b

    def test_second_hop_stays_within_tolerance(self, tmp_path):
        """Export the import, import again — still the same solid."""
        from kenforma.export.step import export_step

        native, _h, fixture, imported, _node = self._export_and_import(
            tmp_path)
        hop = tmp_path / 'hop.step'
        result = export_step(imported, hop)
        assert result.success, result.errors
        second, _node = _import_only(hop, name='Housing')
        native_m = _metrics(_evaluate(native)[0])
        first_m = _metrics(_evaluate(imported)[0])
        second_m = _metrics(_evaluate(second)[0])
        _assert_geometry_close(native_m, second_m, label='box second hop')
        _assert_geometry_close(first_m, second_m, label='import→import hop')
        assert [f.identifier for f in second.named_faces()] == [
            f.identifier for f in imported.named_faces()
        ]

    def test_tree_is_one_foreign_body(self, tmp_path):
        _native, _h, _p, imported, node = self._export_and_import(tmp_path)
        kinds = [n.kind for n in imported._features]
        assert kinds == [IMPORT_STEP_KIND]
        assert node is imported._features[0]


@pytest.mark.occ
class TestBoxReferenceOnlyAfterRoundTrip:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP round-trip')

    @pytest.fixture
    def imported(self, tmp_path):
        from kenforma.export.step import export_step
        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part, _node = _import_only(fixture, name='Housing')
        return part

    def test_chamfer_of_an_imported_face_is_accepted(self, imported):
        face = imported.named_face('Housing.plane_0')
        node = imported.chamfer(face, distance=1.0 * mm, name='C1')
        assert node.kind == 'chamfer'
        assert node.params.get('selector') == face.identifier

    def test_cut_extrude_on_import_only_is_accepted(self, imported):
        @imported.sketch(imported.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([(1 * mm, 1 * mm), (3 * mm, 1 * mm),
                         (3 * mm, 3 * mm), (1 * mm, 3 * mm)])
            return sk

        node = imported.cut_extrude(cut, depth=2 * mm, name='Hole')
        assert node.kind == 'cut_extrude'

    def test_shell_on_import_only_is_accepted(self, imported):
        face = imported.named_face('Housing.plane_0')
        node = imported.shell(1.0 * mm, openings=face, name='Skin')
        assert node.kind == 'shell'
        assert node.params.get('openings') == [face.identifier]

    def test_draft_of_an_imported_face_is_accepted(self, imported):
        face = imported.named_face('Housing.plane_0')
        node = imported.draft(face, 2 * degree, name='Taper')
        assert node.kind == 'draft'
        assert node.params.get('faces') == [face.identifier]

    def test_native_extrude_after_import_is_still_allowed(self, imported):
        @imported.sketch(imported.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([(30 * mm, 0 * mm), (38 * mm, 0 * mm),
                         (38 * mm, 8 * mm), (30 * mm, 8 * mm)])
            return sk

        node = imported.extrude(boss, depth=4 * mm, name='Boss')
        assert node.kind == 'extrude'
        assert imported.has_named_face('Boss.top')

    def test_evaluator_compounds_until_a_public_union(self, tmp_path):
        """Import + overlapping native extrude stay two volumes until Union.

        Without a public boolean the evaluator compounds, so two
        coincident 20×10×5 mm boxes stay 2000 mm³. A public Union
        Fuses them to one 1000 mm³ solid (#3450).
        """
        from kenforma.export.step import export_step
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part, import_node = _import_only(fixture, name='Housing')

        @part.sketch(part.XY_plane, name='overlap')
        def overlap(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        native_node = part.extrude(overlap, depth=5.0 * mm, name='Boss')
        compound, solids = _evaluate(part)
        props = GProp_GProps()
        brepgprop.VolumeProperties(compound, props)
        assert props.Mass() == pytest.approx(2000.0, rel=1e-6)

        part.union(import_node, native_node, name='Op')
        assert any(n.kind == 'union' for n in part._features)
        compound, solids = _evaluate(part)
        assert solids
        props = GProp_GProps()
        brepgprop.VolumeProperties(solids[0], props)
        assert props.Mass() == pytest.approx(1000.0, rel=1e-6)
        assert props.Mass() != pytest.approx(2000.0, rel=1e-4)


@pytest.mark.occ
class TestBoxIdentityAfterRoundTrip:
    """#653 identity path still holds after a real export→import."""

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for S1 identity')

    def test_identity_binding_names_every_imported_plane(self, tmp_path):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.drawing.view._hidden_line import _build_face_index
        from kenforma.export.step import export_step
        from kenforma.geometry.step_import import identity_import_assignments

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part, _node = _import_only(fixture, name='Housing')
        compound, _shapes = _evaluate(part)
        assignments = identity_import_assignments(part, compound)
        assert len(assignments) == 6
        pairs = _build_face_index(part, compound)
        bound = [nf.identifier for _of, nf in pairs if nf is not None]
        assert set(bound) == {f'Housing.plane_{i}' for i in range(6)}
        for named in part.named_faces():
            attrs = expected_attrs(named, part)
            assert attrs.get('identity') is True
            assert attrs['kind'] == 'plane'
            assert named.occ_face() is not None

    def test_hlr_still_projects_the_imported_box(self, tmp_path):
        from kenforma.drawing.view._hidden_line import project_part
        from kenforma.export.step import export_step

        fixture = tmp_path / 'box.step'
        export_step(_box_part(), fixture)
        part, _node = _import_only(fixture, name='Housing')
        data = project_part(part, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0


# ── OCC: the shipped Round 1 eight ────────────────────────────────────────────

@pytest.fixture(scope='module')
def shipped_roundtrip(tmp_path_factory):
    """{stem: (native, native_hash, step_path, step_text)} for the eight."""
    pytest.importorskip(
        'OCC.Core',
        reason='pythonocc-core required for shipped-example STEP')
    from kenforma.export.step import export_step
    from kenforma.runner import KenformaRunner

    out = tmp_path_factory.mktemp('s1_roundtrip')
    built = {}
    for filename in REPRESENTATIVE:
        path = EXAMPLES_DIR / filename
        result = KenformaRunner().run(str(path))
        assert result.errors == [], (
            f'{filename} failed to build:\n  '
            + '\n  '.join(result.errors)
        )
        assert result.part is not None, (
            f'{filename} is an assembly; the Round 1 set is parts'
        )
        native = result.part
        native_hash = part_geometry_hash(native)
        step_path = out / f'{path.stem}.step'
        exported = export_step(native, step_path)
        assert exported.success, (
            f'{filename} STEP export failed: {exported.errors}'
        )
        built[path.stem] = (
            native,
            native_hash,
            step_path,
            step_path.read_text(errors='replace', encoding='utf-8'),
        )
    return built


@pytest.mark.occ
class TestShippedNativeSolidsRoundTrip:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for shipped-example STEP')

    @pytest.mark.parametrize('stem', [p[:-len('.kenforma')]
                                      for p in REPRESENTATIVE])
    def test_geometry_hash_and_naming_do_not_launder(
            self, shipped_roundtrip, stem):
        native, native_hash, step_path, step_text = shipped_roundtrip[stem]
        imported, node = _import_only(step_path, name='Imported')

        native_shape, _ = _evaluate(native)
        imported_shape, _ = _evaluate(imported)
        _assert_geometry_close(
            _metrics(native_shape), _metrics(imported_shape),
            label=stem)

        n_lo, n_hi = native.bbox_si()
        i_lo, i_hi = imported.bbox_si()
        for a, b in zip(n_lo + n_hi, i_lo + i_hi):
            assert b == pytest.approx(a, abs=BBOX_ABS_M), stem

        digest = hash_step_bytes(step_path.read_bytes())
        assert node.params['content_hash'] == digest
        assert node.params['content_hash'] != native_hash
        assert part_geometry_hash(native) == native_hash
        assert part_geometry_hash(imported) != native_hash
        assert [n.kind for n in imported._features] == [IMPORT_STEP_KIND]

        _assert_names_not_laundered(native, imported, step_text, 'Imported')

    @pytest.mark.parametrize('stem', [p[:-len('.kenforma')]
                                      for p in REPRESENTATIVE])
    def test_imported_face_draft_is_accepted(
            self, shipped_roundtrip, stem):
        _native, _h, step_path, _text = shipped_roundtrip[stem]
        imported, _node = _import_only(step_path, name='Imported')
        faces = list(imported.named_faces())
        assert faces, stem
        node = imported.draft(faces[0], 2 * degree, name='Taper')
        assert node.kind == 'draft'
        assert node.params.get('faces') == [faces[0].identifier]

    def test_bracket_identity_and_hlr_after_round_trip(self, shipped_roundtrip):
        """The #653 path on a shipped solid, not just the in-test box."""
        from kenforma.drawing.binding import expected_attrs
        from kenforma.drawing.view._hidden_line import project_part
        from kenforma.geometry.step_import import identity_import_assignments

        native, _h, step_path, _text = shipped_roundtrip['bracket']
        imported, _node = _import_only(step_path, name='Imported')
        compound, _shapes = _evaluate(imported)
        assignments = identity_import_assignments(imported, compound)
        named = list(imported.named_faces())
        assert named
        assert len(assignments) == len(named)
        for face in named:
            attrs = expected_attrs(face, imported)
            assert attrs.get('identity') is True
            assert attrs['kind'] != 'unknown'
        data = project_part(imported, (0.0, 0.0, -1.0))
        n_vis = (len(data.visible_sharp) + len(data.visible_smooth)
                 + len(data.visible_outline))
        assert n_vis > 0, 'imported bracket produced no visible HLR'
        # Native tree names stay on the native part only.
        assert native.has_named_face('Boss1.top')
        assert not imported.has_named_face('Boss1.top')
        assert not imported.has_named_face('Cut1.wall')
