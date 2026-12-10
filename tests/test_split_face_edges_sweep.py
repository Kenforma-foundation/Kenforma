"""#3262: per-example sweep, one build per stem, both checks kept.

Pure Python. Pins the helpers and the OCC test file's wiring so a
later edit cannot put the 47-example loop back behind one 135 s
module fixture, drop a check, or rebuild the same stem twice.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

from tests.split_face_edges_sweep import (
    EXAMPLES,
    SLOW_SWEEP_STEMS,
    ExampleBuildCache,
    enumerate_split_faces,
    example_params,
    example_paths,
    moved_for,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
OCC_FILE = REPO_ROOT / 'tests' / 'test_geometry_split_face_edges.py'
SHIPPED = 47


class _Face:
    def __init__(self, identifier, pieces, n_edges):
        self.identifier = identifier
        self._pieces = pieces
        self.edges = [object()] * n_edges

    def _matched_occ_faces(self):
        return self._pieces


class _Registry:
    def __init__(self, faces):
        self._faces = faces

    def active_faces(self):
        return list(self._faces)


class _Part:
    def __init__(self, faces):
        self._face_registry = _Registry(faces)


class _Result:
    def __init__(self, part=None, errors=None):
        self.part = part
        self.errors = list(errors or [])


def _split_part():
    return _Part([
        _Face('Bore.wall', (object(), object()), 6),
        _Face('Pad.top', (object(),), 4),
        _Face('Ghost.wall', (object(), object()), 0),
    ])


def test_example_paths_are_the_shipped_set():
    paths = example_paths()
    assert len(paths) == SHIPPED
    assert paths == tuple(sorted(EXAMPLES.glob('*.kenforma')))
    assert all(path.suffix == '.kenforma' for path in paths)
    assert len({path.stem for path in paths}) == SHIPPED


def test_moved_for_keeps_only_that_stem():
    moved = {
        'spur_gear:BoreCut.wall': 6,
        'spur_gear:GapCut.wall': 7,
        'open_box:Skin.inner': 12,
    }
    assert moved_for(moved, 'spur_gear') == {
        'spur_gear:BoreCut.wall': 6,
        'spur_gear:GapCut.wall': 7,
    }
    assert moved_for(moved, 'open_box') == {'open_box:Skin.inner': 12}
    assert moved_for(moved, 'bracket') == {}


def test_enumerate_matches_the_old_sweep_rules():
    moved, empty = enumerate_split_faces(_split_part(), 'demo')
    assert moved == {'demo:Bore.wall': 6, 'demo:Ghost.wall': 0}
    assert empty == ['demo:Ghost.wall']
    assert enumerate_split_faces(None, 'demo') == ({}, [])


def test_cache_builds_a_stem_once():
    calls = []
    part = _split_part()

    def run(path):
        calls.append(path)
        return _Result(part=part)

    cache = ExampleBuildCache(run)
    path = EXAMPLES / 'spur_gear.kenforma'
    first = cache.sweep(path)
    second = cache.sweep(path)
    again = cache.result(path)
    assert calls == [str(path)]
    assert cache.n_builds == 1
    assert first == second
    assert first[0] == {'spur_gear:Bore.wall': 6, 'spur_gear:Ghost.wall': 0}
    assert first[1] == ['spur_gear:Ghost.wall']
    assert again.part is part
    assert cache.part(path) is part


def test_cache_does_not_rerun_a_failed_build():
    calls = []

    def run(path):
        calls.append(path)
        return _Result(errors=['no solid'])

    cache = ExampleBuildCache(run)
    path = EXAMPLES / 'bracket.kenforma'
    assert cache.sweep(path) == ({}, [])
    assert cache.part(path) is None
    assert cache.result(path).errors == ['no solid']
    assert calls == [str(path)]
    assert cache.n_builds == 1


def test_cache_keys_stems_not_paths():
    calls = []

    def run(path):
        calls.append(path)
        return _Result(part=_Part([]))

    cache = ExampleBuildCache(run)
    a = REPO_ROOT / 'examples' / 'open_box.kenforma'
    b = EXAMPLES / 'open_box.kenforma'
    cache.sweep(a)
    cache.sweep(b)
    assert cache.n_builds == 1
    assert len(calls) == 1


def test_every_moved_stem_is_a_shipped_example():
    """Coverage must not drop a MOVED row by omitting its file."""
    src = OCC_FILE.read_text(encoding='utf-8')
    stems = {path.stem for path in example_paths()}
    keys = re.findall(r"'([a-z0-9_]+:[^']+)'", src)
    moved_stems = {key.split(':', 1)[0] for key in keys if ':' in key}
    assert moved_stems
    missing = moved_stems - stems
    assert missing == set(), missing


def test_occ_file_parametrizes_both_checks_per_example():
    src = OCC_FILE.read_text(encoding='utf-8')
    assert 'whole_example_sweep' not in src
    assert 'scope=\'module\'' not in src
    assert 'scope="module"' not in src
    assert 'test_only_the_split_faces_moved' in src
    assert 'test_every_face_that_bound_still_has_edges' in src
    assert src.count('@pytest.mark.parametrize(\'path\'') == 2
    assert 'example_params()' in src
    assert 'moved_for(MOVED, path.stem)' in src
    assert 'empty == []' in src
    assert 'ExampleBuildCache' in src
    helper = (REPO_ROOT / 'tests' / 'split_face_edges_sweep.py').read_text(
        encoding='utf-8')
    assert 'xdist_group' in helper
    assert 'split_face_' in helper


def test_example_params_cover_every_shipped_stem():
    """The factory the OCC file calls must still be the full glob."""
    params = example_params()
    ids = [param.id for param in params]
    stems = [path.stem for path in example_paths()]
    assert ids == stems
    assert len(params) == SHIPPED
    for param, path in zip(params, example_paths(), strict=True):
        assert param.values == (path,)
        marks = [mark.name for mark in param.marks]
        assert 'xdist_group' in marks
        group = next(mark for mark in param.marks if mark.name == 'xdist_group')
        assert group.args == (f'split_face_{path.stem}',)


def test_xdist_group_is_per_stem_so_loadgroup_keeps_both_checks():
    """Two tests, one group name per example — not one group for the class.

    The measured bug: an unmarked class split across workers and the
    module fixture ran twice. A single class-level group would pack
    all 47 examples onto one worker and recreate the 135 s test.
    """
    groups = [
        next(mark.args[0] for mark in param.marks if mark.name == 'xdist_group')
        for param in example_params()
    ]
    assert len(set(groups)) == SHIPPED
    assert all(name.startswith('split_face_') for name in groups)


def test_castle_dice_tower_is_not_slow():
    """#3264: castle stays in the shipped sweep and is no longer ``slow``."""
    assert 'castle_dice_tower' not in SLOW_SWEEP_STEMS
    helper = (REPO_ROOT / 'tests' / 'split_face_edges_sweep.py').read_text(
        encoding='utf-8')
    assert '#3264' in helper
    assert 'castle_dice_tower' in helper
    found = None
    for param in example_params():
        if param.id == 'castle_dice_tower':
            found = param
            break
    assert found is not None
    names = [mark.name for mark in found.marks]
    assert 'slow' not in names
    assert 'xdist_group' in names
    assert all(
        'slow' not in [mark.name for mark in param.marks]
        for param in example_params()
    )
    stems = {path.stem for path in example_paths()}
    assert SLOW_SWEEP_STEMS <= stems
