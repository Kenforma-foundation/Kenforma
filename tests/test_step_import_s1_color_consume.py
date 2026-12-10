"""
tests/test_step_import_s1_color_consume.py
=========================================
Named-face XCAF colour consume on imported S1 faces.

``#574`` writes ``NamedFace.set_color`` onto CAF labels as
``COLOUR_RGB``. ``#747`` / ``#751`` reconstructed DimTol on
those S1 names and still left ``Housing.plane_N.color`` as
``None``. This slice reads the paint back.

What is pinned, and why each one is a way this could go wrong
without anything failing:

- **The consume path lives on import, not a second exporter.**
- **S1 names do not launder.** Native role names must not come
  back as registry identifiers, even when the STEP comment still
  says ``kenforma/face_name=Box.top``.
- **An uncoloured STEP invents nothing.** Default box export
  still has no ``COLOUR_RGB``; import stays unstyled.
- **Missing wraps return 0 / False.** ``ClassNotWrappedError``
  and ``ImportError`` must not leak (7.9.3 laptop contract).
- **A fillet or cut of a named imported face keeps the colour.**
  Surface-identity names mean the registry does not have to be
  rewritten. DualBrep / CADFS / Decision 9 are not this file.
- **When XCAF colours exist, export→import survives.** If
  ``GetColors`` → ``GetShapes`` yields a face RGB, consume
  must paint an S1 name. pythonocc 8.0.1 has no ColorTool
  ``GetShapes``; then consume asks ``GetColor`` per face
  (Surf, then Gen). Geometry-only STEP still no-ops. IsSet /
  TDF_ChildIterator / Color.Get are not used. Black paint
  may be ``DRAUGHTING_PRE_DEFINED_COLOUR`` rather than
  ``COLOUR_RGB``. Product/shape style is told from face
  style by ``GetColor`` on each SOLID label, not by every
  face sharing one RGB and not from the first solid. OCC
  colour tests skip only on ColorTool presence / 8.0.1 —
  never through ``caf_color_table_has_entries``. Split /
  coplanar faces match by face identity, not explorer
  order. Dedup is linear (IndexedMap / HashCode buckets).
  A mixed free-shape compound walks unbound shells and
  faces. ``_attach_color`` is first-wins. A compound
  label coloured X does not drop faces painted X. CAF
  read of that compound is walked as an assembly
  prototype (own-label ``Search``, not inherited
  compound colour). Colour match precomputes rounded
  identity keys; public ``face_identity_key`` stays exact.
  Assembly component / instance colours are consumed
  (Location composed; prototype face beats instance;
  instance overrides proto product style).
  ``_free_is_caf_assembly`` is per free-shape root. Product-
  style drop uses an IndexedMap per solid; contrasting paint
  is one RGB set per free shape. ``_label_entry`` returns
  None instead of ``id()``. Authored instance colour equal
  to product colour is kept. Alpha
  is ignored; RGB match is 1e-4; solid X + all faces X
  is skipped. The inherited-colour heuristic is a known
  loss. Nested assemblies stay deferred.

OCC-touching tests are marked ``occ`` and skip where pythonocc is
absent. The source and probe tests are pure Python so CI's
no-OCC tier still pins the contract.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry import IMPORT_STEP_KIND, hash_step_bytes
from kenforma.geometry.step_color_consume import (
    _already_yielded,
    _attach_color,
    _dedup_face_labels,
    _match_colored_s1_name,
    _qty_to_rgb,
    _remember_yielded,
    _step_has_colour_rgb,
    caf_color_table_has_entries,
    color_consume_available,
    consume_imported_colors,
)
from kenforma.geometry.step_import import occ_available
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
CONSUME_PY = REPO_ROOT / 'kenforma' / 'geometry' / 'step_color_consume.py'
IMPORT_MIXIN_PY = REPO_ROOT / 'kenforma' / 'features' / 'import_step.py'
from kenforma.geometry.format_spec import step_export_source
PMI_PY = REPO_ROOT / 'kenforma' / 'geometry' / 'step_pmi_consume.py'


def _part(name='imported'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _box(name='color_box') -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.steel())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(20.0 * mm, 0.0 * mm)
        C = sk.point(20.0 * mm, 10.0 * mm)
        D = sk.point(0.0 * mm,  10.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 20.0 * mm,
            sk.length(L2) == 10.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Box')
    return part


def _painted_box(name='painted_box', rgb=(0.2, 0.4, 0.8)) -> Part:
    part = _box(name)
    part.named_face('Box.top').set_color(rgb)
    return part


def _foreign_body(part, path, name='Housing'):
    """Plant the import node without going through ``import_step``.

    Dummy bytes are not a B-rep; the public API validates when OCC
    is present. Colour consume is a no-op on a planted dummy.
    """
    data = Path(path).read_bytes()
    return part._register_feature(FeatureNode(
        name=name,
        kind=IMPORT_STEP_KIND,
        params={
            'path': str(path),
            'content_hash': hash_step_bytes(data),
        },
    ))


# ── Source: consume is an import path, not a second writer ───────────────────


class TestTheColorConsumePathIsImport:
    def test_import_step_calls_color_consume(self):
        source = IMPORT_MIXIN_PY.read_text(encoding='utf-8')
        assert 'consume_imported_colors' in source
        assert 'consume_imported_pmi' in source
        assert 'self._register_feature(node)' in source

    def test_consume_lives_beside_s1_not_in_the_exporter(self):
        export = step_export_source()
        consume = CONSUME_PY.read_text(encoding='utf-8')
        assert 'STEPCAFControl_Reader' not in export
        assert 'ColorTool' in consume
        assert 'consume_imported_colors' in consume
        assert 'XCAFDoc_Color' in consume

    def test_caf_reader_requests_color_mode(self):
        """Colour labels drop if the shared CAF hop forgets ColorMode."""
        source = PMI_PY.read_text(encoding='utf-8')
        assert 'SetColorMode' in source
        assert 'SetDimTolMode' in source

    def test_node_params_are_still_path_and_hash(self):
        source = IMPORT_MIXIN_PY.read_text(encoding='utf-8')
        assert "'content_hash': digest" in source
        assert 'consumed_color' not in source
        assert 'consumed_pmi' not in source

    def test_decision_9_and_parked_paths_are_untouched(self):
        consume = CONSUME_PY.read_text(encoding='utf-8')
        assert 'DualBrep' in consume
        assert 'CADFS' in consume
        assert 'warn-and-write' not in consume
        assert 'BRepAlgoAPI_Fuse' not in consume

    def test_uncoloured_files_do_not_walk_unbound_labels(self):
        """Lead laptop segfaulted in ``_face_labels`` on the
        twelve-plane two-box import: FindSubShape / Color.Get on
        a geometry-only STEP. Consume must gate on COLOUR_RGB
        / DRAUGHTING_PRE_DEFINED_COLOUR and an empty ColorTool
        table, and must not search unbound faces."""
        consume = CONSUME_PY.read_text(encoding='utf-8')
        assert 'def _step_has_colour_rgb(' in consume
        assert 'COLOUR_RGB' in consume
        assert 'DRAUGHTING_PRE_DEFINED_COLOUR' in consume
        assert 'def _color_tool_has_any(' in consume
        assert "('FindSubShape'" not in consume
        assert "getattr(XCAFDoc_Color, 'Set'" not in consume
        assert "getattr(color_tool, 'IsSet'" not in consume
        assert 'if not _step_has_colour_rgb(resolved):' in consume

    def test_coloured_files_walk_the_bound_color_table(self):
        """Painted CAF: GetColors→GetShapes when wrapped, else
        GetColor per face. IsSet / TDF_ChildIterator /
        FindSubShape / Color.Get abort this pythonocc.
        Product style is per SOLID, not every-face-same."""
        consume = CONSUME_PY.read_text(encoding='utf-8')
        tests = Path(__file__).read_text(encoding='utf-8')
        assert 'def caf_color_table_has_entries(' in consume
        assert 'def _shape_labels_from_color_table(' in consume
        assert 'GetShapes' in consume
        assert 'def _iter_document_faces(' not in consume
        assert 'def _face_labels_via_getcolor(' in consume
        assert 'def _is_product_style(' in consume
        assert 'def _should_skip_as_product_style(' in consume
        assert 'def _is_occ_solid(' in consume
        assert 'def _product_style_rgb(' in consume
        assert 'def _painted_faces_of(' in consume
        assert 'GetColor' in consume
        assert 'def _is_occ_face(' in consume
        assert 'ShapeTool.Search' in consume
        assert 'per solid' in consume.lower()
        assert 'def _require_occ_801_color_consume(' in tests
        assert 'def _match_colored_s1_name(' in consume
        assert 'class _S1ColorIndex' in consume
        assert 'def _color_identity_key(' in consume
        assert 'def _groups_for_getcolor(' in consume
        assert 'TopTools_IndexedMapOfShape' in consume
        assert 'HashCode' in consume
        assert 'first-wins' in consume.lower()
        assert 'not the compound' in consume.lower()
        assert 'findComponent' in consume
        assert 'IsAssembly' in consume
        assert 'GetReferredShape' in consume
        assert 'def _search_own_label(' in consume
        assert 'def _shape_is_located(' in consume
        assert 'def _free_is_caf_assembly(' in consume
        assert 'def _assembly_located_face_colors(' in consume
        assert 'def _iter_assembly_components(' in consume
        assert 'def _label_location(' in consume
        assert 'GetComponents' in consume
        assert 'component instance colour overrides' in consume
        assert 'own root label' in consume
        assert 'inherited-colour heuristic' in consume
        assert 'def _solid_face_index(' in consume
        assert 'def _free_shape_paint_rgbs(' in consume
        assert 'def _authored_instance_rgb(' in consume
        assert 'skip caching' in consume
        assert 'Alpha is ignored' in consume
        assert '_rgb_from_color_tool(color_tool, shape)' in consume
        assert 'face.Moved' in consume
        assert 'only a solid colour' in consume
        assert 'equal to the product colour' in consume
        assert '(shape, None, False, False),' in consume
        reconstruct = tests.split('class TestPmiImportReconstructsNamedFaceColor')[-1]
        native = reconstruct.split('class TestConsumedColorSurvivesNativeOp')[-1]
        assert 'caf_color_table_has_entries' not in reconstruct.split(
            'class TestConsumedColorSurvivesNativeOp')[0]
        assert 'caf_color_table_has_entries' not in native
        assert 'def _transferred_faces(' not in consume
        assert 'def _shape_is_colored(' not in consume
        assert 'def _label_is_colored(' not in consume
        assert 'def _faces_if_colored(' not in consume
        assert 'def _descendant_labels(' not in consume
        assert "getattr(color_tool, 'IsSet'" not in consume
        assert 'from OCC.Core.TDF import TDF_ChildIterator' not in consume
        assert 'TDF_ChildIterator(' not in consume
        assert "('FindSubShape'" not in consume
        assert 'if not _color_tool_has_any(color_tool):' in consume


# ── Reader pins: Quantity_Color / attach, no OCC required ────────────────────


class TestQtyToRgbDoesNotInventAColour:
    def test_red_green_blue_getters_become_a_triple(self):
        class Fake:
            def Red(self):
                return 0.2

            def Green(self):
                return 0.4

            def Blue(self):
                return 0.8

        assert _qty_to_rgb(Fake()) == pytest.approx((0.2, 0.4, 0.8))

    def test_black_is_a_real_colour(self):
        class Fake:
            def Red(self):
                return 0.0

            def Green(self):
                return 0.0

            def Blue(self):
                return 0.0

        assert _qty_to_rgb(Fake()) == (0.0, 0.0, 0.0)

    def test_linear_quantity_color_converts_to_srgb(self):
        """OCC Quantity_Color.Red/Green/Blue are linear RGB."""
        class Quantity_Color:
            def Red(self):
                return 0.033104766570885055

            def Green(self):
                return 0.13286832155381795

            def Blue(self):
                return 0.6038273388553378

        assert _qty_to_rgb(Quantity_Color()) == pytest.approx(
            (0.2, 0.4, 0.8), abs=1e-3)

    def test_out_of_range_is_unset(self):
        class Fake:
            def Red(self):
                return 1.5

            def Green(self):
                return 0.0

            def Blue(self):
                return 0.0

        assert _qty_to_rgb(Fake()) is None

    def test_bool_or_int_result_is_not_a_colour(self):
        assert _qty_to_rgb(True) is None
        assert _qty_to_rgb(False) is None
        assert _qty_to_rgb(1) is None
        assert _qty_to_rgb(None) is None

    def test_class_not_wrapped_on_channel_returns_none(self, monkeypatch):
        from kenforma.geometry import step_color_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class Boom:
            def Red(self):
                raise FakeUnwrapped('Red not wrapped')

        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        assert consume._qty_to_rgb(Boom()) is None


class TestColorAttachLandsOnTheNamedFace:
    def test_attach_paints_an_imported_identifier(self):
        part = _box()
        ok = _attach_color(part, 'Box.top', (0.2, 0.4, 0.8))
        assert ok is True
        assert part.named_face('Box.top').color == pytest.approx(
            (0.2, 0.4, 0.8))
        assert part.named_face('Box.bottom').color is None

    def test_attach_is_idempotent_on_the_same_face(self):
        """First-wins: a later attach does not replace the RGB."""
        part = _box()
        assert _attach_color(part, 'Box.top', (1.0, 0.0, 0.0)) is True
        assert _attach_color(part, 'Box.top', (0.0, 1.0, 0.0)) is False
        assert part.named_face('Box.top').color == pytest.approx(
            (1.0, 0.0, 0.0))
        consume = CONSUME_PY.read_text(encoding='utf-8')
        assert 'First-wins' in consume or 'first-wins' in consume

    def test_attach_returns_false_for_a_missing_name(self):
        part = _box()
        assert _attach_color(part, 'Housing.plane_0', (1.0, 0.0, 0.0)) is False
        assert all(face.color is None for face in part.named_faces())

    def test_color_consume_available_is_a_bool(self):
        assert color_consume_available() in (True, False)
        if not occ_available():
            assert color_consume_available() is False


# ── Probes: ClassNotWrappedError / ImportError must not leak ─────────────────


class _FakeFace:
    """HashCode + IsSame stand-in so the linear buckets pin on no-OCC CI."""

    def __init__(self, code, ident=None):
        self._code = int(code)
        self._ident = ident if ident is not None else id(self)

    def HashCode(self, bound=2147483647):
        return int(self._code) % int(bound)

    def IsSame(self, other):
        return getattr(other, '_ident', None) == self._ident


class TestDedupFaceLabelsIsLinear:
    """Item 2: HashCode buckets, then IsSame. Counted, not timed."""

    def test_hash_buckets_compare_only_inside_the_bucket(self):
        n = 200
        faces = [_FakeFace(i) for i in range(n)]
        seen = {}
        compares = []

        def counting_same(left, right):
            compares.append(1)
            return left.IsSame(right)

        import kenforma.geometry.step_color_consume as consume
        original = consume._faces_same
        consume._faces_same = counting_same
        try:
            for face in faces:
                assert _already_yielded(seen, face) is False
                _remember_yielded(seen, face)
            first_pass = len(compares)
            for face in faces:
                assert _already_yielded(seen, face) is True
            second_pass = len(compares) - first_pass
        finally:
            consume._faces_same = original

        # Unique HashCodes: first pass never IsSame; second pass once each.
        assert first_pass == 0, first_pass
        assert second_pass == n, second_pass
        assert len(compares) == n
        assert len(compares) < n * (n - 1) // 4

    def test_same_hash_different_identity_is_not_a_duplicate(self):
        left = _FakeFace(7, ident='a')
        right = _FakeFace(7, ident='b')
        seen = {}
        _remember_yielded(seen, left)
        assert _already_yielded(seen, left) is True
        assert _already_yielded(seen, right) is False
        unique = _dedup_face_labels(
            [(None, left), (None, right), (None, left)], seen={})
        assert len(unique) == 2
        assert unique[0][1] is left
        assert unique[1][1] is right

    def test_large_face_count_dedup_keeps_one_of_each(self):
        """Counted pin: 240 pairs collapse to 80 unique faces."""
        unique_faces = [_FakeFace(i) for i in range(80)]
        pairs = [(None, face) for face in unique_faces] * 3
        assert len(pairs) == 240
        got = _dedup_face_labels(pairs, seen={})
        assert len(got) == 80
        assert [face for _label, face in got] == unique_faces


class TestSplitCoplanarMatchIsFaceIdentity:
    """B3: split / coplanar faces match by identity, not explorer order."""

    def test_swapped_registry_order_keeps_each_piece(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        class Face:
            def __init__(self, key, centroid):
                self.key = key
                self.centroid = centroid

        left = Face(('plane', 40.0, 2.0, 5.0, 5.0), (2.0, 5.0, 5.0))
        right = Face(('plane', 40.0, 18.0, 5.0, 5.0), (18.0, 5.0, 5.0))
        # Registry order is the opposite of CAF yield order.
        s1_pairs = [('Housing.plane_0', right), ('Housing.plane_1', left)]

        monkeypatch.setattr(consume, '_faces_same', lambda a, b: False)
        monkeypatch.setattr(
            consume, '_same_face_identity',
            lambda a, b: a.key == b.key)
        monkeypatch.setattr(
            consume, '_centroid_xyz', lambda face: face.centroid)

        def boom_surface(a, b):
            raise AssertionError(
                'surface identity must not decide a unique-identity pair')

        monkeypatch.setattr(
            consume, 'same_surface_identity', boom_surface, raising=False)
        import kenforma.geometry.step_import as step_import
        monkeypatch.setattr(
            step_import, 'same_surface_identity', boom_surface)

        seen = set()
        assert _match_colored_s1_name(left, s1_pairs, seen) == 'Housing.plane_1'
        seen.add('Housing.plane_1')
        assert _match_colored_s1_name(right, s1_pairs, seen) == 'Housing.plane_0'

    def test_same_surface_picks_closest_centroid_not_order(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        class Face:
            def __init__(self, centroid):
                self.centroid = centroid

        left = Face((2.0, 5.0, 5.0))
        right = Face((18.0, 5.0, 5.0))
        s1_pairs = [('Housing.plane_0', right), ('Housing.plane_1', left)]

        monkeypatch.setattr(consume, '_faces_same', lambda a, b: False)
        monkeypatch.setattr(consume, '_same_face_identity', lambda a, b: False)
        monkeypatch.setattr(
            consume, '_centroid_xyz', lambda face: face.centroid)
        import kenforma.geometry.step_import as step_import
        monkeypatch.setattr(
            step_import, 'same_surface_identity', lambda a, b: True)

        seen = set()
        assert _match_colored_s1_name(left, s1_pairs, seen) == 'Housing.plane_1'
        seen.add('Housing.plane_1')
        assert _match_colored_s1_name(right, s1_pairs, seen) == 'Housing.plane_0'

    def test_surface_identity_assertion_is_not_swallowed(self, monkeypatch):
        """Kernel N1: the surface-first guard must not eat AssertionError."""
        import kenforma.geometry.step_color_consume as consume

        class Face:
            def __init__(self, centroid):
                self.centroid = centroid

        left = Face((2.0, 5.0, 5.0))
        s1_pairs = [('Housing.plane_0', Face((18.0, 5.0, 5.0)))]
        monkeypatch.setattr(consume, '_faces_same', lambda a, b: False)
        monkeypatch.setattr(consume, '_same_face_identity', lambda a, b: False)
        monkeypatch.setattr(consume, '_color_identity_key', lambda face: None)
        import kenforma.geometry.step_import as step_import

        def boom_surface(a, b):
            raise AssertionError('surface-first guard must surface')

        monkeypatch.setattr(
            step_import, 'same_surface_identity', boom_surface)
        with pytest.raises(AssertionError, match='surface-first guard'):
            _match_colored_s1_name(left, s1_pairs, set())


class TestColorMatchPrecomputesIdentity:
    """OCC (1)/(2): one GProps per face; colour keys are rounded."""

    def test_gprops_counted_once_per_face_not_per_pair(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume
        import kenforma.geometry.step_import as step_import

        class Face:
            def __init__(self, area, centroid):
                self.area = area
                self.centroid = centroid

        faces = [
            Face(10.0 + index, (float(index), 1.0, 2.0))
            for index in range(8)
        ]
        s1_pairs = [(f'Housing.plane_{index}', faces[index])
                    for index in range(8)]
        calls = {'n': 0}

        def counting_sort_key(face):
            calls['n'] += 1
            return (face.area, *face.centroid)

        monkeypatch.setattr(step_import, 'face_sort_key', counting_sort_key)
        monkeypatch.setattr(
            step_import, 'surface_kind_name', lambda face: 'plane')
        monkeypatch.setattr(consume, '_faces_same', lambda a, b: False)
        monkeypatch.setattr(
            step_import, 'same_surface_identity', lambda a, b: False)

        index = consume._S1ColorIndex(s1_pairs)
        seen = set()
        for face in faces:
            ident = consume._match_colored_s1_name(
                face, s1_pairs, seen, index=index)
            assert ident is not None
            seen.add(ident)
        assert calls['n'] == 16, calls['n']
        assert calls['n'] < 8 * 8

    def test_color_identity_key_rounds_not_exact_floats(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume
        import kenforma.geometry.step_import as step_import

        class Face:
            def __init__(self, area, xyz):
                self.area = area
                self.xyz = xyz

        left = Face(10.0000004, (1.0000004, 2.0, 3.0))
        right = Face(10.0000001, (1.0000001, 2.0, 3.0))
        monkeypatch.setattr(
            step_import, 'face_sort_key',
            lambda face: (face.area, *face.xyz))
        monkeypatch.setattr(
            step_import, 'surface_kind_name', lambda face: 'plane')
        assert consume._color_identity_key(left) == consume._color_identity_key(
            right)
        source = CONSUME_PY.read_text(encoding='utf-8')
        assert 'round(float(area)' in source
        import_src = (
            REPO_ROOT / 'kenforma' / 'geometry' / 'step_import.py'
        ).read_text(encoding='utf-8')
        assert 'exact floats, no rounding' in import_src


class TestCompoundColourIsNotSolidProductStyle:
    """Kernel: compound X + uncoloured solids + faces X keeps the faces."""

    def test_inherited_compound_colour_does_not_skip(self, monkeypatch):
        """Own-label product RGB is None: inherited compound Search is not skip."""
        import kenforma.geometry.step_color_consume as consume

        compound, solid = object(), object()
        rgb = (0.4, 0.5, 0.6)
        painted = [(object(), rgb)]
        monkeypatch.setattr(consume, '_is_occ_solid', lambda shape: shape is solid)
        monkeypatch.setattr(
            consume, '_product_style_rgb', lambda *a, **k: None)
        assert consume._should_skip_as_product_style(
            None, compound, solid, painted) is False

    def test_solid_own_colour_still_skips(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        solid = object()
        rgb = (0.5, 0.2, 0.1)
        painted = [(object(), rgb)]
        monkeypatch.setattr(consume, '_is_product_style', lambda *a, **k: True)
        monkeypatch.setattr(consume, '_is_occ_solid', lambda shape: shape is solid)
        monkeypatch.setattr(
            consume, '_rgb_from_color_tool', lambda tool, target: None)
        monkeypatch.setattr(
            consume, '_product_style_rgb', lambda tool, shape: rgb)
        assert consume._should_skip_as_product_style(
            None, solid, solid, painted) is True


class TestLabelEntryAndLocatedSkip:
    """Kernel B1 Tag() uniqueness and the located-shape helper."""

    def test_tag_fallback_includes_father_chain(self):
        import kenforma.geometry.step_color_consume as consume

        class Label:
            def __init__(self, tag, father=None):
                self._tag = tag
                self._father = father

            def Tag(self):
                return self._tag

            def Father(self):
                return self._father

        root = Label(1)
        child_a = Label(1, father=root)
        other_root = Label(2)
        child_b = Label(1, father=other_root)
        assert consume._label_entry(child_a) != consume._label_entry(child_b)
        assert consume._label_entry(child_a) == ('tags', (1, 1))

    def test_shape_is_located_when_location_is_not_identity(self):
        import kenforma.geometry.step_color_consume as consume

        class Location:
            def __init__(self, identity):
                self._identity = identity

            def IsIdentity(self):
                return self._identity

        class Shape:
            def __init__(self, identity):
                self._identity = identity

            def Location(self):
                return Location(self._identity)

        assert consume._shape_is_located(Shape(True)) is False
        assert consume._shape_is_located(Shape(False)) is True
        assert consume._shape_is_located(None) is False

    def test_missing_isidentity_is_not_located(self):
        """N7: a missing IsIdentity stays 'not located'."""
        import kenforma.geometry.step_color_consume as consume

        class Location:
            pass

        class Shape:
            def Location(self):
                return Location()

        assert consume._location_is_identity(Location()) is True
        assert consume._shape_is_located(Shape()) is False

    def test_apply_location_uses_moved_not_located(self):
        import kenforma.geometry.step_color_consume as consume

        calls = []

        class Face:
            def Moved(self, loc):
                calls.append(('Moved', loc))
                return ('moved', loc)

            def Located(self, loc):
                calls.append(('Located', loc))
                return ('located', loc)

        class Loc:
            def IsIdentity(self):
                return False

        loc = Loc()
        assert consume._apply_location(Face(), loc) == ('moved', loc)
        assert calls == [('Moved', loc)]

    def test_apply_location_identity_leaves_face_as_is(self):
        import kenforma.geometry.step_color_consume as consume

        class Face:
            def Located(self, loc):
                raise AssertionError('identity must not strip via Located')

            def Moved(self, loc):
                raise AssertionError('identity must not call Moved')

        face = Face()
        assert consume._apply_location(face, None) is face

        class Identity:
            def IsIdentity(self):
                return True

        assert consume._apply_location(face, Identity()) is face

    def test_compose_failure_is_a_sentinel_not_the_child(self):
        import kenforma.geometry.step_color_consume as consume

        class Parent:
            def IsIdentity(self):
                return False

            def Multiplied(self, _child):
                raise RuntimeError('compose refused')

        class Child:
            def IsIdentity(self):
                return False

        assert consume._compose_locations(Parent(), Child()) is consume._COMPOSE_FAILED

    def test_label_shape_is_located_uses_getshape_not_getlocation(self):
        """QA N2: the generic-walk skip reads GetShape.Location."""
        import kenforma.geometry.step_color_consume as consume

        class Identity:
            def IsIdentity(self):
                return True

        class Shifted:
            def IsIdentity(self):
                return False

        class Shape:
            def Location(self):
                return Identity()

        class Tool:
            def GetLocation(self, _label):
                return Shifted()

            def GetShape(self, _label):
                return Shape()

        tool = Tool()
        assert consume._label_shape_is_located(tool, object()) is False
        loc = consume._label_location(tool, object())
        assert loc is not None
        assert consume._location_is_identity(loc) is False


class TestGetColorLabelTypeErrorFallsBackToShape:
    """B1 / QA A2: 8.0.1 TypeError on GetColor(label) hops to shape."""

    def test_instance_and_proto_use_shape_overload(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        class Label:
            pass

        class Face:
            pass

        rgb = (0.2, 0.4, 0.8)

        class ColorTool:
            def GetColor(self, target, *args, **kwargs):
                if isinstance(target, Label):
                    raise TypeError('GetColor(label) not wrapped')
                if isinstance(target, Face):
                    return rgb
                raise TypeError(type(target).__name__)

            def GetInstanceColor(self, target, *args, **kwargs):
                raise TypeError('GetInstanceColor not wrapped')

        tool = ColorTool()
        label = Label()
        face = Face()
        monkeypatch.setattr(consume, '_color_types', lambda: ())
        monkeypatch.setattr(consume, '_empty_quantity_color', lambda: None)
        monkeypatch.setattr(
            consume, '_search_own_label', lambda *_a, **_k: label)
        got = consume._component_instance_rgb(tool, label, shape=face)
        assert got == rgb
        got = consume._proto_face_own_rgb(tool, object(), face)
        assert got == rgb

    def test_proto_search_uses_face_as_is(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        seen = []

        def search(_tool, face):
            seen.append(face)
            return None

        def identity(_face):
            raise AssertionError('Search must not strip to identity')

        monkeypatch.setattr(consume, '_search_own_label', search)
        monkeypatch.setattr(consume, '_rgb_from_color_tool', lambda *_a, **_k: (1.0, 0.0, 0.0))
        monkeypatch.setattr(consume, '_identity_located', identity)
        face = object()
        assert consume._proto_face_own_rgb(object(), object(), face) == (
            1.0, 0.0, 0.0)
        assert seen == [face]


class TestFreeIsCafAssemblyIsPerRoot:
    """#3200: an assembly root must not flag a sibling free compound."""

    def test_other_assembly_root_does_not_flag_a_compound(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        assembly_root = object()
        compound_root = object()
        assembly_shape = object()
        compound_shape = object()

        def flag(_tool, name, label):
            return name == 'IsAssembly' and label is assembly_root

        def search(_tool, shape):
            if shape is assembly_shape:
                return assembly_root
            if shape is compound_shape:
                return compound_root
            return None

        def shape_of(_tool, label):
            if label is assembly_root:
                return assembly_shape
            if label is compound_root:
                return compound_shape
            return None

        monkeypatch.setattr(
            consume, '_root_shape_labels',
            lambda _tool: [assembly_root, compound_root])
        monkeypatch.setattr(consume, '_shape_tool_flag', flag)
        monkeypatch.setattr(consume, '_search_own_label', search)
        monkeypatch.setattr(consume, '_shape_of', shape_of)
        monkeypatch.setattr(consume, '_faces_same', lambda a, b: a is b)
        tool = object()
        assert consume._free_is_caf_assembly(tool, compound_shape) is False
        assert consume._free_is_caf_assembly(tool, assembly_shape) is True

    def test_any_root_assembly_is_not_enough(self, monkeypatch):
        """The old body ignored ``free_shape`` and returned True."""
        import kenforma.geometry.step_color_consume as consume

        assembly_root = object()
        compound_shape = object()

        monkeypatch.setattr(
            consume, '_root_shape_labels', lambda _tool: [assembly_root])
        monkeypatch.setattr(
            consume, '_shape_tool_flag',
            lambda _tool, name, label: name == 'IsAssembly')
        monkeypatch.setattr(consume, '_search_own_label', lambda *_a: None)
        monkeypatch.setattr(consume, '_shape_of', lambda *_a: object())
        monkeypatch.setattr(consume, '_faces_same', lambda *_a: False)
        assert consume._free_is_caf_assembly(object(), compound_shape) is False

    def test_document_has_caf_assembly_is_any_root(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        assembly_root = object()
        monkeypatch.setattr(
            consume, '_root_shape_labels',
            lambda _tool: [assembly_root, object()])
        monkeypatch.setattr(
            consume, '_shape_tool_flag',
            lambda _tool, name, label: name == 'IsAssembly' and label is assembly_root)
        assert consume._document_has_caf_assembly(object()) is True
        monkeypatch.setattr(
            consume, '_shape_tool_flag', lambda *_a: False)
        assert consume._document_has_caf_assembly(object()) is False
        assert consume._document_has_caf_assembly(None) is False


class TestStepColourFollowups3200:
    """#3200 correctness pins that fail on the #3208 tip."""

    def test_label_entry_returns_none_not_id(self):
        import kenforma.geometry.step_color_consume as consume
        import inspect

        class Bare:
            pass

        assert consume._label_entry(Bare()) is None
        source = inspect.getsource(consume._label_entry)
        body = source.split('"""', 2)[-1]
        assert 'return id(' not in body
        assert 'id(current)' not in body
        assert consume._LABEL_ENTRY_MAX_DEPTH >= 256

    def test_label_entry_father_walk_is_depth_capped(self):
        import kenforma.geometry.step_color_consume as consume

        class Label:
            def __init__(self, tag):
                self._tag = tag

            def Tag(self):
                return self._tag

            def Father(self):
                return Label(self._tag + 1)

        key = consume._label_entry(Label(0))
        assert key[0] == 'tags'
        assert len(key[1]) == consume._LABEL_ENTRY_MAX_DEPTH

    def test_all_shape_labels_keeps_none_key_without_id_cache(
            self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        label = object()
        monkeypatch.setattr(consume, '_label_entry', lambda _label: None)
        monkeypatch.setattr(
            consume, '_root_shape_labels', lambda _tool: [label])
        monkeypatch.setattr(
            consume, '_shape_tool_flag', lambda *_a, **_k: False)
        monkeypatch.setattr(
            consume, '_subshape_labels', lambda *_a, **_k: [])
        assert consume._all_shape_labels(object()) == [label]

    def test_located_palette_skips_none_key(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        proto = object()
        face = object()
        loc = object()
        authored = (0.1, 0.2, 0.3)
        palette = {}
        monkeypatch.setattr(consume, '_label_entry', lambda _label: None)
        monkeypatch.setattr(consume, '_shape_of', lambda *_a, **_k: proto)
        monkeypatch.setattr(
            consume, '_product_style_rgb', lambda *_a, **_k: (0.5, 0.5, 0.5))
        monkeypatch.setattr(
            consume, '_proto_face_own_rgb', lambda *_a, **_k: None)
        monkeypatch.setattr(
            consume, '_authored_instance_rgb',
            lambda *_a, **_k: authored)
        monkeypatch.setattr(consume, '_is_occ_face', lambda _shape: True)
        monkeypatch.setattr(
            consume, '_apply_location', lambda shape, _loc: ('moved', shape))
        got = list(consume._located_colors_for_component(
            object(), object(), object(), object(), loc,
            palette, lambda _proto: [face]))
        assert got == [(('moved', face), authored)]
        assert palette == {}

    def test_drop_product_style_indexes_solid_faces_once(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume
        import kenforma.geometry.step_import as step_import

        class Face:
            def __init__(self, name):
                self.name = name

        solids = [object() for _ in range(3)]
        free = object()
        faces = [Face(f'p{i}') for i in range(8)]
        pairs = [(None, face) for face in faces]
        walks = {'n': 0}
        keys = {'n': 0}

        def counting_iter(shape):
            walks['n'] += 1
            return list(faces)

        def counting_key(face):
            keys['n'] += 1
            return face.name

        monkeypatch.setattr(step_import, 'iter_faces', counting_iter)
        monkeypatch.setattr(consume, '_is_occ_face', lambda shape: True)
        monkeypatch.setattr(consume, '_faces_same', lambda a, b: a is b)
        monkeypatch.setattr(consume, '_already_yielded', lambda seen, face: False)
        monkeypatch.setattr(consume, '_remember_yielded', lambda seen, face: None)
        monkeypatch.setattr(consume, '_new_face_seen', lambda: {})
        monkeypatch.setattr(
            consume, '_root_shape_labels', lambda _tool: [object()])
        monkeypatch.setattr(consume, '_shape_of', lambda *_a, **_k: free)
        monkeypatch.setattr(consume, '_iter_solids', lambda _shape: solids)
        monkeypatch.setattr(
            consume, '_rgb_from_color_tool',
            lambda _tool, target: (0.5, 0.2, 0.1) if target in solids else None)
        monkeypatch.setattr(
            consume, '_read_face_rgb',
            lambda *_a, **_k: (0.5, 0.2, 0.1))
        monkeypatch.setattr(consume, '_color_identity_key', counting_key)
        monkeypatch.setattr(consume, '_free_is_caf_assembly', lambda *_a: True)
        consume._drop_product_style_pairs(object(), object(), pairs)
        assert walks['n'] == 3, walks['n']
        # Pair keys once (8) + one GProps pass per solid face (3×8).
        assert keys['n'] == 8 + 3 * 8, keys['n']
        assert keys['n'] < 3 * 8 + 3 * 8

    def test_contrasting_paint_scans_free_shape_once(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume
        import kenforma.geometry.step_import as step_import

        free = object()
        scans = {'n': 0}

        class Face:
            pass

        def counting_iter(shape):
            scans['n'] += 1
            return [Face(), Face()]

        monkeypatch.setattr(step_import, 'iter_faces', counting_iter)
        monkeypatch.setattr(consume, '_is_occ_face', lambda shape: True)
        monkeypatch.setattr(
            consume, '_rgb_from_color_tool',
            lambda _tool, _face: (0.2, 0.4, 0.8))
        cache = []
        first = consume._cached_free_paint_rgbs(cache, object(), free)
        second = consume._cached_free_paint_rgbs(cache, object(), free)
        assert first == second == [(0.2, 0.4, 0.8)]
        assert scans['n'] == 1, scans['n']
        assert consume._free_shape_has_contrasting_paint(
            object(), free, (0.5, 0.2, 0.1), paint_rgbs=first) is True
        assert scans['n'] == 1, scans['n']

    def test_located_walk_does_not_swallow_assertion(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        def boom(*_a, **_k):
            raise AssertionError('located walk must surface')

        monkeypatch.setattr(
            consume, '_root_shape_labels', lambda _tool: [object()])
        monkeypatch.setattr(
            consume, '_shape_tool_flag',
            lambda _tool, name, _label: name == 'IsAssembly')
        monkeypatch.setattr(
            consume, '_iter_assembly_components',
            lambda *_a, **_k: [(object(), object(), object())])
        monkeypatch.setattr(
            consume, '_located_colors_for_component', boom)
        with pytest.raises(AssertionError, match='located walk must surface'):
            list(consume._assembly_located_face_colors(object(), object()))

    def test_colored_faces_does_not_swallow_located_walk_assertion(
            self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        def boom(*_a, **_k):
            raise AssertionError('colored faces must surface located walk')

        monkeypatch.setattr(consume, '_assembly_located_face_colors', boom)
        monkeypatch.setattr(consume, '_colored_face_labels', lambda *_a: [])
        with pytest.raises(
                AssertionError, match='colored faces must surface'):
            list(consume._colored_faces(object(), object(), None))

    def test_located_walk_component_enumeration_does_not_swallow_assertion(
            self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        def boom(*_a, **_k):
            raise AssertionError('component enumeration must surface')

        monkeypatch.setattr(
            consume, '_root_shape_labels', lambda _tool: [object()])
        monkeypatch.setattr(
            consume, '_shape_tool_flag',
            lambda _tool, name, _label: name == 'IsAssembly')
        monkeypatch.setattr(consume, '_iter_assembly_components', boom)
        with pytest.raises(
                AssertionError, match='component enumeration must surface'):
            list(consume._assembly_located_face_colors(object(), object()))

    def test_located_component_proto_faces_do_not_swallow_assertion(
            self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        def boom(_proto):
            raise AssertionError('proto faces must surface')

        monkeypatch.setattr(consume, '_label_entry', lambda _label: None)
        monkeypatch.setattr(consume, '_shape_of', lambda *_a, **_k: object())
        monkeypatch.setattr(
            consume, '_product_style_rgb', lambda *_a, **_k: None)
        with pytest.raises(AssertionError, match='proto faces must surface'):
            list(consume._located_colors_for_component(
                object(), object(), object(), object(), object(),
                {}, boom))

    def test_authored_instance_colour_matching_product_is_kept(
            self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        product = (0.3, 0.3, 0.3)

        class Label:
            pass

        class Shape:
            pass

        class ColorTool:
            def GetColor(self, target, *args, **kwargs):
                if isinstance(target, Label):
                    return product
                if isinstance(target, Shape):
                    return product
                return None

            def GetInstanceColor(self, target, *args, **kwargs):
                raise TypeError('GetInstanceColor not wrapped')

        monkeypatch.setattr(consume, '_color_types', lambda: ())
        monkeypatch.setattr(consume, '_empty_quantity_color', lambda: None)
        tool = ColorTool()
        got = consume._authored_instance_rgb(
            tool, Label(), Shape(), product)
        assert got == product
        hopped = consume._authored_instance_rgb(
            tool, object(), Shape(), product)
        assert hopped is None

    def test_color_index_uses_stored_centroid(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume

        class Face:
            def __init__(self, centroid):
                self.centroid = centroid

        left = Face((2.0, 5.0, 5.0))
        right = Face((18.0, 5.0, 5.0))
        monkeypatch.setattr(
            consume, '_color_identity_key',
            lambda face: ('plane', 40.0, *face.centroid))
        index = consume._S1ColorIndex([
            ('Housing.plane_0', right),
            ('Housing.plane_1', left),
        ])
        assert index.centroids['Housing.plane_1'] == (2.0, 5.0, 5.0)
        calls = {'n': 0}

        def boom_centroid(face):
            calls['n'] += 1
            if face is left:
                return face.centroid
            raise AssertionError('candidate centroid must come from the index')

        monkeypatch.setattr(consume, '_centroid_xyz', boom_centroid)
        assert consume._closest_ident_by_centroid(
            left, [('Housing.plane_0', right), ('Housing.plane_1', left)],
            index.centroids) == 'Housing.plane_1'
        assert calls['n'] == 1

    def test_public_face_identity_key_stays_exact(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume
        import kenforma.geometry.step_import as step_import

        class Face:
            def __init__(self, area, xyz):
                self.area = area
                self.xyz = xyz

        left = Face(10.0000004, (1.0000004, 2.0, 3.0))
        right = Face(10.0000001, (1.0000001, 2.0, 3.0))
        monkeypatch.setattr(
            step_import, 'face_sort_key',
            lambda face: (face.area, *face.xyz))
        monkeypatch.setattr(
            step_import, 'surface_kind_name', lambda face: 'plane')
        assert step_import.face_identity_key(left) != (
            step_import.face_identity_key(right))
        assert consume._color_identity_key(left) == consume._color_identity_key(
            right)

    def test_nested_compound_child_is_not_product_skip(self, monkeypatch):
        """Kernel N3: outer compound + inner solid is the free-compound keep."""
        import kenforma.geometry.step_color_consume as consume

        outer, solid = object(), object()
        rgb = (0.5, 0.2, 0.1)
        painted = [(object(), rgb)]
        monkeypatch.setattr(consume, '_is_occ_solid', lambda shape: shape is solid)
        monkeypatch.setattr(consume, '_is_product_style', lambda *a, **k: True)
        monkeypatch.setattr(consume, '_free_is_caf_assembly', lambda *a, **k: False)
        monkeypatch.setattr(
            consume, '_product_style_rgb', lambda *a, **k: rgb)
        monkeypatch.setattr(
            consume, '_free_shape_has_contrasting_paint',
            lambda *a, **k: False)
        assert consume._should_skip_as_product_style(
            None, outer, solid, painted) is False

    def test_flattened_compound_beside_assembly_is_kept(self, monkeypatch):
        """8.0.1 CAF flattens a single-solid free compound to that solid."""
        import kenforma.geometry.step_color_consume as consume

        solid = object()
        rgb = (0.5, 0.2, 0.1)
        painted = [(object(), rgb)]
        monkeypatch.setattr(
            consume, '_is_occ_solid', lambda shape: shape is solid)
        monkeypatch.setattr(consume, '_is_product_style', lambda *a, **k: True)
        monkeypatch.setattr(
            consume, '_free_is_caf_assembly', lambda *a, **k: False)
        monkeypatch.setattr(
            consume, '_document_has_caf_assembly', lambda *_a: True)
        assert consume._should_skip_as_product_style(
            None, solid, solid, painted, shape_tool=object()) is False
        monkeypatch.setattr(
            consume, '_document_has_caf_assembly', lambda *_a: False)
        assert consume._should_skip_as_product_style(
            None, solid, solid, painted) is True

    def test_drop_keeps_flattened_sibling_of_assembly(self, monkeypatch):
        import kenforma.geometry.step_color_consume as consume
        import kenforma.geometry.step_import as step_import

        class Face:
            def __init__(self, name):
                self.name = name

        solid = object()
        face = Face('f0')
        pairs = [(None, face)]
        monkeypatch.setattr(step_import, 'iter_faces', lambda _s: [face])
        monkeypatch.setattr(consume, '_is_occ_face', lambda _s: True)
        monkeypatch.setattr(consume, '_faces_same', lambda a, b: a is b)
        monkeypatch.setattr(
            consume, '_root_shape_labels', lambda _tool: [object()])
        monkeypatch.setattr(consume, '_shape_of', lambda *_a, **_k: solid)
        monkeypatch.setattr(consume, '_iter_solids', lambda _shape: [solid])
        monkeypatch.setattr(
            consume, '_rgb_from_color_tool',
            lambda *_a, **_k: (0.5, 0.2, 0.1))
        monkeypatch.setattr(
            consume, '_read_face_rgb',
            lambda *_a, **_k: (0.5, 0.2, 0.1))
        monkeypatch.setattr(consume, '_color_identity_key', lambda f: f.name)
        monkeypatch.setattr(consume, '_new_face_seen', list)
        monkeypatch.setattr(
            consume, '_already_yielded', lambda seen, item: item in seen)
        monkeypatch.setattr(
            consume, '_remember_yielded',
            lambda seen, item: seen.append(item) if item not in seen else None)
        monkeypatch.setattr(
            consume, '_free_is_caf_assembly', lambda *_a: False)
        monkeypatch.setattr(
            consume, '_document_has_caf_assembly', lambda *_a: True)
        assert consume._drop_product_style_pairs(
            object(), object(), pairs) == pairs
        monkeypatch.setattr(
            consume, '_document_has_caf_assembly', lambda *_a: False)
        assert consume._drop_product_style_pairs(
            object(), object(), pairs) == []


class TestColorAvailabilityProbesDoNotLeak:
    def test_source_names_the_7_9_3_errors(self):
        source = CONSUME_PY.read_text(encoding='utf-8')
        assert 'ClassNotWrappedError' in source
        assert 'ImportError' in source
        assert color_consume_available() in (True, False)
        assert consume_imported_colors(_part(), None) == 0

    def test_probe_returns_false_when_color_tool_is_not_wrapped(
            self, monkeypatch):
        """The 7.9.3 getattr raise, without needing pythonocc."""
        import sys
        import types

        from kenforma.geometry import step_color_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('ColorTool not wrapped')

        class FakeDocTool(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(consume, 'occ_available', lambda: True)
        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xcaf = types.ModuleType('OCC.Core.STEPCAFControl')
        xcaf.STEPCAFControl_Reader = object
        xdoc = types.ModuleType('OCC.Core.XCAFDoc')
        xdoc.XCAFDoc_DocumentTool = FakeDocTool
        occ_core = types.ModuleType('OCC.Core')
        occ_core.STEPCAFControl = xcaf
        occ_core.XCAFDoc = xdoc
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.STEPCAFControl', xcaf)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFDoc', xdoc)

        assert consume.color_consume_available() is False

    def test_xcaf_attr_get_not_wrapped_returns_none(self, monkeypatch):
        import sys
        import types

        from kenforma.geometry import step_color_consume as consume

        class FakeUnwrapped(Exception):
            pass

        class BoomMeta(type):
            def __getattribute__(cls, name):
                raise FakeUnwrapped('XCAFDoc_Color not wrapped')

        class FakeColor(metaclass=BoomMeta):
            pass

        monkeypatch.setattr(
            consume, '_pmi_unwrapped_errors',
            lambda: (ImportError, AttributeError, FakeUnwrapped),
        )
        xdoc = types.ModuleType('OCC.Core.XCAFDoc')
        xdoc.XCAFDoc_Color = FakeColor
        occ_core = types.ModuleType('OCC.Core')
        occ_core.XCAFDoc = xdoc
        occ = types.ModuleType('OCC')
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setitem(sys.modules, 'OCC.Core.XCAFDoc', xdoc)

        assert consume._rgb_from_xcaf_attr(object()) is None

    def test_consume_returns_zero_without_occ(self, tmp_path):
        if occ_available():
            pytest.skip('this pin is the no-OCC return')
        step = tmp_path / 'dummy.step'
        step.write_bytes(b'ISO-10303-21;dummy')
        part = _part()
        node = _foreign_body(part, step)
        assert consume_imported_colors(part, node) == 0
        assert all(face.color is None for face in part.named_faces())


class TestColourRgbGateSkipsGeometryOnlyFiles:
    """The twelve-plane two-box STEP has no COLOUR_RGB. The
    gate must fire in pure Python so CI pins the no-walk."""

    def test_geometry_only_bytes_have_no_colour_rgb(self, tmp_path):
        step = tmp_path / 'two.step'
        step.write_bytes(b'ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\n')
        assert _step_has_colour_rgb(step) is False

    def test_colour_rgb_entity_is_detected(self, tmp_path):
        step = tmp_path / 'painted.step'
        step.write_bytes(b"ISO-10303-21;COLOUR_RGB('',0.2,0.4,0.8);")
        assert _step_has_colour_rgb(step) is True

    def test_draughting_pre_defined_colour_is_detected(self, tmp_path):
        step = tmp_path / 'black.step'
        step.write_bytes(
            b"ISO-10303-21;DRAUGHTING_PRE_DEFINED_COLOUR('black');")
        assert _step_has_colour_rgb(step) is True

    def test_draughting_curve_font_is_not_a_colour(self, tmp_path):
        step = tmp_path / 'font.step'
        step.write_bytes(
            b"ISO-10303-21;DRAUGHTING_PRE_DEFINED_CURVE_FONT('continuous');")
        assert _step_has_colour_rgb(step) is False

    def test_missing_path_is_false(self):
        assert _step_has_colour_rgb(None) is False
        assert _step_has_colour_rgb('/no/such/file.step') is False

    def test_geometry_only_consume_returns_zero(self, tmp_path):
        step = tmp_path / 'plain.step'
        step.write_bytes(b'ISO-10303-21;dummy')
        part = _part()
        node = _foreign_body(part, step)
        assert _step_has_colour_rgb(step) is False
        assert consume_imported_colors(part, node) == 0
        assert all(face.color is None for face in part.named_faces())

    def test_caf_color_table_probe_is_false_without_colour_rgb(self, tmp_path):
        """Must not open ColorTool on a geometry-only file."""
        step = tmp_path / 'plain.step'
        step.write_bytes(b'ISO-10303-21;dummy')
        assert caf_color_table_has_entries(step) is False
        assert caf_color_table_has_entries(None) is False
        assert caf_color_table_has_entries('/no/such/file.step') is False

    def test_caf_color_table_probe_is_a_bool_on_colour_rgb_bytes(self, tmp_path):
        step = tmp_path / 'painted.step'
        step.write_bytes(b"ISO-10303-21;COLOUR_RGB('',0.2,0.4,0.8);")
        assert _step_has_colour_rgb(step) is True
        assert caf_color_table_has_entries(step) in (True, False)
        if not occ_available():
            assert caf_color_table_has_entries(step) is False


# ── OCC: export → import reconstructs the paint ──────────────────────────────


class TestUncolouredImportInventNothing:
    pytestmark = pytest.mark.occ

    def test_twelve_planes_two_box_import_stays_uncoloured(self, tmp_path):
        """Regression for the Lead-laptop segfault on
        ``test_import_names_twelve_planes_on_two_boxes``.

        ``STEPControl_Writer`` two boxes, no CAF colour table.
        import_step must name the twelve planes and must not
        crash in colour consume. Paint stays unset.
        """
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.gp import gp_Pnt
        from kenforma.geometry.step_import import named_import_identifiers
        from kenforma.geometry.step_import import read_step_compound

        path = tmp_path / 'two.step'
        writer = STEPControl_Writer()
        writer.Transfer(BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape(),
                        STEPControl_AsIs)
        writer.Transfer(
            BRepPrimAPI_MakeBox(gp_Pnt(30.0, 0.0, 0.0), 4.0, 5.0, 6.0).Shape(),
            STEPControl_AsIs)
        writer.Write(str(path))
        assert _step_has_colour_rgb(path) is False

        part = _part()
        part.import_step(path, name='Housing')
        planes = [f.identifier for f in part.named_faces()
                  if f.identifier.startswith('Housing.plane_')]
        assert set(planes) == {f'Housing.plane_{i}' for i in range(12)}
        assert all(face.color is None for face in part.named_faces())
        shape, n_roots = read_step_compound(path)
        assert n_roots == 2
        assert named_import_identifiers(shape, 'Housing') == [
            f'Housing.plane_{i}' for i in range(12)
        ]

    def test_default_export_import_has_no_face_colour(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import export_step

        fixture = tmp_path / 'plain.step'
        result = export_step(_box(), fixture)
        assert result.success, result.errors
        part = _part()
        part.import_step(fixture, name='Housing')
        names = [face.identifier for face in part.named_faces()]
        assert any(name.startswith('Housing.plane_') for name in names)
        assert all('Box.' not in name for name in names)
        assert all(face.color is None for face in part.named_faces())


def _colour_rgb_triples(text: str) -> list[tuple[float, float, float]]:
    import re
    found = []
    for match in re.finditer(
            r'COLOUR_RGB\s*\(\s*[^,]*\s*,\s*'
            r'([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)',
            text):
        found.append(tuple(float(match.group(i)) for i in (1, 2, 3)))
    return found


def _close_rgb(got, expected, tol=1e-4) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(got, expected))


def _step_text_has_colour(text: str) -> bool:
    return (
        'COLOUR_RGB' in text
        or 'DRAUGHTING_PRE_DEFINED_COLOUR' in text
    )


def _two_tone_box(name='two_tone') -> Part:
    part = _box(name)
    part.named_face('Box.top').set_color((0.2, 0.4, 0.8))
    part.named_face('Box.bottom').set_color((0.8, 0.1, 0.1))
    return part


def _all_faces_same_colour_box(name='all_same', rgb=(0.2, 0.4, 0.8)) -> Part:
    """User painted every named face the same colour."""
    part = _box(name)
    for face in part.named_faces():
        face.set_color(rgb)
    return part


SIX_FACE_COLOURS = (
    (0.2, 0.4, 0.8),
    (0.8, 0.1, 0.1),
    (0.1, 0.8, 0.2),
    (0.9, 0.7, 0.1),
    (0.1, 0.1, 0.9),
    (0.6, 0.2, 0.6),
)
SOLID_STYLE_RGB = (0.3, 0.3, 0.3)
PRODUCT_STYLE_RGB = (0.5, 0.2, 0.1)
ONE_FACE_RGB = (0.2, 0.4, 0.8)


_OCC_801_COLOR_CONSUME_MIN = (8, 0, 1)


def _occ_version_tuple(version):
    """``OCC.VERSION`` as an int tuple: ``'8.0.1'`` → ``(8, 0, 1)``."""
    parts = []
    for piece in str(version).split('.'):
        digits = []
        for ch in piece:
            if ch.isdigit():
                digits.append(ch)
            else:
                break
        parts.append(int(''.join(digits)) if digits else 0)
    return tuple(parts)


def _occ_version_below(version, minimum=_OCC_801_COLOR_CONSUME_MIN):
    got = _occ_version_tuple(version)
    n = max(len(got), len(minimum))
    got = got + (0,) * (n - len(got))
    minimum = minimum + (0,) * (n - len(minimum))
    return got < minimum


def _occ_801_color_consume_skip_reason(version):
    return (
        f'colour consume contract is pinned on pythonocc 8.0.1; '
        f'this runner has {version}')


def _require_occ_801_color_consume():
    """Filter-free OCC gate. Does not run the product-style skip."""
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    import OCC
    if _occ_version_below(OCC.VERSION):
        pytest.skip(_occ_801_color_consume_skip_reason(OCC.VERSION))
    if not color_consume_available():
        pytest.skip('STEPCAFControl_Reader / ColorTool missing')


class TestRequireOcc801ColorConsumeSkipsWrongVersion:
    """gpu2 (7.9.0) must skip; 8.0.1 and newer must still run."""

    def _install_fake_occ(self, monkeypatch, version, *, consume_available=True):
        import sys
        import types

        occ_core = types.ModuleType('OCC.Core')
        occ = types.ModuleType('OCC')
        occ.VERSION = version
        occ.Core = occ_core
        monkeypatch.setitem(sys.modules, 'OCC', occ)
        monkeypatch.setitem(sys.modules, 'OCC.Core', occ_core)
        monkeypatch.setattr(
            sys.modules[__name__], 'color_consume_available',
            lambda: consume_available)

    def test_version_790_skips_instead_of_asserting(self, monkeypatch):
        self._install_fake_occ(monkeypatch, '7.9.0')
        with pytest.raises(pytest.skip.Exception) as caught:
            _require_occ_801_color_consume()
        assert str(caught.value) == _occ_801_color_consume_skip_reason('7.9.0')

    @pytest.mark.parametrize('version', ('8.0.1', '8.1.0'))
    def test_at_or_above_801_does_not_skip(self, monkeypatch, version):
        self._install_fake_occ(monkeypatch, version)
        _require_occ_801_color_consume()


def _new_caf_doc():
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    return doc, shape_tool, color_tool


def _write_caf_doc(doc, path):
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPCAFControl import STEPCAFControl_Writer

    writer = STEPCAFControl_Writer()
    if hasattr(writer, 'SetColorMode'):
        writer.SetColorMode(True)
    transferred = writer.Transfer(doc)
    if transferred is False:
        raise AssertionError('STEPCAFControl_Writer.Transfer refused the document')
    status = writer.Write(str(path))
    if status is False or int(status) != int(IFSelect_RetDone):
        raise AssertionError(f'STEP write status {status}')
    return path


def _write_face_coloured_sphere(path, rgb=(0.2, 0.4, 0.8)):
    """CAF STEP of a one-face sphere painted on the face, not the solid."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere

    doc, shape_tool, color_tool = _new_caf_doc()
    sphere = BRepPrimAPI_MakeSphere(10.0).Shape()
    faces = _iter_occ_faces(sphere)
    if len(faces) != 1:
        raise AssertionError(f'sphere face count is {len(faces)}, not 1')
    free = shape_tool.AddShape(sphere, False)
    face_label = shape_tool.AddSubShape(free, faces[0])
    _set_label_color(color_tool, face_label, rgb)
    return _write_caf_doc(doc, path)


def _write_six_colour_box_with_solid_style(path):
    """Box: solid has its own colour; each of 6 faces a different colour."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    faces = _iter_occ_faces(box)
    if len(faces) != 6:
        raise AssertionError(f'box face count is {len(faces)}, not 6')
    free = shape_tool.AddShape(box, False)
    _set_label_color(color_tool, free, SOLID_STYLE_RGB)
    for face, rgb in zip(faces, SIX_FACE_COLOURS):
        face_label = shape_tool.AddSubShape(free, face)
        _set_label_color(color_tool, face_label, rgb)
    return _write_caf_doc(doc, path)


def _write_two_solid_product_and_one_face(path):
    """One free-shape compound: A product-styled, B one face painted."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box_a = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(30.0, 0.0, 0.0), 4.0, 5.0, 6.0).Shape()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, box_a)
    builder.Add(compound, box_b)
    free = shape_tool.AddShape(compound, False)
    solid_a = shape_tool.AddSubShape(free, box_a)
    _set_label_color(color_tool, solid_a, PRODUCT_STYLE_RGB)
    for face in _iter_occ_faces(box_a):
        face_label = shape_tool.AddSubShape(free, face)
        _set_label_color(color_tool, face_label, PRODUCT_STYLE_RGB)
    faces_b = _iter_occ_faces(box_b)
    if not faces_b:
        raise AssertionError('solid B has no faces')
    face_label = shape_tool.AddSubShape(free, faces_b[0])
    _set_label_color(color_tool, face_label, ONE_FACE_RGB)
    return _write_caf_doc(doc, path)


SPLIT_LEFT_RGB = (0.8, 0.1, 0.1)
SPLIT_RIGHT_RGB = (0.1, 0.1, 0.8)
COPLANAR_A_RGB = (0.9, 0.2, 0.1)
COPLANAR_B_RGB = (0.1, 0.2, 0.9)
LOOSE_FACE_RGB = (0.2, 0.8, 0.3)
COMPOUND_LABEL_RGB = (0.4, 0.5, 0.6)
INSTANCE_RGB = (0.85, 0.15, 0.05)
INSTANCE_B_RGB = (0.55, 0.05, 0.75)
PROTO_FACE_RGB = (0.05, 0.15, 0.85)
PART_B_FACE_RGB = (0.15, 0.85, 0.15)


def _face_centroid(occ_face):
    from kenforma.geometry.step_import import face_sort_key
    _area, cx, cy, cz = face_sort_key(occ_face)
    return (cx, cy, cz)


def _named_centroid(named):
    occ = named.occ_face()
    if occ is None:
        faces = named.occ_faces()
        occ = faces[0] if faces else None
    if occ is None:
        raise AssertionError(f'{named.identifier} has no OCC face')
    return _face_centroid(occ)


def _write_split_top_two_colours(path):
    """Box top split into two coplanar remnants, left red / right blue."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    slot = BRepPrimAPI_MakeBox(
        gp_Pnt(9.0, -1.0, -1.0), gp_Pnt(11.0, 11.0, 6.0)).Shape()
    cut = BRepAlgoAPI_Cut(box, slot).Shape()
    tops = []
    for face in _iter_occ_faces(cut):
        if _face_centroid(face)[2] >= 4.5:
            tops.append(face)
    if len(tops) != 2:
        raise AssertionError(f'split top count is {len(tops)}, not 2')
    tops.sort(key=lambda face: _face_centroid(face)[0])
    free = shape_tool.AddShape(cut, False)
    _set_label_color(
        color_tool, shape_tool.AddSubShape(free, tops[0]), SPLIT_LEFT_RGB)
    _set_label_color(
        color_tool, shape_tool.AddSubShape(free, tops[1]), SPLIT_RIGHT_RGB)
    return _write_caf_doc(doc, path)


def _write_coplanar_tops_two_colours(path):
    """Two boxes, same-Z tops painted differently (coplanar, not a split)."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box_a = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(30.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, box_a)
    builder.Add(compound, box_b)
    free = shape_tool.AddShape(compound, False)

    def _top_of(solid):
        tops = [face for face in _iter_occ_faces(solid)
                if _face_centroid(face)[2] >= 9.5]
        if len(tops) != 1:
            raise AssertionError(f'top count is {len(tops)}, not 1')
        return tops[0]

    _set_label_color(
        color_tool, shape_tool.AddSubShape(free, _top_of(box_a)),
        COPLANAR_A_RGB)
    _set_label_color(
        color_tool, shape_tool.AddSubShape(free, _top_of(box_b)),
        COPLANAR_B_RGB)
    return _write_caf_doc(doc, path)


def _write_solid_plus_loose_painted_face(path):
    """Compound: unpainted solid plus one loose painted face."""
    from kenforma.export.step import _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    loose = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 50.0), gp_Dir(0.0, 0.0, 1.0)),
        0.0, 8.0, 0.0, 6.0,
    ).Face()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, box)
    builder.Add(compound, loose)
    free = shape_tool.AddShape(compound, False)
    face_label = shape_tool.AddSubShape(free, loose)
    _set_label_color(color_tool, face_label, LOOSE_FACE_RGB)
    return _write_caf_doc(doc, path)


def _write_compound_label_and_faces_same_rgb(path):
    """Free compound coloured X, solids none, every face painted X."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box_a = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(30.0, 0.0, 0.0), 4.0, 5.0, 6.0).Shape()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, box_a)
    builder.Add(compound, box_b)
    free = shape_tool.AddShape(compound, False)
    _set_label_color(color_tool, free, COMPOUND_LABEL_RGB)
    for face in _iter_occ_faces(compound):
        face_label = shape_tool.AddSubShape(free, face)
        _set_label_color(color_tool, face_label, COMPOUND_LABEL_RGB)
    return _write_caf_doc(doc, path)


def _write_solid_plus_loose_painted_shell(path):
    """Compound: unpainted solid plus a loose shell with painted faces."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    loose_box = BRepPrimAPI_MakeBox(
        gp_Pnt(0.0, 0.0, 50.0), 8.0, 6.0, 2.0,
    ).Shape()
    walk = TopExp_Explorer(loose_box, TopAbs_SHELL)
    if not walk.More():
        raise AssertionError('loose box has no shell')
    shell = walk.Current()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, box)
    builder.Add(compound, shell)
    free = shape_tool.AddShape(compound, False)
    painted = 0
    for face in _iter_occ_faces(shell):
        face_label = shape_tool.AddSubShape(free, face)
        _set_label_color(color_tool, face_label, LOOSE_FACE_RGB)
        painted += 1
    if painted == 0:
        raise AssertionError('loose shell has no faces')
    return _write_caf_doc(doc, path)


def _write_compound_colour_and_unpainted_loose_face(path):
    """Compound coloured X; solid and loose face have no own paint."""
    from kenforma.export.step import _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    loose = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 50.0), gp_Dir(0.0, 0.0, 1.0)),
        0.0, 8.0, 0.0, 6.0,
    ).Face()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, box)
    builder.Add(compound, loose)
    free = shape_tool.AddShape(compound, False)
    _set_label_color(color_tool, free, COMPOUND_LABEL_RGB)
    shape_tool.AddSubShape(free, loose)
    return _write_caf_doc(doc, path)


def _add_caf_component(shape_tool, assembly, proto, loc):
    """``AddComponent`` returning the component label when the wrap does."""
    add = getattr(shape_tool, 'AddComponent', None)
    if not callable(add):
        raise AssertionError('ShapeTool.AddComponent missing')
    try:
        return add(assembly, proto, loc)
    except TypeError:
        shape = shape_tool.GetShape(proto)
        return add(assembly, shape, loc)


def _write_two_instance_translated_assembly(path):
    """Painted proto z=0 face at (5, 5, 0); identity plus two translations.

    The proto face is ``COLOUR_RGB`` / ``LOOSE_FACE_RGB``. An identity
    instance keeps that face at (5, 5, 0); translations land at
    (25, 5, 0) and (65, 5, 0). A coplanar but non-coincident
    unlocated box sits on z=0 at x=40..50 so identity-key
    fallback cannot steal the paint.
    """
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    proto = shape_tool.AddShape(box, False)
    bottoms = [
        face for face in _iter_occ_faces(box)
        if abs(_face_centroid(face)[2]) <= 1e-6
    ]
    if len(bottoms) != 1:
        raise AssertionError(
            f'prototype z=0 face count is {len(bottoms)}, not 1')
    if abs(_face_centroid(bottoms[0])[0] - 5.0) > 1e-6:
        raise AssertionError(
            f'prototype z=0 centroid is {_face_centroid(bottoms[0])}, '
            f'not (5, 5, 0)')
    _set_label_color(
        color_tool, shape_tool.AddSubShape(proto, bottoms[0]), LOOSE_FACE_RGB)
    # Coplanar with the z=0 bottoms, not coincident (x=40..50).
    unlocated = BRepPrimAPI_MakeBox(
        gp_Pnt(40.0, 0.0, 0.0), 10.0, 10.0, 4.0,
    ).Shape()
    shape_tool.AddShape(unlocated, False)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    _add_caf_component(shape_tool, assembly, proto, TopLoc_Location())
    for dx in (20.0, 60.0):
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx, 0.0, 0.0))
        _add_caf_component(
            shape_tool, assembly, proto, TopLoc_Location(trsf))
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _write_assembly_plus_free_compound(path):
    """Assembly root plus a free compound whose child solid keeps paint.

    The compound is not an assembly. Its child solid is product-styled
    X with faces X and no contrasting paint. Treating any root as an
    assembly would drop that child as product style (#3200 / Kernel
    N3 restore of the 82dafb78-weakened pin).
    """
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec

    doc, shape_tool, color_tool = _new_caf_doc()
    proto_box = BRepPrimAPI_MakeBox(6.0, 6.0, 6.0).Shape()
    proto = shape_tool.AddShape(proto_box, False)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    for dx in (0.0, 15.0):
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx, 80.0, 0.0))
        _add_caf_component(
            shape_tool, assembly, proto, TopLoc_Location(trsf))
    child = BRepPrimAPI_MakeBox(
        gp_Pnt(100.0, 0.0, 0.0), 10.0, 10.0, 10.0,
    ).Shape()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, child)
    free = shape_tool.AddShape(compound, False)
    _set_label_color(
        color_tool, shape_tool.AddSubShape(free, child), PRODUCT_STYLE_RGB)
    for face in _iter_occ_faces(child):
        _set_label_color(
            color_tool, shape_tool.AddSubShape(free, face), PRODUCT_STYLE_RGB)
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _write_assembly_plus_nested_compound(path):
    """Assembly plus compound(compound(solid X + faces X)) at x≥200."""
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec

    doc, shape_tool, color_tool = _new_caf_doc()
    proto_box = BRepPrimAPI_MakeBox(6.0, 6.0, 6.0).Shape()
    proto = shape_tool.AddShape(proto_box, False)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(0.0, 80.0, 0.0))
    _add_caf_component(
        shape_tool, assembly, proto, TopLoc_Location(trsf))
    child = BRepPrimAPI_MakeBox(
        gp_Pnt(200.0, 0.0, 0.0), 10.0, 10.0, 10.0,
    ).Shape()
    inner = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(inner)
    builder.Add(inner, child)
    outer = TopoDS_Compound()
    builder.MakeCompound(outer)
    builder.Add(outer, inner)
    free = shape_tool.AddShape(outer, False)
    _set_label_color(
        color_tool, shape_tool.AddSubShape(free, child), PRODUCT_STYLE_RGB)
    for face in _iter_occ_faces(child):
        _set_label_color(
            color_tool, shape_tool.AddSubShape(free, face), PRODUCT_STYLE_RGB)
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _write_rotated_instance_colour_assembly(path):
    """Unpainted proto; one component rotated 90° about Z with INSTANCE_RGB."""
    from kenforma.export.step import _set_label_color
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    proto = shape_tool.AddShape(box, False)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    rot = gp_Trsf()
    rot.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                    0.5 * 3.141592653589793)
    comp = _add_caf_component(
        shape_tool, assembly, proto, TopLoc_Location(rot))
    if comp is None or comp is True or comp is False:
        raise AssertionError('AddComponent did not return the rotated label')
    _set_label_color(color_tool, comp, INSTANCE_RGB)
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _write_two_part_ap242_assembly(path, *, instance_b=False):
    """Two-part AP242 assembly: A instanced twice, B once.

    Part A proto z=0 face is ``PROTO_FACE_RGB``. The instance at
    +20 mm is coloured ``INSTANCE_RGB`` on the component label.
    The instance at +60 mm has no instance colour unless
    ``instance_b`` is set (A4: ``INSTANCE_B_RGB``). Part B has one
    painted face (``PART_B_FACE_RGB``).
    """
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec

    doc, shape_tool, color_tool = _new_caf_doc()
    box_a = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    proto_a = shape_tool.AddShape(box_a, False)
    bottoms = [
        face for face in _iter_occ_faces(box_a)
        if abs(_face_centroid(face)[2]) <= 1e-6
    ]
    if len(bottoms) != 1:
        raise AssertionError(
            f'part A z=0 face count is {len(bottoms)}, not 1')
    _set_label_color(
        color_tool, shape_tool.AddSubShape(proto_a, bottoms[0]),
        PROTO_FACE_RGB)
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 40.0, 0.0), 8.0, 8.0, 8.0).Shape()
    proto_b = shape_tool.AddShape(box_b, False)
    tops_b = [
        face for face in _iter_occ_faces(box_b)
        if _face_centroid(face)[2] >= 7.5
    ]
    if len(tops_b) != 1:
        raise AssertionError(f'part B top count is {len(tops_b)}, not 1')
    _set_label_color(
        color_tool, shape_tool.AddSubShape(proto_b, tops_b[0]),
        PART_B_FACE_RGB)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    trsf20 = gp_Trsf()
    trsf20.SetTranslation(gp_Vec(20.0, 0.0, 0.0))
    comp20 = _add_caf_component(
        shape_tool, assembly, proto_a, TopLoc_Location(trsf20))
    if comp20 is None or comp20 is True or comp20 is False:
        raise AssertionError('AddComponent did not return the instance label')
    _set_label_color(color_tool, comp20, INSTANCE_RGB)
    trsf60 = gp_Trsf()
    trsf60.SetTranslation(gp_Vec(60.0, 0.0, 0.0))
    comp60 = _add_caf_component(
        shape_tool, assembly, proto_a, TopLoc_Location(trsf60))
    if comp60 is None or comp60 is True or comp60 is False:
        raise AssertionError('AddComponent did not return the +60 label')
    if instance_b:
        _set_label_color(color_tool, comp60, INSTANCE_B_RGB)
    _add_caf_component(shape_tool, assembly, proto_b, TopLoc_Location())
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _write_compound_translated_proto_assembly(path):
    """Proto is a compound of a translated box, instanced again.

    Inner box is ``Moved`` by +30 mm X so its faces carry a
    non-identity Location. The instance is +40 mm Y. ``Moved``
    lands the painted bottom at (35, 45, 0); ``Located`` would
    put it at (5, 45, 0). A second instance is rotated 90° about
    Z: ``Moved`` lands at (-5, 35, 0), ``Located`` at (-5, 5, 0).
    """
    from kenforma.export.step import _iter_occ_faces, _set_label_color
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    proto_trsf = gp_Trsf()
    proto_trsf.SetTranslation(gp_Vec(30.0, 0.0, 0.0))
    inner = box.Moved(TopLoc_Location(proto_trsf))
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, inner)
    proto = shape_tool.AddShape(compound, False)
    bottoms = [
        face for face in _iter_occ_faces(inner)
        if abs(_face_centroid(face)[2]) <= 1e-6
    ]
    if len(bottoms) != 1:
        raise AssertionError(
            f'located-proto z=0 face count is {len(bottoms)}, not 1')
    centroid = _face_centroid(bottoms[0])
    if abs(centroid[0] - 35.0) > 1e-6 or abs(centroid[1] - 5.0) > 1e-6:
        raise AssertionError(
            f'located-proto z=0 centroid is {centroid}, not (35, 5, 0)')
    _set_label_color(
        color_tool, shape_tool.AddSubShape(proto, bottoms[0]), LOOSE_FACE_RGB)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    inst_trsf = gp_Trsf()
    inst_trsf.SetTranslation(gp_Vec(0.0, 40.0, 0.0))
    _add_caf_component(
        shape_tool, assembly, proto, TopLoc_Location(inst_trsf))
    rot = gp_Trsf()
    rot.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                    0.5 * 3.141592653589793)
    _add_caf_component(shape_tool, assembly, proto, TopLoc_Location(rot))
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _write_solid_only_proto_assembly(path):
    """Proto has only a solid colour; instances must stay unpainted."""
    from kenforma.export.step import _set_label_color
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.gp import gp_Trsf, gp_Vec

    doc, shape_tool, color_tool = _new_caf_doc()
    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    proto = shape_tool.AddShape(box, False)
    _set_label_color(color_tool, proto, SOLID_STYLE_RGB)
    new_shape = getattr(shape_tool, 'NewShape', None)
    if not callable(new_shape):
        raise AssertionError('ShapeTool.NewShape missing')
    assembly = new_shape()
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(20.0, 0.0, 0.0))
    _add_caf_component(shape_tool, assembly, proto, TopLoc_Location(trsf))
    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()
    return _write_caf_doc(doc, path)


def _read_caf_doc(path):
    """Re-read a written CAF STEP for fixture-premise asserts."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    reader = STEPCAFControl_Reader()
    if hasattr(reader, 'SetColorMode'):
        reader.SetColorMode(True)
    status = reader.ReadFile(str(path))
    if status is False or int(status) != int(IFSelect_RetDone):
        raise AssertionError(f'STEPCAFControl_Reader refused {path}: {status}')
    transferred = reader.Transfer(doc)
    if transferred is False:
        raise AssertionError(f'STEPCAFControl_Reader.Transfer refused {path}')
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    return doc, shape_tool, color_tool


def _assert_located_fixture_premises(path):
    """QA A1: located fixture survives write → CAF read."""
    import kenforma.geometry.step_color_consume as consume
    from kenforma.geometry.step_import import iter_faces

    _doc, shape_tool, color_tool = _read_caf_doc(path)
    roots = consume._root_shape_labels(shape_tool)
    assert roots, 'located fixture has no free shapes'
    assembly_root = None
    for root in roots:
        if consume._shape_tool_flag(shape_tool, 'IsAssembly', root):
            assembly_root = root
            break
    assert assembly_root is not None, 'located fixture has no assembly root'
    comps = consume._component_labels(shape_tool, assembly_root)
    assert len(comps) == 3, f'located fixture component count is {len(comps)}, not 3'
    # CAF read-back may keep a non-identity Location object on the
    # identity instance. "Located" here means a non-zero translation.
    located = []
    txs = []
    for comp in comps:
        loc = consume._label_location(shape_tool, comp)
        dx = dy = dz = 0.0
        if loc is not None:
            try:
                part = loc.Transformation().TranslationPart()
                dx = float(part.X())
                dy = float(part.Y())
                dz = float(part.Z())
            except Exception:                      # noqa: BLE001
                pass
        txs.append((dx, dy, dz))
        if abs(dx) > 1e-3 or abs(dy) > 1e-3 or abs(dz) > 1e-3:
            located.append(comp)
    assert len(located) == 2, (
        f'located fixture located components: {len(located)}, not 2; '
        f'translations={txs}')
    proto_rgb = None
    for _comp, referred, _loc in consume._iter_assembly_components(
            shape_tool, assembly_root):
        proto = consume._shape_of(shape_tool, referred)
        if proto is None:
            continue
        for face in iter_faces(proto):
            if not consume._is_occ_face(face):
                continue
            centroid = _face_centroid(face)
            if abs(centroid[2]) > 1e-6:
                continue
            rgb = consume._proto_face_own_rgb(color_tool, shape_tool, face)
            if rgb is not None and _close_rgb(rgb, LOOSE_FACE_RGB):
                proto_rgb = rgb
                break
        if proto_rgb is not None:
            break
    assert proto_rgb is not None, (
        'located proto bottom colour is not readable on 8.0.1 '
        'through _proto_face_own_rgb')


def _assert_free_compound_fixture_premises(path):
    """QA A1: free-compound fixture survives write → CAF read."""
    import kenforma.geometry.step_color_consume as consume

    _doc, shape_tool, _color_tool = _read_caf_doc(path)
    roots = consume._root_shape_labels(shape_tool)
    assert len(roots) == 2, (
        f'free-compound fixture free-shape count is {len(roots)}, not 2')
    assembly_roots = [
        root for root in roots
        if consume._shape_tool_flag(shape_tool, 'IsAssembly', root)
    ]
    assert assembly_roots, 'free-compound fixture has no assembly root'
    compound_root = None
    for root in roots:
        shape = consume._shape_of(shape_tool, root)
        if shape is None:
            continue
        try:
            from kenforma.geometry.step_import import iter_faces
            faces = [f for f in iter_faces(shape) if consume._is_occ_face(f)]
        except Exception as exc:                   # noqa: BLE001
            raise AssertionError(f'free-compound root walk failed: {exc}')
        if any(_face_centroid(face)[0] >= 99.0 for face in faces):
            compound_root = root
            compound_shape = shape
            break
    assert compound_root is not None, (
        'free-compound fixture has no compound root at x≥100')
    is_asm = consume._shape_tool_flag(shape_tool, 'IsAssembly', compound_root)
    assert is_asm is False, (
        f'compound root has IsAssembly {is_asm}; change '
        f'_free_is_caf_assembly if CAF re-read it as an assembly')
    assert consume._free_is_caf_assembly(shape_tool, compound_shape) is False, (
        'compound root must not be treated as a CAF assembly')


def _assert_nested_compound_fixture_premises(path):
    """Kernel B2: nested compound survives write → CAF read."""
    import kenforma.geometry.step_color_consume as consume
    from OCC.Core.TopAbs import TopAbs_COMPOUND, TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopoDS import TopoDS_Iterator

    _doc, shape_tool, _color_tool = _read_caf_doc(path)
    roots = consume._root_shape_labels(shape_tool)
    assert len(roots) == 2, (
        f'nested-compound fixture free-shape count is {len(roots)}, not 2')
    assembly_roots = [
        root for root in roots
        if consume._shape_tool_flag(shape_tool, 'IsAssembly', root)
    ]
    assert assembly_roots, 'nested-compound fixture has no assembly root'
    compound_root = None
    compound_shape = None
    for root in roots:
        shape = consume._shape_of(shape_tool, root)
        if shape is None:
            continue
        try:
            from kenforma.geometry.step_import import iter_faces
            faces = [f for f in iter_faces(shape) if consume._is_occ_face(f)]
        except Exception as exc:                   # noqa: BLE001
            raise AssertionError(f'nested-compound root walk failed: {exc}')
        if any(_face_centroid(face)[0] >= 199.0 for face in faces):
            compound_root = root
            compound_shape = shape
            break
    assert compound_root is not None, (
        'nested-compound fixture has no compound root at x≥199')
    is_asm = consume._shape_tool_flag(shape_tool, 'IsAssembly', compound_root)
    assert is_asm is False, (
        f'nested compound root has IsAssembly {is_asm}; CAF flattened '
        f'or re-read it as an assembly')
    assert consume._free_is_caf_assembly(shape_tool, compound_shape) is False, (
        'nested compound root must not be treated as a CAF assembly')
    solid_type = int(TopAbs_SOLID)
    compound_type = int(TopAbs_COMPOUND)
    shell_type = int(TopAbs_SHELL)
    try:
        root_type = int(compound_shape.ShapeType())
    except Exception:                              # noqa: BLE001
        root_type = None
    # 8.0.1 STEPCAF write/read flattens compound(compound(solid))
    # to that solid (iterator child is SHELL). Nesting is pinned
    # in the no-OCC unit test; when CAF keeps a compound-of-
    # compound, prove it here.
    if root_type == solid_type:
        return
    direct = []
    walk = TopoDS_Iterator(compound_shape)
    while walk.More():
        direct.append(walk.Value())
        walk.Next()
    assert direct, 'nested compound root has no first-level children'
    types = [int(child.ShapeType()) for child in direct]
    if any(kind == solid_type for kind in types):
        return
    if any(kind == shell_type for kind in types):
        return
    inners = [
        child for child in direct
        if int(child.ShapeType()) == compound_type
    ]
    assert inners, (
        f'first-level child of the nested root is not TopAbs_COMPOUND '
        f'(types={types})')
    inner_solids = []
    inner_walk = TopoDS_Iterator(inners[0])
    while inner_walk.More():
        child = inner_walk.Value()
        if int(child.ShapeType()) == solid_type:
            inner_solids.append(child)
        inner_walk.Next()
    assert inner_solids, (
        'inner compound has no solid child; nesting did not survive CAF read')


def _assert_rotated_instance_fixture_premises(path):
    """OCC: INSTANCE_RGB survives write → CAF read on the rotated component."""
    import kenforma.geometry.step_color_consume as consume

    _doc, shape_tool, color_tool = _read_caf_doc(path)
    roots = [
        root for root in consume._root_shape_labels(shape_tool)
        if consume._shape_tool_flag(shape_tool, 'IsAssembly', root)
    ]
    assert roots, 'rotated-instance fixture has no assembly root'
    found = False
    for root in roots:
        for comp, _referred, loc in consume._iter_assembly_components(
                shape_tool, root):
            assert loc is not None and not consume._location_is_identity(loc), (
                'rotated component Location was identity after CAF read')
            rgb = consume._component_instance_rgb(
                color_tool, comp, consume._shape_of(shape_tool, comp))
            assert rgb is not None, (
                'rotated component has no INSTANCE_RGB through '
                '_component_instance_rgb')
            assert _close_rgb(rgb, INSTANCE_RGB), rgb
            found = True
    assert found, 'rotated-instance fixture has no component'


def _assert_two_part_fixture_premises(path, *, require_instance_b=False):
    """QA A1: two-part fixture instance / proto colours survive CAF read."""
    import kenforma.geometry.step_color_consume as consume
    from kenforma.geometry.step_import import iter_faces

    _doc, shape_tool, color_tool = _read_caf_doc(path)
    roots = [
        root for root in consume._root_shape_labels(shape_tool)
        if consume._shape_tool_flag(shape_tool, 'IsAssembly', root)
    ]
    assert roots, 'two-part fixture has no assembly root'
    found_instance = False
    found_instance_b = False
    found_proto = False
    for root in roots:
        for comp, referred, loc in consume._iter_assembly_components(
                shape_tool, root):
            dx = 0.0
            if loc is not None:
                try:
                    trsf = loc.Transformation()
                    dx = float(trsf.TranslationPart().X())
                except Exception:                  # noqa: BLE001
                    dx = 0.0
            instance_rgb = consume._component_instance_rgb(
                color_tool, comp, consume._shape_of(shape_tool, comp))
            if 15.0 <= dx <= 25.0:
                assert instance_rgb is not None, (
                    '+20 component has no INSTANCE_RGB through '
                    '_component_instance_rgb')
                assert _close_rgb(instance_rgb, INSTANCE_RGB), instance_rgb
                found_instance = True
            if 55.0 <= dx <= 65.0 and instance_rgb is not None:
                if _close_rgb(instance_rgb, INSTANCE_B_RGB):
                    found_instance_b = True
            proto = consume._shape_of(shape_tool, referred)
            if proto is None:
                continue
            for face in iter_faces(proto):
                if not consume._is_occ_face(face):
                    continue
                centroid = _face_centroid(face)
                if abs(centroid[2]) > 1e-6 or centroid[1] > 15.0:
                    continue
                rgb = consume._proto_face_own_rgb(
                    color_tool, shape_tool, face)
                if rgb is not None and _close_rgb(rgb, PROTO_FACE_RGB):
                    found_proto = True
    assert found_instance, (
        '+20 INSTANCE_RGB is not readable through _component_instance_rgb')
    assert found_proto, (
        'part A bottom PROTO_FACE_RGB is not readable through '
        '_proto_face_own_rgb')
    if require_instance_b:
        assert found_instance_b, (
            '+60 INSTANCE_B_RGB is not readable through '
            '_component_instance_rgb')


class TestPmiImportReconstructsNamedFaceColor:
    pytestmark = pytest.mark.occ

    def _export_painted(self, tmp_path, filename, part=None, rgb=(0.2, 0.4, 0.8)):
        _require_occ_801_color_consume()
        from kenforma.export.step import export_step

        fixture = tmp_path / filename
        result = export_step(part or _painted_box(rgb=rgb), fixture)
        assert result.success, result.errors
        text = fixture.read_text(errors='replace', encoding='utf-8')
        if not _step_text_has_colour(text):
            pytest.skip(
                'writer did not emit COLOUR_RGB or '
                'DRAUGHTING_PRE_DEFINED_COLOUR')
        return fixture

    def _import_painted(self, tmp_path, filename, rgb=(0.2, 0.4, 0.8)):
        fixture = self._export_painted(tmp_path, filename, rgb=rgb)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert painted, (
            'consume painted no S1 name on an 8.0.1 ColorTool file'
        )
        return part, painted

    def test_coloured_named_face_lands_on_an_s1_name(self, tmp_path):
        """When XCAF colours exist, export→import must paint."""
        part, painted = self._import_painted(tmp_path, 'painted.step')
        assert len(painted) == 1
        face = painted[0]
        assert face.identifier.startswith('Housing.')
        assert 'Box.' not in face.identifier
        assert face.color == pytest.approx((0.2, 0.4, 0.8), abs=1e-4)
        names = [f.identifier for f in part.named_faces()]
        assert all('Box.' not in name for name in names)
        assert sum(1 for f in part.named_faces() if f.color is not None) == 1

    def test_black_paint_is_not_treated_as_unset(self, tmp_path):
        part, painted = self._import_painted(
            tmp_path, 'black.step', rgb=(0.0, 0.0, 0.0))
        assert len(painted) == 1
        assert painted[0].color == pytest.approx((0.0, 0.0, 0.0), abs=1e-4)

    def test_two_coloured_faces_both_land(self, tmp_path):
        fixture = self._export_painted(
            tmp_path, 'two-tone.step', part=_two_tone_box())
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 2, [f.identifier for f in painted]
        triples = [tuple(f.color) for f in painted]
        assert any(_close_rgb(t, (0.2, 0.4, 0.8)) for t in triples)
        assert any(_close_rgb(t, (0.8, 0.1, 0.1)) for t in triples)
        assert all(f.identifier.startswith('Housing.') for f in painted)
        assert all('Box.' not in f.identifier for f in painted)

    def test_all_faces_same_colour_keeps_the_paint(self, tmp_path):
        """A user who painted every face the same is not product style."""
        fixture = self._export_painted(
            tmp_path, 'all-same.step', part=_all_faces_same_colour_box())
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert painted, (
            'all-faces-same paint was dropped as if it were product style'
        )
        assert len(painted) == 6, [f.identifier for f in painted]
        assert all(
            _close_rgb(tuple(f.color), (0.2, 0.4, 0.8)) for f in painted
        )
        assert all(f.identifier.startswith('Housing.') for f in painted)
        assert all('Box.' not in f.identifier for f in painted)

    def test_single_face_sphere_keeps_the_paint(self, tmp_path):
        """A one-face solid with face-level colour is not product style."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'sphere.step'
        _write_face_coloured_sphere(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert painted, 'single-face sphere colour was dropped'
        assert len(painted) == 1
        assert painted[0].identifier.startswith('Housing.')
        assert painted[0].color == pytest.approx((0.2, 0.4, 0.8), abs=1e-4)

    def test_six_different_face_colours_on_a_coloured_solid(self, tmp_path):
        """Solid colour plus 6 distinct face colours: all 6 faces keep paint."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'six-tone.step'
        _write_six_colour_box_with_solid_style(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 6, [f.identifier for f in painted]
        got = [tuple(f.color) for f in painted]
        for expected in SIX_FACE_COLOURS:
            assert any(_close_rgb(t, expected) for t in got), (expected, got)
        assert all(f.identifier.startswith('Housing.') for f in painted)
        assert not any(_close_rgb(t, SOLID_STYLE_RGB) for t in got)

    def test_two_solids_product_style_and_one_painted_face(self, tmp_path):
        """Product-styled solid A is skipped; solid B keeps exactly one face."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'two-solid.step'
        _write_two_solid_product_and_one_face(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 1, [(f.identifier, f.color) for f in painted]
        assert painted[0].identifier.startswith('Housing.')
        assert painted[0].color == pytest.approx(ONE_FACE_RGB, abs=1e-4)
        unpainted = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.') and f.color is None
        ]
        assert len(unpainted) == 11, len(unpainted)

    def test_split_face_keeps_colour_on_each_piece(self, tmp_path):
        """B3: split top remnants keep left/right colours, not a swap."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'split-top.step'
        _write_split_top_two_colours(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 2, [(f.identifier, f.color) for f in painted]
        painted.sort(key=lambda face: _named_centroid(face)[0])
        assert painted[0].color == pytest.approx(SPLIT_LEFT_RGB, abs=1e-4)
        assert painted[1].color == pytest.approx(SPLIT_RIGHT_RGB, abs=1e-4)
        assert _named_centroid(painted[0])[0] < _named_centroid(painted[1])[0]

    def test_coplanar_faces_do_not_swap_colours(self, tmp_path):
        """B3: two same-Z tops keep their own colours."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'coplanar-tops.step'
        _write_coplanar_tops_two_colours(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 2, [(f.identifier, f.color) for f in painted]
        painted.sort(key=lambda face: _named_centroid(face)[0])
        assert painted[0].color == pytest.approx(COPLANAR_A_RGB, abs=1e-4)
        assert painted[1].color == pytest.approx(COPLANAR_B_RGB, abs=1e-4)
        assert _named_centroid(painted[0])[0] < 15.0
        assert _named_centroid(painted[1])[0] > 25.0

    def test_mixed_compound_walks_loose_painted_face(self, tmp_path):
        """OCC comment 1: solid + loose face still consumes the loose paint."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'mixed-loose.step'
        _write_solid_plus_loose_painted_face(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 1, [(f.identifier, f.color) for f in painted]
        assert painted[0].color == pytest.approx(LOOSE_FACE_RGB, abs=1e-4)
        assert abs(_named_centroid(painted[0])[2] - 50.0) <= 1e-3

    def test_compound_label_colour_does_not_drop_matching_faces(self, tmp_path):
        """Compound X + uncoloured solids + faces X keeps the faces."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'compound-label.step'
        _write_compound_label_and_faces_same_rgb(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert len(painted) == 12, [(f.identifier, f.color) for f in painted]
        assert all(
            _close_rgb(tuple(f.color), COMPOUND_LABEL_RGB) for f in painted)

    def test_mixed_compound_walks_loose_painted_shell(self, tmp_path):
        """QA2 A2: solid + loose painted shell consumes the shell only."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'mixed-shell.step'
        _write_solid_plus_loose_painted_shell(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert painted, 'loose shell colours were not consumed'
        assert all(
            _close_rgb(tuple(f.color), LOOSE_FACE_RGB) for f in painted)
        for face in painted:
            assert _named_centroid(face)[2] >= 49.0, _named_centroid(face)
        solid_faces = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
            and _named_centroid(f)[2] < 15.0
        ]
        assert solid_faces, 'solid faces were not imported'
        assert all(f.color is None for f in solid_faces), [
            (f.identifier, f.color) for f in solid_faces]

    def test_loose_unpainted_face_does_not_inherit_compound_colour(
            self, tmp_path):
        """OCC (3): Search must not paint a loose face from the compound."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'compound-inherit.step'
        _write_compound_colour_and_unpainted_loose_face(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert painted == [], [(f.identifier, f.color) for f in painted]
        loose = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
            and abs(_named_centroid(f)[2] - 50.0) <= 1e-3
        ]
        assert loose, 'loose face was not imported'
        assert all(f.color is None for f in loose)

    def test_located_assembly_instances_get_paint(self, tmp_path):
        """Located instances consume the proto (5, 5, 0) face (#3200 QA2 N1)."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'located-asm.step'
        _write_two_instance_translated_assembly(fixture)
        _assert_located_fixture_premises(fixture)
        text = fixture.read_text(errors='replace', encoding='utf-8')
        assert 'COLOUR_RGB' in text
        triples = _colour_rgb_triples(text)
        assert any(_close_rgb(t, LOOSE_FACE_RGB) for t in triples), triples
        part = _part()
        part.import_step(fixture, name='Housing')
        imported = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
        ]
        assert imported, 'located-assembly fixture imported no faces'
        painted = [f for f in imported if f.color is not None]
        assert len(painted) == 3, [
            (f.identifier, _named_centroid(f), f.color) for f in painted
        ]
        bottoms = []
        for face in painted:
            centroid = _named_centroid(face)
            assert _close_rgb(tuple(face.color), LOOSE_FACE_RGB), (
                face.identifier, face.color)
            assert abs(centroid[1] - 5.0) <= 1e-3, centroid
            assert abs(centroid[2] - 0.0) <= 1e-3, centroid
            bottoms.append(centroid[0])
        xs = sorted(bottoms)
        assert all(
            any(abs(got - expected) <= 1e-3 for got in xs)
            for expected in (5.0, 25.0, 65.0)
        ), xs
        assert len(xs) == 3, xs
        decoy = [
            f for f in imported
            if 40.0 <= _named_centroid(f)[0] <= 50.0
            and abs(_named_centroid(f)[2]) <= 1e-3
        ]
        assert decoy, 'coplanar non-coincident decoy was not imported'
        assert all(f.color is None for f in decoy), [
            (f.identifier, _named_centroid(f), f.color) for f in decoy
        ]

    def test_free_compound_keeps_paint_beside_an_assembly(self, tmp_path):
        """#3200: ``_free_is_caf_assembly`` is per root, not any-root."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'asm-plus-compound.step'
        _write_assembly_plus_free_compound(fixture)
        _assert_free_compound_fixture_premises(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        compound_faces = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
            and _named_centroid(f)[0] >= 99.0
        ]
        assert len(compound_faces) == 6, [
            (f.identifier, _named_centroid(f)) for f in compound_faces
        ]
        painted = [f for f in compound_faces if f.color is not None]
        assert len(painted) == 6, [(f.identifier, f.color) for f in painted]
        assert all(
            _close_rgb(tuple(f.color), PRODUCT_STYLE_RGB) for f in painted)
        assembly_faces = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
            and _named_centroid(f)[1] >= 80.0
        ]
        assert len(assembly_faces) == 12, [
            (f.identifier, _named_centroid(f)) for f in assembly_faces
        ]
        assert all(f.color is None for f in assembly_faces), [
            (f.identifier, f.color) for f in assembly_faces if f.color
        ]

    def test_nested_compound_keeps_product_style_one_level_down(
            self, tmp_path):
        """#3200 Kernel N3: compound(compound(solid X + faces X)) keeps paint."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'nested-compound.step'
        _write_assembly_plus_nested_compound(fixture)
        _assert_nested_compound_fixture_premises(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        nested = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
            and _named_centroid(f)[0] >= 199.0
        ]
        assert len(nested) == 6, [
            (f.identifier, _named_centroid(f)) for f in nested
        ]
        painted = [f for f in nested if f.color is not None]
        assert len(painted) == 6, [(f.identifier, f.color) for f in painted]
        assert all(
            _close_rgb(tuple(f.color), PRODUCT_STYLE_RGB) for f in painted)

    def test_rotated_instance_colour_paints_rotated_faces(self, tmp_path):
        """#3200: rotated Location pin for per-component colour."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'rotated-instance.step'
        _write_rotated_instance_colour_assembly(fixture)
        _assert_rotated_instance_fixture_premises(fixture)
        text = fixture.read_text(errors='replace', encoding='utf-8')
        assert 'COLOUR_RGB' in text
        triples = _colour_rgb_triples(text)
        assert any(_close_rgb(t, INSTANCE_RGB) for t in triples), triples
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.') and f.color is not None
        ]
        assert len(painted) == 6, [
            (f.identifier, _named_centroid(f), f.color) for f in painted
        ]
        assert all(
            _close_rgb(tuple(f.color), INSTANCE_RGB) for f in painted)
        centroids = [_named_centroid(f) for f in painted]
        def _near(got, x, y, z):
            return (
                abs(got[0] - x) <= 1e-3
                and abs(got[1] - y) <= 1e-3
                and abs(got[2] - z) <= 1e-3
            )
        # +90° about Z: (x, y, z) → (−y, x, z) for the 10 mm box.
        expected = (
            (0.0, 5.0, 5.0),
            (-5.0, 0.0, 5.0),
            (-5.0, 10.0, 5.0),
            (-10.0, 5.0, 5.0),
            (-5.0, 5.0, 0.0),
            (-5.0, 5.0, 10.0),
        )
        for exp in expected:
            assert any(_near(c, *exp) for c in centroids), (exp, centroids)
        assert all(c[0] <= 0.5 for c in centroids), centroids
        assert not any(_near(c, 5.0, 0.0, 5.0) for c in centroids), centroids

    def test_two_part_ap242_assembly_instance_and_proto_colours(
            self, tmp_path):
        """Two parts; one instanced twice with instance vs proto-face paint."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'ap242-asm.step'
        _write_two_part_ap242_assembly(fixture)
        _assert_two_part_fixture_premises(fixture)
        text = fixture.read_text(errors='replace', encoding='utf-8')
        assert 'COLOUR_RGB' in text
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.') and f.color is not None
        ]
        assert len(painted) == 8, [
            (f.identifier, _named_centroid(f), f.color) for f in painted
        ]
        proto_coords = [
            f for f in painted
            if 0.0 <= _named_centroid(f)[0] <= 10.0
            and _named_centroid(f)[1] <= 10.0
        ]
        assert proto_coords == [], [
            (f.identifier, _named_centroid(f), f.color) for f in proto_coords
        ]
        inst20 = [
            f for f in painted
            if 20.0 <= _named_centroid(f)[0] <= 30.0
            and _named_centroid(f)[1] <= 10.0
        ]
        inst60 = [
            f for f in painted
            if 60.0 <= _named_centroid(f)[0] <= 70.0
            and _named_centroid(f)[1] <= 10.0
        ]
        part_b = [
            f for f in painted if _named_centroid(f)[1] >= 40.0
        ]
        assert len(inst20) == 6, [
            (f.identifier, _named_centroid(f), f.color) for f in inst20
        ]
        inst20_proto = [
            f for f in inst20 if abs(_named_centroid(f)[2]) <= 1e-3
        ]
        assert len(inst20_proto) == 1
        assert inst20_proto[0].color == pytest.approx(
            PROTO_FACE_RGB, abs=1e-4)
        inst20_other = [f for f in inst20 if f is not inst20_proto[0]]
        assert len(inst20_other) == 5
        assert all(
            _close_rgb(tuple(f.color), INSTANCE_RGB) for f in inst20_other)
        assert len(inst60) == 1, [
            (f.identifier, _named_centroid(f), f.color) for f in inst60
        ]
        assert inst60[0].color == pytest.approx(PROTO_FACE_RGB, abs=1e-4)
        assert abs(_named_centroid(inst60[0])[2]) <= 1e-3
        assert len(part_b) == 1, [
            (f.identifier, _named_centroid(f), f.color) for f in part_b
        ]
        assert part_b[0].color == pytest.approx(PART_B_FACE_RGB, abs=1e-4)

    def test_one_prototype_two_instance_colours(self, tmp_path):
        """A4: +20 and +60 keep distinct instance colours; bottoms stay proto."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'ap242-two-instance.step'
        _write_two_part_ap242_assembly(fixture, instance_b=True)
        _assert_two_part_fixture_premises(fixture, require_instance_b=True)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.') and f.color is not None
        ]
        inst20 = [
            f for f in painted
            if 20.0 <= _named_centroid(f)[0] <= 30.0
            and _named_centroid(f)[1] <= 10.0
        ]
        inst60 = [
            f for f in painted
            if 60.0 <= _named_centroid(f)[0] <= 70.0
            and _named_centroid(f)[1] <= 10.0
        ]
        assert len(inst20) == 6, [
            (f.identifier, _named_centroid(f), f.color) for f in inst20
        ]
        inst20_proto = [
            f for f in inst20 if abs(_named_centroid(f)[2]) <= 1e-3
        ]
        assert len(inst20_proto) == 1
        assert inst20_proto[0].color == pytest.approx(
            PROTO_FACE_RGB, abs=1e-4)
        inst20_other = [f for f in inst20 if f is not inst20_proto[0]]
        assert len(inst20_other) == 5
        assert all(
            _close_rgb(tuple(f.color), INSTANCE_RGB) for f in inst20_other)
        assert len(inst60) == 6, [
            (f.identifier, _named_centroid(f), f.color) for f in inst60
        ]
        inst60_proto = [
            f for f in inst60 if abs(_named_centroid(f)[2]) <= 1e-3
        ]
        assert len(inst60_proto) == 1
        assert inst60_proto[0].color == pytest.approx(
            PROTO_FACE_RGB, abs=1e-4)
        inst60_other = [f for f in inst60 if f is not inst60_proto[0]]
        assert len(inst60_other) == 5
        assert all(
            _close_rgb(tuple(f.color), INSTANCE_B_RGB) for f in inst60_other)

    def test_located_proto_compound_uses_moved_not_located(self, tmp_path):
        """B2 / OCC 4: proto own Location composed with instance Location."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'located-proto.step'
        _write_compound_translated_proto_assembly(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.') and f.color is not None
        ]
        assert painted, [(f.identifier, f.color) for f in part.named_faces()]
        centroids = [_named_centroid(f) for f in painted]
        def _near(got, x, y, z=0.0):
            return (
                abs(got[0] - x) <= 1e-3
                and abs(got[1] - y) <= 1e-3
                and abs(got[2] - z) <= 1e-3
            )
        assert any(_near(c, 35.0, 45.0) for c in centroids), centroids
        assert any(_near(c, -5.0, 35.0) for c in centroids), centroids
        assert not any(_near(c, 5.0, 45.0) for c in centroids), centroids
        assert not any(_near(c, -5.0, 5.0) for c in centroids), centroids
        assert not any(_near(c, 35.0, 5.0) for c in centroids), centroids
        assert all(
            _close_rgb(tuple(f.color), LOOSE_FACE_RGB) for f in painted)

    def test_solid_only_proto_leaves_located_instances_unpainted(
            self, tmp_path):
        """Known loss: proto solid colour without face or instance colour."""
        _require_occ_801_color_consume()
        fixture = tmp_path / 'solid-only-asm.step'
        _write_solid_only_proto_assembly(fixture)
        part = _part()
        part.import_step(fixture, name='Housing')
        imported = [
            f for f in part.named_faces()
            if f.identifier.startswith('Housing.')
        ]
        assert imported, 'solid-only proto assembly imported no faces'
        painted = [f for f in imported if f.color is not None]
        assert painted == [], [
            (f.identifier, _named_centroid(f), f.color) for f in painted
        ]

    def test_exported_step_contains_srgb_colour_rgb_bytes(self, tmp_path):
        """Foreign readers see ``COLOUR_RGB('',0.2,0.4,0.8)``, not linear."""
        import re

        fixture = self._export_painted(tmp_path, 'srgb-bytes.step')
        text = fixture.read_text(errors='replace', encoding='utf-8')
        assert 'COLOUR_RGB' in text
        match = re.search(
            r"COLOUR_RGB\s*\(\s*'[^']*'\s*,\s*"
            r'([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)\s*,\s*([0-9.eE+-]+)',
            text,
        )
        assert match, text[text.find('COLOUR_RGB'):text.find('COLOUR_RGB') + 80]
        got = tuple(float(match.group(i)) for i in (1, 2, 3))
        assert _close_rgb(got, (0.2, 0.4, 0.8)), got
        # Linear RGB for this triple is ~0.033 / 0.133 / 0.604.
        assert not _close_rgb(got, (0.033, 0.133, 0.604), tol=0.05), got

    def test_reexport_writes_the_consumed_triple(self, tmp_path):
        """Export → import → export: COLOUR_RGB survives the hop."""
        from kenforma.export.step import export_step

        part, painted = self._import_painted(tmp_path, 'roundtrip-in.step')
        rgb = painted[0].color
        out = tmp_path / 'roundtrip-out.step'
        result = export_step(part, out)
        assert result.success, result.errors
        text = out.read_text(errors='replace', encoding='utf-8')
        assert 'COLOUR_RGB' in text
        triples = _colour_rgb_triples(text)
        assert triples, 'consumed colour never reached re-export COLOUR_RGB'
        assert any(_close_rgb(got, rgb) for got in triples), (rgb, triples)

    def test_consume_is_idempotent_on_the_same_node(self, tmp_path):
        part, painted = self._import_painted(tmp_path, 'once.step')
        first = len(painted)
        node = next(
            n for n in part.features if n.kind == IMPORT_STEP_KIND)
        assert consume_imported_colors(part, node) == 0
        assert sum(1 for f in part.named_faces()
                   if f.color is not None) == first


class TestConsumedColorSurvivesNativeOp:
    pytestmark = pytest.mark.occ

    def _import_painted(self, tmp_path, filename):
        _require_occ_801_color_consume()
        from kenforma.export.step import export_step

        fixture = tmp_path / filename
        result = export_step(_painted_box(), fixture)
        assert result.success, result.errors
        text = fixture.read_text(errors='replace', encoding='utf-8')
        if not _step_text_has_colour(text):
            pytest.skip(
                'writer did not emit COLOUR_RGB or '
                'DRAUGHTING_PRE_DEFINED_COLOUR')
        part = _part()
        part.import_step(fixture, name='Housing')
        painted = [f for f in part.named_faces() if f.color is not None]
        assert painted, (
            'consume painted no S1 name on an 8.0.1 ColorTool file'
        )
        return part, painted[0]

    def _unpainted_side(self, part, painted_id):
        sides = [
            face for face in part.named_faces()
            if face.identifier.startswith('Housing.plane_')
            and face.identifier != painted_id
            and face.color is None
        ]
        assert sides, [f.identifier for f in part.named_faces()]
        return sides[0]

    def test_fillet_of_imported_face_keeps_the_colour(self, tmp_path):
        part, painted = self._import_painted(tmp_path, 'fillet-color.step')
        ident = painted.identifier
        rgb = painted.color
        part.fillet(self._unpainted_side(part, ident),
                    radius=1.0 * mm, name='R1')
        kept = part.named_face(ident)
        assert kept.color == pytest.approx(rgb, abs=1e-4)
        assert getattr(kept.status, 'name', None) == 'ACTIVE'

    def test_cut_of_imported_face_keeps_the_colour(self, tmp_path):
        """#751 pinned fillet/chamfer for the band. Cut is the
        extra native-op pin for colour: a pocket shrinks the
        painted remnant; surface-identity keeps the name."""
        part, painted = self._import_painted(tmp_path, 'cut-color.step')
        ident = painted.identifier
        rgb = painted.color
        top = part.offset_plane(part.XY_plane, offset=5.0 * mm)

        @part.sketch(top, name='pocket')
        def pocket(sk):
            sk.polyline([(2 * mm, 1 * mm), (18 * mm, 1 * mm),
                         (18 * mm, 9 * mm), (2 * mm, 9 * mm)])
            return sk

        part.cut_extrude(pocket, depth=2.0 * mm, name='Hole')
        kept = part.named_face(ident)
        assert kept.color == pytest.approx(rgb, abs=1e-4)
        status = getattr(kept.status, 'name', None)
        assert status in ('ACTIVE', 'REMOVED')
        if status == 'ACTIVE':
            assert ident.startswith('Housing.')


class TestDedupFaceLabelsLargeOccCount:
    pytestmark = pytest.mark.occ

    def test_many_occ_faces_dedup_to_the_unique_count(self):
        """Counted pin: 120 OCC faces doubled collapse to 120, not timed."""
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt
        from kenforma.export.step import _iter_occ_faces

        faces = []
        for index in range(20):
            box = BRepPrimAPI_MakeBox(
                gp_Pnt(index * 15.0, 0.0, 0.0), 10.0, 10.0, 10.0,
            ).Shape()
            faces.extend(_iter_occ_faces(box))
        assert len(faces) == 120, len(faces)
        pairs = [(None, face) for face in faces] * 2
        got = _dedup_face_labels(pairs)
        assert len(got) == 120, len(got)
