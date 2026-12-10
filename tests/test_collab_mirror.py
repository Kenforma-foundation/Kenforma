"""
tests/test_collab_mirror.py
===========================
Round nine — no object of a controlled repository under the ordinary cache.

The defect this closes
----------------------
A git mirror is not metadata. ``ensure_mirror`` makes a blobless clone
(``--filter=blob:none``), which is a *promisor* clone: ``git cat-file``
on a missing blob fetches it and keeps it. Worse, a transport that does
not implement filtering at all — ``file://`` among them, which is what
these tests use and what a two-repos-on-one-machine workflow uses —
brings every blob on the first fetch regardless.

So before this change, pulling a controlled part left its bytes in a
pack under ``$KENFORMA_CACHE_DIR``, where they survived deletion of the
upstream repository, and where a byte-level grep could not see them
because pack objects are zlib-compressed. That last point is why every
assertion here asks **git**, not the filesystem: a grep returning
nothing is not evidence of anything.

What is proved here
-------------------
The two proofs the finding rested on, run in the opposite direction:

* after a **refused** pull, no object of the controlled part exists
  anywhere under the ordinary cache;
* after a **successful** controlled pull, the same holds.

Plus the properties that make those two true and keep them true: the
mirror of a controlled remote is in the vault, a remote that turns out
to serve controlled parts is remembered so the next pull skips the
probe, no probe survives any outcome, and the offline second pull still
touches neither the network nor the disk.

Everything runs over ``file://`` against throwaway git repositories.

Run with:
    pytest tests/test_collab_mirror.py -v
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    ClassificationBoundaryError,
    ControlledCacheUnconfiguredError,
    ControlledPullRefusedError,
    RemotePart,
    pull_part,
)
from kenforma.collab import _cache
from kenforma.runner import Classification


#: Appears only in the controlled source, so a question about leakage
#: has one unambiguous answer.
CANARY = 'THROAT_DIAMETER_CANARY_4b71'

ITAR_PART = (
    '# Classification: ITAR CONTROLLED\n'
    f'{CANARY} = 12.7\n'
)

UNCONTROLLED_PART = (
    '# Classification: UNCONTROLLED\n'
    'BRACKET_THICKNESS = 3.0\n'
)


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
            ['git', '-c', 'user.email=seat6@example.invalid',
             '-c', 'user.name=seat six', *args],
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


# ── The measurement ───────────────────────────────────────────────────────────

def _objects_under(root: Path, commit: str, path: str) -> list:
    """Every mirror under ``root`` that can produce this file, asked of git.

    The instrument the finding needed and a grep cannot be: it opens
    every mirror and asks for the blob by name, which reads packs,
    loose objects and alternates alike.

    ``GIT_NO_LAZY_FETCH`` is set so a promisor mirror cannot answer by
    going back to the network mid-assertion and then claim the object
    was here all along.
    """
    import os

    found = []
    repos = root / 'repos'
    if not repos.is_dir():
        return found
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1')
    for mirror in sorted(repos.iterdir()):
        result = subprocess.run(
            ['git', '-C', str(mirror), 'cat-file', 'blob', f'{commit}:{path}'],
            capture_output=True, text=True, env=env,
        )
        if result.returncode == 0:
            found.append((mirror, result.stdout))
    return found


def _grep(root: Path) -> list:
    """Byte scan, kept only to demonstrate that it proves nothing."""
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


@pytest.fixture
def itar_repo(tmp_path):
    repo = _Upstream(tmp_path / 'up_itar')
    commit = repo.write('parts/nozzle.kenforma', ITAR_PART)
    return repo, commit


@pytest.fixture
def pin(itar_repo):
    repo, _ = itar_repo
    return RemotePart(url=repo.url, path='parts/nozzle.kenforma', ref='main')


# ── Proof one: a refused pull ─────────────────────────────────────────────────

class TestARefusedPullLeavesNothingInTheOrdinaryCache:
    """The first of the two proofs the round-eight finding rested on.

    A pull can be refused three ways — no controlled root, a CI runner,
    or the C1.d boundary. All three must leave the ordinary cache with
    no object of the controlled part in it, because a refusal that
    still writes the bytes is not a refusal.
    """

    def test_refused_for_want_of_a_controlled_root(self, tmp_path, pin,
                                                   itar_repo, monkeypatch):
        _, commit = itar_repo
        monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV)
        with pytest.raises(ControlledCacheUnconfiguredError):
            pull_part(pin, update=True)
        assert _objects_under(tmp_path / 'cache', commit,
                              'parts/nozzle.kenforma') == []

    def test_refused_on_a_ci_runner(self, tmp_path, pin, itar_repo,
                                    monkeypatch):
        _, commit = itar_repo
        monkeypatch.setenv('CI', 'true')
        with pytest.raises(ControlledPullRefusedError):
            pull_part(pin, update=True)
        assert _objects_under(tmp_path / 'cache', commit,
                              'parts/nozzle.kenforma') == []

    def test_refused_at_the_classification_boundary(self, tmp_path, pin,
                                                    itar_repo):
        _, commit = itar_repo
        with pytest.raises(ClassificationBoundaryError):
            pull_part(pin, update=True, into=Classification.UNCONTROLLED)
        assert _objects_under(tmp_path / 'cache', commit,
                              'parts/nozzle.kenforma') == []

    def test_no_mirror_of_the_refused_remote_is_left_at_all(
        self, tmp_path, pin,
    ):
        with pytest.raises(ClassificationBoundaryError):
            pull_part(pin, update=True, into=Classification.UNCONTROLLED)
        # Not merely empty of the blob — the remote has no mirror in the
        # ordinary cache, because it was never mirrored there.
        assert not _cache.mirror_dir(pin.url,
                                     root=tmp_path / 'cache').exists()

    def test_and_no_probe_survives_the_refusal(self, tmp_path, pin,
                                               monkeypatch):
        monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV)
        with pytest.raises(ControlledCacheUnconfiguredError):
            pull_part(pin, update=True)
        leftovers = list((tmp_path / 'cache').rglob('*mirror*'))
        assert leftovers == []


# ── Proof two: a successful controlled pull ───────────────────────────────────

class TestASuccessfulControlledPullLeavesNothingEither:
    """The second proof. This is the case that used to leak silently:
    nothing refused anything, so nothing looked wrong."""

    @pytest.fixture
    def pulled(self, pin):
        return pull_part(pin, update=True)

    def test_no_object_of_the_part_is_under_the_ordinary_cache(
        self, tmp_path, pulled,
    ):
        assert _objects_under(tmp_path / 'cache', pulled.commit,
                              'parts/nozzle.kenforma') == []

    def test_the_vault_is_where_it_is(self, tmp_path, pulled):
        # The control for the assertion above: the measurement finds the
        # object where it is supposed to be, so finding nothing in the
        # ordinary cache means absent rather than unmeasurable.
        found = _objects_under(tmp_path / 'vault', pulled.commit,
                               'parts/nozzle.kenforma')
        assert len(found) == 1
        assert CANARY in found[0][1]

    def test_it_still_answers_with_the_upstream_deleted(self, tmp_path,
                                                        pulled):
        # Which is what makes the mirror's location matter: the objects
        # are stored here, not proxied from anywhere.
        shutil.rmtree(tmp_path / 'up_itar')
        found = _objects_under(tmp_path / 'vault', pulled.commit,
                               'parts/nozzle.kenforma')
        assert len(found) == 1

    def test_a_grep_of_the_ordinary_cache_proves_nothing(self, tmp_path,
                                                         pulled):
        # Kept as a warning, not as evidence. It was clean before this
        # change too, while git handed the file over on request.
        assert _grep(tmp_path / 'cache') == []

    def test_the_extracted_part_is_in_the_vault(self, tmp_path, pulled):
        assert str(pulled.cached_path).startswith(str(tmp_path / 'vault'))

    def test_no_probe_survives_a_success(self, tmp_path, pulled):
        assert list((tmp_path / 'vault').glob('kenforma-probe-*')) == []
        assert list((tmp_path / 'cache').glob('kenforma-probe-*')) == []


# ── The registry that keeps it true ───────────────────────────────────────────

class TestTheRepositoryRegistry:

    def test_a_controlled_remote_is_remembered(self, pin):
        pull_part(pin, update=True)
        assert _cache.repo_classification(pin.url) is Classification.ITAR

    def test_an_uncontrolled_remote_is_remembered_as_such(self, tmp_path):
        repo = _Upstream(tmp_path / 'up_plain')
        repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        part = RemotePart(url=repo.url, path='parts/l_bracket.kenforma',
                          ref='main')
        pull_part(part, update=True)
        assert (_cache.repo_classification(repo.url)
                is Classification.UNCONTROLLED)

    def test_the_registry_never_downgrades(self, tmp_path, pin):
        """A mixed repository is controlled as a whole (Andrew's rule).

        Pull the controlled part, then an uncontrolled one from the same
        remote: the remote stays controlled, because its mirror holds
        both and one of them is controlled.
        """
        pull_part(pin, update=True)
        repo = _Upstream(tmp_path / 'up_itar')
        commit = repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        plain = RemotePart(url=pin.url, path='parts/l_bracket.kenforma',
                           ref='main')
        result = pull_part(plain, update=True)

        assert _cache.repo_classification(pin.url) is Classification.ITAR
        assert result.classification == 'UNCONTROLLED'
        # And the mixed repo's objects are all in the vault, including
        # the uncontrolled part's, because the mirror is one thing.
        assert _objects_under(tmp_path / 'cache', commit,
                              'parts/l_bracket.kenforma') == []

    def test_a_known_controlled_remote_refuses_before_it_fetches(
        self, tmp_path, pin, monkeypatch,
    ):
        """Once a remote is known controlled, an unconfigured vault is a
        refusal that never opens a connection — there is nowhere the
        objects would be allowed to land."""
        pull_part(pin, update=True)
        monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV)
        with pytest.raises(ControlledCacheUnconfiguredError):
            pull_part(pin, update=True)
        assert list((tmp_path / 'cache').glob('kenforma-probe-*')) == []


# ── The uncontrolled path is unchanged ────────────────────────────────────────

class TestUncontrolledPullsStillBehave:

    @pytest.fixture
    def plain(self, tmp_path):
        repo = _Upstream(tmp_path / 'up_plain')
        commit = repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART)
        part = RemotePart(url=repo.url, path='parts/l_bracket.kenforma',
                          ref='main')
        return part, commit, pull_part(part, update=True)

    def test_it_lands_in_the_ordinary_cache(self, tmp_path, plain):
        _, _, result = plain
        assert str(result.cached_path).startswith(str(tmp_path / 'cache'))

    def test_its_mirror_is_in_the_ordinary_cache(self, tmp_path, plain):
        part, commit, _ = plain
        found = _objects_under(tmp_path / 'cache', commit,
                               'parts/l_bracket.kenforma')
        assert len(found) == 1

    def test_a_second_pull_is_offline_and_writes_nothing(self, tmp_path,
                                                         plain):
        """The promoted mirror answers without a fetch, which is what
        makes `kenforma pull` instant the second time. Proved by taking
        the upstream away first."""
        part, commit, first = plain
        shutil.rmtree(tmp_path / 'up_plain')
        again = pull_part(first.part)
        assert again.commit == commit
        assert again.fetched is False

    def test_the_probe_is_gone(self, tmp_path, plain):
        assert list((tmp_path / 'cache').glob('kenforma-probe-*')) == []
        assert list((tmp_path / 'vault').glob('kenforma-probe-*')) == []
