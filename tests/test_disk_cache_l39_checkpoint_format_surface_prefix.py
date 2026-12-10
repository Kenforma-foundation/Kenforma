"""A surface-only checkpoint prefix refuses a stale sidecar format.

#4432 OCC MED-1: in ``load_checkpoint`` the ``verify_sidecar`` re-check
runs only when the checkpoint carries a solid (``not current_none``).
A prefix with no solid yet, such as a leading ``surface_extrude``, is
guarded by the reader's own ``format`` check alone, so dropping that
check resumed a format-4 sidecar. These pins stamp the ``current_none``
checkpoint's sidecar, evaluate an edited part, and assert it is not
resumed and is re-stored at the current format. Every test uses a temp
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
    CACHE_DIR_ENV, CACHE_FORMAT_VERSION, checkpoint_hits,
    disk_checkpoint_key, entry_paths, flush_pending_checkpoints,
    last_checkpoint_resume, reset_stats,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, mm  # noqa: E402


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def _surface_first(*, depth=5.0) -> Part:
    part = Part(name='tube', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())
    zero, size = 0.0 * mm, 20.0 * mm

    @part.sketch(part.XY_plane)
    def tube_edge(sk):
        sk.polyline([(zero, zero), (size, zero)], closed=False, name='tube')
        return sk

    part.surface_extrude(tube_edge, depth=10.0 * mm, name='Tube')

    @part.sketch(part.XZ_plane)
    def outline(sk):
        sk.polyline([(zero, zero), (size, zero), (size, size), (zero, size)],
                    name='outline')
        return sk

    part.extrude(outline, depth=depth * mm, name='Block')
    return part


def _surface_at(part) -> int:
    return next(i for i, f in enumerate(part._features)
                if f.kind == 'surface_extrude')


def _sidecar(part):
    key = disk_checkpoint_key(part, _surface_at(part))
    assert key is not None
    return entry_paths(key, part)[1]


def _read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _cold_store():
    part = _surface_first(depth=5.0)
    FeatureEvaluator(part).evaluate()
    assert flush_pending_checkpoints() >= 1
    return part


def _edited_evaluate(depth=7.0):
    reset_stats()
    FeatureEvaluator(_surface_first(depth=depth)).evaluate()


def test_the_surface_prefix_checkpoint_has_no_solid(cache_dir):
    part = _cold_store()
    payload = _read(_sidecar(part))
    assert payload['current_none'] is True
    assert payload['format'] == CACHE_FORMAT_VERSION == 5
    assert payload['role'] == 'checkpoint'
    assert payload['through'] == _surface_at(part)


def test_a_current_format_surface_checkpoint_is_resumed(cache_dir):
    part = _cold_store()
    _edited_evaluate()
    assert checkpoint_hits() == 1
    assert last_checkpoint_resume() == _surface_at(part)


@pytest.mark.parametrize('old', [4, '4', None, 'x'],
                         ids=['format_4', 'format_str_4', 'format_missing',
                              'format_junk'])
def test_a_stale_surface_checkpoint_is_not_resumed_and_is_restored(
        cache_dir, old):
    part = _cold_store()
    path = _sidecar(part)
    payload = _read(path)
    if old is None:
        del payload['format']
    else:
        payload['format'] = old
    path.write_text(json.dumps(payload), encoding='utf-8')
    _edited_evaluate()
    assert checkpoint_hits() == 0
    assert last_checkpoint_resume() is None
    flush_pending_checkpoints()
    again = _read(path)
    assert again['format'] == 5 and again['role'] == 'checkpoint'
    assert again['current_none'] is True
    _edited_evaluate(depth=9.0)
    assert checkpoint_hits() == 1
    assert last_checkpoint_resume() == _surface_at(part)


@pytest.mark.parametrize('old', [4, '4', None],
                         ids=['format_4', 'format_str_4', 'format_missing'])
def test_verify_sidecar_alone_refuses_a_stale_format(cache_dir, old):
    """#4432 OCC LOW-1: pin verify_sidecar's own format check directly.

    On checkpoint paths load_checkpoint refuses first, so this is the
    only test that fails if verify_sidecar's check alone is dropped.
    """
    from kenforma.geometry.disk_cache import (
        _bintools_read, _immediate_children, _wrap_like_evaluate,
        disk_cache_key, verify_sidecar,
    )
    part = _surface_first(depth=5.0)
    FeatureEvaluator(part).evaluate()
    kbc, side = entry_paths(disk_cache_key(part, posed=False), part)
    assert kbc.is_file() and side.is_file()
    # The whole-part reader verifies the current solid (child 0),
    # wrapped as evaluate() returns it.
    children = _immediate_children(_bintools_read(kbc))
    compound = _wrap_like_evaluate(children[0])
    payload = _read(side)
    assert verify_sidecar(compound, dict(payload), part) is True
    stale = dict(payload)
    if old is None:
        del stale['format']
    else:
        stale['format'] = old
    assert verify_sidecar(compound, stale, part) is False
