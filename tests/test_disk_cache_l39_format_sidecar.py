"""The disk-cache format is pinned by what is written and what is refused.

#4389 QA2 FU: test_the_format_is_5 compared CACHE_FORMAT_VERSION with
itself. These pins read the sidecar a cold store writes, and show that
an entry stamped with an older format (4: face stems, before #4389's
surface-body packing) is a miss that is re-stored at format 5.
Every test uses a temp ``KENFORMA_BREP_CACHE_DIR``, never the real cache.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.geometry.disk_cache import (  # noqa: E402
    CACHE_DIR_ENV, disk_cache_key, entry_paths, hits, misses, reset_stats,
    stores,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, degree, mm  # noqa: E402


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def _tube():
    part = Part(name='tube', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='tube')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.surface_extrude(outline, depth=20 * mm, name='Wall')
    return part


def _names():
    evaluator = FeatureEvaluator(_tube(), posed=False)
    evaluator.evaluate()
    return sorted(evaluator._surface_bodies)


def _sidecar_path():
    part = _tube()
    return entry_paths(disk_cache_key(part, posed=False), part)[1]


def _read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def test_a_cold_store_writes_format_5(cache_dir):
    assert _names() == ['Wall']
    assert stores() == 1
    assert _read(_sidecar_path())['format'] == 5


def test_a_format_5_entry_is_a_hit(cache_dir):
    _names()
    reset_stats()
    assert _names() == ['Wall']
    assert (hits(), misses()) == (1, 0)


@pytest.mark.parametrize('old', [4, 3, '4', None],
                         ids=['4_face_stems', '3', 'str_4', 'missing'])
def test_an_older_format_is_a_miss_and_is_restored_at_5(cache_dir, old):
    _names()
    path = _sidecar_path()
    sidecar = _read(path)
    if old is None:
        del sidecar['format']
    else:
        sidecar['format'] = old
    path.write_text(json.dumps(sidecar), encoding='utf-8')
    reset_stats()
    assert _names() == ['Wall']
    assert (hits(), misses(), stores()) == (0, 1, 1)
    assert _read(path)['format'] == 5
    reset_stats()
    assert _names() == ['Wall']
    assert (hits(), misses()) == (1, 0)
