"""A warm whole-part disk-cache hit keeps the surface bodies.

OCC on #4386 (comment 7165626937, reproduced on main): "a warm disk-cache
(~/.cache/kenforma/brep) hit drops every surface body from
_surface_bodies — the second evaluation of the same surface_extrude or
surface_extend in a fresh process returns {}." ``store_evaluated`` now
packs ``_surface_bodies`` beside the solid (CACHE_FORMAT_VERSION 5) and
``load_evaluated`` restores it, as ``load_checkpoint`` already did.
Every test uses a temp ``KENFORMA_BREP_CACHE_DIR``, never the real cache.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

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

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def _part(name):
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())


def _tube():
    part = _part('tube')

    @part.sketch(part.XY_plane, name='tube')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.surface_extrude(outline, depth=20 * mm, name='Wall')
    return part


def _two_walls():
    part = _part('walls')
    for name, sk, (x0, y0, x1, y1) in (('A', 'a', (0, 0, 10, 0)),
                                       ('B', 'b', (10, 0, 10, 10))):
        @part.sketch(part.XY_plane, name=sk)
        def edge(s, x0=x0, y0=y0, x1=x1, y1=y1):
            s.polyline([(x0 * mm, y0 * mm), (x1 * mm, y1 * mm)],
                       closed=False, name='span')
            return s

        part.surface_extrude(edge, depth=10 * mm, name=name)
    return part


def _block():
    part = _part('block')

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=5 * mm, name='Boss1')
    return part


def _area(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return round(props.Mass(), 6)


def _bodies(build):
    evaluator = FeatureEvaluator(build(), posed=False)
    evaluator.evaluate()
    return {name: _area(shape)
            for name, shape in evaluator._surface_bodies.items()}


@pytest.mark.parametrize('build, expected', [
    (_tube, {'Wall': 800.0}),
    (_two_walls, {'A': 100.0, 'B': 100.0}),
], ids=['tube', 'two_walls'])
def test_a_warm_hit_keeps_every_surface_body(cache_dir, build, expected):
    cold = _bodies(build)
    assert (hits(), stores()) == (0, 1)
    warm = _bodies(build)
    assert hits() == 1
    assert cold == expected
    assert warm == expected


def test_a_solid_part_hit_has_no_surface_bodies(cache_dir):
    assert _bodies(_block) == {}
    assert _bodies(_block) == {}
    assert hits() == 1


def test_an_entry_without_surface_rows_is_a_miss(cache_dir):
    part = _tube()
    _bodies(_tube)
    key = disk_cache_key(part, posed=False)
    _kbc, sidecar_path = entry_paths(key, part)
    sidecar = json.loads(sidecar_path.read_text(encoding='utf-8'))
    assert sidecar['surfaces'] == [{'name': 'Wall', 'none': False}]
    del sidecar['surfaces']
    sidecar_path.write_text(json.dumps(sidecar), encoding='utf-8')
    reset_stats()
    assert _bodies(_tube) == {'Wall': 800.0}
    assert (hits(), misses()) == (0, 1)


_CHILD = r'''
import sys
sys.path.insert(0, {repo!r})
from tests.test_disk_cache_surface_bodies_occ import _bodies, _tube, _two_walls
from kenforma.geometry.disk_cache import hits
print(sorted(_bodies(_tube)), sorted(_bodies(_two_walls)), hits())
'''


def test_a_second_fresh_process_keeps_the_surface_bodies(tmp_path):
    env = dict(os.environ)
    env[CACHE_DIR_ENV] = str(tmp_path / 'brep')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    code = _CHILD.format(repo=str(REPO))
    lines = []
    for _ in range(2):
        out = subprocess.run(
            [sys.executable, '-c', code], cwd=str(REPO), env=env,
            capture_output=True, text=True, timeout=300, check=True)
        lines.append(out.stdout.strip().splitlines()[-1])
    assert lines == ["['Wall'] ['A', 'B'] 0", "['Wall'] ['A', 'B'] 2"]
