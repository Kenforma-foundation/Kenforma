"""
tests/test_iges_cache_freshness.py
=================================
The IGES read cache must not serve old geometry under a new content
hash. Same size and mtime are not enough: a vendor replacement of
equal length has to rebuild.

OCC transfer is stubbed at the reader boundary so this file collects
and runs without pythonocc-core. An OCC-marked integration uses the
shipped same-length fixtures when OCC is present.
"""

from __future__ import annotations

import os
import warnings
from contextlib import nullcontext
from pathlib import Path

import pytest

from kenforma.geometry.iges_import import (
    READ_CACHE_LIMIT,
    IgesContentChangedWarning,
    IgesImportWarning,
    IgesReadResult,
    IgesShapeClass,
    check_iges_content_hash,
    clear_iges_read_cache,
    copy_iges_read_result,
    hash_iges_bytes,
    hash_iges_file,
    occ_available,
    read_iges_compound,
    read_iges_for_node,
    resolve_iges_path,
)
from kenforma.geometry.iges_import import _READ_CACHE, _cache_put


REPO = Path(__file__).resolve().parent.parent
BOX_FACE = REPO / 'tests' / 'data' / 'iges_corpus' / 'box_face_20x10.igs'
INCH_FACE = REPO / 'tests' / 'data' / 'iges_corpus' / 'inch_face_1x1.igs'

PAYLOAD_A = b'A' * 64
PAYLOAD_B = b'B' * 64
HASH_CHANGED_TAIL = 'Building with the new file; face names may move.'
KNOWN_NODE_PARAM_KEYS = frozenset({
    'path',
    'content_hash',
    'body_kind',
    'n_solids',
    'n_shells',
    'n_faces',
    'n_roots',
    'n_skipped',
    '_iges_import_warnings',
})


class _ShapeMarker:
    """Deterministic stand-in for an OCC shape, tagged by file bytes."""

    def __init__(self, payload: bytes):
        self.payload = payload

    def IsNull(self):
        return False


@pytest.fixture(autouse=True)
def _clear_iges_cache():
    clear_iges_read_cache()
    yield
    clear_iges_read_cache()


def _write_same_length(path: Path, payload: bytes, *, mtime_ns=None):
    path.write_bytes(payload)
    if mtime_ns is not None:
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, mtime_ns))
    return path.stat()


def _replace_preserving_mtime(path: Path, payload: bytes):
    before = path.stat()
    path.write_bytes(payload)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    return before, after


def _stub_occ_transfer(monkeypatch, transfers):
    """Stub OCC transfer/assembly only. Cache and hashing stay live."""

    def _geometry(path):
        payload = Path(path).read_bytes()
        transfers.append(payload)
        return [_ShapeMarker(payload)], 1, 0, None

    def _assemble(shapes, *, tolerance=1.0e-4):
        shape = shapes[0] if shapes else None
        return IgesShapeClass('solid', 1, 1, 6, shape)

    monkeypatch.setattr(
        'kenforma.geometry.iges_import.occ_available', lambda: True)
    monkeypatch.setattr(
        'kenforma.geometry.iges_import._cascade_unit_guard', nullcontext)
    monkeypatch.setattr(
        'kenforma.geometry.iges_import._read_iges_caf',
        lambda path: (None, None, 'stub-caf'),
    )
    monkeypatch.setattr(
        'kenforma.geometry.iges_import._read_iges_geometry', _geometry)
    monkeypatch.setattr(
        'kenforma.geometry.iges_import._count_failed_bspline_transfers',
        lambda reader: 0,
    )
    monkeypatch.setattr(
        'kenforma.geometry.iges_import.assemble_iges_shapes', _assemble)


def _content_changed_message(path, stored, current) -> str:
    return (
        f'Imported IGES {path} changed: {stored} → {current}. '
        f'{HASH_CHANGED_TAIL}'
    )


class TestSameLengthVendorReplacement:
    def test_read_iges_compound_returns_the_new_shape(
            self, tmp_path, monkeypatch):
        transfers = []
        _stub_occ_transfer(monkeypatch, transfers)
        path = tmp_path / 'vendor.igs'
        first_stat = _write_same_length(path, PAYLOAD_A)

        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            first = read_iges_compound(path)
        assert first.shape.payload == PAYLOAD_A
        assert transfers == [PAYLOAD_A]

        before, after = _replace_preserving_mtime(path, PAYLOAD_B)
        assert after.st_size == before.st_size == first_stat.st_size
        assert after.st_mtime_ns == before.st_mtime_ns == first_stat.st_mtime_ns
        digest_a = hash_iges_bytes(PAYLOAD_A)
        digest_b = hash_iges_file(path)
        assert digest_a != digest_b
        assert digest_b == hash_iges_bytes(PAYLOAD_B)

        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            second = read_iges_compound(path)
        assert second.shape.payload == PAYLOAD_B
        assert first.shape.payload == PAYLOAD_A
        assert transfers == [PAYLOAD_A, PAYLOAD_B]

    def test_read_iges_for_node_warns_and_matches_the_current_digest(
            self, tmp_path, monkeypatch):
        transfers = []
        _stub_occ_transfer(monkeypatch, transfers)
        path = tmp_path / 'vendor.igs'
        _write_same_length(path, PAYLOAD_A)
        digest_a = hash_iges_bytes(PAYLOAD_A)
        node = type('N', (), {
            'name': 'Housing',
            'params': {
                'path': str(path),
                'content_hash': digest_a,
            },
        })()

        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            primed = read_iges_compound(path)
        assert primed.shape.payload == PAYLOAD_A

        _replace_preserving_mtime(path, PAYLOAD_B)
        digest_b = hash_iges_bytes(PAYLOAD_B)
        resolved = resolve_iges_path(path)
        expected = _content_changed_message(resolved, digest_a, digest_b)
        assert expected == (
            f'Imported IGES {resolved} changed: {digest_a} → {digest_b}. '
            'Building with the new file; face names may move.'
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            result = read_iges_for_node(object(), node)
        content_warnings = [
            w for w in caught
            if w.category is IgesContentChangedWarning
        ]
        assert len(content_warnings) == 1
        assert str(content_warnings[0].message) == expected
        assert result.shape.payload == PAYLOAD_B
        assert result.content_hash == digest_b
        assert node.params['content_hash'] == digest_b
        assert set(node.params) <= KNOWN_NODE_PARAM_KEYS
        assert set(node.params) >= {
            'path', 'content_hash', 'body_kind',
            'n_solids', 'n_shells', 'n_faces', 'n_roots', 'n_skipped',
        }
        assert transfers == [PAYLOAD_A, PAYLOAD_B]


class TestUnchangedFileStillHits:
    def test_unchanged_bytes_reuse_the_transferred_shape(
            self, tmp_path, monkeypatch):
        transfers = []
        _stub_occ_transfer(monkeypatch, transfers)
        path = tmp_path / 'vendor.igs'
        _write_same_length(path, PAYLOAD_A)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            first = read_iges_compound(path)
            second = read_iges_compound(path)
        assert transfers == [PAYLOAD_A]
        assert first.shape is second.shape
        assert first.shape.payload == PAYLOAD_A
        assert second.content_hash == first.content_hash

    def test_warning_lists_returned_to_callers_stay_isolated(
            self, tmp_path, monkeypatch):
        _stub_occ_transfer(monkeypatch, [])
        path = tmp_path / 'vendor.igs'
        _write_same_length(path, PAYLOAD_A)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            first = read_iges_compound(path)
        first.warnings.append('caller-mutated')
        isolated = copy_iges_read_result(first)
        isolated.warnings.append('copy-mutated')
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            second = read_iges_compound(path)
        assert 'caller-mutated' not in second.warnings
        assert 'copy-mutated' not in second.warnings
        assert first.warnings is not second.warnings

    def test_lru_capacity_remains_read_cache_limit(
            self, tmp_path, monkeypatch):
        _stub_occ_transfer(monkeypatch, [])
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            for index in range(READ_CACHE_LIMIT + 2):
                path = tmp_path / f'vendor_{index}.igs'
                _write_same_length(path, PAYLOAD_A)
                read_iges_compound(path)
        assert len(_READ_CACHE) == READ_CACHE_LIMIT
        stored = IgesReadResult(shape='shape', n_roots=1, doc=None)
        for index in range(READ_CACHE_LIMIT + 2):
            _cache_put((str(index), 0, 0), stored)
        assert len(_READ_CACHE) == READ_CACHE_LIMIT

    def test_size_and_mtime_changes_still_invalidate(
            self, tmp_path, monkeypatch):
        transfers = []
        _stub_occ_transfer(monkeypatch, transfers)
        path = tmp_path / 'vendor.igs'
        _write_same_length(path, PAYLOAD_A)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            read_iges_compound(path)
        path.write_bytes(PAYLOAD_A + b'X')
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            grown = read_iges_compound(path)
        assert grown.shape.payload == PAYLOAD_A + b'X'
        assert len(transfers) == 2

        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            bumped = read_iges_compound(path)
        assert bumped.shape.payload == PAYLOAD_A + b'X'
        assert len(transfers) == 3


class TestPinnedHashHelper:
    def test_check_iges_content_hash_sentence_is_exact(self, tmp_path):
        path = tmp_path / 'vendor.igs'
        path.write_bytes(PAYLOAD_B)
        stored = hash_iges_bytes(PAYLOAD_A)
        current = hash_iges_bytes(PAYLOAD_B)
        node = type('N', (), {
            'params': {'path': str(path), 'content_hash': stored},
        })()
        expected = _content_changed_message(path, stored, current)
        with pytest.warns(IgesContentChangedWarning) as caught:
            digest = check_iges_content_hash(node, path)
        assert digest == current
        assert node.params['content_hash'] == current
        assert str(caught[0].message) == expected


@pytest.mark.occ
class TestOccSameLengthVendorSwap:
    def test_bbox_follows_the_new_file(self, tmp_path):
        if not occ_available():
            pytest.skip('pythonocc-core is required for IGES I/O')
        bytes_a = BOX_FACE.read_bytes()
        bytes_b = INCH_FACE.read_bytes()
        assert len(bytes_a) == len(bytes_b)
        assert hash_iges_bytes(bytes_a) != hash_iges_bytes(bytes_b)

        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        def bbox(shape):
            box = Bnd_Box()
            brepbndlib.Add(shape, box)
            return box.Get()

        path = tmp_path / 'vendor.igs'
        path.write_bytes(bytes_a)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            first = read_iges_compound(path)
        x0, y0, z0, x1, y1, z1 = bbox(first.shape)
        assert (x1 - x0) == pytest.approx(20.0, abs=1e-3)
        assert (y1 - y0) == pytest.approx(10.0, abs=1e-3)

        before, after = _replace_preserving_mtime(path, bytes_b)
        assert after.st_size == before.st_size
        assert after.st_mtime_ns == before.st_mtime_ns

        with warnings.catch_warnings():
            warnings.simplefilter('ignore', IgesImportWarning)
            second = read_iges_compound(path)
        x0, y0, z0, x1, y1, z1 = bbox(second.shape)
        assert (x1 - x0) == pytest.approx(25.4, abs=1e-2)
        assert (y1 - y0) == pytest.approx(25.4, abs=1e-2)
        old_x0, old_y0, old_z0, old_x1, old_y1, old_z1 = bbox(first.shape)
        assert (old_x1 - old_x0) == pytest.approx(20.0, abs=1e-3)
        assert (old_y1 - old_y0) == pytest.approx(10.0, abs=1e-3)
