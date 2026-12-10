"""
tests/test_collab_purge.py
==========================
Phase C1.d — ``kenforma pull --purge-controlled``.

Decision 2 chose *where* a controlled part may be cached. This is how an
operator takes it back off the machine, and it is the last piece of C1.d
(`docs/phase-c1-collaboration-design.md`).

The shape of the thing
----------------------
It takes **no assembly**: it is about the cache, not about any one file.
It empties ``$KENFORMA_CONTROLLED_CACHE_DIR`` and nothing else — the
ordinary cache never holds a controlled part, because
``resolve_write_root`` refuses before the write.

It also removes the **git mirror of every repo that served a
controlled part**, because those mirrors hold the controlled blob.
``ensure_mirror`` makes a blobless clone (``--filter=blob:none``),
which makes it tempting to say they carry only metadata — an earlier
draft of this file said exactly that. They do not: a blobless clone is
a *promisor* clone, and ``git cat-file`` lazily fetches a missing blob
**and keeps it**. ``read_blob`` does that for every part pulled.

``TestTheMirrorsHoldControlledContent`` below is what settles it, and
it settles it the only way that works: delete the upstream repository
entirely, then ask the mirror for the blob. It still answers. A
byte-level grep of the cache finds nothing, because pack objects are
zlib-compressed — which is why grepping is the wrong instrument and why
that test greps *and* asks git, and asserts the two disagree.

**This means there is a live defect underneath this command**, and
purging is not a fix for it: an ordinary pull leaves controlled bytes
in the uncontrolled cache the moment it runs. Raised for Andrew in the
PR body; the tests here pin the behaviour as it is.

"Purged" has to mean purged, so a partial delete exits non-zero and
names what survived.

Everything runs over ``file://`` against throwaway git repos.

Run with:
    pytest tests/test_collab_purge.py -v
"""

from __future__ import annotations

import errno
import ntpath
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    ClassificationBoundaryError,
    CollabError,
    ControlledCacheRootError,
    GitCommandError,
    ProbeResidualError,
    RemotePart,
    StaleMirrorError,
    controlled_parts_on_disk,
    controlled_cache_root,
    mirror_dir,
    pull_part,
    purge_controlled,
)
from kenforma.collab import _cache
from kenforma.collab._pull import add_pull_subparser, run_pull_subcommand
from kenforma.collab._rmtree import (
    _WIN_BACKOFF_S,
    _force_writable,
    _retry_func,
    is_git_object_path,
    remove,
    rmtree,
    unlink,
)
from kenforma.runner import Classification


#: A string that appears only inside the controlled part's source, so a
#: grep over the caches answers "did any of this leak" directly.
CANARY = 'THROAT_DIAMETER_CANARY_9f2c'

ITAR_PART = (
    '# Classification: ITAR CONTROLLED\n'
    f'{CANARY} = 12.7\n'
)

UNCONTROLLED_PART = (
    '# Classification: UNCONTROLLED\n'
    'BRACKET_THICKNESS = 3.0\n'
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', lambda: home)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'cache'))
    monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
    monkeypatch.delenv(ALLOW_CONTROLLED_IN_CI_ENV, raising=False)
    monkeypatch.delenv('CI', raising=False)


class _Upstream:
    def __init__(self, path: Path):
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self._git('init', '--quiet', '-b', 'main')

    def _git(self, *args) -> str:
        result = subprocess.run(
            ['git', '-c', 'user.email=seat1@example.invalid',
             '-c', 'user.name=seat one', *args],
            cwd=self.path, capture_output=True, text=True)
        if result.returncode != 0:
            raise AssertionError(
                f'test git {" ".join(args)} failed: {result.stderr}')
        return result.stdout.strip()

    @property
    def url(self) -> str:
        return f'file://{self.path}'

    def write(self, rel: str, content: str) -> str:
        target = self.path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        self._git('add', '-A')
        self._git('commit', '--quiet', '-m', f'add {rel}')
        return self._git('rev-parse', 'HEAD')


@pytest.fixture
def pulled_controlled(tmp_path):
    """One ITAR part, pulled into the vault."""
    repo = _Upstream(tmp_path / 'up_itar')
    repo.write('parts/nozzle.kenforma', ITAR_PART)
    pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma', ref='main')
    return pull_part(pin, update=True)


def _args(**overrides):
    """The parsed args ``kenforma pull`` would hand the subcommand."""
    import argparse

    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest='command')
    add_pull_subparser(subparsers)
    argv = ['pull', '--purge-controlled']
    if overrides.pop('yes', False):
        argv.append('--yes')
    return parser.parse_args(argv)


# ── The function ─────────────────────────────────────────────────────────────

class TestPurgeControlled:

    def test_it_removes_the_part(self, tmp_path, pulled_controlled):
        assert pulled_controlled.cached_path.is_file()
        result = purge_controlled()
        assert result.removed
        assert not pulled_controlled.cached_path.exists()

    def test_it_reports_what_it_removed(self, tmp_path, pulled_controlled):
        result = purge_controlled()
        assert len(result.parts) == 1
        assert 'nozzle.kenforma' in str(result.parts[0])

    def test_the_vault_is_empty_afterwards(self, tmp_path,
                                           pulled_controlled):
        purge_controlled()
        root = tmp_path / 'vault'
        assert not root.exists() or list(root.rglob('*')) == []

    def test_the_index_goes_too(self, tmp_path, pulled_controlled):
        """It records url, path, commit and classification of every
        controlled pull — a description of controlled work, so it has no
        business surviving a purge."""
        index = tmp_path / 'vault' / 'index.json'
        assert index.is_file()
        purge_controlled()
        assert not index.exists()

    def test_it_is_idempotent(self, tmp_path, pulled_controlled):
        assert purge_controlled().removed
        again = purge_controlled()
        assert again.removed
        assert again.parts == []

    def test_an_unconfigured_root_is_nothing_to_do(self, monkeypatch):
        monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV)
        result = purge_controlled()
        assert not result.configured
        assert 'nothing to purge' in result.describe()

    def test_a_configured_but_missing_root_is_nothing_to_do(self,
                                                            tmp_path):
        assert not (tmp_path / 'vault').exists()
        result = purge_controlled()
        assert result.removed
        assert result.parts == []


# ── What it must not touch ───────────────────────────────────────────────────

class TestItLeavesTheOrdinaryCacheAlone:

    @pytest.fixture
    def both(self, tmp_path):
        plain = _Upstream(tmp_path / 'up_plain')
        plain.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        ok = pull_part(RemotePart(url=plain.url, ref='main',
                                  path='parts/l_bracket.kenforma'),
                       update=True)
        itar = _Upstream(tmp_path / 'up_itar')
        itar.write('parts/nozzle.kenforma', ITAR_PART)
        controlled = pull_part(RemotePart(url=itar.url, ref='main',
                                          path='parts/nozzle.kenforma'),
                               update=True)
        return ok, controlled

    def test_the_uncontrolled_part_survives(self, both):
        ok, _ = both
        purge_controlled()
        assert ok.cached_path.is_file()

    def test_and_the_controlled_one_does_not(self, both):
        _, controlled = both
        purge_controlled()
        assert not controlled.cached_path.exists()

    def test_the_ordinary_index_survives(self, tmp_path, both):
        purge_controlled()
        assert (tmp_path / 'cache' / 'index.json').is_file()

    def test_the_two_repos_mirror_into_different_roots(self, tmp_path,
                                                       both):
        """Two upstreams, one controlled. They never share a root: the
        controlled remote's mirror is in the vault from the first pull,
        which is what stops its blobs reaching the ordinary cache."""
        assert len(_mirrors_in(tmp_path / 'cache')) == 1
        assert len(_mirrors_in(tmp_path / 'vault')) == 1

    def test_only_the_controlled_repos_mirror_goes(self, tmp_path, both):
        """The controlled repo's mirror holds its blob and must go; the
        other is untouched work."""
        result = purge_controlled()
        assert len(result.mirrors) == 1
        assert len(_mirrors_in(tmp_path / 'cache')) == 1
        assert _mirrors_in(tmp_path / 'vault') == []

    def test_the_surviving_mirror_still_serves_its_part(self, tmp_path,
                                                        both):
        """Removal is per-repo, not a blanket wipe of repos/."""
        ok, _ = both
        purge_controlled()
        mirror = _mirror_of(tmp_path, 'cache')
        out = subprocess.run(
            ['git', '-C', str(mirror), 'cat-file', 'blob',
             f'{ok.commit}:parts/l_bracket.kenforma'],
            capture_output=True, text=True)
        assert out.returncode == 0
        assert 'BRACKET_THICKNESS' in out.stdout


def _grep(root: Path) -> list:
    """Every file under ``root`` whose bytes contain the canary."""
    hits = []
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        try:
            if CANARY.encode() in path.read_bytes():
                hits.append(path)
        except OSError:
            pass
    return hits


def _mirrors_in(root: Path) -> list:
    repos = root / 'repos'
    return sorted(repos.iterdir()) if repos.is_dir() else []


def _mirror_of(tmp_path, where='vault'):
    """The one mirror under `where`. Controlled remotes live in the vault."""
    repos = _mirrors_in(tmp_path / where)
    assert len(repos) == 1, repos
    return repos[0]


def _cat_blob(mirror: Path, commit: str, path: str):
    return subprocess.run(
        ['git', '-C', str(mirror), 'cat-file', 'blob', f'{commit}:{path}'],
        capture_output=True, text=True)


def _plant_ordinary_itar_mirror(tmp_path: Path):
    """A registry-named ITAR mirror under the ordinary cache, no vault."""
    repo = _Upstream(tmp_path / 'up_legacy_itar')
    commit = repo.write('parts/nozzle.kenforma', ITAR_PART)
    _cache.record_repo_classification(repo.url, Classification.ITAR)
    dest = _cache.mirror_dir(repo.url, root=_cache.cache_root())
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(repo.path, dest)
    return dest, commit


class TestTheMirrorsHoldControlledContent:
    """The measurement the purge's scope rests on.

    A blobless clone is a promisor clone: ``cat-file`` fetches a missing
    blob and keeps it. So the mirror under the *uncontrolled* cache ends
    up holding the controlled source, and the purge has to remove it.
    """

    def test_git_can_produce_the_controlled_file_from_the_mirror(
        self, tmp_path, pulled_controlled,
    ):
        out = _cat_blob(_mirror_of(tmp_path), pulled_controlled.commit,
                        'parts/nozzle.kenforma')
        assert out.returncode == 0
        assert CANARY in out.stdout

    def test_and_it_still_can_with_the_upstream_deleted(self, tmp_path,
                                                        pulled_controlled):
        """The proof the bytes are *stored* here rather than proxied:
        take the upstream away and ask again."""
        shutil.rmtree(tmp_path / 'up_itar')
        out = _cat_blob(_mirror_of(tmp_path), pulled_controlled.commit,
                        'parts/nozzle.kenforma')
        assert out.returncode == 0
        assert CANARY in out.stdout

    def test_a_byte_grep_does_not_find_it(self, tmp_path,
                                          pulled_controlled):
        """Why grepping is the wrong instrument, pinned so nobody
        concludes 'clean' from a grep again: pack objects are
        zlib-compressed, so the canary is unreadable to a byte scan
        while git hands it over on request."""
        assert _grep(tmp_path / 'cache') == []

    def test_the_canary_is_greppable_in_the_vault(self, tmp_path,
                                                  pulled_controlled):
        """The control for the test above: the grep works when the
        bytes are stored uncompressed, as the extracted part is."""
        assert _grep(tmp_path / 'vault')


class TestNoControlledContentIsLeftBehind:

    def test_the_mirror_is_removed(self, tmp_path, pulled_controlled):
        mirror = _mirror_of(tmp_path)
        purge_controlled()
        assert not mirror.exists()

    def test_and_git_can_no_longer_produce_the_file(self, tmp_path,
                                                    pulled_controlled):
        commit = pulled_controlled.commit
        mirror = _mirror_of(tmp_path)
        purge_controlled()
        out = _cat_blob(mirror, commit, 'parts/nozzle.kenforma')
        assert out.returncode != 0
        assert CANARY not in out.stdout

    def test_the_result_names_the_mirror_it_removed(self, tmp_path,
                                                    pulled_controlled):
        result = purge_controlled()
        assert len(result.mirrors) == 1
        assert 'held the controlled blob' in result.describe()

    def test_nothing_greppable_survives_anywhere(self, tmp_path,
                                                 pulled_controlled):
        purge_controlled()
        assert _grep(tmp_path / 'cache') == []
        assert _grep(tmp_path / 'vault') == []


class TestALegacyCacheIsStillSweptUp:
    """A cache filled before controlled mirrors moved into the vault.

    Those installations have a controlled remote's mirror sitting under
    ``$KENFORMA_CACHE_DIR``, holding the blob. Purging has to find it,
    and has to say so rather than report success when it cannot.
    """

    @pytest.fixture
    def legacy(self, tmp_path, pulled_controlled):
        """Put the controlled mirror where an older kenforma left it."""
        import shutil as _shutil

        vault_mirror = _mirror_of(tmp_path)
        legacy_mirror = tmp_path / 'cache' / 'repos' / vault_mirror.name
        legacy_mirror.parent.mkdir(parents=True, exist_ok=True)
        _shutil.copytree(vault_mirror, legacy_mirror)
        return legacy_mirror

    def test_the_planted_mirror_really_does_hold_the_blob(
        self, tmp_path, pulled_controlled, legacy,
    ):
        # The fixture is only worth anything if it reproduces the thing.
        out = _cat_blob(legacy, pulled_controlled.commit,
                        'parts/nozzle.kenforma')
        assert out.returncode == 0
        assert CANARY in out.stdout

    def test_the_registry_finds_it_and_the_purge_removes_it(
        self, tmp_path, pulled_controlled, legacy,
    ):
        # The repository registry lives in the ordinary index, which is
        # why it survives losing the vault's own index.
        (tmp_path / 'vault' / 'index.json').unlink()
        result = purge_controlled()
        assert not legacy.exists()
        assert legacy in result.mirrors
        assert result.removed

    def test_and_git_can_no_longer_produce_the_file_from_it(
        self, tmp_path, pulled_controlled, legacy,
    ):
        commit = pulled_controlled.commit
        purge_controlled()
        out = _cat_blob(legacy, commit, 'parts/nozzle.kenforma')
        assert out.returncode != 0
        assert CANARY not in out.stdout


class TestItRefusesWhenItCannotIdentifyTheMirrors:
    """With neither record, a legacy mirror cannot be found.

    Reporting success then would be a lie: the blob is still on the
    machine, in a pack, where no grep will show it.
    """

    @pytest.fixture
    def blinded(self, tmp_path, pulled_controlled):
        """A legacy mirror, and both records of it destroyed."""
        import shutil as _shutil

        vault_mirror = _mirror_of(tmp_path)
        legacy_mirror = tmp_path / 'cache' / 'repos' / vault_mirror.name
        legacy_mirror.parent.mkdir(parents=True, exist_ok=True)
        _shutil.copytree(vault_mirror, legacy_mirror)
        (tmp_path / 'vault' / 'index.json').unlink()
        (tmp_path / 'cache' / 'index.json').unlink()
        return legacy_mirror

    def test_it_stops_the_purge(self, tmp_path, blinded):
        assert not purge_controlled().removed

    def test_and_removes_nothing(self, tmp_path, pulled_controlled,
                                 blinded):
        purge_controlled()
        assert pulled_controlled.cached_path.is_file()
        assert blinded.exists()

    def test_the_message_says_what_is_still_on_disk(self, tmp_path,
                                                    blinded):
        text = purge_controlled().describe()
        assert 'could not be identified' in text
        assert 'PURGE INCOMPLETE' in text

    def test_the_cli_exits_non_zero(self, tmp_path, blinded):
        assert run_pull_subcommand(_args(yes=True)) == 1


# ── The CLI ──────────────────────────────────────────────────────────────────

class TestTheSubcommand:

    def test_purge_needs_no_assembly(self, tmp_path, pulled_controlled,
                                     capsys):
        assert run_pull_subcommand(_args(yes=True)) == 0
        assert not pulled_controlled.cached_path.exists()

    def test_it_lists_what_it_will_remove_first(self, tmp_path,
                                                pulled_controlled, capsys):
        run_pull_subcommand(_args(yes=True))
        out = capsys.readouterr().out
        assert 'About to remove 1 controlled part(s)' in out
        assert 'nozzle.kenforma' in out

    def test_the_prompt_count_does_not_follow_a_symlink_under_parts(
        self, tmp_path, pulled_controlled, capsys,
    ):
        """A junction or symlink under parts\\ must not inflate the count.

        ``Path.rglob`` follows directory links. On Windows a junction to
        a large tree made the purge prompt list files kenforma did not
        write. The walk skips symlinks and junctions.
        """
        outside = tmp_path / 'elsewhere'
        outside.mkdir()
        for index in range(6):
            (outside / f'decoy_{index}.kenforma').write_text(
                '# Classification: UNCONTROLLED\n', encoding='utf-8',
            )
        parts = tmp_path / 'vault' / 'parts'
        assert parts.is_dir()
        (parts / 'junction').symlink_to(outside)
        assert controlled_parts_on_disk(tmp_path / 'vault') == [
            pulled_controlled.cached_path,
        ]
        run_pull_subcommand(_args(yes=True))
        out = capsys.readouterr().out
        assert 'About to remove 1 controlled part(s)' in out
        assert 'decoy_0.kenforma' not in out
        assert (outside / 'decoy_0.kenforma').is_file()

    def test_the_purge_unlinks_symlink_entries_under_parts(
        self, tmp_path, pulled_controlled,
    ):
        """N2. Listing skips links; purge still unlinks the entries.

        A Windows junction is the same entry type. CI exercises a
        symlink; the junction path is not run in hosted CI.
        """
        outside = tmp_path / 'elsewhere'
        outside.mkdir()
        decoy = outside / 'decoy.kenforma'
        decoy.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
        parts = tmp_path / 'vault' / 'parts'
        dir_link = parts / 'junction'
        dir_link.symlink_to(outside)
        file_link = parts / 'alias.kenforma'
        file_link.symlink_to(decoy)
        result = purge_controlled()
        assert result.removed
        assert not os.path.lexists(dir_link)
        assert not os.path.lexists(file_link)
        assert decoy.is_file()
        assert decoy.read_text(encoding='utf-8') == (
            '# Classification: UNCONTROLLED\n'
        )
        assert not pulled_controlled.cached_path.exists()

    def test_controlled_parts_on_disk_skips_a_parts_symlink(self, tmp_path):
        outside = tmp_path / 'elsewhere'
        outside.mkdir()
        (outside / 'decoy.kenforma').write_text('x', encoding='utf-8')
        (tmp_path / 'parts').symlink_to(outside)
        assert controlled_parts_on_disk(tmp_path) == []

    def test_controlled_parts_on_disk_skips_a_file_symlink(self, tmp_path):
        parts = tmp_path / 'parts'
        parts.mkdir()
        real = parts / 'real.kenforma'
        real.write_text('x', encoding='utf-8')
        outside = tmp_path / 'decoy.kenforma'
        outside.write_text('y', encoding='utf-8')
        (parts / 'link.kenforma').symlink_to(outside)
        assert controlled_parts_on_disk(tmp_path) == [real]

    def test_controlled_parts_on_disk_still_finds_a_nested_file(self, tmp_path):
        nested = tmp_path / 'parts' / 'a' / 'b'
        nested.mkdir(parents=True)
        part = nested / 'kept.kenforma'
        part.write_text('x', encoding='utf-8')
        assert controlled_parts_on_disk(tmp_path) == [part]

    def test_without_yes_and_without_a_tty_it_refuses(self, tmp_path,
                                                     pulled_controlled,
                                                     monkeypatch, capsys):
        """A script must say --yes rather than reach a prompt nobody
        answers. Refusing is the safe direction: the data stays."""
        import sys as _sys

        monkeypatch.setattr(_sys.stdin, 'isatty', lambda: False)
        assert run_pull_subcommand(_args()) == 1
        assert pulled_controlled.cached_path.is_file()
        assert 'Re-run with --yes' in capsys.readouterr().err

    def test_declining_the_prompt_removes_nothing(self, tmp_path,
                                                  pulled_controlled,
                                                  monkeypatch, capsys):
        import sys as _sys

        monkeypatch.setattr(_sys.stdin, 'isatty', lambda: True)
        monkeypatch.setattr('builtins.input', lambda *a: 'n')
        assert run_pull_subcommand(_args()) == 1
        assert pulled_controlled.cached_path.is_file()

    def test_accepting_the_prompt_purges(self, tmp_path, pulled_controlled,
                                         monkeypatch):
        import sys as _sys

        monkeypatch.setattr(_sys.stdin, 'isatty', lambda: True)
        monkeypatch.setattr('builtins.input', lambda *a: 'y')
        assert run_pull_subcommand(_args()) == 0
        assert not pulled_controlled.cached_path.exists()

    def test_an_empty_vault_exits_zero_and_says_so(self, tmp_path, capsys):
        assert run_pull_subcommand(_args(yes=True)) == 0
        assert 'nothing to purge' in capsys.readouterr().out

    def test_an_unconfigured_vault_exits_zero_and_says_so(self, monkeypatch,
                                                          capsys):
        monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV)
        assert run_pull_subcommand(_args(yes=True)) == 0
        out = capsys.readouterr().out
        assert CONTROLLED_CACHE_DIR_ENV in out
        assert 'nothing to purge' in out

    def test_a_normal_pull_still_needs_an_assembly(self, capsys):
        """The positional went optional; it must not have gone away."""
        import argparse

        parser = argparse.ArgumentParser()
        subparsers = parser.add_subparsers(dest='command')
        add_pull_subparser(subparsers)
        args = parser.parse_args(['pull'])
        assert run_pull_subcommand(args) == 1
        assert 'an assembly path is required' in capsys.readouterr().err


# ── Helpers the purge is built on ────────────────────────────────────────────

class TestControlledPartsOnDisk:

    def test_it_reads_the_tree_not_the_index(self, tmp_path,
                                             pulled_controlled):
        """A purge answers for what is actually there. Deleting the
        index must not make a part invisible to it."""
        (tmp_path / 'vault' / 'index.json').unlink()
        found = controlled_parts_on_disk(controlled_cache_root())
        assert len(found) == 1
        assert found[0].name == 'nozzle.kenforma'

    def test_an_empty_root_lists_nothing(self, tmp_path):
        assert controlled_parts_on_disk(tmp_path / 'vault') == []


# ── Windows read-only git objects (the #3326 leak) ────────────────────────────

def _simulate_windows_readonly_unlink(monkeypatch):
    """Make ``os.unlink`` raise ``PermissionError`` when the file is 0444.

    Linux unlinks a read-only file the caller owns. Windows does not:
    git's loose objects and pack files are written without ``S_IWRITE``,
    and ``os.unlink`` then raises ``PermissionError: [WinError 5]``.
    Patching the syscall is how this suite fails on Linux CI without
    the chmod-and-retry handler, and passes with it.
    """
    real_unlink = os.unlink

    def guarded(path, *args, **kwargs):
        dir_fd = kwargs.get('dir_fd')
        try:
            info = (os.stat(path, dir_fd=dir_fd) if dir_fd is not None
                    else os.stat(path))
        except OSError:
            return real_unlink(path, *args, **kwargs)
        if not (info.st_mode & stat.S_IWRITE):
            raise PermissionError(13, 'Access is denied', path)
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, 'unlink', guarded)
    monkeypatch.setattr(os, 'remove', guarded)


def _plant_readonly_loose_and_pack(mirror: Path) -> tuple:
    """Leave a 0444 loose object *and* a 0444 pack in ``mirror``.

    ``file://`` fetch already packs; ``hash-object -w`` adds a loose
    object so the purge has to clear both shapes git uses.
    """
    planted = subprocess.run(
        ['git', '-C', str(mirror), 'hash-object', '-w', '--stdin'],
        input=b'KENFORMA_LOOSE_OBJECT_CANARY\n',
        capture_output=True, check=True,
    )
    assert planted.stdout.strip(), planted.stderr

    objects = mirror / 'objects'
    loose, packs = [], []
    for path in objects.rglob('*'):
        if not path.is_file():
            continue
        path.chmod(0o444)
        rel = path.relative_to(objects)
        if rel.parts[0] == 'pack' and path.suffix == '.pack':
            packs.append(path)
        elif (len(rel.parts) == 2
              and rel.parts[0] not in ('info', 'pack')):
            loose.append(path)

    if not packs:
        subprocess.run(
            ['git', '-C', str(mirror), 'repack', '-ad', '--quiet'],
            check=True, capture_output=True,
        )
        subprocess.run(
            ['git', '-C', str(mirror), 'hash-object', '-w', '--stdin'],
            input=b'KENFORMA_LOOSE_OBJECT_CANARY_AFTER_REPACK\n',
            capture_output=True, check=True,
        )
        loose, packs = [], []
        for path in objects.rglob('*'):
            if not path.is_file():
                continue
            path.chmod(0o444)
            rel = path.relative_to(objects)
            if rel.parts[0] == 'pack' and path.suffix == '.pack':
                packs.append(path)
            elif (len(rel.parts) == 2
                  and rel.parts[0] not in ('info', 'pack')):
                loose.append(path)

    assert loose, f'no loose object under {objects}'
    assert packs, f'no pack file under {objects}'
    return loose, packs


def _probes_under(*roots: Path) -> list:
    found = []
    for root in roots:
        if root.is_dir():
            found.extend(sorted(root.glob('kenforma-probe-*')))
    return found


class TestReadOnlyGitObjectsOnWindows:
    """The leak: purge reported honestly and still left the blob.

    On Windows, ``shutil.rmtree`` with no handler cannot unlink git's
    read-only objects. ``git cat-file`` on the leftover mirror still
    produced the ITAR canary. These tests simulate that unlink on
    Linux so they fail on main and pass with the handler.
    """

    def test_plain_rmtree_cannot_remove_a_readonly_object(
        self, tmp_path, monkeypatch,
    ):
        tree = tmp_path / 'repos' / 'aabbccdd'
        obj = tree / 'objects' / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'pack-or-loose')
        obj.chmod(0o444)
        _simulate_windows_readonly_unlink(monkeypatch)
        with pytest.raises(PermissionError):
            shutil.rmtree(tree)
        assert obj.is_file()
        rmtree(tree)
        assert not tree.exists()

    def test_plain_rmtree_cannot_remove_a_readonly_pack(
        self, tmp_path, monkeypatch,
    ):
        tree = tmp_path / 'repos' / 'aabbccdd'
        pack = tree / 'objects' / 'pack' / 'pack-deadbeef.pack'
        pack.parent.mkdir(parents=True)
        pack.write_bytes(b'PACK')
        pack.chmod(0o444)
        _simulate_windows_readonly_unlink(monkeypatch)
        with pytest.raises(PermissionError):
            shutil.rmtree(tree)
        assert pack.is_file()
        rmtree(tree)
        assert not tree.exists()

    def test_purge_clears_readonly_loose_objects_and_packs(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        mirror = _mirror_of(tmp_path)
        commit = pulled_controlled.commit
        _plant_readonly_loose_and_pack(mirror)
        assert _cat_blob(mirror, commit, 'parts/nozzle.kenforma').returncode == 0

        _simulate_windows_readonly_unlink(monkeypatch)
        result = purge_controlled()

        assert result.removed
        assert result.remaining == []
        assert result.errors == []
        assert not mirror.exists()
        out = _cat_blob(mirror, commit, 'parts/nozzle.kenforma')
        assert out.returncode != 0
        assert CANARY not in out.stdout
        vault = tmp_path / 'vault'
        assert not vault.exists() or list(vault.rglob('*')) == []
        assert _probes_under(vault, tmp_path / 'cache') == []

    def test_the_cli_exits_zero_after_clearing_readonly_objects(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        _plant_readonly_loose_and_pack(_mirror_of(tmp_path))
        _simulate_windows_readonly_unlink(monkeypatch)
        assert run_pull_subcommand(_args(yes=True)) == 0
        assert _probes_under(tmp_path / 'vault', tmp_path / 'cache') == []

    def test_a_pull_leaves_no_probe_when_unlink_refuses_readonly(
        self, tmp_path, monkeypatch,
    ):
        """The product-side half of the Windows leak: first contact."""
        _simulate_windows_readonly_unlink(monkeypatch)
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        pulled = pull_part(pin, update=True)
        assert pulled.cached_path.is_file()
        assert _probes_under(tmp_path / 'vault', tmp_path / 'cache') == []

    def test_an_unremovable_path_keeps_purge_incomplete(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        """The handler retries once. A second failure is still a failure."""
        mirror = _mirror_of(tmp_path)
        commit = pulled_controlled.commit

        def locked(path, *args, **kwargs):
            raise PermissionError(13, 'Access is denied', path)

        monkeypatch.setattr(os, 'unlink', locked)
        monkeypatch.setattr(os, 'remove', locked)
        result = purge_controlled()

        assert result.removed is False
        assert result.errors
        assert 'PURGE INCOMPLETE' in result.describe()
        leftover = _cat_blob(mirror, commit, 'parts/nozzle.kenforma')
        assert leftover.returncode == 0
        assert CANARY in leftover.stdout
        assert run_pull_subcommand(_args(yes=True)) == 1


def _simulate_windows_readonly_rmdir(monkeypatch):
    """Make ``os.rmdir`` raise when the directory itself is not writable."""
    real_rmdir = os.rmdir

    def guarded(path, *args, **kwargs):
        dir_fd = kwargs.get('dir_fd')
        try:
            info = (os.stat(path, dir_fd=dir_fd) if dir_fd is not None
                    else os.stat(path))
        except OSError:
            return real_rmdir(path, *args, **kwargs)
        if not (info.st_mode & stat.S_IWRITE):
            raise PermissionError(13, 'Access is denied', path)
        return real_rmdir(path, *args, **kwargs)

    monkeypatch.setattr(os, 'rmdir', guarded)


def _plant_raw_test_data(root: Path) -> Path:
    raw = root / 'raw_test_data'
    raw.mkdir(parents=True, exist_ok=True)
    blob = raw / 'write_once.bin'
    blob.write_bytes(b'WRITE_ONCE_RAW')
    blob.chmod(0o444)
    raw.chmod(0o555)
    return raw


def _restore_mode(path: Path, mode: int = 0o755) -> None:
    try:
        path.chmod(mode)
    except OSError:
        pass


class TestRound1Fold:
    """Pins that fail at 3253a725 and pass with the Lead 2 scope.

    (a)–(h) match the fold prompt. Each assertion is one the head
    helper gets wrong: a swallowed symlink, a chmod through a link,
    force-deleting ``raw_test_data/``, a TypeError on ``os.open``,
    or a ``finally`` that replaces the refusal.
    """

    def test_a_top_level_symlink_to_an_outside_dir_is_refused(
        self, tmp_path, pulled_controlled,
    ):
        outside = tmp_path / 'elsewhere'
        outside.mkdir()
        kept = outside / 'kept.txt'
        kept.write_text('keep-me', encoding='utf-8')
        outside.chmod(0o500)
        link = tmp_path / 'vault' / 'moved'
        link.symlink_to(outside)
        result = purge_controlled()
        assert link.is_symlink()
        assert any(p.name == 'moved' for p in result.skipped)
        assert kept.read_text(encoding='utf-8') == 'keep-me'
        assert (outside.stat().st_mode & 0o777) == 0o500
        assert result.removed
        _restore_mode(outside)

    def test_a_symlink_inside_the_tree_does_not_touch_the_target(
        self, tmp_path, pulled_controlled,
    ):
        outside = tmp_path / 'elsewhere'
        outside.mkdir()
        kept = outside / 'blob'
        kept.write_text('outside', encoding='utf-8')
        mode = outside.stat().st_mode & 0o777
        link = _mirror_of(tmp_path) / 'escape'
        link.symlink_to(outside)
        result = purge_controlled()
        assert result.removed is False
        assert 'PURGE INCOMPLETE' in result.describe()
        assert kept.read_text(encoding='utf-8') == 'outside'
        assert (outside.stat().st_mode & 0o777) == mode
        _restore_mode(outside)

    def test_a_legacy_sweep_symlink_is_not_reported_purged(
        self, tmp_path, pulled_controlled,
    ):
        vault_mirror = _mirror_of(tmp_path)
        relocated = tmp_path / 'relocated'
        shutil.copytree(vault_mirror, relocated)
        legacy = tmp_path / 'cache' / 'repos' / vault_mirror.name
        legacy.parent.mkdir(parents=True, exist_ok=True)
        if legacy.exists() or legacy.is_symlink():
            if legacy.is_symlink() or legacy.is_file():
                legacy.unlink()
            else:
                rmtree(legacy)
        legacy.symlink_to(relocated)
        commit = pulled_controlled.commit
        result = purge_controlled()
        assert result.removed is False
        assert legacy not in result.mirrors
        assert legacy.is_symlink()
        assert 'symlink' in result.describe()
        out = _cat_blob(relocated, commit, 'parts/nozzle.kenforma')
        assert out.returncode == 0
        assert CANARY in out.stdout

    def test_b_symlink_to_outside_readonly_file_leaves_mode_alone(
        self, tmp_path, pulled_controlled,
    ):
        outside = tmp_path / 'secret.bin'
        outside.write_bytes(b'SECRET')
        outside.chmod(0o444)
        vault = tmp_path / 'vault'
        link = vault / 'alias'
        link.symlink_to(outside)
        vault.chmod(0o555)
        try:
            result = purge_controlled()
            assert (outside.stat().st_mode & 0o777) == 0o444
            assert result.removed is False
            assert 'PURGE INCOMPLETE' in result.describe()
            assert link.is_symlink()
        finally:
            _restore_mode(vault)
            _restore_mode(outside, 0o644)

    def test_c_raw_test_data_is_kept_and_listed(
        self, tmp_path, pulled_controlled,
    ):
        raw = _plant_raw_test_data(tmp_path / 'vault')
        try:
            result = purge_controlled()
            assert raw.is_dir()
            assert (raw / 'write_once.bin').is_file()
            assert any(p.name == 'raw_test_data' for p in result.skipped)
            assert 'skipped' in result.describe()
            assert result.removed
            assert run_pull_subcommand(_args(yes=True)) == 1
            assert raw.is_dir()
        finally:
            _restore_mode(raw)

    def test_d_readonly_loose_and_pack_go_in_mirror_probe_and_legacy(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        mirror = _mirror_of(tmp_path)
        commit = pulled_controlled.commit
        _plant_readonly_loose_and_pack(mirror)
        for path in (mirror / 'objects' / 'pack').glob('*.idx'):
            path.chmod(0o444)

        probe = tmp_path / 'vault' / 'kenforma-probe-fold'
        probe_mirror = probe / 'mirror'
        shutil.copytree(mirror, probe_mirror)
        _plant_readonly_loose_and_pack(probe_mirror)
        for path in (probe_mirror / 'objects' / 'pack').glob('*.idx'):
            path.chmod(0o444)

        vault_name = mirror.name
        legacy = tmp_path / 'cache' / 'repos' / vault_name
        if not legacy.exists():
            shutil.copytree(mirror, legacy)
        _plant_readonly_loose_and_pack(legacy)
        for path in (legacy / 'objects' / 'pack').glob('*.idx'):
            path.chmod(0o444)

        raw = _plant_raw_test_data(tmp_path / 'vault')
        _simulate_windows_readonly_unlink(monkeypatch)
        result = purge_controlled()

        assert not mirror.exists()
        assert not probe.exists()
        assert not legacy.exists()
        out = _cat_blob(mirror, commit, 'parts/nozzle.kenforma')
        assert out.returncode != 0
        assert CANARY not in out.stdout
        assert raw.is_dir()
        assert (raw / 'write_once.bin').is_file()
        assert any(p.name == 'raw_test_data' for p in result.skipped)
        assert result.removed
        _restore_mode(raw)

    def test_f_a_refused_pull_keeps_the_refusal_when_the_probe_is_locked(
        self, tmp_path, monkeypatch,
    ):
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')

        def locked(path, *args, **kwargs):
            raise PermissionError(13, 'Access is denied', path)

        monkeypatch.setattr(os, 'unlink', locked)
        monkeypatch.setattr(os, 'remove', locked)
        with pytest.raises(ClassificationBoundaryError) as caught:
            pull_part(pin, update=True, into=Classification.UNCONTROLLED)
        notes = getattr(caught.value, '__notes__', [])
        assert any('probe' in note for note in notes)

    def test_f_success_path_raises_named_probe_error(
        self, tmp_path, monkeypatch,
    ):
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')

        def boom(path):
            raise PermissionError(13, 'Access is denied', str(path))

        monkeypatch.setattr(_cache, 'remove_tree', boom)
        with pytest.raises(ProbeResidualError) as caught:
            pull_part(pin, update=True)
        assert 'could not be removed' in str(caught.value)
        assert 'kenforma-probe-' in str(caught.value)

    def test_g_posix_0555_git_dir_goes_and_raw_data_stays(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        mirror = _mirror_of(tmp_path)
        obj_dir = mirror / 'objects' / 'ab'
        obj_dir.mkdir(parents=True, exist_ok=True)
        loose = obj_dir / ('d' * 38)
        loose.write_bytes(b'loose')
        loose.chmod(0o444)
        obj_dir.chmod(0o555)
        raw = _plant_raw_test_data(tmp_path / 'vault')
        _simulate_windows_readonly_unlink(monkeypatch)
        _simulate_windows_readonly_rmdir(monkeypatch)
        try:
            result = purge_controlled()
        finally:
            _restore_mode(obj_dir)
            _restore_mode(raw)
        assert not mirror.exists()
        assert raw.is_dir()
        assert any(p.name == 'raw_test_data' for p in result.skipped)
        assert result.removed

    def test_h_onerror_signature_reraises_islink_and_open(self):
        link_exc = OSError('Cannot call rmtree on a symbolic link')
        with pytest.raises(OSError) as caught:
            _force_writable(
                os.path.islink, '/tmp/nope',
                (type(link_exc), link_exc, None),
            )
        assert caught.value is link_exc

        open_exc = OSError(13, 'Permission denied')
        with pytest.raises(OSError) as caught:
            _force_writable(
                os.open, '/tmp/nope',
                (type(open_exc), open_exc, None),
            )
        assert caught.value is open_exc

    def test_remove_does_not_treat_a_symlink_as_a_tree(self, tmp_path):
        target = tmp_path / 'target'
        target.mkdir()
        (target / 'file').write_text('keep', encoding='utf-8')
        link = tmp_path / 'link'
        link.symlink_to(target)
        with pytest.raises(OSError, match='symlink'):
            remove(link)
        assert (target / 'file').read_text(encoding='utf-8') == 'keep'
        assert link.is_symlink()

class TestQA2Fold:
    """QA2 6062627944 A1–A6 / S5–S11 pins. Fail at 3253a725.

    Run this class under ``-W error::ResourceWarning``: a swallowed
    ``os.scandir`` retry leaked an iterator on the previous head.
    """

    def test_s7_home_as_root_keeps_documents_and_notes(
        self, tmp_path, monkeypatch,
    ):
        home = Path.home()
        documents = home / 'Documents'
        documents.mkdir()
        notes = home / 'notes.txt'
        notes.write_text('keep-notes', encoding='utf-8')
        notes.chmod(0o444)
        documents.chmod(0o555)
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(home))
        try:
            with pytest.raises(ControlledCacheRootError, match='HOME'):
                controlled_cache_root()
            result = purge_controlled()
            assert result.removed is False
            assert documents.is_dir()
            assert notes.is_file()
            assert notes.read_text(encoding='utf-8') == 'keep-notes'
            assert (notes.stat().st_mode & 0o777) == 0o444
            text = result.describe()
            assert 'HOME' in text
            assert 'Nothing was removed' in text
            assert run_pull_subcommand(_args(yes=True)) == 1
            assert documents.is_dir()
            assert notes.is_file()
        finally:
            _restore_mode(documents)
            _restore_mode(notes, 0o644)

    def test_s7b_symlinked_root_is_refused(self, tmp_path, monkeypatch):
        real = tmp_path / 'real_vault'
        real.mkdir()
        kept = real / 'keep.txt'
        kept.write_text('stay', encoding='utf-8')
        link = tmp_path / 'link_vault'
        link.symlink_to(real)
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(link))
        with pytest.raises(ControlledCacheRootError, match='symlink'):
            controlled_cache_root()
        result = purge_controlled()
        assert result.removed is False
        assert kept.read_text(encoding='utf-8') == 'stay'
        assert kept.is_file()
        assert link.is_symlink()
        assert 'symlink or junction' in result.describe()
        assert run_pull_subcommand(_args(yes=True)) == 1
        assert kept.read_text(encoding='utf-8') == 'stay'

    def test_s7_empty_relative_and_fs_root_are_refused(
        self, tmp_path, monkeypatch,
    ):
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, '   ')
        with pytest.raises(ControlledCacheRootError, match='empty after strip'):
            controlled_cache_root()
        assert purge_controlled().removed is False

        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, 'relative/vault')
        with pytest.raises(ControlledCacheRootError, match='relative'):
            controlled_cache_root()

        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, os.sep)
        with pytest.raises(ControlledCacheRootError,
                           match='filesystem or drive root'):
            controlled_cache_root()

        ancestor = Path.home().parent
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(ancestor))
        with pytest.raises(ControlledCacheRootError, match='ancestor of HOME'):
            controlled_cache_root()

    def test_a1_s8_scandir_is_not_retried(self):
        err = PermissionError(errno.EACCES, 'Permission denied')
        with pytest.raises(PermissionError) as caught:
            _force_writable(os.scandir, '/tmp/nope', err)
        assert caught.value is err

    def test_a1_s9_eio_is_not_retried(self, tmp_path, monkeypatch):
        tree = tmp_path / 'repos' / 'aabb'
        obj = tree / 'objects' / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'loose')
        calls = []
        real_unlink = os.unlink

        def counting(path, *args, **kwargs):
            calls.append(os.fspath(path))
            if os.path.basename(os.fspath(path)) == obj.name:
                raise OSError(errno.EIO, 'I/O error')
            return real_unlink(path, *args, **kwargs)

        monkeypatch.setattr(os, 'unlink', counting)
        with pytest.raises(OSError) as caught:
            rmtree(tree)
        assert caught.value.errno == errno.EIO
        assert not isinstance(caught.value, PermissionError)
        assert obj.is_file()
        assert sum(1 for c in calls
                   if os.path.basename(os.fspath(c)) == obj.name) == 1

    def test_a1_s10_s11_islink_open_lstat_are_not_retried(self):
        link_exc = OSError('Cannot call rmtree on a symbolic link')
        with pytest.raises(OSError) as caught:
            _force_writable(os.path.islink, '/tmp/nope', link_exc)
        assert caught.value is link_exc

        open_exc = PermissionError(errno.EACCES, 'Permission denied')
        with pytest.raises(PermissionError) as caught:
            _force_writable(os.open, '/tmp/nope', open_exc)
        assert caught.value is open_exc

        lstat_exc = PermissionError(errno.EACCES, 'Permission denied')
        with pytest.raises(PermissionError) as caught:
            _force_writable(os.lstat, '/tmp/nope', lstat_exc)
        assert caught.value is lstat_exc

        remove_exc = PermissionError(errno.EACCES, 'Permission denied')
        with pytest.raises(PermissionError) as caught:
            _force_writable(os.remove, '/tmp/nope', remove_exc)
        assert caught.value is remove_exc

    def test_a3_git_object_path_is_repos_or_probe_mirror_only(self, tmp_path):
        repos = tmp_path / 'repos' / 'deadbeef' / 'objects' / 'ab' / ('c' * 38)
        repos.parent.mkdir(parents=True)
        repos.write_bytes(b'loose')
        assert is_git_object_path(repos)

        probe = (tmp_path / 'kenforma-probe-x' / 'mirror' / 'objects' / 'ab'
                 / ('d' * 38))
        probe.parent.mkdir(parents=True)
        probe.write_bytes(b'loose')
        assert is_git_object_path(probe)

        rogue = (tmp_path / 'kenforma-probe-x' / 'objects' / 'ab' / ('e' * 38))
        rogue.parent.mkdir(parents=True)
        rogue.write_bytes(b'no-mirror')
        assert not is_git_object_path(rogue)

        other = tmp_path / 'raw_test_data' / 'objects' / 'ab' / ('f' * 38)
        other.parent.mkdir(parents=True)
        other.write_bytes(b'raw')
        assert not is_git_object_path(other)

    def test_a3_probe_objects_without_mirror_are_kept(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        rogue = (tmp_path / 'vault' / 'kenforma-probe-rogue' / 'objects'
                 / 'ab' / ('c' * 38))
        rogue.parent.mkdir(parents=True)
        rogue.write_bytes(b'not-a-mirror-object')
        rogue.chmod(0o444)
        _simulate_windows_readonly_unlink(monkeypatch)
        result = purge_controlled()
        assert rogue.is_file()
        assert result.removed is False
        assert 'PURGE INCOMPLETE' in result.describe()
        _restore_mode(rogue.parent.parent)

    def test_a5_m2_real_0555_objects_dir_is_removed(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        mirror = _mirror_of(tmp_path)
        pack_dir = mirror / 'objects' / 'pack'
        pack_dir.mkdir(parents=True, exist_ok=True)
        blob = pack_dir / 'pack-m2.pack'
        blob.write_bytes(b'PACK')
        blob.chmod(0o444)
        pack_dir.chmod(0o555)
        _simulate_windows_readonly_unlink(monkeypatch)
        _simulate_windows_readonly_rmdir(monkeypatch)
        try:
            result = purge_controlled()
        finally:
            if pack_dir.exists():
                _restore_mode(pack_dir)
        assert not mirror.exists()
        assert result.removed

    def test_a5_m7_readonly_file_in_root_via_unlink(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        vault = tmp_path / 'vault'
        notes = vault / 'notes.txt'
        notes.write_text('keep-root-file', encoding='utf-8')
        notes.chmod(0o444)
        obj = (tmp_path / 'repos' / 'aabb' / 'objects' / 'ab' / ('c' * 38))
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'loose')
        obj.chmod(0o444)
        _simulate_windows_readonly_unlink(monkeypatch)
        unlink(obj)
        assert not obj.exists()
        result = purge_controlled()
        assert notes.is_file()
        assert notes.read_text(encoding='utf-8') == 'keep-root-file'
        assert any(p.name == 'notes.txt' for p in result.skipped)
        assert result.removed
        _restore_mode(notes, 0o644)

    def test_a5_m9_legacy_sweep_clears_readonly_objects(
        self, tmp_path, pulled_controlled, monkeypatch,
    ):
        vault_mirror = _mirror_of(tmp_path)
        commit = pulled_controlled.commit
        legacy = tmp_path / 'cache' / 'repos' / vault_mirror.name
        if not legacy.exists():
            shutil.copytree(vault_mirror, legacy)
        _plant_readonly_loose_and_pack(legacy)
        _simulate_windows_readonly_unlink(monkeypatch)
        result = purge_controlled()
        assert not legacy.exists()
        assert legacy in result.mirrors
        out = _cat_blob(legacy, commit, 'parts/nozzle.kenforma')
        assert out.returncode != 0
        assert CANARY not in out.stdout

    def test_a5_m11_obtain_cleanup_adds_note(self, tmp_path, monkeypatch):
        from kenforma.collab import _git

        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')

        def boom_mirror(*_a, **_k):
            raise GitCommandError('fetch failed')

        def boom_remove(path):
            raise PermissionError(errno.EACCES, 'Access is denied', str(path))

        monkeypatch.setattr(_git, 'ensure_mirror', boom_mirror)
        monkeypatch.setattr(_cache, 'remove_tree', boom_remove)
        with pytest.raises(GitCommandError) as caught:
            pull_part(pin, update=True)
        notes = getattr(caught.value, '__notes__', [])
        assert any('probe' in note for note in notes)

    def test_a5_m12_install_probe_stale_mirror_is_named(
        self, tmp_path, monkeypatch,
    ):
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        stale = mirror_dir(pin.url, root=tmp_path / 'cache')
        stale.mkdir(parents=True)
        (stale / 'HEAD').write_text('ref: refs/heads/main\n', encoding='utf-8')
        real = _cache.remove_tree

        def wrapped(path):
            if Path(path) == stale:
                raise PermissionError(
                    errno.EACCES, 'Access is denied', str(path),
                )
            return real(path)

        monkeypatch.setattr(_cache, 'remove_tree', wrapped)
        with pytest.raises(StaleMirrorError) as caught:
            pull_part(pin, update=True)
        assert 'stale uncontrolled mirror of a controlled repository' in (
            str(caught.value)
        )
        assert str(stale) in str(caught.value)

    def test_a5_000_dir_is_purge_incomplete_not_typeerror(
        self, tmp_path, pulled_controlled,
    ):
        locked = _mirror_of(tmp_path) / 'objects' / 'ab'
        locked.mkdir(parents=True, exist_ok=True)
        locked.chmod(0o000)
        try:
            result = purge_controlled()
            assert result.removed is False
            assert result.errors
            assert 'PURGE INCOMPLETE' in result.describe()
            assert run_pull_subcommand(_args(yes=True)) == 1
        except TypeError:
            raise AssertionError('purge raised TypeError on os.open')
        finally:
            _restore_mode(locked)


class TestIssue3344DataSafety:
    """Pins that fail on main and on 01d49056, and pass on this tip.

    S2 sentinel + layout-only delete, S1 pull_part residual probe,
    KR-A B2 HOME guard, KR-A B1 mutants M4b/M6/M5b, KR-A S1
    objects/ relative to the mirror, QA2 r2 EIO/R15/guards,
    OCC r1 B1 kenforma-root predicate, OCC r1 B2 always-sweep,
    KR-A r1 B1 sentinel-last, B2 option (b), B3 M6/R15,
    KR-A r2 B1' adopt-on-purge so a legacy partial wipe can retry.
    """

    def test_s2_documents_style_root_keeps_user_files(
        self, tmp_path, monkeypatch,
    ):
        documents = tmp_path / 'Documents'
        documents.mkdir()
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(documents))
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pulled = pull_part(
            RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                       ref='main'),
            update=True,
        )
        assert (documents / _cache.CONTROLLED_CACHE_SENTINEL).is_file()
        notes = documents / 'notes.txt'
        notes.write_text('keep-me', encoding='utf-8')
        photos = documents / 'photos'
        photos.mkdir()
        (photos / 'family.jpg').write_bytes(b'JPEG')
        result = purge_controlled()
        assert result.removed
        assert notes.read_text(encoding='utf-8') == 'keep-me'
        assert (photos / 'family.jpg').read_bytes() == b'JPEG'
        assert any(p.name == 'notes.txt' for p in result.skipped)
        assert any(p.name == 'photos' for p in result.skipped)
        assert not pulled.cached_path.exists()
        assert run_pull_subcommand(_args(yes=True)) == 1
        assert notes.is_file()

    def test_s2_unmarked_root_is_refused_and_deletes_nothing(
        self, tmp_path, monkeypatch,
    ):
        documents = tmp_path / 'Documents'
        documents.mkdir()
        notes = documents / 'notes.txt'
        notes.write_text('keep-me', encoding='utf-8')
        planted = documents / 'repos' / 'fake'
        planted.mkdir(parents=True)
        (planted / 'HEAD').write_text('not-ours\n', encoding='utf-8')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(documents))
        result = purge_controlled()
        assert result.removed is False
        text = result.describe()
        assert _cache.CONTROLLED_CACHE_SENTINEL in text
        assert str(documents) in text
        assert 'nothing was removed' in text
        assert f'Create {documents / _cache.CONTROLLED_CACHE_SENTINEL}' in text
        assert notes.read_text(encoding='utf-8') == 'keep-me'
        assert (planted / 'HEAD').read_text(encoding='utf-8') == 'not-ours\n'
        repo = _Upstream(tmp_path / 'up_plain')
        repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        with pytest.raises(CollabError) as caught:
            pull_part(
                RemotePart(url=repo.url, path='parts/l_bracket.kenforma',
                           ref='main'),
                update=True,
            )
        assert 'unrecognized entries' in str(caught.value)
        assert 'notes.txt' in str(caught.value)
        assert not (documents / _cache.CONTROLLED_CACHE_SENTINEL).exists()
        assert run_pull_subcommand(_args(yes=True)) == 1
        assert notes.is_file()
        assert planted.is_dir()

    def test_b1_user_repos_file_refuses_write_and_purge(
        self, tmp_path, monkeypatch,
    ):
        documents = tmp_path / 'Documents'
        documents.mkdir()
        user = documents / 'repos' / 'x.txt'
        user.parent.mkdir()
        user.write_text('mine', encoding='utf-8')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(documents))
        repo = _Upstream(tmp_path / 'up_plain')
        repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        with pytest.raises(CollabError) as caught:
            pull_part(
                RemotePart(url=repo.url, path='parts/l_bracket.kenforma',
                           ref='main'),
                update=True,
            )
        text = str(caught.value)
        assert 'unrecognized entries' in text
        assert 'repos' in text
        assert 'Nothing was written' in text
        assert not (documents / _cache.CONTROLLED_CACHE_SENTINEL).exists()
        assert user.read_text(encoding='utf-8') == 'mine'
        result = purge_controlled()
        assert result.removed is False
        report = result.describe()
        assert _cache.CONTROLLED_CACHE_SENTINEL in report
        assert f'Create {documents / _cache.CONTROLLED_CACHE_SENTINEL}' in report
        assert user.read_text(encoding='utf-8') == 'mine'
        assert user.is_file()

    def test_b1_pre_sentinel_kenforma_cache_purges(
        self, tmp_path, pulled_controlled,
    ):
        vault = tmp_path / 'vault'
        sentinel = vault / _cache.CONTROLLED_CACHE_SENTINEL
        assert sentinel.is_file()
        sentinel.unlink()
        assert not sentinel.exists()
        result = purge_controlled()
        assert result.removed
        assert not pulled_controlled.cached_path.exists()
        leftovers = [
            child for child in vault.iterdir()
            if _cache.is_controlled_layout_name(child.name)
        ] if vault.exists() else []
        assert leftovers == []

    def test_b1_partial_purge_keeps_sentinel_so_retry_succeeds(
        self, tmp_path, pulled_controlled,
    ):
        vault = tmp_path / 'vault'
        sentinel = vault / _cache.CONTROLLED_CACHE_SENTINEL
        mirror = _mirror_of(tmp_path)
        commit = pulled_controlled.commit
        locked = mirror / 'objects' / 'ab'
        locked.mkdir(parents=True, exist_ok=True)
        locked.chmod(0o000)
        try:
            result = purge_controlled()
            assert result.removed is False
            assert sentinel.is_file()
            assert mirror.exists()
        finally:
            _restore_mode(locked)
        again = purge_controlled()
        assert again.removed
        assert not mirror.exists()
        assert not sentinel.exists()
        after = _cat_blob(mirror, commit, 'parts/nozzle.kenforma')
        assert after.returncode != 0
        assert CANARY not in after.stdout

    def test_b1_prime_pre_sentinel_partial_purge_can_retry(
        self, tmp_path, pulled_controlled,
    ):
        vault = tmp_path / 'vault'
        sentinel = vault / _cache.CONTROLLED_CACHE_SENTINEL
        assert sentinel.is_file()
        sentinel.unlink()
        assert not sentinel.exists()
        mirror = _mirror_of(tmp_path)
        commit = pulled_controlled.commit
        locked = mirror / 'objects' / 'ab'
        locked.mkdir(parents=True, exist_ok=True)
        locked.chmod(0o000)
        try:
            result = purge_controlled()
            assert result.removed is False
            assert sentinel.is_file()
            assert mirror.exists()
        finally:
            _restore_mode(locked)
        again = purge_controlled()
        assert again.removed
        assert not mirror.exists()
        assert not sentinel.exists()
        after = _cat_blob(mirror, commit, 'parts/nozzle.kenforma')
        assert after.returncode != 0
        assert CANARY not in after.stdout

    def test_b2_user_repos_and_parts_survive_purge_yes(
        self, tmp_path, monkeypatch,
    ):
        documents = tmp_path / 'Documents'
        thesis = documents / 'repos' / 'my-thesis' / 'chapter1.tex'
        thesis.parent.mkdir(parents=True)
        thesis.write_text('thesis', encoding='utf-8')
        step = documents / 'parts' / 'bracket.step'
        step.parent.mkdir(parents=True)
        step.write_bytes(b'STEP')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(documents))
        repo = _Upstream(tmp_path / 'up_plain')
        repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        with pytest.raises(CollabError) as caught:
            pull_part(
                RemotePart(url=repo.url, path='parts/l_bracket.kenforma',
                           ref='main'),
                update=True,
            )
        assert 'unrecognized entries' in str(caught.value)
        assert not (documents / _cache.CONTROLLED_CACHE_SENTINEL).exists()
        assert thesis.read_text(encoding='utf-8') == 'thesis'
        assert step.read_bytes() == b'STEP'
        assert run_pull_subcommand(_args(yes=True)) == 1
        assert thesis.is_file()
        assert step.is_file()
        result = purge_controlled()
        assert result.removed is False
        assert thesis.read_text(encoding='utf-8') == 'thesis'
        assert step.read_bytes() == b'STEP'

    def test_b1_empty_root_gets_sentinel_on_first_pull(self, tmp_path):
        vault = tmp_path / 'vault'
        assert not vault.exists()
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pull_part(
            RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                       ref='main'),
            update=True,
        )
        assert (vault / _cache.CONTROLLED_CACHE_SENTINEL).is_file()

    def test_b2_missing_root_still_sweeps_ordinary_mirror(self, tmp_path):
        vault = tmp_path / 'vault'
        assert not vault.exists()
        dest, commit = _plant_ordinary_itar_mirror(tmp_path)
        before = _cat_blob(dest, commit, 'parts/nozzle.kenforma')
        assert before.returncode == 0
        assert CANARY in before.stdout
        result = purge_controlled()
        assert result.removed
        assert dest in result.mirrors
        assert not dest.exists()
        after = _cat_blob(dest, commit, 'parts/nozzle.kenforma')
        assert after.returncode != 0
        assert CANARY not in after.stdout

    def test_b2_empty_root_cli_sweeps_ordinary_mirror(
        self, tmp_path, capsys,
    ):
        vault = tmp_path / 'vault'
        vault.mkdir()
        dest, commit = _plant_ordinary_itar_mirror(tmp_path)
        before = _cat_blob(dest, commit, 'parts/nozzle.kenforma')
        assert before.returncode == 0
        assert CANARY in before.stdout
        assert run_pull_subcommand(_args(yes=True)) == 0
        assert not dest.exists()
        after = _cat_blob(dest, commit, 'parts/nozzle.kenforma')
        assert after.returncode != 0
        assert CANARY not in after.stdout

    def test_s1_success_inside_outer_except_raises_probe_residual(
        self, tmp_path, monkeypatch,
    ):
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')

        def boom(path):
            raise PermissionError(13, 'Access is denied', str(path))

        monkeypatch.setattr(_cache, 'remove_tree', boom)
        try:
            raise RuntimeError('outer-except-residual')
        except RuntimeError:
            with pytest.raises(ProbeResidualError) as caught:
                pull_part(pin, update=True)
        assert 'could not be removed' in str(caught.value)
        assert 'kenforma-probe-' in str(caught.value)

    def test_b2_symlinked_parent_reaching_home_is_refused(
        self, tmp_path, monkeypatch,
    ):
        real_parent = tmp_path / 'real_parent'
        real_parent.mkdir()
        real_home = real_parent / 'home'
        real_home.mkdir()
        notes = real_home / 'notes.txt'
        notes.write_text('keep-home', encoding='utf-8')
        alias = tmp_path / 'alias'
        alias.symlink_to(real_parent)
        configured = alias / 'home'
        monkeypatch.setattr(Path, 'home', lambda: real_home)
        monkeypatch.setenv('HOME', str(real_home))
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(configured))
        with pytest.raises(ControlledCacheRootError, match='HOME'):
            controlled_cache_root()
        result = purge_controlled()
        assert result.removed is False
        assert notes.read_text(encoding='utf-8') == 'keep-home'
        assert run_pull_subcommand(_args(yes=True)) == 1
        assert notes.is_file()

    def test_b2_home_spelled_through_a_link(self, tmp_path, monkeypatch):
        real_home = tmp_path / 'real_home'
        real_home.mkdir()
        notes = real_home / 'notes.txt'
        notes.write_text('keep-linked-home', encoding='utf-8')
        link_home = tmp_path / 'link_home'
        link_home.symlink_to(real_home)
        monkeypatch.setattr(Path, 'home', lambda: link_home)
        monkeypatch.setenv('HOME', str(link_home))
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(real_home))
        with pytest.raises(ControlledCacheRootError, match='HOME'):
            controlled_cache_root()
        result = purge_controlled()
        assert result.removed is False
        assert notes.read_text(encoding='utf-8') == 'keep-linked-home'

    def test_b2_windows_case_variants_of_home_and_ancestor(
        self, tmp_path, monkeypatch,
    ):
        home = tmp_path / 'Users' / 'Ben'
        home.mkdir(parents=True)
        monkeypatch.setattr(Path, 'home', lambda: home)
        monkeypatch.setenv('HOME', str(home))
        # ntpath.normcase lowercases and flips slashes; restore os.sep
        # so posix commonpath can still see the ancestor relationship.
        monkeypatch.setattr(
            os.path, 'normcase',
            lambda p: ntpath.normcase(os.fspath(p)).replace('\\', os.sep),
        )
        variant_home = str(home).replace('Users', 'users').replace('Ben', 'ben')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, variant_home)
        with pytest.raises(ControlledCacheRootError, match='HOME'):
            controlled_cache_root()
        variant_ancestor = str(home.parent).replace('Users', 'users')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, variant_ancestor)
        with pytest.raises(ControlledCacheRootError, match='ancestor of HOME'):
            controlled_cache_root()

    def test_qa2_windows_junction_parent_documents_and_settings(
        self, tmp_path, monkeypatch,
    ):
        users = tmp_path / 'Users' / 'ben'
        users.mkdir(parents=True)
        notes = users / 'notes.txt'
        notes.write_text('keep-junction-home', encoding='utf-8')
        docs = tmp_path / 'Documents and Settings' / 'ben'
        docs.mkdir(parents=True)
        real_realpath = os.path.realpath

        def fake_realpath(p):
            raw = os.path.abspath(os.fspath(p))
            docs_s = os.path.abspath(docs)
            users_s = os.path.abspath(users)
            if raw == docs_s or raw.startswith(docs_s + os.sep):
                return users_s + raw[len(docs_s):]
            return real_realpath(p)

        monkeypatch.setattr(os.path, 'realpath', fake_realpath)
        monkeypatch.setattr(Path, 'home', lambda: users)
        monkeypatch.setenv('HOME', str(users))
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(docs))
        with pytest.raises(ControlledCacheRootError, match='HOME'):
            controlled_cache_root()
        result = purge_controlled()
        assert result.removed is False
        assert notes.read_text(encoding='utf-8') == 'keep-junction-home'
        assert run_pull_subcommand(_args(yes=True)) == 1
        assert notes.is_file()

    def test_m4b_symlinked_stale_mirror_does_not_delete_target_objects(
        self, tmp_path,
    ):
        target = tmp_path / 'itar_store'
        obj = target / 'objects' / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(CANARY.encode())
        obj.chmod(0o444)
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        stale = mirror_dir(pin.url, root=tmp_path / 'cache')
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.symlink_to(target)
        with pytest.raises(StaleMirrorError):
            pull_part(pin, update=True)
        assert obj.is_file()
        assert obj.read_bytes() == CANARY.encode()

    def test_m6_dirs_are_rmdir_not_unlink(self, tmp_path, monkeypatch):
        real_unlink = os.unlink

        def guarded(path, *args, **kwargs):
            if os.path.isdir(path) and not os.path.islink(path):
                raise OSError(errno.EISDIR, 'Is a directory', path)
            return real_unlink(path, *args, **kwargs)

        monkeypatch.setattr(os, 'unlink', guarded)
        _simulate_windows_readonly_rmdir(monkeypatch)
        tree = tmp_path / 'repos' / 'aabb'
        obj_dir = tree / 'objects' / 'ab'
        obj_dir.mkdir(parents=True)
        obj_dir.chmod(0o555)
        try:
            rmtree(tree)
        finally:
            if obj_dir.exists():
                _restore_mode(obj_dir)
        assert not tree.exists()

    def test_m5b_chmod_never_touches_outside_purge_target(
        self, tmp_path, monkeypatch,
    ):
        outside = tmp_path / 'repos' / 'm'
        target = outside / 'objects'
        obj = target / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'loose')
        obj.chmod(0o444)
        target.chmod(0o555)
        outside.chmod(0o555)
        _simulate_windows_readonly_unlink(monkeypatch)
        _simulate_windows_readonly_rmdir(monkeypatch)
        try:
            try:
                rmtree(target)
            except OSError:
                pass
            assert not obj.exists()
            assert (outside.stat().st_mode & 0o777) == 0o555
        finally:
            _restore_mode(outside)
            if target.exists():
                _restore_mode(target)

    def test_s1_repos_name_above_mirror_keeps_objects_data(
        self, tmp_path, monkeypatch,
    ):
        vault = tmp_path / 'repos' / 'team'
        vault.mkdir(parents=True)
        user_obj = vault / 'objects' / 'pack' / 'secret.bin'
        user_obj.parent.mkdir(parents=True)
        user_obj.write_bytes(b'USER_OBJECTS_ITAR')
        user_obj.chmod(0o444)
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(vault))
        _cache.write_controlled_cache_sentinel(vault)
        repo = _Upstream(tmp_path / 'up_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART)
        pull_part(
            RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                       ref='main'),
            update=True,
        )
        result = purge_controlled()
        assert user_obj.is_file()
        assert user_obj.read_bytes() == b'USER_OBJECTS_ITAR'
        assert any(p.name == 'objects' for p in result.skipped)
        assert result.removed
        _restore_mode(user_obj, 0o644)

    def test_r15_linux_retries_unlink_once(self, tmp_path, monkeypatch):
        tree = tmp_path / 'repos' / 'aabb'
        obj = tree / 'objects' / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'loose')
        obj.chmod(0o444)
        _simulate_windows_readonly_unlink(monkeypatch)
        calls = []
        real_unlink = os.unlink

        def counting(path, *args, **kwargs):
            if os.path.basename(os.fspath(path)) == obj.name:
                calls.append('unlink')
            return real_unlink(path, *args, **kwargs)

        monkeypatch.setattr(os, 'unlink', counting)
        rmtree(tree)
        assert calls == ['unlink', 'unlink']
        assert not tree.exists()

    def test_r15_linux_persistent_permission_error_unlinks_twice_no_sleep(
        self, tmp_path, monkeypatch,
    ):
        import kenforma.collab._rmtree as rmtree_mod

        tree = tmp_path / 'repos' / 'aabb'
        obj = tree / 'objects' / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'loose')
        sleeps = []
        monkeypatch.setattr(rmtree_mod.time, 'sleep',
                            lambda s: sleeps.append(s))
        calls = []
        real_unlink = os.unlink

        def always_fail(path, *args, **kwargs):
            if os.path.basename(os.fspath(path)) == obj.name:
                calls.append('unlink')
                raise PermissionError(errno.EACCES, 'Access is denied', path)
            return real_unlink(path, *args, **kwargs)

        monkeypatch.setattr(os, 'unlink', always_fail)
        with pytest.raises(PermissionError):
            rmtree(tree)
        assert calls == ['unlink', 'unlink']
        assert sleeps == []
        assert obj.is_file()

    def test_r15_windows_four_backoffs_on_persistent_failure(
        self, tmp_path, monkeypatch,
    ):
        import kenforma.collab._rmtree as rmtree_mod

        obj = tmp_path / 'repos' / 'aabb' / 'objects' / 'ab' / ('c' * 38)
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b'loose')
        monkeypatch.setattr(rmtree_mod.sys, 'platform', 'win32')
        sleeps = []
        monkeypatch.setattr(rmtree_mod.time, 'sleep',
                            lambda s: sleeps.append(s))

        def always_fail(path, *args, **kwargs):
            exc = PermissionError(13, 'Access is denied', path)
            exc.winerror = 32
            raise exc

        monkeypatch.setattr(os, 'unlink', always_fail)
        with pytest.raises(PermissionError):
            _retry_func(os.unlink, str(obj))
        assert sleeps == list(_WIN_BACKOFF_S)
        assert obj.is_file()
