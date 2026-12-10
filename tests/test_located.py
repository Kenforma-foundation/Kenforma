"""Located-instance helpers and the copy=True / copy=False split.

The 3×4 fingerprint is the location key ``occ_face_attrs`` uses in
place of ``HashCode()`` without an upper bound. These pins do not
need pythonocc: they read the helpers and the call sites.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.geometry.format_spec import step_export_source
from kenforma.geometry.located import fingerprint_matrix


REPO = Path(__file__).resolve().parent.parent


def test_fingerprint_matrix_rounds_and_distinguishes():
    identity = (
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
    )
    almost = (
        (1.0, 0.0, 0.0, 1e-12),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
    )
    shifted = (
        (1.0, 0.0, 0.0, 10.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
    )
    assert fingerprint_matrix(identity) == fingerprint_matrix(almost)
    assert fingerprint_matrix(identity) != fingerprint_matrix(shifted)
    assert fingerprint_matrix(shifted)[0][3] == 10.0


def test_occ_face_attrs_keys_the_location_fingerprint():
    text = (REPO / 'kenforma' / 'drawing' / 'binding' / 'occ_attrs.py').read_text(encoding='utf-8')
    assert 'location_fingerprint' in text
    assert 'int(loc.HashCode())' not in text
    key_fn = text[text.index('def _occ_face_attrs_cache_key'):]
    key_fn = key_fn[:key_fn.index('\ndef ')]
    assert 'location_fingerprint(loc)' in key_fn

    fuse = step_export_source()
    fuse_fn = fuse[fuse.index('def _fuse_shape_hash'):]
    fuse_fn = fuse_fn[:fuse_fn.index('\ndef ')]
    assert 'location_fingerprint(location)' in fuse_fn


def test_pattern_copies_and_boolean_inputs_stay_deep_copies():
    """Boolean inputs keep copy=True. Display/export use located copies."""
    import inspect

    from kenforma.export.step import FeatureEvaluator

    body = inspect.getsource(FeatureEvaluator._apply_pattern_copies)
    assert 'self._apply_transform(seed_shape, trsf, copy=True)' in body
    assert '_pattern_boolean' in body

    clash = (REPO / 'kenforma' / 'assembly' / 'clash.py').read_text(encoding='utf-8')
    assert 'BRepBuilderAPI_Transform(\n        solid, _gp_trsf(_transform_mm(inst.transform)), True,' in clash

    stl = (REPO / 'kenforma' / 'export' / 'stl.py').read_text(encoding='utf-8')
    assert 'BRepBuilderAPI_Transform(solid, trsf, True)' in stl

    loft = (REPO / 'kenforma' / 'ui' / 'gl' / 'loft_fallback.py').read_text(encoding='utf-8')
    assert 'copy=True' in loft


def test_display_and_assembly_export_use_located_instances():
    pose = step_export_source()
    assert 'locate_shape(solid, gp_trsf_from_si_matrix(T), copy=True)' in pose

    assembly = (REPO / 'kenforma' / 'drawing' / 'view' / 'assembly.py').read_text(encoding='utf-8')
    assert 'locate(compound, _gp_trsf(pose), copy=False)' in assembly

    assembly_step = (REPO / 'kenforma' / 'export' / 'step_assembly.py').read_text(encoding='utf-8')
    assert 'def _xcaf_document_with_assembly' in assembly_step
    assert 'AddComponent' in assembly_step
    assert '_is_assembly' in pose
    assert 'step_assembly' in pose


def test_export_step_menu_prefers_the_viewport_assembly():
    text = (REPO / 'kenforma' / 'ui' / 'mainwindow.py').read_text(encoding='utf-8')
    start = text.index('def _export_step_target')
    body = text[start:start + 900]
    assert '_assembly' in body
    assert 'def _export_step' in text[text.index('def _export_step_target'):]
    assert 'export_step(target, path)' in text
