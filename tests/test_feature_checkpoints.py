"""Per-feature checkpoint keys: upstream invalidates, downstream reuses.

OCC proofs live in ``tests/test_feature_checkpoints_occ.py``. This file
pins the prefix hash and the disk key: an edit at feature *K* moves
every digest ``i >= K`` and leaves ``i < K`` unchanged.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.hashing import prefix_geometry_hash, prefix_geometry_hashes
from kenforma.part import Material, Part
from kenforma.part.feature_names import occurrence_of
from kenforma.units import UnitSystem, mm


def _block(*, depth=40.0, radius=3.0) -> Part:
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 40.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=depth * mm, name='Block')
    part.fillet(part.named_face('Block.top'), radius=radius * mm, name='TopRound')
    return part


def test_prefix_hashes_are_one_per_feature():
    part = _block()
    hashes = prefix_geometry_hashes(part)
    assert len(hashes) == len(part._features)
    assert len(set(hashes)) == len(hashes)
    assert all(len(item) == 64 for item in hashes)
    for index, digest in enumerate(hashes):
        assert prefix_geometry_hash(part, index) == digest
        assert occurrence_of(part, part._features[index]) == index


def test_upstream_edit_invalidates_every_downstream_prefix():
    original = prefix_geometry_hashes(_block(depth=40.0, radius=3.0))
    edited = prefix_geometry_hashes(_block(depth=45.0, radius=3.0))
    kinds = [feature.kind for feature in _block()._features]
    extrude_at = kinds.index('extrude')
    assert original[extrude_at] != edited[extrude_at]
    for index in range(extrude_at, len(original)):
        assert original[index] != edited[index], (index, kinds[index])
    for index in range(extrude_at):
        assert original[index] == edited[index], (index, kinds[index])


def test_harness_nudges_the_last_solid_feature():
    from tests.pattern_benchmark import last_nudgeable_feature, nudge_feature

    part = _block(radius=3.0)
    node = last_nudgeable_feature(part)
    assert node is not None
    assert node.kind == 'fillet'
    key, value = nudge_feature(node)
    assert key == 'radius_si'
    assert value == pytest.approx(0.003 * 1.05)


def test_load_checkpoint_checks_format_before_current_none():
    """A v2 sidecar at a v3 key must miss, including the current_none path."""
    root = Path(__file__).resolve().parent.parent / 'kenforma' / 'geometry'
    text = (root / 'disk_cache.py').read_text(encoding='utf-8')
    start = text.index('def load_checkpoint(')
    end = text.index('\ndef load_latest_checkpoint(')
    body = text[start:end]
    assert body.index("sidecar.get('format'") < body.index(
        "sidecar.get('current_none')")
    assert 'CACHE_FORMAT_VERSION' in body


def test_checkpoint_modules_do_not_name_dualbrep_or_cadfs():
    root = Path(__file__).resolve().parent.parent / 'kenforma' / 'geometry'
    for name in ('disk_cache.py', 'hashing.py', 'brep_cache.py'):
        text = (root / name).read_text(encoding='utf-8')
        assert 'DualBrep' not in text
        assert 'CADFS' not in text


def test_downstream_edit_reuses_every_upstream_prefix():
    original = prefix_geometry_hashes(_block(depth=40.0, radius=3.0))
    edited = prefix_geometry_hashes(_block(depth=40.0, radius=4.0))
    kinds = [feature.kind for feature in _block()._features]
    fillet_at = kinds.index('fillet')
    assert original[fillet_at] != edited[fillet_at]
    for index in range(fillet_at):
        assert original[index] == edited[index], (index, kinds[index])
    for index in range(fillet_at, len(original)):
        assert original[index] != edited[index], (index, kinds[index])
