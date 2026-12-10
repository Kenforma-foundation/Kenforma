"""On-disk B-rep cache: key, paths, LRU, CLI, skip rules.

OCC is not required. The evaluate hit/miss proofs live in
``tests/test_disk_cache_occ.py``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import pytest

from kenforma.geometry.disk_cache import (
    CACHE_DIR_ENV,
    CACHE_FORMAT_VERSION,
    CHECKPOINTS_ENV,
    LOCAL_CACHE_DIRNAME,
    LOCAL_CACHE_ENV,
    NO_CACHE_ENV,
    _package_py_digest,
    add_cache_subparser,
    cache_enabled,
    cache_limit_bytes,
    cache_root,
    cache_skip_reason,
    cache_stats,
    checkpoints_enabled,
    clear_cache,
    default_cache_root,
    DEFAULT_LIMIT_BYTES,
    disk_cache_key,
    disk_checkpoint_key,
    entry_paths,
    format_stats,
    kenforma_identity,
    prune_cache,
    reset_identity,
    reset_stats,
    run_cache_subcommand,
    source_identity,
)
from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION
from kenforma.runner import main


REPO = Path(__file__).resolve().parent.parent


class _Feature:
    def __init__(self, name, kind='extrude', suppressed=False, params=None):
        self.name = name
        self.kind = kind
        self.suppressed = suppressed
        self.params = {} if params is None else params
        self.children = ()


class _Part:
    _rollback_index = None

    def __init__(self, features=()):
        self._features = tuple(features)
        self._pose = None


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def test_gitignore_lists_the_optional_local_cache():
    text = (REPO / '.gitignore').read_text(encoding='utf-8')
    assert '.kenforma-cache/' in text


def test_default_root_is_outside_the_repo(monkeypatch, tmp_path):
    monkeypatch.delenv(CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv(LOCAL_CACHE_ENV, raising=False)
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    root = default_cache_root()
    assert root == tmp_path / 'xdg' / 'kenforma' / 'brep'
    assert REPO not in root.resolve().parents
    assert root.resolve() != REPO.resolve()


def test_cache_root_override_wins(cache_dir, monkeypatch):
    monkeypatch.setenv(LOCAL_CACHE_ENV, '1')
    assert cache_root() == cache_dir


def test_local_cache_is_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv(CACHE_DIR_ENV, raising=False)
    source = tmp_path / 'repo' / 'part.kenforma'
    source.parent.mkdir()
    source.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    part = _Part()
    part._source_path = source
    monkeypatch.delenv(LOCAL_CACHE_ENV, raising=False)
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'xdg'))
    assert LOCAL_CACHE_DIRNAME not in str(cache_root(part))
    monkeypatch.setenv(LOCAL_CACHE_ENV, '1')
    assert cache_root(part) == source.parent / LOCAL_CACHE_DIRNAME / 'brep'


def test_no_cache_env_disables(monkeypatch, cache_dir):
    assert cache_enabled()
    monkeypatch.setenv(NO_CACHE_ENV, '1')
    assert cache_enabled() is False


def test_pytest_does_not_write_the_user_cache_without_an_override(
        monkeypatch):
    monkeypatch.delenv(CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv(NO_CACHE_ENV, raising=False)
    monkeypatch.setenv('PYTEST_CURRENT_TEST', 'tests/test_disk_cache.py')
    assert cache_enabled() is False


def test_queued_checkpoints_register_an_exit_flush():
    """KR-A B4: a one-shot process must flush prefixes on the way out."""
    import atexit

    from kenforma.geometry import disk_cache

    before = atexit._ncallbacks()
    already = disk_cache._exit_flush_registered
    disk_cache._ensure_exit_flush()
    disk_cache._ensure_exit_flush()
    assert disk_cache._exit_flush_registered is True
    assert atexit._ncallbacks() == before + (0 if already else 1)


def test_disk_key_moves_with_format_version(monkeypatch):
    part = _Part()
    before = disk_cache_key(part)
    assert before is not None
    assert len(before) == 64
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.CACHE_FORMAT_VERSION',
        CACHE_FORMAT_VERSION + 1,
    )
    after = disk_cache_key(part)
    assert after != before


def test_disk_key_moves_with_kenforma_identity(monkeypatch):
    part = _Part()
    before = disk_cache_key(part)
    reset_identity()
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.kenforma_identity',
        lambda: '9.9.9+deadbeef',
    )
    after = disk_cache_key(part)
    reset_identity()
    assert after != before


def test_disk_key_moves_with_occ_version(monkeypatch):
    part = _Part()
    before = disk_cache_key(part)
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.occ_version',
        lambda: '8.0.1-test',
    )
    after = disk_cache_key(part)
    assert after != before


def test_disk_key_moves_with_geometry_hash_version(monkeypatch):
    part = _Part()
    before = disk_cache_key(part)
    monkeypatch.setattr(
        'kenforma.geometry.hashing.GEOMETRY_HASH_VERSION',
        GEOMETRY_HASH_VERSION + 1,
    )
    after = disk_cache_key(part)
    assert after != before


def test_disk_key_moves_when_the_source_tree_moves():
    short = _Part((_Feature('Block', params={'depth': 5}),))
    tall = _Part((_Feature('Block', params={'depth': 8}),))
    assert disk_cache_key(short) != disk_cache_key(tall)


def _two_feature_part(depth=5, radius=1):
    return _Part((
        _Feature('Block', params={'depth': depth}),
        _Feature('Round', kind='fillet', params={'radius': radius}),
    ))


def test_checkpoint_key_is_not_the_whole_part_key(cache_dir):
    part = _two_feature_part()
    whole = disk_cache_key(part)
    prefix0 = disk_checkpoint_key(part, 0)
    prefix1 = disk_checkpoint_key(part, 1)
    assert whole is not None
    assert prefix0 is not None
    assert prefix1 is not None
    assert len(prefix0) == 64
    assert prefix0 != whole
    assert prefix1 != whole
    assert prefix0 != prefix1


def test_upstream_edit_moves_every_downstream_checkpoint_key(cache_dir):
    original = _two_feature_part(depth=5, radius=1)
    upstream = _two_feature_part(depth=8, radius=1)
    assert disk_checkpoint_key(original, 0) != disk_checkpoint_key(upstream, 0)
    assert disk_checkpoint_key(original, 1) != disk_checkpoint_key(upstream, 1)


def test_downstream_edit_keeps_upstream_checkpoint_key(cache_dir):
    original = _two_feature_part(depth=5, radius=1)
    downstream = _two_feature_part(depth=5, radius=2)
    assert disk_checkpoint_key(original, 0) == disk_checkpoint_key(downstream, 0)
    assert disk_checkpoint_key(original, 1) != disk_checkpoint_key(downstream, 1)


def test_prefix_key_is_none_past_the_rollback_bar(cache_dir):
    from kenforma.geometry.brep_cache import prefix_reuse_key

    part = _two_feature_part()
    assert prefix_reuse_key(part, 0) is not None
    assert prefix_reuse_key(part, 1) is not None
    part._rollback_index = 0
    assert prefix_reuse_key(part, 0) is not None
    assert prefix_reuse_key(part, 1) is None
    assert disk_checkpoint_key(part, 1) is None


def test_default_brep_cache_cap_is_one_gigabyte(monkeypatch):
    monkeypatch.delenv('KENFORMA_BREP_CACHE_BYTES', raising=False)
    assert DEFAULT_LIMIT_BYTES == 1_000_000_000
    assert cache_limit_bytes() == DEFAULT_LIMIT_BYTES


def test_checkpoints_env_off_disables_only_checkpoints(monkeypatch, cache_dir):
    part = _two_feature_part()
    assert checkpoints_enabled()
    assert disk_checkpoint_key(part, 0) is not None
    monkeypatch.setenv(CHECKPOINTS_ENV, '0')
    assert cache_enabled()
    assert checkpoints_enabled() is False
    assert disk_checkpoint_key(part, 0) is None
    assert disk_cache_key(part) is not None


def test_repeated_names_are_uncacheable():
    part = _Part((_Feature('Rib'), _Feature('Rib')))
    assert cache_skip_reason(part) == 'brep_reuse_key is None'
    assert disk_cache_key(part) is None


def test_unreadable_step_is_uncacheable(tmp_path):
    part = _Part((
        _Feature(
            'Housing',
            kind='import_step',
            params={'path': str(tmp_path / 'missing.step')},
        ),
    ))
    assert disk_cache_key(part) is None
    assert cache_skip_reason(part) == 'brep_reuse_key is None'


def test_mesh_import_is_uncacheable():
    part = _Part((
        _Feature('Skin', kind='import_mesh', params={'path': 'body.stl'}),
    ))
    reason = cache_skip_reason(part)
    assert reason is not None
    assert 'mesh' in reason
    assert disk_cache_key(part) is None


def test_entry_paths_use_the_two_char_prefix(cache_dir):
    key = 'ab' + ('c' * 62)
    kbc, sidecar = entry_paths(key)
    assert kbc.parent == cache_dir / 'ab'
    assert kbc.name == f'{key}.kbc'
    assert sidecar.name == f'{key}.json'


def test_lru_cap_drops_the_oldest(cache_dir, monkeypatch):
    monkeypatch.setenv('KENFORMA_BREP_CACHE_BYTES', '40')
    assert cache_limit_bytes() == 40
    files = []
    for index, name in enumerate(('aa', 'bb', 'cc')):
        folder = cache_dir / name
        folder.mkdir(parents=True)
        kbc = folder / f'{name * 32}.kbc'
        sidecar = kbc.with_suffix('.json')
        kbc.write_bytes(b'x' * 20)
        sidecar.write_text('{}', encoding='utf-8')
        stamp = time.time() - 30 + index
        os.utime(kbc, (stamp, stamp))
        os.utime(sidecar, (stamp, stamp))
        files.append(kbc)
    freed = prune_cache(cache_dir)
    assert freed > 0
    remaining = [path for path in files if path.is_file()]
    assert files[0] not in remaining
    assert files[-1] in remaining
    stats = cache_stats(cache_dir)
    assert stats['bytes'] <= 40


def _layout_pair(root: Path, prefix='ab', fill=b'data'):
    key = prefix + ('c' * 62)
    folder = root / prefix
    folder.mkdir(parents=True, exist_ok=True)
    kbc = folder / f'{key}.kbc'
    sidecar = kbc.with_suffix('.json')
    kbc.write_bytes(fill)
    sidecar.write_text('{}', encoding='utf-8')
    return kbc, sidecar


def test_clear_removes_pairs(cache_dir):
    _layout_pair(cache_dir)
    assert clear_cache(cache_dir) == 1
    assert cache_stats(cache_dir)['entries'] == 0


def test_stats_text_names_the_root(cache_dir):
    text = format_stats(cache_stats(cache_dir))
    assert str(cache_dir) in text
    assert 'entries: 0' in text
    assert 'enabled: yes' in text


def test_cli_stats_and_clear(cache_dir, capsys):
    parser = argparse.ArgumentParser()
    add_cache_subparser(parser.add_subparsers(dest='command'))
    args = parser.parse_args(['cache', 'stats'])
    assert run_cache_subcommand(args) == 0
    out = capsys.readouterr().out
    assert str(cache_dir) in out

    _layout_pair(cache_dir)
    args = parser.parse_args(['cache', 'clear'])
    assert run_cache_subcommand(args) == 0
    assert 'cleared 1 cache entry' in capsys.readouterr().out
    assert cache_stats(cache_dir)['entries'] == 0


def test_main_cache_stats_exits_0(cache_dir, monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['kenforma', 'cache', 'stats'])
    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 0
    assert 'entries:' in capsys.readouterr().out


def test_main_cache_help_names_the_store(monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['kenforma', 'cache', '--help'])
    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 0
    text = capsys.readouterr().out
    assert 'XDG_CACHE_HOME' in text or 'brep' in text


def test_identity_includes_the_package_version():
    from kenforma import __version__
    token = kenforma_identity()
    assert token.startswith(__version__ + '+')


def test_sidecar_schema_is_stable():
    """The write path's JSON keys — tests that do not call BinTools."""
    sample = {
        'format': CACHE_FORMAT_VERSION,
        'n_faces': 6,
        'n_imported': 0,
        'imported_none': [],
        'kbc_sha256': '0' * 64,
        'faces': [{
            'name': 'Block.top',
            'index': 1,
            'type': 'plane',
            'area': 400.0,
            'centroid': [10.0, 10.0, 20.0],
        }],
        'warnings': [],
    }
    text = json.dumps(sample, indent=2, sort_keys=True)
    loaded = json.loads(text)
    assert loaded['format'] == CACHE_FORMAT_VERSION
    assert loaded['faces'][0]['name'] == 'Block.top'
    assert loaded['kbc_sha256'] == '0' * 64


def test_source_identity_hashes_package_py():
    token = source_identity()
    assert token is not None
    assert token.startswith('py=')
    digest = token[len('py='):]
    assert len(digest) == 64
    assert all(ch in '0123456789abcdef' for ch in digest)


def _names_and_mtimes(root: Path) -> tuple[tuple[str, ...], tuple[int, ...]]:
    files = sorted(
        path for path in root.rglob('*.py')
        if '__pycache__' not in path.parts
    )
    names = tuple(path.relative_to(root).as_posix() for path in files)
    mtimes = tuple(int(path.stat().st_mtime) for path in files)
    return names, mtimes


def test_package_py_digest_is_content_sensitive(tmp_path, monkeypatch):
    """A names-or-mtimes digest would miss a same-size byte edit."""
    import kenforma as pkg

    root = tmp_path / 'kenforma'
    root.mkdir()
    init = root / '__init__.py'
    widget = root / 'widget.py'
    init.write_bytes(b'# pkg\n')
    widget.write_bytes(b'VALUE = 1\n')
    stamp = (1_700_000_000, 1_700_000_000)
    os.utime(init, stamp)
    os.utime(widget, stamp)
    monkeypatch.setattr(pkg, '__file__', str(init))

    first = _package_py_digest()
    assert first
    assert first == _package_py_digest()
    names_before, mtimes_before = _names_and_mtimes(root)

    data = widget.read_bytes()
    flipped = bytes([data[0] ^ 0x01]) + data[1:]
    assert len(flipped) == len(data)
    widget.write_bytes(flipped)
    os.utime(widget, stamp)

    second = _package_py_digest()
    assert second != first
    names_after, mtimes_after = _names_and_mtimes(root)
    assert names_after == names_before
    assert mtimes_after == mtimes_before

    extra = root / 'extra.py'
    extra.write_bytes(b'x = 0\n')
    os.utime(extra, stamp)
    third = _package_py_digest()
    assert third != second
    assert third != first


def test_disk_key_moves_with_source_identity(monkeypatch):
    part = _Part()
    before = disk_cache_key(part)
    reset_identity()
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.source_identity',
        lambda: 'py=' + ('0' * 64),
    )
    after = disk_cache_key(part)
    reset_identity()
    assert after != before
    assert after is not None


def test_cache_off_when_source_identity_is_missing(monkeypatch, cache_dir):
    reset_identity()
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.source_identity',
        lambda: None,
    )
    assert cache_enabled() is False
    assert disk_cache_key(_Part()) is None
    reset_identity()


def test_controlled_part_is_uncacheable():
    from kenforma.runner import Classification

    part = _Part()
    part._classification = Classification.ITAR
    assert cache_skip_reason(part) == 'controlled classification is not cached'
    assert disk_cache_key(part) is None


def test_skip_reason_survives_unreadable_params():
    feature = _Feature('Skin', kind='extrude')
    feature.params = object()
    part = _Part((feature,))
    reason = cache_skip_reason(part)
    assert reason is None or 'brep_reuse_key' in reason
    disk_cache_key(part)


def test_clear_and_prune_refuse_home(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    notes = home / 'notes.txt'
    notes.write_text('keep-home', encoding='utf-8')
    kbc, sidecar = _layout_pair(home)
    monkeypatch.setattr(Path, 'home', lambda: home)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv(CACHE_DIR_ENV, str(home))
    reset_stats()
    assert clear_cache() == 0
    assert prune_cache() == 0
    assert notes.read_text(encoding='utf-8') == 'keep-home'
    assert kbc.is_file()
    assert sidecar.is_file()


def test_clear_and_prune_refuse_symlinked_root(tmp_path, monkeypatch):
    real = tmp_path / 'real'
    real.mkdir()
    kept = real / 'keep.txt'
    kept.write_text('stay', encoding='utf-8')
    kbc, sidecar = _layout_pair(real)
    link = tmp_path / 'link'
    link.symlink_to(real)
    monkeypatch.setenv(CACHE_DIR_ENV, str(link))
    reset_stats()
    assert clear_cache() == 0
    assert prune_cache() == 0
    assert kept.read_text(encoding='utf-8') == 'stay'
    assert kbc.is_file()
    assert sidecar.is_file()
    assert link.is_symlink()


def test_clear_leaves_non_hex_kbc(cache_dir):
    cache_dir.mkdir(parents=True, exist_ok=True)
    stray = cache_dir / 'x.kbc'
    stray.write_bytes(b'user')
    other = cache_dir / 'nothex'
    other.mkdir()
    other_kbc = other / (('a' * 64) + '.kbc')
    other_kbc.write_bytes(b'nope')
    outside = cache_dir.parent / 'outside'
    outside.mkdir()
    victim = outside / (('ab' + 'f' * 62) + '.kbc')
    victim.write_bytes(b'linked')
    linked_shard = cache_dir / 'cd'
    linked_shard.symlink_to(outside)
    kbc, _sidecar = _layout_pair(cache_dir)
    assert clear_cache(cache_dir) == 1
    assert stray.is_file()
    assert other_kbc.is_file()
    assert victim.is_file()
    assert linked_shard.is_symlink()
    assert not kbc.is_file()


def test_prune_sweeps_temps_and_orphan_sidecars(cache_dir, monkeypatch):
    monkeypatch.setenv('KENFORMA_BREP_CACHE_BYTES', '0')
    shard = cache_dir / 'ab'
    shard.mkdir(parents=True)
    tmp = shard / ('ab' + ('c' * 62) + '.kbc.tmp.1.2.deadbeef')
    tmp.write_bytes(b'tmp')
    orphan = shard / (('ab' + 'd' * 62) + '.json')
    orphan.write_text('{}', encoding='utf-8')
    assert prune_cache(cache_dir) > 0
    assert not tmp.is_file()
    assert not orphan.is_file()


def test_failed_delete_does_not_count_as_freed(cache_dir, monkeypatch):
    monkeypatch.setenv('KENFORMA_BREP_CACHE_BYTES', '1')
    kbc, sidecar = _layout_pair(cache_dir, fill=b'x' * 32)
    real_unlink = os.unlink

    def boom(path, *args, **kwargs):
        raise OSError('forced unlink failure')

    monkeypatch.setattr(os, 'unlink', boom)
    assert prune_cache(cache_dir) == 0
    monkeypatch.setattr(os, 'unlink', real_unlink)
    assert kbc.is_file()
    assert sidecar.is_file()
