"""
tests/test_format_spec_v01.py
=============================
format-spec v0.1 starter STEP / .kenforma conformance leftover.

Wave 218 OCC leftover (Decision 4′ 0.1 IN). Pins format identity
for features already on main, including Union / Difference /
Intersection leftover remnant identity (#1373 / #1375). Does not
invent unshipped features. Offset-of-other nests are one
depth-agnostic peel loop; this slice does not add a per-depth def.
DualBrep /
CADFS stay parked. Decision 9 is superseded — U/D/I are real
solids, not warn-and-write. Does not redefine
``boolean_*_leftover_attrs`` (F811 — hotfix #1420).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.drawing.binding.occ_attrs import (
    BOOLEAN_LEFTOVER_OPERATIONS,
    boolean_difference_leftover_attrs,
    boolean_intersection_leftover_attrs,
    boolean_leftover_attrs,
    boolean_union_leftover_attrs,
)
from kenforma.export.step import (
    BOOLEAN_STEP_WARN_KINDS,
    FACE_NAME_ATTRIBUTE,
    FACE_NAME_SEPARATOR,
    StepExportConfig,
    StepScheme,
)
from kenforma.geometry._propagation import (
    BOOLEAN_BUILD_KINDS,
    UNBUILT_FEATURE_KINDS,
)
from kenforma.geometry.format_spec import (
    BOOLEAN_FEATURE_KINDS,
    FORMAT_SPEC_LEFTOVER_KIND,
    FORMAT_SPEC_LEFTOVER_SURFACES,
    FORMAT_SPEC_VERSION,
    KENFORMA_SOURCE_SUFFIX,
    OFFSET_WRAP_PAUSED,
    OFFSET_WRAP_SHIPPED_THROUGH,
    PARKED_SYSTEMS,
    REFUSED_FEATURE_KINDS,
    SHIPPED_FEATURE_KINDS,
    STEP_DEFAULT_SCHEME,
    STEP_EXCHANGE_MAGIC,
    STEP_PMI_SCHEMA,
    check_boolean_leftover_defs_unique,
    check_format_spec_source_pins,
    check_no_paused_offset_wrap,
    check_parked_systems_unimplemented,
    format_spec_identity,
    step_export_paths,
    step_export_source,
    format_spec_leftover_attrs,
    is_boolean_feature_kind,
    is_shipped_feature_kind,
    kenforma_source_conformance,
    step_payload_conformance,
)
from kenforma.geometry.step_import import IMPORT_STEP_KIND
from kenforma.runner import Classification, detect_classification


REPO_ROOT = Path(__file__).resolve().parent.parent
OCC_ATTRS = REPO_ROOT / 'kenforma' / 'drawing' / 'binding' / 'occ_attrs.py'
SPEC_DOC = REPO_ROOT / 'docs' / 'format-spec-v0.1.md'

_DEFAULT_BBOX = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)


def _leftover_basis(*, leftover='extrusion', **extra):
    basis = {
        'kind':        'other',
        'leftover':    leftover,
        'center':      (0.0, 0.0, 0.0),
        'axis':        (0.316227766, 0.0, 0.948683298),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':      10.0,
        'bbox':        _DEFAULT_BBOX,
    }
    basis.update(extra)
    return basis


class TestFormatSpecCatalog:
    def test_version_is_starter_0_1(self):
        assert FORMAT_SPEC_VERSION == '0.1'
        identity = format_spec_identity()
        assert identity['version'] == '0.1'
        assert identity['kenforma_suffix'] == KENFORMA_SOURCE_SUFFIX == '.kenforma'
        assert identity['step_magic'] == STEP_EXCHANGE_MAGIC == 'ISO-10303-21'
        assert identity['step_default_scheme'] == STEP_DEFAULT_SCHEME == 'AP214'
        assert identity['step_pmi_schema'] == STEP_PMI_SCHEMA == 'AP242DIS'
        assert identity['face_name_attribute'] == FACE_NAME_ATTRIBUTE
        assert FACE_NAME_ATTRIBUTE == 'kenforma/face_name'
        assert identity['face_name_separator'] == FACE_NAME_SEPARATOR == ' | '
        assert identity['leftover_kind'] == FORMAT_SPEC_LEFTOVER_KIND == 'other'
        assert identity['leftover_surfaces'] == FORMAT_SPEC_LEFTOVER_SURFACES
        assert identity['offset_wrap_shipped_through'] == OFFSET_WRAP_SHIPPED_THROUGH
        assert OFFSET_WRAP_SHIPPED_THROUGH == 'depth-agnostic-peel-loop'
        assert identity['offset_wrap_paused'] == OFFSET_WRAP_PAUSED
        assert OFFSET_WRAP_PAUSED == 'per-depth-nested-offset-def'
        assert identity['parked_systems'] == PARKED_SYSTEMS == frozenset({
            'DualBrep', 'CADFS',
        })

    def test_shipped_kinds_include_udi_booleans_and_import_step(self):
        assert BOOLEAN_FEATURE_KINDS == frozenset({
            'union', 'difference', 'intersection',
        })
        assert BOOLEAN_FEATURE_KINDS == BOOLEAN_BUILD_KINDS
        assert BOOLEAN_FEATURE_KINDS == BOOLEAN_LEFTOVER_OPERATIONS
        assert BOOLEAN_FEATURE_KINDS <= SHIPPED_FEATURE_KINDS
        assert IMPORT_STEP_KIND == 'import_step'
        assert IMPORT_STEP_KIND in SHIPPED_FEATURE_KINDS
        from kenforma.geometry.iges_import import IMPORT_IGES_KIND
        assert IMPORT_IGES_KIND == 'import_iges'
        assert IMPORT_IGES_KIND in SHIPPED_FEATURE_KINDS
        for kind in (
            'sketch', 'extrude', 'cut_extrude', 'revolve', 'sweep',
            'pattern_linear', 'pattern_circular', 'mirror', 'loft',
            'shell', 'draft', 'fillet', 'chamfer', 'rib', 'thread',
        ):
            assert is_shipped_feature_kind(kind)
        assert is_boolean_feature_kind('union')
        assert is_boolean_feature_kind('difference')
        assert is_boolean_feature_kind('intersection')
        assert not is_boolean_feature_kind('smooth_union')
        assert not is_shipped_feature_kind('smooth_union')
        assert not is_shipped_feature_kind('DualBrep')
        assert not is_shipped_feature_kind('CADFS')

    def test_decision_9_is_superseded_not_re_stubbed(self):
        assert REFUSED_FEATURE_KINDS == frozenset({'smooth_union'})
        assert UNBUILT_FEATURE_KINDS == REFUSED_FEATURE_KINDS
        assert BOOLEAN_STEP_WARN_KINDS == frozenset()
        assert format_spec_identity()['boolean_step_warn_kinds'] == frozenset()
        assert format_spec_identity()['boolean_feature_kinds'] == (
            BOOLEAN_FEATURE_KINDS)
        config = StepExportConfig()
        assert config.scheme is StepScheme.AP214


class TestFormatSpecLeftoverIdentity:
    def test_authored_leftover_keeps_other_fields(self):
        attrs = format_spec_leftover_attrs(_leftover_basis())
        assert attrs is not None
        assert attrs['kind'] == 'other'
        assert attrs['leftover'] == 'extrusion'
        assert attrs['radius'] == pytest.approx(10.0)
        assert attrs['bbox'] == _DEFAULT_BBOX
        assert 'operation' not in attrs
        assert 'offset' not in attrs

    def test_revolution_leftover_is_distinct_from_extrusion(self):
        extrusion = format_spec_leftover_attrs(
            _leftover_basis(leftover='extrusion'))
        revolution = format_spec_leftover_attrs(
            _leftover_basis(leftover='revolution'))
        assert extrusion['leftover'] == 'extrusion'
        assert revolution['leftover'] == 'revolution'

    def test_udi_operations_compose_with_shipped_boolean_leftover(self):
        basis = _leftover_basis()
        for op, helper in (
            ('union', boolean_union_leftover_attrs),
            ('difference', boolean_difference_leftover_attrs),
            ('intersection', boolean_intersection_leftover_attrs),
        ):
            stamped = format_spec_leftover_attrs(
                _leftover_basis(operation=op))
            shipped = helper(basis)
            assert stamped is not None
            assert shipped is not None
            assert stamped == shipped
            assert stamped['operation'] == op
            assert stamped['kind'] == 'other'
            assert boolean_leftover_attrs(basis, op) == stamped

    def test_smooth_union_is_an_honest_refuse(self):
        assert format_spec_leftover_attrs(
            _leftover_basis(operation='smooth_union')) is None
        assert format_spec_leftover_attrs(
            _leftover_basis(operation='fuse')) is None
        assert boolean_leftover_attrs(
            _leftover_basis(), 'smooth_union') is None

    def test_named_analytics_are_not_this_leftover(self):
        assert format_spec_leftover_attrs({
            'kind': 'plane',
            'point': (0.0, 0.0, 0.0),
            'normal': (0.0, 0.0, 1.0),
        }) is None
        assert format_spec_leftover_attrs({
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }) is None
        assert format_spec_leftover_attrs({
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
        }) is None
        assert format_spec_leftover_attrs({
            'kind': 'other',
            'bbox': _DEFAULT_BBOX,
        }) is None

    def test_offset_wrap_stays_on_wave_178_217(self):
        assert format_spec_leftover_attrs(
            _leftover_basis(offset=1.0)) is None
        assert format_spec_leftover_attrs(
            _leftover_basis(operation='union', offset=1.0)) is None
        assert boolean_union_leftover_attrs(
            _leftover_basis(offset=1.0)) is None

    def test_does_not_invent_dualbrep_or_cadfs_kinds(self):
        assert format_spec_leftover_attrs({
            'kind': 'DualBrep',
            'leftover': 'extrusion',
        }) is None
        assert format_spec_leftover_attrs({
            'kind': 'CADFS',
            'leftover': 'extrusion',
        }) is None


class TestKenformaAndStepHeaders:
    def test_shipped_example_header_is_uncontrolled(self):
        path = REPO_ROOT / 'examples' / 'bracket.kenforma'
        source = path.read_text(encoding='utf-8')
        result = kenforma_source_conformance(source, path=path)
        assert result['suffix_ok'] is True
        assert result['classification'] is Classification.UNCONTROLLED
        assert result['classification_value'] == 'UNCONTROLLED'
        assert result['known_classification'] is True
        assert detect_classification(source) is Classification.UNCONTROLLED

    def test_itar_header_is_recognized(self):
        source = '# Classification: ITAR CONTROLLED\npart = None\n'
        result = kenforma_source_conformance(
            source, path='nozzle.kenforma')
        assert result['classification'] is Classification.ITAR
        assert result['suffix_ok'] is True

    def test_wrong_suffix_is_reported(self):
        result = kenforma_source_conformance(
            '# Classification: UNCONTROLLED\n', path='part.py')
        assert result['suffix_ok'] is False

    def test_step_magic_and_default_scheme(self):
        ok = step_payload_conformance(b'ISO-10303-21;dummy')
        assert ok['has_exchange_magic'] is True
        assert ok['default_scheme'] == 'AP214'
        assert ok['face_name_attribute'] == 'kenforma/face_name'
        assert ok['face_name_separator'] == FACE_NAME_SEPARATOR == ' | '
        missing = step_payload_conformance('not-a-step-file')
        assert missing['has_exchange_magic'] is False


class TestSourcePins:
    def test_boolean_leftover_helpers_are_defined_once(self):
        text = OCC_ATTRS.read_text(encoding='utf-8')
        assert check_boolean_leftover_defs_unique(text) == []
        assert text.count('def boolean_leftover_attrs(') == 1
        assert text.count('def boolean_union_leftover_attrs(') == 1
        assert text.count('def boolean_difference_leftover_attrs(') == 1
        assert text.count('def boolean_intersection_leftover_attrs(') == 1
        assert 'def format_spec_leftover_attrs(' not in text

    def test_peel_loop_replaces_per_depth_defs(self):
        """Source shape of the retired per-depth nest chain.

        Behaviour (kind, analytic params, identity key) is the
        parametrized sweep in ``tests/test_occ_attrs_nest_loop.py``.
        This pin only refuses a new per-depth ``def``.
        """
        occ = OCC_ATTRS.read_text(encoding='utf-8')
        step = step_export_source()
        spec = (
            REPO_ROOT / 'kenforma' / 'geometry' / 'format_spec.py'
        ).read_text(encoding='utf-8')
        from kenforma.geometry.format_spec import _DEF_NAME

        def _ndef(source, name):
            return sum(
                1 for found in _DEF_NAME.findall(source) if found == name)

        assert check_no_paused_offset_wrap(occ) == []
        assert check_no_paused_offset_wrap(step) == []
        assert _ndef(occ, 'offset_nested_offset_other_attrs') == 1
        assert _ndef(
            occ, '_offset_nested_offset_other_handle_as_analytic') == 1
        assert 'TEMP shim for export/step.py until SG3a-S6b' not in occ
        assert 'def __getattr__(' not in occ
        assert 'depth-agnostic-peel-loop' in spec
        assert 'per-depth-nested-offset-def' in spec
        leaked = (
            'def offset_triple_nested_offset_other_attrs('
            'basis, offset_mm):\n    return None\n'
        )
        assert check_no_paused_offset_wrap(leaked)
        # Indented (method) and step.py family names are the same leak.
        indented = (
            'class Holder:\n'
            '    def offset_triple_nested_offset_other_attrs('
            'self, basis, offset_mm):\n'
            '        return None\n'
        )
        assert check_no_paused_offset_wrap(indented)
        step_family = (
            'def _classify_offset_quadruple_nested_offset_other_face('
            'face):\n'
            '    return None\n'
            '    def _make_offset_quintuple_nested_offset_other_solid('
            'self, classified):\n'
            '        return None\n'
        )
        assert check_no_paused_offset_wrap(step_family)
        allowed = (
            'def _classify_offset_nested_offset_other_face(face):\n'
            '    return None\n'
            'def offset_nested_offset_other_attrs('
            'basis, offset_mm, bbox=None):\n'
            '    return None\n'
        )
        assert check_no_paused_offset_wrap(allowed) == []
        assert check_no_paused_offset_wrap(
            '# def offset_triple_nested_offset_other_attrs(\n') == []
        # ``async def`` is a definition. A comment that quotes the
        # depth-agnostic stem is not a second copy.
        async_leak = (
            'async def offset_triple_nested_offset_other_attrs('
            'basis, offset_mm):\n'
            '    return None\n'
        )
        assert check_no_paused_offset_wrap(async_leak)
        commented = (
            '# def offset_nested_offset_other_attrs('
            'basis, offset_mm, bbox=None):\n'
            'def offset_nested_offset_other_attrs('
            'basis, offset_mm, bbox=None):\n'
            '    return None\n'
            'async def _offset_nested_offset_other_handle_as_analytic('
            'geom, bbox=None):\n'
            '    return None\n'
        )
        assert check_no_paused_offset_wrap(commented) == []
        doubled = commented + (
            'def offset_nested_offset_other_attrs('
            'basis, offset_mm, bbox=None):\n'
            '    return None\n'
        )
        assert any(
            'offset_nested_offset_other_attrs' in item
            for item in check_no_paused_offset_wrap(doubled))

    def test_dualbrep_and_cadfs_stay_parked(self):
        for path in (OCC_ATTRS, *step_export_paths()):
            findings = check_parked_systems_unimplemented(path.read_text(encoding='utf-8'))
            assert findings == [], (path.name, findings)

    def test_evaluator_still_builds_udi(self):
        from kenforma.features import get_feature
        text = step_export_source()
        for kind in ('union', 'difference', 'intersection'):
            spec = get_feature(kind)
            assert spec is not None and spec.occ_eval is not None
        assert 'def _apply_boolean(' in text
        assert 'BOOLEAN_STEP_WARN_KINDS: frozenset[str] = frozenset()' in text

    def test_whole_tree_source_pins_are_clean(self):
        assert check_format_spec_source_pins() == []

    def test_spec_doc_exists_and_stays_honest(self):
        text = SPEC_DOC.read_text(encoding='utf-8')
        assert 'format-spec v0.1' in text.lower() or 'Format-spec v0.1' in text
        assert 'union' in text.lower()
        assert 'difference' in text.lower()
        assert 'intersection' in text.lower()
        assert 'smooth_union' in text
        assert 'DualBrep' in text
        assert 'CADFS' in text
        assert 'depth-agnostic' in text
        assert 'NestedOffsetCycleError' in text
        assert 'NestedOffsetDepthError' in text
        assert 'def offset_<ordinal>_nested_offset_other_attrs' in text
        assert 'boolean_*_leftover_attrs' in text
        assert 'docs/STATUS.md' not in text
        assert 'STATUS.md' not in text
