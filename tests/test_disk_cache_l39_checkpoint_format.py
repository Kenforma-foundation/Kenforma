"""The checkpoint sidecar's format is pinned by what is written and refused.

#4420 OCC LOW-1: l39_405 pinned the whole-part entry's ``format``; the
checkpoint writer (``role: 'checkpoint'``) and its reader check were
left unpinned. These pins read the sidecar a cold evaluate queues, and
show that a checkpoint stamped with an older format, or another role,
is not resumed and is re-stored at format 5. Every test uses a temp
``KENFORMA_BREP_CACHE_DIR``, never the real cache.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry  # noqa: E402
from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.geometry.disk_cache import (  # noqa: E402
    CACHE_DIR_ENV, checkpoint_hits, disk_checkpoint_key, entry_paths,
    flush_pending_checkpoints, last_checkpoint_resume, reset_stats,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, mm  # noqa: E402


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def _block(*, radius=3.0) -> Part:
    part = Part(name='block', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())
    size, zero = 40.0 * mm, 0.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline([(zero, zero), (size, zero), (size, size), (zero, size)],
                    name='outline')
        return sk

    part.extrude(outline, depth=40.0 * mm, name='Block')
    part.fillet(part.named_face('Block.top'), radius=radius * mm,
                name='TopRound')
    return part


def _extrude_at(part) -> int:
    return next(i for i, f in enumerate(part._features)
                if f.kind == 'extrude')


def _sidecar(part):
    key = disk_checkpoint_key(part, _extrude_at(part))
    assert key is not None
    return entry_paths(key, part)[1]


def _read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _cold_store():
    part = _block(radius=3.0)
    FeatureEvaluator(part).evaluate()
    assert flush_pending_checkpoints() >= 1
    return part


def _edited_evaluate(radius=4.0):
    reset_stats()
    FeatureEvaluator(_block(radius=radius)).evaluate()


def test_a_cold_checkpoint_writes_format_5(cache_dir):
    part = _cold_store()
    payload = _read(_sidecar(part))
    assert payload['format'] == 5
    assert payload['role'] == 'checkpoint'
    assert payload['through'] == _extrude_at(part)


def test_a_format_5_checkpoint_is_resumed(cache_dir):
    part = _cold_store()
    _edited_evaluate()
    assert checkpoint_hits() == 1
    assert last_checkpoint_resume() == _extrude_at(part)


@pytest.mark.parametrize('field, old', [
    ('format', 4), ('format', 3), ('format', '4'), ('format', None),
    ('format', 'x'), ('role', 'part'), ('role', None),
], ids=['format_4', 'format_3', 'format_str_4', 'format_missing',
        'format_junk', 'role_part', 'role_missing'])
def test_a_stale_checkpoint_is_not_resumed_and_is_restored_at_5(
        cache_dir, field, old):
    part = _cold_store()
    path = _sidecar(part)
    payload = _read(path)
    if old is None:
        del payload[field]
    else:
        payload[field] = old
    path.write_text(json.dumps(payload), encoding='utf-8')
    _edited_evaluate()
    assert checkpoint_hits() == 0
    assert last_checkpoint_resume() is None
    flush_pending_checkpoints()
    again = _read(path)
    assert again['format'] == 5 and again['role'] == 'checkpoint'
    _edited_evaluate(radius=5.0)
    assert checkpoint_hits() == 1
    assert last_checkpoint_resume() == _extrude_at(part)
