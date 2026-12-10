"""
tests/test_collab_pull.py
=========================
Phase C1.a and C1.b — ``RemotePart`` pins, the pin parser and rewriter,
the cache and its export-control policy, the git layer, and
``kenforma pull``.

Everything here is pure Python and runs on the cloud tier. The git tests
build throwaway repositories in ``tmp_path`` and pull over ``file://``:
real git, real commits, deterministic, and no network. No test reads or
writes the developer's real home directory, and every test controls the
``CI`` environment variable explicitly — a test whose meaning changes
because it happens to run on a CI runner is a test that proves nothing.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    ControlledCacheUnconfiguredError,
    ControlledPullRefusedError,
    GitCommandError,
    PinVerificationError,
    RemotePart,
    RemotePartSpecError,
    RemotePartUnavailableError,
    cache_root,
    controlled_cache_root,
    is_controlled,
    mirror_dir,
    parse_pins,
    part_cache_path,
    pull_assembly,
    pull_part,
    resolve_cached_part,
    resolve_write_root,
    rewrite_pins,
    run_pull_subcommand,
    running_in_ci,
    source_file_hash,
    status_assembly,
)
from kenforma.collab import _git
from kenforma.runner import Classification

COMMIT_A = 'a' * 40
HASH_A = 'sha256:' + 'b' * 64

UNCONTROLLED_PART = (
    '# Classification: UNCONTROLLED\n'
    'from kenforma.units import UnitSystem\n'
    'from kenforma.part import Part\n'
    "part = Part(name='l_bracket', units=UnitSystem('mm', 'degree'))\n"
)
ITAR_PART = (
    '# ══════════════════════════════════════\n'
    '# PART:           nozzle.kenforma\n'
    '# Classification: ITAR CONTROLLED\n'
    '# ══════════════════════════════════════\n'
    'from kenforma.units import UnitSystem\n'
    'from kenforma.part import Part\n'
    "part = Part(name='nozzle', units=UnitSystem('mm', 'degree'))\n"
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """A cache in tmp_path, a home in tmp_path, and a known CI state.

    ``CI`` is cleared for every test: this suite runs *on* a CI runner,
    where the controlled-pull refusal would otherwise fire in tests that
    are not about it. Tests that care set it themselves.
    """
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', lambda: home)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'cache'))
    monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv(ALLOW_CONTROLLED_IN_CI_ENV, raising=False)
    monkeypatch.delenv('CI', raising=False)
    return home


class _Upstream:
    """A throwaway git repository to pull from over ``file://``."""

    def __init__(self, path: Path):
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self._git('init', '--quiet', '-b', 'main')

    def _git(self, *args) -> str:
        result = subprocess.run(
            ['git', '-c', 'user.email=seat6@example.invalid',
             '-c', 'user.name=seat six', *args],
            cwd=self.path, capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise AssertionError(
                f'test git {" ".join(args)} failed: {result.stderr}'
            )
        return result.stdout.strip()

    @property
    def url(self) -> str:
        return f'file://{self.path}'

    def write(self, rel: str, content: str, *, message: str = 'change') -> str:
        target = self.path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        self._git('add', '-A')
        self._git('commit', '--quiet', '-m', message)
        return self.head

    @property
    def head(self) -> str:
        return self._git('rev-parse', 'HEAD')

    def tag(self, name: str) -> None:
        self._git('tag', name)


@pytest.fixture
def upstream(tmp_path) -> _Upstream:
    repo = _Upstream(tmp_path / 'upstream')
    repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART,
               message='add l_bracket')
    return repo


def _assembly(tmp_path, *pins: str, classification='UNCONTROLLED') -> Path:
    path = tmp_path / 'assembly.kenforma'
    body = '\n'.join(pins)
    path.write_text(
        f'# Classification: {classification}\n'
        'from kenforma.collab import RemotePart\n'
        '\n'
        f'{body}\n',
        encoding='utf-8',
    )
    return path


def _pin_source(url: str, path: str, ref: str = 'main', name: str = 'bracket') -> str:
    return (
        f'{name} = RemotePart(\n'
        f'    url  = {url!r},   # the team repo\n'
        f'    path = {path!r},\n'
        f'    ref  = {ref!r},\n'
        f')'
    )


# ── RemotePart ────────────────────────────────────────────────────────────────

class TestRemotePart:

    def test_minimal_pin(self):
        part = RemotePart(url='file:///srv/x.git', path='a.kenforma', ref='main')
        assert part.scheme == 'file'
        assert part.is_pinned is False

    def test_ref_is_required(self):
        # Andrew, 2026-09-06: no default. A pin whose intent is unstated
        # cannot be reasoned about when it moves.
        with pytest.raises(RemotePartSpecError, match='explicit ref'):
            RemotePart(url='file:///srv/x.git', path='a.kenforma', ref='')

    def test_url_needs_a_scheme(self):
        with pytest.raises(RemotePartSpecError, match='scheme'):
            RemotePart(url='/srv/x.git', path='a.kenforma', ref='main')

    def test_unknown_scheme_refused(self):
        with pytest.raises(RemotePartSpecError, match='ftp'):
            RemotePart(url='ftp://x/y.git', path='a.kenforma', ref='main')

    def test_file_scheme_is_first_class(self):
        # Andrew, 2026-09-06: file:// is a real transport, not test-only.
        RemotePart(url='file:///srv/x.git', path='a.kenforma', ref='main')

    def test_path_must_be_relative(self):
        with pytest.raises(RemotePartSpecError, match='repo-relative'):
            RemotePart(url='file:///srv/x.git', path='/etc/passwd', ref='main')

    def test_path_may_not_escape(self):
        with pytest.raises(RemotePartSpecError, match=r'\.\.'):
            RemotePart(url='file:///srv/x.git', path='../../a.kenforma',
                       ref='main')

    def test_commit_must_be_full_length(self):
        with pytest.raises(RemotePartSpecError, match='40-character'):
            RemotePart(url='file:///srv/x.git', path='a.kenforma', ref='main',
                       commit='abc1234')

    def test_file_hash_must_be_sha256(self):
        with pytest.raises(RemotePartSpecError, match='sha256'):
            RemotePart(url='file:///srv/x.git', path='a.kenforma', ref='main',
                       file_hash='md5:deadbeef')

    def test_resolved_records_the_pull(self):
        part = RemotePart(url='file:///srv/x.git', path='a.kenforma', ref='main')
        pulled = part.resolved(commit=COMMIT_A, file_hash=HASH_A,
                               classification='UNCONTROLLED')
        assert pulled.is_pinned
        assert pulled.commit == COMMIT_A
        assert pulled.classification == 'UNCONTROLLED'
        assert part.commit is None          # frozen: the original is untouched

    def test_source_file_hash_is_stable(self):
        assert source_file_hash(b'abc') == source_file_hash(b'abc')
        assert source_file_hash(b'abc') != source_file_hash(b'abd')
        assert source_file_hash(b'abc').startswith('sha256:')


# ── Pins in a file ────────────────────────────────────────────────────────────

class TestParsePins:

    def test_finds_a_pin(self, tmp_path):
        path = _assembly(tmp_path, _pin_source('file:///srv/x.git', 'a.kenforma'))
        pins = parse_pins(path.read_text(encoding='utf-8'))
        assert len(pins) == 1
        assert pins[0].part.path == 'a.kenforma'

    def test_finds_several_pins_in_order(self, tmp_path):
        path = _assembly(
            tmp_path,
            _pin_source('file:///srv/x.git', 'a.kenforma', name='a'),
            _pin_source('file:///srv/y.git', 'b.kenforma', name='b'),
        )
        pins = parse_pins(path.read_text(encoding='utf-8'))
        assert [p.part.path for p in pins] == ['a.kenforma', 'b.kenforma']

    def test_qualified_call_is_found(self):
        source = ("import kenforma\n"
                  "p = kenforma.collab.RemotePart(url='file:///x', "
                  "path='a.kenforma', ref='main')\n")
        assert len(parse_pins(source)) == 1

    def test_no_pins_is_not_an_error(self):
        assert parse_pins('x = 1\n') == []

    def test_positional_arguments_refused(self):
        with pytest.raises(RemotePartSpecError, match='keyword'):
            parse_pins("p = RemotePart('file:///x', 'a.kenforma', 'main')\n")

    def test_non_literal_refused(self):
        # A pin computed at runtime cannot be read from a diff, and
        # `kenforma pull` must not execute the file to find out.
        with pytest.raises(RemotePartSpecError, match='literal'):
            parse_pins("p = RemotePart(url=URL, path='a.kenforma', ref='main')\n")

    def test_unknown_field_refused(self):
        with pytest.raises(RemotePartSpecError, match='branch'):
            parse_pins("p = RemotePart(url='file:///x', path='a.kenforma', "
                       "ref='main', branch='old')\n")

    def test_missing_ref_refused(self):
        with pytest.raises(RemotePartSpecError, match='explicit ref'):
            parse_pins("p = RemotePart(url='file:///x', path='a.kenforma')\n")

    def test_unparseable_file_refused(self):
        with pytest.raises(RemotePartSpecError, match='does not parse'):
            parse_pins('def (:\n')

    def test_the_file_is_never_executed(self, tmp_path):
        # The whole point of parsing: an assembly whose parts are not
        # pulled yet cannot be run.
        source = ("raise SystemExit('this file must not run')\n"
                  "p = RemotePart(url='file:///x', path='a.kenforma', ref='m')\n")
        assert len(parse_pins(source)) == 1


class TestRewritePins:

    def test_records_a_pulled_pin(self, tmp_path):
        source = _assembly(
            tmp_path, _pin_source('file:///srv/x.git', 'a.kenforma'),
        ).read_text(encoding='utf-8')
        out = rewrite_pins(source, {0: {
            'commit': COMMIT_A, 'file_hash': HASH_A,
            'classification': 'UNCONTROLLED',
        }})
        pin = parse_pins(out)[0].part
        assert pin.commit == COMMIT_A
        assert pin.file_hash == HASH_A
        assert pin.classification == 'UNCONTROLLED'

    def test_preserves_comments_and_layout(self, tmp_path):
        source = _assembly(
            tmp_path, _pin_source('file:///srv/x.git', 'a.kenforma'),
        ).read_text(encoding='utf-8')
        out = rewrite_pins(source, {0: {'commit': COMMIT_A}})
        assert '# the team repo' in out
        assert "url  = 'file:///srv/x.git'" in out      # alignment intact

    def test_replaces_an_existing_value_in_place(self):
        source = ("p = RemotePart(url='file:///x', path='a.kenforma', "
                  f"ref='main', commit='{COMMIT_A}')\n")
        out = rewrite_pins(source, {0: {'commit': 'c' * 40}})
        assert out.count('commit=') == 1
        assert parse_pins(out)[0].part.commit == 'c' * 40

    def test_only_touches_the_named_pin(self, tmp_path):
        source = _assembly(
            tmp_path,
            _pin_source('file:///srv/x.git', 'a.kenforma', name='a'),
            _pin_source('file:///srv/y.git', 'b.kenforma', name='b'),
        ).read_text(encoding='utf-8')
        out = rewrite_pins(source, {1: {'commit': COMMIT_A}})
        pins = parse_pins(out)
        assert pins[0].part.commit is None
        assert pins[1].part.commit == COMMIT_A

    def test_refuses_to_rewrite_intent(self, tmp_path):
        # --update records what it pulled; it never edits what the
        # author asked for.
        source = _assembly(
            tmp_path, _pin_source('file:///srv/x.git', 'a.kenforma'),
        ).read_text(encoding='utf-8')
        with pytest.raises(RemotePartSpecError, match='refusing to rewrite'):
            rewrite_pins(source, {0: {'ref': 'other'}})

    def test_unknown_pin_index_refused(self):
        source = "p = RemotePart(url='file:///x', path='a.kenforma', ref='m')\n"
        with pytest.raises(RemotePartSpecError, match='index 3'):
            rewrite_pins(source, {3: {'commit': COMMIT_A}})

    def test_result_reparses(self, tmp_path):
        source = _assembly(
            tmp_path, _pin_source('file:///srv/x.git', 'a.kenforma'),
        ).read_text(encoding='utf-8')
        out = rewrite_pins(source, {0: {
            'commit': COMMIT_A, 'file_hash': HASH_A,
            'classification': 'ITAR CONTROLLED',
        }})
        # Round trip: what we wrote is what a later pull will read.
        again = rewrite_pins(out, {0: {'commit': 'd' * 40}})
        assert parse_pins(again)[0].part.commit == 'd' * 40


# ── Cache locations and export-control policy ─────────────────────────────────

class TestCacheLocations:

    def test_cache_root_honours_the_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'elsewhere'))
        assert cache_root() == tmp_path / 'elsewhere'

    def test_cache_root_defaults_under_home(self, monkeypatch, isolated_environment):
        monkeypatch.delenv(CACHE_DIR_ENV, raising=False)
        assert cache_root() == isolated_environment / '.kenforma' / 'cache'

    def test_controlled_root_has_no_default(self):
        # The decision that matters most: unset is an error, not $HOME.
        assert controlled_cache_root() is None

    def test_controlled_root_honours_its_own_variable(self, tmp_path, monkeypatch):
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        assert controlled_cache_root() == tmp_path / 'vault'

    def test_mirror_dir_is_stable_and_distinct(self):
        a = mirror_dir('https://x/y.git')
        assert a == mirror_dir('https://x/y.git/')      # trailing slash
        assert a != mirror_dir('https://x/z.git')

    def test_part_cache_path_is_commit_addressed(self, tmp_path):
        p = part_cache_path(COMMIT_A, 'parts/a.kenforma', root=tmp_path)
        assert p == tmp_path / 'parts' / COMMIT_A / 'parts' / 'a.kenforma'


class TestControlledPolicy:

    def test_uncontrolled_goes_to_the_normal_cache(self):
        root = resolve_write_root(Classification.UNCONTROLLED,
                                  part_description='a.kenforma')
        assert root == cache_root()

    def test_controlled_without_a_location_refuses(self):
        with pytest.raises(ControlledCacheUnconfiguredError,
                           match=CONTROLLED_CACHE_DIR_ENV):
            resolve_write_root(Classification.ITAR,
                               part_description='nozzle.kenforma')

    def test_classified_without_a_location_refuses(self):
        with pytest.raises(ControlledCacheUnconfiguredError):
            resolve_write_root(Classification.CLASSIFIED,
                               part_description='x.kenforma')

    def test_controlled_with_a_location_uses_it(self, tmp_path, monkeypatch):
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        root = resolve_write_root(Classification.ITAR,
                                  part_description='nozzle.kenforma')
        assert root == tmp_path / 'vault'

    def test_ci_refuses_a_controlled_part(self, tmp_path, monkeypatch):
        monkeypatch.setenv('CI', 'true')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        with pytest.raises(ControlledPullRefusedError, match='CI is set'):
            resolve_write_root(Classification.ITAR,
                               part_description='nozzle.kenforma')

    def test_ci_refusal_names_the_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv('CI', '1')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        with pytest.raises(ControlledPullRefusedError,
                           match=ALLOW_CONTROLLED_IN_CI_ENV):
            resolve_write_root(Classification.ITAR, part_description='x')

    def test_ci_override_allows_it(self, tmp_path, monkeypatch):
        monkeypatch.setenv('CI', 'true')
        monkeypatch.setenv(ALLOW_CONTROLLED_IN_CI_ENV, '1')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        assert resolve_write_root(Classification.ITAR,
                                  part_description='x') == tmp_path / 'vault'

    def test_ci_does_not_restrict_uncontrolled_parts(self, monkeypatch):
        monkeypatch.setenv('CI', 'true')
        assert resolve_write_root(Classification.UNCONTROLLED,
                                  part_description='x') == cache_root()

    def test_ci_detection_ignores_falsey_values(self, monkeypatch):
        for value in ('', '0', 'false', 'no'):
            monkeypatch.setenv('CI', value)
            assert running_in_ci() is False
        monkeypatch.setenv('CI', 'true')
        assert running_in_ci() is True

    def test_is_controlled_treats_the_unknown_as_controlled(self):
        assert is_controlled(Classification.UNCONTROLLED) is False
        assert is_controlled(Classification.ITAR) is True
        assert is_controlled(Classification.CLASSIFIED) is True
        assert is_controlled('something new') is True


# ── The git layer, against real throwaway repositories ────────────────────────

class TestGitLayer:

    def test_fetch_resolves_a_branch(self, upstream, tmp_path):
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        assert _git.fetch_ref(mirror, 'main') == upstream.head

    def test_fetch_resolves_a_tag(self, upstream, tmp_path):
        upstream.tag('v1')
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        assert _git.fetch_ref(mirror, 'v1') == upstream.head

    def test_missing_ref_fails(self, upstream, tmp_path):
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        with pytest.raises(GitCommandError):
            _git.fetch_ref(mirror, 'no-such-branch')

    def test_has_commit_before_and_after(self, upstream, tmp_path):
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        assert _git.has_commit(mirror, upstream.head) is False
        _git.fetch_ref(mirror, 'main')
        assert _git.has_commit(mirror, upstream.head) is True

    def test_read_blob_returns_the_source(self, upstream, tmp_path):
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        commit = _git.fetch_ref(mirror, 'main')
        data = _git.read_blob(mirror, commit, 'parts/l_bracket.kenforma')
        assert data.decode('utf-8') == UNCONTROLLED_PART

    def test_read_blob_missing_path_fails(self, upstream, tmp_path):
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        commit = _git.fetch_ref(mirror, 'main')
        with pytest.raises(GitCommandError, match='not found'):
            _git.read_blob(mirror, commit, 'parts/nope.kenforma')

    def test_ensure_mirror_is_idempotent(self, upstream, tmp_path):
        mirror = tmp_path / 'mirror'
        _git.ensure_mirror(upstream.url, mirror)
        _git.fetch_ref(mirror, 'main')
        _git.ensure_mirror(upstream.url, mirror)        # must not re-init
        assert _git.has_commit(mirror, upstream.head)

    def test_git_version_parses(self):
        version = _git.git_version()
        assert isinstance(version, tuple) and version[0] >= 1

    def test_missing_git_is_reported(self, monkeypatch):
        def no_git(*a, **k):
            raise FileNotFoundError('git')
        monkeypatch.setattr(subprocess, 'run', no_git)
        with pytest.raises(GitCommandError, match='not installed'):
            _git.run_git(['status'])

    def test_timeout_is_reported(self, monkeypatch):
        def slow(*a, **k):
            raise subprocess.TimeoutExpired(cmd='git', timeout=0.1)
        monkeypatch.setattr(subprocess, 'run', slow)
        with pytest.raises(GitCommandError, match='timed out'):
            _git.run_git(['fetch'], timeout=0.1)

    def test_no_shell_is_used(self, monkeypatch):
        seen = {}

        def record(argv, **kwargs):
            seen['argv'] = argv
            seen['kwargs'] = kwargs
            return SimpleNamespace(returncode=0, stdout='', stderr='')

        monkeypatch.setattr(subprocess, 'run', record)
        _git.run_git(['status'])
        assert isinstance(seen['argv'], list)
        assert seen['kwargs'].get('shell') in (None, False)


# ── Pulling ───────────────────────────────────────────────────────────────────

class TestPullPart:

    def _pin(self, upstream, path='parts/l_bracket.kenforma', ref='main', **kw):
        return RemotePart(url=upstream.url, path=path, ref=ref, **kw)

    def test_unpinned_pull_resolves_and_caches(self, upstream):
        result = pull_part(self._pin(upstream))
        assert result.commit == upstream.head
        assert result.classification == 'UNCONTROLLED'
        assert result.cached_path.read_text(encoding='utf-8') == UNCONTROLLED_PART
        assert result.file_hash == source_file_hash(UNCONTROLLED_PART.encode())

    def test_pinned_pull_uses_the_pin(self, upstream):
        first = upstream.head
        upstream.write('parts/l_bracket.kenforma',
                       UNCONTROLLED_PART + '# later edit\n', message='edit')
        result = pull_part(self._pin(upstream, commit=first))
        assert result.commit == first          # the tip moved; the pin did not
        assert '# later edit' not in result.cached_path.read_text(encoding='utf-8')

    def test_update_moves_the_pin(self, upstream):
        first = upstream.head
        second = upstream.write('parts/l_bracket.kenforma',
                                UNCONTROLLED_PART + '# v2\n', message='v2')
        result = pull_part(self._pin(upstream, commit=first), update=True)
        assert result.commit == second
        assert result.updated is True

    def test_second_pull_is_offline(self, upstream, monkeypatch):
        pinned = pull_part(self._pin(upstream)).part
        calls = []
        real_fetch = _git.fetch_ref

        def counting_fetch(*a, **k):
            calls.append(a)
            return real_fetch(*a, **k)

        monkeypatch.setattr(_git, 'fetch_ref', counting_fetch)
        result = pull_part(pinned)
        assert result.fetched is False
        assert calls == []                     # nothing touched the network

    def test_unreachable_commit_names_the_update_flag(self, upstream):
        pin = self._pin(upstream, commit='f' * 40)
        with pytest.raises(RemotePartUnavailableError, match='--update'):
            pull_part(pin)

    def test_hash_mismatch_at_the_same_commit_is_fatal(self, upstream):
        pulled = pull_part(self._pin(upstream)).part
        tampered = RemotePart(
            url=pulled.url, path=pulled.path, ref=pulled.ref,
            commit=pulled.commit, file_hash='sha256:' + '0' * 64,
        )
        with pytest.raises(PinVerificationError, match='does not match its pin'):
            pull_part(tampered)

    def test_classification_change_under_a_pin_is_fatal(self, upstream):
        # Decision 5: the pin records the classification, and a
        # divergence is an error rather than a warning nobody reads.
        pulled = pull_part(self._pin(upstream)).part
        lying = RemotePart(
            url=pulled.url, path=pulled.path, ref=pulled.ref,
            commit=pulled.commit, file_hash=pulled.file_hash,
            classification='ITAR CONTROLLED',
        )
        with pytest.raises(PinVerificationError, match='classified'):
            pull_part(lying)

    def test_a_new_commit_may_change_the_hash(self, upstream):
        first = pull_part(self._pin(upstream)).part
        upstream.write('parts/l_bracket.kenforma',
                       UNCONTROLLED_PART + '# v2\n', message='v2')
        result = pull_part(first, update=True)
        assert result.file_hash != first.file_hash      # legitimately moved

    def test_index_records_the_pull(self, upstream):
        result = pull_part(self._pin(upstream))
        index = json.loads((cache_root() / 'index.json').read_text(encoding='utf-8'))
        entry = index['parts'][f'{upstream.url}#parts/l_bracket.kenforma']
        assert entry['commit'] == result.commit
        assert entry['classification'] == 'UNCONTROLLED'


class TestPullControlledPart:

    @pytest.fixture
    def controlled_upstream(self, tmp_path) -> _Upstream:
        repo = _Upstream(tmp_path / 'upstream_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART, message='add nozzle')
        return repo

    def _pin(self, repo):
        return RemotePart(url=repo.url, path='parts/nozzle.kenforma', ref='main')

    def test_refused_without_a_controlled_cache(self, controlled_upstream):
        with pytest.raises(ControlledCacheUnconfiguredError):
            pull_part(self._pin(controlled_upstream))

    def test_nothing_is_written_when_refused(self, controlled_upstream, tmp_path):
        with pytest.raises(ControlledCacheUnconfiguredError):
            pull_part(self._pin(controlled_upstream))
        # The refusal happens before any controlled byte reaches disk.
        written = list((tmp_path / 'cache').rglob('nozzle.kenforma'))
        assert written == []

    def test_refused_in_ci(self, controlled_upstream, tmp_path, monkeypatch):
        monkeypatch.setenv('CI', 'true')
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        with pytest.raises(ControlledPullRefusedError):
            pull_part(self._pin(controlled_upstream))
        assert list(tmp_path.glob('vault/**/nozzle.kenforma')) == []

    def test_allowed_with_a_configured_location(self, controlled_upstream,
                                                tmp_path, monkeypatch):
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        result = pull_part(self._pin(controlled_upstream))
        assert result.classification == 'ITAR CONTROLLED'
        assert (tmp_path / 'vault') in result.cached_path.parents

    def test_controlled_part_never_lands_in_the_normal_cache(
        self, controlled_upstream, tmp_path, monkeypatch,
    ):
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        pull_part(self._pin(controlled_upstream))
        assert list((tmp_path / 'cache').rglob('nozzle.kenforma')) == []

    def test_classification_is_read_from_a_banner_header(
        self, controlled_upstream, tmp_path, monkeypatch,
    ):
        # The ITAR marker sits on line 3 inside an ASCII banner, which
        # is where the pre-PR#25 scan used to miss it.
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(tmp_path / 'vault'))
        assert pull_part(self._pin(controlled_upstream)).classification \
            == 'ITAR CONTROLLED'


class TestPullAssembly:

    def test_pulls_every_pin_and_rewrites_on_update(self, upstream, tmp_path):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )
        results = pull_assembly(assembly, update=True)
        assert len(results) == 1
        pin = parse_pins(assembly.read_text(encoding='utf-8'))[0].part
        assert pin.commit == upstream.head
        assert pin.classification == 'UNCONTROLLED'

    def test_without_update_the_file_is_untouched(self, upstream, tmp_path):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )
        before = assembly.read_text(encoding='utf-8')
        pull_assembly(assembly)
        assert assembly.read_text(encoding='utf-8') == before

    def test_status_fetches_nothing(self, upstream, tmp_path, monkeypatch):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )

        def explode(*a, **k):
            raise AssertionError('--status must not fetch')

        monkeypatch.setattr(_git, 'fetch_ref', explode)
        rows = status_assembly(assembly)
        assert len(rows) == 1
        assert rows[0]['cached'] is None

    def test_status_sees_a_cached_part(self, upstream, tmp_path):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )
        pull_assembly(assembly, update=True)
        rows = status_assembly(assembly)
        assert rows[0]['cached'] is not None


# ── Resolving from the cache (the hook C1.c calls) ────────────────────────────

class TestResolveCachedPart:
    """Reads the cache; never fetches; re-verifies on every load."""

    def _pinned(self, upstream):
        return pull_part(RemotePart(
            url=upstream.url, path='parts/l_bracket.kenforma', ref='main',
        )).part

    def test_returns_the_cached_file(self, upstream):
        pin = self._pinned(upstream)
        assert resolve_cached_part(pin).read_text(encoding='utf-8') \
            == UNCONTROLLED_PART

    def test_never_fetches(self, upstream, monkeypatch):
        pin = self._pinned(upstream)

        def explode(*a, **k):
            raise AssertionError('resolving must never reach the network')

        monkeypatch.setattr(_git, 'fetch_ref', explode)
        monkeypatch.setattr(_git, 'ensure_mirror', explode)
        assert resolve_cached_part(pin).is_file()

    def test_uncached_names_the_pull_command(self, upstream, tmp_path,
                                             monkeypatch):
        pin = self._pinned(upstream)
        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'empty-cache'))
        with pytest.raises(RemotePartUnavailableError, match='kenforma pull'):
            resolve_cached_part(pin)

    def test_unpinned_is_an_error(self, upstream):
        pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                         ref='main')
        with pytest.raises(RemotePartSpecError, match='no commit pinned'):
            resolve_cached_part(pin)

    def test_a_tampered_cache_is_caught(self, upstream):
        pin = self._pinned(upstream)
        cached = resolve_cached_part(pin)
        cached.write_text(UNCONTROLLED_PART + '# edited in the cache\n',
                          encoding='utf-8')
        with pytest.raises(PinVerificationError, match='does not match its pin'):
            resolve_cached_part(pin)

    def test_a_reclassified_cache_is_caught(self, upstream):
        # Decision 5: the cache is the only copy the runner reads, so
        # its header is re-checked on every load, not just at pull time.
        pin = self._pinned(upstream)
        cached = resolve_cached_part(pin)
        rewritten = ITAR_PART
        cached.write_text(rewritten, encoding='utf-8')
        tampered = RemotePart(
            url=pin.url, path=pin.path, ref=pin.ref, commit=pin.commit,
            classification=pin.classification,
        )
        with pytest.raises(PinVerificationError, match='ITAR CONTROLLED'):
            resolve_cached_part(tampered)

    def test_verification_can_be_skipped_deliberately(self, upstream):
        pin = self._pinned(upstream)
        cached = resolve_cached_part(pin)
        cached.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
        assert resolve_cached_part(pin, verify=False) == cached


# ── The CLI ───────────────────────────────────────────────────────────────────

class TestPullCli:

    def _args(self, path, **kw):
        return SimpleNamespace(
            assembly_path=str(path), update=False, status=False,
            timeout=_git.DEFAULT_TIMEOUT, **kw,
        )

    def test_missing_file_exits_one(self, tmp_path, capsys):
        code = run_pull_subcommand(self._args(tmp_path / 'nope.kenforma'))
        assert code == 1
        assert 'not found' in capsys.readouterr().err

    def test_pull_reports_each_part(self, upstream, tmp_path, capsys):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )
        code = run_pull_subcommand(self._args(assembly))
        out = capsys.readouterr().out
        assert code == 0
        assert 'l_bracket' in out and '1 part(s) pulled' in out

    def test_update_says_the_pin_moved(self, upstream, tmp_path, capsys):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )
        args = self._args(assembly)
        args.update = True
        assert run_pull_subcommand(args) == 0
        assert 'pin(s) updated' in capsys.readouterr().out

    def test_status_needs_no_network(self, upstream, tmp_path, capsys,
                                     monkeypatch):
        assembly = _assembly(
            tmp_path, _pin_source(upstream.url, 'parts/l_bracket.kenforma'),
        )

        def explode(*a, **k):
            raise AssertionError('--status must not fetch')

        monkeypatch.setattr(_git, 'fetch_ref', explode)
        args = self._args(assembly)
        args.status = True
        assert run_pull_subcommand(args) == 0
        # Nothing was fetched, and an unresolved pin says so rather than
        # claiming to know whether it is cached.
        assert 'unpinned' in capsys.readouterr().out

    def test_a_refusal_exits_one_with_the_reason(self, tmp_path, capsys):
        repo = _Upstream(tmp_path / 'upstream_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART, message='add nozzle')
        assembly = _assembly(
            tmp_path, _pin_source(repo.url, 'parts/nozzle.kenforma'),
            classification='ITAR CONTROLLED',
        )
        code = run_pull_subcommand(self._args(assembly))
        err = capsys.readouterr().err
        assert code == 1
        assert CONTROLLED_CACHE_DIR_ENV in err

    def test_a_malformed_pin_exits_one(self, tmp_path, capsys):
        assembly = tmp_path / 'bad.kenforma'
        assembly.write_text(
            "p = RemotePart(url='file:///x', path='a.kenforma')\n",
            encoding='utf-8',
        )
        assert run_pull_subcommand(self._args(assembly)) == 1
        assert 'explicit ref' in capsys.readouterr().err

    def test_no_pins_is_not_an_error(self, tmp_path, capsys):
        assembly = tmp_path / 'plain.kenforma'
        assembly.write_text('x = 1\n', encoding='utf-8')
        assert run_pull_subcommand(self._args(assembly)) == 0
        assert 'no RemotePart pins' in capsys.readouterr().out


def test_no_test_here_touches_the_real_home(isolated_environment):
    # The fixture is autouse, so this asserts the guard itself works.
    assert Path.home() == isolated_environment
    assert os.environ[CACHE_DIR_ENV].startswith(str(isolated_environment.parent))
