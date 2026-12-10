"""
tests/test_collab_boundary.py
=============================
Phase C1.d — the export-control boundary, at pull time.

``docs/phase-c1-collaboration-design.md``, "The rule":

==================  ==========================  =========
Part                Assembly                    Behaviour
==================  ==========================  =========
UNCONTROLLED        any                         proceeds
ITAR / CLASSIFIED   same or higher              proceeds
ITAR / CLASSIFIED   UNCONTROLLED or undeclared  refused
==================  ==========================  =========

and Andrew's decision 1 of 2026-09-06: **no flag override.** The only way
through is the consuming assembly declaring its own classification in its
header, which is a reviewable edit in the repo rather than a line of
shell history.

The rule lives in one function so the two call sites cannot drift.
``Assembly.insert``'s half is in ``tests/test_collab_insert.py``; this
file is ``kenforma pull``'s half plus the rule itself. The two are not
redundant: the pull-time check is the early refusal and the reason a
refused pull leaves no extracted file behind, while the insert-time check
is load-bearing because it fires however the cache was filled.

Upstreams are throwaway git repos pulled over ``file://`` — real git,
real commits, no network.

Run with:
    pytest tests/test_collab_boundary.py -v
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    ClassificationBoundaryError,
    CollabError,
    RemotePart,
    check_classification_boundary,
    pull_assembly,
    pull_part,
)
from kenforma.runner import Classification, at_least_as_restrictive


UNCONTROLLED_PART = (
    '# Classification: UNCONTROLLED\n'
    'from kenforma.units import UnitSystem, mm\n'
    'from kenforma.part import Part, Material\n'
    "units = UnitSystem('mm', 'degree')\n"
    "part = Part(name='l_bracket', units=units, material=Material.aluminum())\n"
)

ITAR_PART = UNCONTROLLED_PART.replace('UNCONTROLLED', 'ITAR CONTROLLED')
CLASSIFIED_PART = UNCONTROLLED_PART.replace('UNCONTROLLED', 'CLASSIFIED')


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
    """A throwaway git repository to pull from over ``file://``."""

    def __init__(self, path: Path):
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self._git('init', '--quiet', '-b', 'main')

    def _git(self, *args) -> str:
        result = subprocess.run(
            ['git', '-c', 'user.email=seat1@example.invalid',
             '-c', 'user.name=seat one', *args],
            cwd=self.path, capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise AssertionError(
                f'test git {" ".join(args)} failed: {result.stderr}')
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
        return self._git('rev-parse', 'HEAD')


def _upstream(tmp_path, name: str, rel: str, body: str) -> _Upstream:
    repo = _Upstream(tmp_path / name)
    repo.write(rel, body, message=f'add {rel}')
    return repo


def _assembly(tmp_path, url: str, path: str, *, header) -> Path:
    """An assembly file with one pin and an explicit (or absent) header."""
    banner = '' if header is None else f'# Classification: {header.value}\n'
    target = tmp_path / 'assembly.kenforma'
    target.write_text(
        f'{banner}'
        'from kenforma.collab import RemotePart\n'
        '\n'
        'thing = RemotePart(\n'
        f'    url  = {url!r},\n'
        f'    path = {path!r},\n'
        "    ref  = 'main',\n"
        ')\n',
        encoding='utf-8',
    )
    return target


def _extracted(tmp_path, stem: str) -> list:
    """Every copy of the part's source anywhere under the caches."""
    return (list((tmp_path / 'cache').rglob(f'{stem}.kenforma'))
            + list((tmp_path / 'vault').rglob(f'{stem}.kenforma')))


# ── The rule itself ──────────────────────────────────────────────────────────

class TestTheRule:
    """Every row of the design doc's table, against the one function both
    call sites use. If these and the call-site tests ever disagree, the
    call sites have grown a second copy of the rule."""

    C = Classification

    @pytest.mark.parametrize('part,assembly', [
        (C.UNCONTROLLED, C.UNCONTROLLED),
        (C.UNCONTROLLED, C.ITAR),
        (C.UNCONTROLLED, C.CLASSIFIED),
        (C.UNCONTROLLED, None),
        (C.ITAR,         C.ITAR),
        (C.ITAR,         C.CLASSIFIED),
        (C.CLASSIFIED,   C.CLASSIFIED),
    ])
    def test_allowed(self, part, assembly):
        check_classification_boundary(part, assembly, part_description='p')

    @pytest.mark.parametrize('part,assembly', [
        (C.ITAR,       C.UNCONTROLLED),
        (C.ITAR,       None),
        (C.CLASSIFIED, C.UNCONTROLLED),
        (C.CLASSIFIED, C.ITAR),
        (C.CLASSIFIED, None),
    ])
    def test_refused(self, part, assembly):
        with pytest.raises(ClassificationBoundaryError):
            check_classification_boundary(part, assembly,
                                          part_description='p')

    def test_an_undeclared_assembly_reads_as_undeclared_not_uncontrolled(self):
        """Both refuse, but they are different sentences: 'declares
        UNCONTROLLED' is a claim, 'declares no classification' is not."""
        with pytest.raises(ClassificationBoundaryError) as undeclared:
            check_classification_boundary(Classification.ITAR, None,
                                          part_description='p')
        with pytest.raises(ClassificationBoundaryError) as uncontrolled:
            check_classification_boundary(Classification.ITAR,
                                          Classification.UNCONTROLLED,
                                          part_description='p')
        assert 'declares no classification' in str(undeclared.value)
        assert 'declares UNCONTROLLED' in str(uncontrolled.value)

    def test_it_is_a_collab_error(self):
        """So a caller catching CollabError catches this too."""
        assert issubclass(ClassificationBoundaryError, CollabError)

    def test_the_predicate_it_is_built_on(self):
        """``at_least_as_restrictive`` is the whole ordering; pinned here
        because the rule above is only as good as it is."""
        assert at_least_as_restrictive(Classification.CLASSIFIED,
                                       Classification.ITAR)
        assert not at_least_as_restrictive(Classification.ITAR,
                                           Classification.CLASSIFIED)
        assert at_least_as_restrictive(Classification.ITAR,
                                       Classification.ITAR)
        assert not at_least_as_restrictive(None, Classification.ITAR)
        assert at_least_as_restrictive(Classification.UNCONTROLLED, None)


# ── kenforma pull ────────────────────────────────────────────────────────────

class TestPullAssemblyHonoursTheBoundary:

    def test_an_uncontrolled_assembly_may_not_pull_an_itar_part(self,
                                                                tmp_path):
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/nozzle.kenforma',
                             header=Classification.UNCONTROLLED)
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)

    def test_and_leaves_no_extracted_file_behind(self, tmp_path):
        """The design doc's own acceptance line. The blob is read into
        memory and classified before anything is written, so the refusal
        lands before the write rather than after it."""
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/nozzle.kenforma',
                             header=Classification.UNCONTROLLED)
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)
        assert _extracted(tmp_path, 'nozzle') == []

    def test_an_assembly_with_no_header_is_refused_too(self, tmp_path):
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/nozzle.kenforma',
                             header=None)
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)

    def test_an_itar_assembly_may_pull_it(self, tmp_path):
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/nozzle.kenforma',
                             header=Classification.ITAR)
        results = pull_assembly(assembly, update=True)
        assert results[0].classification == 'ITAR CONTROLLED'
        assert (tmp_path / 'vault') in results[0].cached_path.parents

    def test_an_uncontrolled_part_is_unaffected(self, tmp_path):
        repo = _upstream(tmp_path, 'up_plain', 'parts/l_bracket.kenforma',
                         UNCONTROLLED_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/l_bracket.kenforma',
                             header=Classification.UNCONTROLLED)
        results = pull_assembly(assembly, update=True)
        assert results[0].classification == 'UNCONTROLLED'

    def test_the_pin_is_not_rewritten_when_the_pull_is_refused(self,
                                                               tmp_path):
        """--update writes the file only after every pull succeeded, so a
        refused assembly keeps the pins it had."""
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/nozzle.kenforma',
                             header=None)
        before = assembly.read_text(encoding='utf-8')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)
        assert assembly.read_text(encoding='utf-8') == before


class TestAPartThatBecomesControlledUpstream:
    """The design doc's other acceptance line: a part whose header changes
    from UNCONTROLLED to ITAR upstream is refused on the next --update."""

    def _setup(self, tmp_path):
        repo = _upstream(tmp_path, 'up_drift', 'parts/l_bracket.kenforma',
                         UNCONTROLLED_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/l_bracket.kenforma',
                             header=Classification.UNCONTROLLED)
        pull_assembly(assembly, update=True)
        return repo, assembly

    def test_the_first_pull_succeeds(self, tmp_path):
        _, assembly = self._setup(tmp_path)
        assert 'UNCONTROLLED' in assembly.read_text(encoding='utf-8')

    def test_the_update_after_it_goes_itar_is_refused(self, tmp_path):
        repo, assembly = self._setup(tmp_path)
        repo.write('parts/l_bracket.kenforma', ITAR_PART,
                   message='classify it')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)

    def test_and_the_newly_controlled_source_is_not_written(self, tmp_path):
        repo, assembly = self._setup(tmp_path)
        head = repo.write('parts/l_bracket.kenforma', ITAR_PART,
                          message='classify it')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)
        written = [p for p in _extracted(tmp_path, 'l_bracket')
                   if head in str(p)]
        assert written == []

    def test_the_declared_assembly_takes_the_new_revision(self, tmp_path):
        """Not a dead end: declaring the assembly is the way through, and
        it is an edit to the repo rather than a flag."""
        repo, assembly = self._setup(tmp_path)
        repo.write('parts/l_bracket.kenforma', ITAR_PART,
                   message='classify it')
        assembly.write_text(
            assembly.read_text(encoding='utf-8').replace(
                '# Classification: UNCONTROLLED',
                '# Classification: ITAR CONTROLLED'),
            encoding='utf-8',
        )
        results = pull_assembly(assembly, update=True)
        assert results[0].classification == 'ITAR CONTROLLED'


class TestNoOverride:
    """Decision 1. There is nothing to pass that turns the refusal off."""

    def test_pull_assembly_takes_no_such_argument(self, tmp_path):
        import inspect
        names = set(inspect.signature(pull_assembly).parameters)
        assert not {n for n in names
                    if 'allow' in n or 'force' in n or 'itar' in n}

    def test_the_ci_override_does_not_open_the_boundary(self, tmp_path,
                                                        monkeypatch):
        """KENFORMA_ALLOW_CONTROLLED_IN_CI answers a different question —
        whether this *runner* may hold controlled data — and must not be
        mistaken for permission to cross into an uncontrolled assembly."""
        monkeypatch.setenv('CI', 'true')
        monkeypatch.setenv(ALLOW_CONTROLLED_IN_CI_ENV, '1')
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/nozzle.kenforma',
                             header=Classification.UNCONTROLLED)
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)

    def test_a_classified_part_needs_more_than_an_itar_header(self,
                                                              tmp_path):
        repo = _upstream(tmp_path, 'up_secret', 'parts/secret.kenforma',
                         CLASSIFIED_PART)
        assembly = _assembly(tmp_path, repo.url, 'parts/secret.kenforma',
                             header=Classification.ITAR)
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(assembly, update=True)


class TestPullPartWithoutAnAssembly:
    """``pull_part(into=None)`` is the library seam, and it is deliberate.

    Fetching a part into the operator's own vault composes it with
    nothing; the boundary is about what may *hold* a part. Where the part
    may live is a separate question that ``resolve_write_root`` already
    answers, and refuses on a CI runner. Every path where composition
    happens names the assembly — and ``Assembly.insert`` re-checks on
    load whatever the cache holds, which is the gate that cannot be
    walked around.
    """

    def test_it_does_not_check(self, tmp_path):
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        assert pull_part(pin, update=True).classification == 'ITAR CONTROLLED'

    def test_naming_an_assembly_does_check(self, tmp_path):
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        with pytest.raises(ClassificationBoundaryError):
            pull_part(pin, update=True, into=Classification.UNCONTROLLED)

    def test_the_vault_is_still_required_without_an_assembly(self,
                                                             tmp_path,
                                                             monkeypatch):
        """The seam opens the boundary question only. Decision 2 still
        applies: no controlled cache configured, no pull."""
        from kenforma.collab import ControlledCacheUnconfiguredError

        monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV)
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        with pytest.raises(ControlledCacheUnconfiguredError):
            pull_part(pin, update=True)

    def test_and_ci_is_still_refused_without_an_assembly(self, tmp_path,
                                                         monkeypatch):
        from kenforma.collab import ControlledPullRefusedError

        monkeypatch.setenv('CI', 'true')
        repo = _upstream(tmp_path, 'up_itar', 'parts/nozzle.kenforma',
                         ITAR_PART)
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        with pytest.raises(ControlledPullRefusedError):
            pull_part(pin, update=True)
