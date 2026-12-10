"""
tests/test_collab_transitive.py
================================
Phase C2.a — a pulled file that pins parts of its own.

C1's design doc said "C1 errors clearly if it sees one." It did not:
``parse_pins`` was called on the local assembly file and nowhere else,
so a pull whose part pinned further parts printed *"1 part(s) pulled"*
and left the failure to surface at run time, one layer down, naming a
file the user had never written — and telling them to run ``kenforma
pull``, the command that produced the state.

C2.a looks, and says so. **It does not refuse**, and that is the
finding this file pins: *pinning the nested parts in your own assembly
already works today*, because pulling them fills the same cache the
sub-assembly reads. A refusal would have been the obvious move and
would have broken the one workaround people have. What was wrong was
never that the pull happened — it was that it called an unbuildable
tree a success. So the pull still pulls, and the exit code tells the
truth.

The full phase is designed in
``docs/phase-c2-transitive-pulls-design.md``; this is item C2.a of §4.

Everything is pure Python over throwaway ``file://`` git repositories,
the pattern ``tests/test_collab_pull.py`` established.

Run with:
    pytest tests/test_collab_transitive.py -v
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.collab import _git
from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    MAX_PULL_DEPTH,
    ClassificationBoundaryError,
    RemotePart,
    TransitivePullError,
    pull_assembly,
    pull_part,
    run_pull_subcommand,
    status_assembly,
    uncovered_nested_pins,
)
from kenforma.collab._pull import PullResult, _pull_nested
from kenforma.runner import KenformaRunner


PART = (
    '# Classification: UNCONTROLLED\n'
    'from kenforma.units import UnitSystem, mm\n'
    'from kenforma.part import Part, Material\n'
    "units = UnitSystem('mm', 'degree')\n"
    "part = Part(name='l_bracket', units=units, material=Material.aluminum())\n"
    "@part.sketch(part.XY_plane, name='sk')\n"
    'def sk(s):\n'
    '    s.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm),\n'
    '                (0*mm, 10*mm)], name="outline")\n'
    '    return s\n'
    "part.extrude(sk, depth=3*mm, name='Body')\n"
)


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', lambda: home)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'cache'))
    monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV, raising=False)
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
            ['git', '-c', 'user.email=seat6@example.invalid',
             '-c', 'user.name=seat six', *args],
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


def _pin_literal(pin: RemotePart, indent: str = '        ') -> str:
    return (
        f'{indent}url={pin.url!r},\n'
        f'{indent}path={pin.path!r},\n'
        f'{indent}ref={pin.ref!r},\n'
        f'{indent}commit={pin.commit!r},\n'
        f'{indent}file_hash={pin.file_hash!r},\n'
    )


def _assembly_source(pin: RemotePart, *, extra_pin: RemotePart = None,
                     prelude: str = '',
                     classification: str = 'UNCONTROLLED') -> str:
    extra = ''
    if extra_pin is not None:
        extra = ('also = RemotePart(\n'
                 + _pin_literal(extra_pin, '    ')
                 + ')\n')
    return (
        f'# Classification: {classification}\n'
        'from kenforma.assembly import Assembly\n'
        'from kenforma.collab import RemotePart\n'
        'from kenforma.units import UnitSystem\n'
        + prelude +
        "assembly = Assembly(name='rig', units=UnitSystem('mm', 'degree'))\n"
        'bracket = assembly.insert(\n'
        '    RemotePart(\n'
        + _pin_literal(pin) +
        '    ),\n'
        "    name='bracket',\n"
        ')\n'
        + extra +
        'bracket.fixed()\n'
    )


@pytest.fixture
def repo_a(tmp_path) -> _Upstream:
    repo = _Upstream(tmp_path / 'repo_a')
    repo.write('parts/l_bracket.kenforma', PART, message='add l_bracket')
    return repo


@pytest.fixture
def inner(repo_a) -> RemotePart:
    """Repo A's part, pinned to a commit."""
    return pull_part(
        RemotePart(url=repo_a.url, path='parts/l_bracket.kenforma',
                   ref='main'),
        update=True,
    ).part


@pytest.fixture
def repo_b(tmp_path, inner) -> _Upstream:
    """A repository serving an assembly that pins repo A's part."""
    repo = _Upstream(tmp_path / 'repo_b')
    repo.write('asm/sub.kenforma', _assembly_source(inner), message='add sub')
    return repo


@pytest.fixture
def empty_cache(tmp_path):
    """Wipe what the fixtures pulled, so only the test's pull fills it."""
    def _wipe():
        shutil.rmtree(tmp_path / 'cache', ignore_errors=True)
    return _wipe


@pytest.fixture
def nested_top(tmp_path, repo_b, empty_cache) -> Path:
    """A local assembly pinning repo B's assembly, and nothing else."""
    empty_cache()
    path = tmp_path / 'top.kenforma'
    path.write_text(
        _assembly_source(RemotePart(url=repo_b.url, path='asm/sub.kenforma',
                                    ref='main')),
        encoding='utf-8',
    )
    return path


@pytest.fixture
def covered_top(tmp_path, repo_b, inner, empty_cache) -> Path:
    """The workaround: the top assembly pins the nested part as well."""
    empty_cache()
    path = tmp_path / 'covered.kenforma'
    path.write_text(
        _assembly_source(
            RemotePart(url=repo_b.url, path='asm/sub.kenforma', ref='main'),
            extra_pin=inner,
        ),
        encoding='utf-8',
    )
    return path


# ── Detection ─────────────────────────────────────────────────────────────────

class TestThePullNoticesNestedPins:

    def test_a_plain_part_has_none(self, tmp_path, repo_a, empty_cache):
        empty_cache()
        path = tmp_path / 'plain.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_a.url,
                                        path='parts/l_bracket.kenforma',
                                        ref='main')),
            encoding='utf-8',
        )
        (result,) = pull_assembly(path, update=True)
        assert result.nested == ()
        assert result.nested_unreadable is None

    def test_a_pulled_assembly_reports_its_own_pin(self, nested_top, repo_a):
        result, *_followed = pull_assembly(nested_top, update=True)
        (pin,) = result.nested
        assert pin.url == repo_a.url
        assert pin.path == 'parts/l_bracket.kenforma'
        assert pin.commit is not None

    def test_the_pulled_file_is_not_executed_to_find_them(
        self, tmp_path, repo_b, inner, empty_cache,
    ):
        """The pins are read statically, and it matters that they are.

        The reason to look inside a pulled file is that it may reference
        parts this machine does not have — which is exactly the file
        that cannot be run. So the survey uses ``parse_pins``, and this
        pulls a file that would take the process down if anything ran
        it.
        """
        repo_b.write(
            'asm/explodes.kenforma',
            _assembly_source(inner, prelude='raise SystemExit(99)\n'),
            message='a sub-assembly nobody can run',
        )
        empty_cache()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url,
                                        path='asm/explodes.kenforma',
                                        ref='main')),
            encoding='utf-8',
        )
        # Recursion is on, so the walk reads this file and then follows
        # what it finds — twice the reason it must not run it.
        results = pull_assembly(path, update=True)
        assert len(results[0].nested) == 1
        assert len(results) == 2

    def test_a_pin_that_cannot_be_read_is_reported_not_raised(
        self, tmp_path, repo_b, empty_cache,
    ):
        # A malformed nested pin is not this pull's failure — the file
        # is still cached and still valid Python — but the reader has to
        # know the tree could not be surveyed.
        repo_b.write(
            'asm/bad.kenforma',
            '# Classification: UNCONTROLLED\n'
            'from kenforma.collab import RemotePart\n'
            "bad = RemotePart(url='file:///x', path='p.kenforma')\n",
            message='a pin with no ref',
        )
        empty_cache()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url, path='asm/bad.kenforma',
                                        ref='main')),
            encoding='utf-8',
        )
        (result,) = pull_assembly(path, update=True)
        assert result.nested == ()
        assert 'ref' in result.nested_unreadable


# ── Coverage ──────────────────────────────────────────────────────────────────

class TestWhichNestedPinsAreSatisfied:
    """"Uncovered" is the exact set that makes a build fail later."""

    def test_a_nested_pin_nothing_pulled_is_uncovered(self, nested_top):
        # `recursive=False` on purpose: with the walk on, this pin is
        # fetched and there is nothing left uncovered, which is the
        # whole reason the walk is the default.
        results = pull_assembly(nested_top, update=True, recursive=False)
        ((owner, pin),) = uncovered_nested_pins(results)
        assert owner.part.path == 'asm/sub.kenforma'
        assert pin.path == 'parts/l_bracket.kenforma'

    def test_a_nested_pin_the_top_also_pins_is_covered(self, covered_top):
        results = pull_assembly(covered_top, update=True, recursive=False)
        assert uncovered_nested_pins(results) == []

    def test_an_unpinned_nested_pin_is_always_uncovered(
        self, tmp_path, repo_a, repo_b, empty_cache,
    ):
        # No commit means nothing to resolve it to, cache or no cache.
        repo_b.write(
            'asm/loose.kenforma',
            _assembly_source(RemotePart(url=repo_a.url,
                                        path='parts/l_bracket.kenforma',
                                        ref='main')),
            message='an unpinned nested pin',
        )
        empty_cache()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url,
                                        path='asm/loose.kenforma',
                                        ref='main')),
            encoding='utf-8',
        )
        results = pull_assembly(path, update=True, recursive=False)
        assert len(uncovered_nested_pins(results)) == 1


# ── The workaround a refusal would have broken ────────────────────────────────

class TestTheWorkaroundStillWorks:
    """The measurement that decided C2.a reports rather than refuses.

    Pinning the nested parts in your own assembly fills the same cache
    the sub-assembly reads, so the tree builds. If a later change makes
    the pull refuse instead, this test is what should stop it.
    """

    def test_pulling_both_makes_the_assembly_build(self, covered_top):
        pull_assembly(covered_top, update=True, recursive=False)
        result = KenformaRunner().run(str(covered_top))
        assert result.errors == [], result.errors
        assert result.exception is None
        assert result.assembly.n_instances == 1

    def test_pulling_only_the_sub_assembly_does_not(self, nested_top):
        # The state C2.a exists to announce, asserted so the announcement
        # stays true. Reachable now only with --no-recursive, which is
        # exactly why that is not the default.
        pull_assembly(nested_top, update=True, recursive=False)
        result = KenformaRunner().run(str(nested_top))
        assert result.errors
        assert 'not in the local cache' in result.errors[0]


# ── The walk (C2.b) ───────────────────────────────────────────────────────────

@pytest.fixture
def three_levels(tmp_path, repo_a, repo_b, inner, empty_cache) -> Path:
    """top → repo C's assembly → repo B's assembly → repo A's part."""
    mid = pull_part(
        RemotePart(url=repo_b.url, path='asm/sub.kenforma', ref='main'),
        update=True,
    ).part
    repo_c = _Upstream(tmp_path / 'repo_c')
    repo_c.write('asm/outer.kenforma', _assembly_source(mid),
                 message='add outer')
    empty_cache()
    path = tmp_path / 'top.kenforma'
    path.write_text(
        _assembly_source(RemotePart(url=repo_c.url, path='asm/outer.kenforma',
                                    ref='main')),
        encoding='utf-8',
    )
    return path


class TestTheRecursiveWalk:

    def test_no_recursive_fetches_one_level(self, three_levels):
        results = pull_assembly(three_levels, update=True, recursive=False)
        assert len(results) == 1
        assert results[0].depth == 0

    def test_the_default_is_to_follow(self, three_levels):
        # Andrew's §5 answer 1, pinned: a caller that says nothing gets
        # the whole tree, because the alternative default was a pull
        # that reports success on a tree that cannot be built.
        results = pull_assembly(three_levels, update=True)
        assert [r.depth for r in results] == [0, 1, 2]

    def test_the_whole_tree_arrives(self, three_levels):
        results = pull_assembly(three_levels, update=True)
        assert [r.depth for r in results] == [0, 1, 2]
        assert [r.part.path for r in results] == [
            'asm/outer.kenforma', 'asm/sub.kenforma',
            'parts/l_bracket.kenforma',
        ]

    def test_and_then_it_builds(self, three_levels):
        # The whole point. With --no-recursive this run reports a
        # missing part two layers down.
        pull_assembly(three_levels, update=True)
        result = KenformaRunner().run(str(three_levels))
        assert result.errors == [], result.errors
        assert result.assembly.n_instances == 1

    def test_nothing_is_left_uncovered(self, three_levels):
        results = pull_assembly(three_levels, update=True)
        assert uncovered_nested_pins(results) == []

    def test_nested_pins_are_never_moved(self, three_levels, repo_a,
                                         tmp_path):
        """``--update`` moves the user's pins. It must not move anyone else's.

        A nested pin names the commit its own assembly was written
        against. Following the ref tip instead would fill the cache with
        a part that assembly does not use — quietly, since nothing would
        report a mismatch until the geometry pin caught it.
        """
        before = pull_assembly(three_levels, update=True)
        inner_commit = before[-1].commit

        repo_a.write('parts/l_bracket.kenforma',
                     PART.replace('depth=3*mm', 'depth=9*mm'),
                     message='move the tip')

        after = pull_assembly(three_levels, update=True)
        assert after[-1].commit == inner_commit
        assert after[-1].updated is False

    def test_a_diamond_is_fetched_once(self, tmp_path, repo_a, inner,
                                       empty_cache):
        # Two sub-assemblies pinning the same part is ordinary, not an
        # error, and should not cost two fetches.
        repo_b = _Upstream(tmp_path / 'repo_diamond')
        repo_b.write('asm/left.kenforma', _assembly_source(inner), message='l')
        repo_b.write('asm/right.kenforma', _assembly_source(inner), message='r')
        left = pull_part(RemotePart(url=repo_b.url, path='asm/left.kenforma',
                                    ref='main'), update=True).part
        right = pull_part(RemotePart(url=repo_b.url, path='asm/right.kenforma',
                                     ref='main'), update=True).part
        empty_cache()
        path = tmp_path / 'diamond.kenforma'
        path.write_text(_assembly_source(left, extra_pin=right),
                        encoding='utf-8')

        results = pull_assembly(path, update=True)
        bracket = [r for r in results
                   if r.part.path == 'parts/l_bracket.kenforma']
        assert len(bracket) == 1


class TestTheGuards:
    """The cycle guard, and why its real-world case cannot be built.

    **A cycle through pinned commits is impossible.** For A@x to pin
    B@y and B@y to pin A@x, each commit's content would have to contain
    the other's hash, and a hash covers the content that names it. So
    the guard is driven directly rather than through git: it is
    insurance against a future that follows refs rather than commits,
    and a test that fabricated a cycle out of real repositories would
    be testing something that cannot happen.
    """

    def _fake_result(self, pin, nested=()):
        return PullResult(
            part=pin, commit=pin.commit or 'a' * 40, file_hash='sha256:' + 'b' * 64,
            classification='UNCONTROLLED', cached_path=Path('/nowhere'),
            fetched=False, updated=False, nested=tuple(nested),
        )

    def test_a_cycle_is_named_in_full(self, inner):
        from kenforma.runner import Classification

        owner = self._fake_result(inner, nested=[inner])
        with pytest.raises(TransitivePullError) as excinfo:
            _pull_nested(owner, timeout=5, seen={}, chain=[inner],
                         into_enum=Classification.UNCONTROLLED)
        message = str(excinfo.value)
        assert 'cycle' in message
        assert inner.path in message
        assert 'exist before the one it names' in message

    def test_the_depth_limit_is_a_number_somebody_chose(self):
        assert MAX_PULL_DEPTH == 8

    def test_a_tree_deeper_than_the_limit_is_refused(self, inner, tmp_path):
        from kenforma.runner import Classification

        # A chain already at the limit, so one more hop is over it.
        chain = [
            RemotePart(url=f'file:///r{i}', path=f'p{i}.kenforma',
                       ref='main', commit=str(i % 10) * 40)
            for i in range(MAX_PULL_DEPTH + 1)
        ]
        owner = self._fake_result(chain[-1], nested=[inner])
        with pytest.raises(TransitivePullError, match='deeper than 8'):
            _pull_nested(owner, timeout=5, seen={}, chain=chain,
                         into_enum=Classification.UNCONTROLLED)


class TestTheBoundaryHoldsThroughTheWalk:
    """C1.d's rule, applied at every edge the walk crosses.

    The design's §2.2: each edge is checked against the classification
    of the file that *declares* it, which gives the most restrictive
    level along a path. Here that is asserted at pull time, where before
    C2.b it only ever fired at load time.
    """

    @pytest.fixture
    def controlled_inner(self, tmp_path, monkeypatch) -> RemotePart:
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        repo = _Upstream(tmp_path / 'repo_itar')
        repo.write(
            'parts/nozzle.kenforma',
            PART.replace('# Classification: UNCONTROLLED',
                         '# Classification: ITAR CONTROLLED'),
            message='add nozzle',
        )
        return pull_part(
            RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                       ref='main'),
            update=True,
        ).part

    def test_an_uncontrolled_middle_may_not_pull_a_controlled_part(
        self, tmp_path, controlled_inner, empty_cache,
    ):
        # The middle declares UNCONTROLLED and pins an ITAR part. The
        # edge below it is checked against the middle, which is what
        # stops a permissive layer laundering a controlled part.
        repo_b = _Upstream(tmp_path / 'repo_mid')
        repo_b.write('asm/sub.kenforma', _assembly_source(controlled_inner),
                     message='add sub')
        empty_cache()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url,
                                        path='asm/sub.kenforma', ref='main')),
            encoding='utf-8',
        )
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(path, update=True)

    def test_with_no_recursive_the_load_time_check_is_what_refuses(
        self, tmp_path, controlled_inner, empty_cache,
    ):
        """The layer below, and why the pull-time check is not the only one.

        With ``--no-recursive`` nothing nested is fetched, so nothing is
        refused at pull time — and if the operator already holds that
        controlled part in their own vault, the tree even reads as
        *covered*, because the part really is on this disk. What stops
        it being used is ``Assembly.insert``, which re-runs the same
        rule against the bytes in the cache however they got there.
        That is the gate C1.d called load-bearing, and C2.b does not
        replace it.
        """
        repo_b = _Upstream(tmp_path / 'repo_mid2')
        repo_b.write('asm/sub.kenforma', _assembly_source(controlled_inner),
                     message='add sub')
        empty_cache()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url,
                                        path='asm/sub.kenforma', ref='main')),
            encoding='utf-8',
        )
        results = pull_assembly(path, update=True, recursive=False)
        assert uncovered_nested_pins(results) == []

        result = KenformaRunner().run(str(path))
        assert result.errors
        assert 'Refusing to bring' in result.errors[0]


class TestTheSurveyAdmitsWhereItStopped:
    """``--status`` and a pull must agree about the depth limit.

    The survey stops descending at ``depth >= MAX_PULL_DEPTH``; the pull
    raises when a child lands at ``depth > MAX_PULL_DEPTH``. Those cover
    the same tree, one hop apart, so both end in the same place — but
    the pull says *"this pin graph is deeper than N levels"* and the
    survey used to return its rows and say nothing.

    That is the bad direction for a preview to be wrong in. ``--status``
    exists to answer "what would a pull do" offline; a clean tree for a
    graph the pull then refuses is a wrong answer that looks like a
    right one, and the deepest row already holding pins is exactly where
    a reader would stop looking.

    ``MAX_PULL_DEPTH`` is monkeypatched rather than built to: ten
    chained repositories would test the same branch as three, and much
    more slowly. The shipped value has its own test above.
    """

    @pytest.fixture
    def at_the_limit(self, three_levels, monkeypatch):
        """A cached three-level tree with the limit lowered to 1."""
        from kenforma.collab import _pull as pull_mod

        pull_assembly(three_levels, update=True)      # fill the cache
        monkeypatch.setattr(pull_mod, 'MAX_PULL_DEPTH', 1)
        return three_levels

    def test_the_survey_stops_and_says_so(self, at_the_limit):
        rows = status_assembly(at_the_limit)
        assert [r['depth'] for r in rows] == [0, 1]
        assert rows[-1]['depth_stopped'] is True
        assert rows[-1]['nested'] == 1      # the pins it did not walk
        assert rows[0]['depth_stopped'] is False

    def test_and_the_pull_of_that_same_tree_refuses(self, at_the_limit):
        """The property, asserted as one thing rather than two.

        Without this, the test above only pins the survey's behaviour;
        what makes it *correct* is that the pull it previews disagrees.
        """
        rows = status_assembly(at_the_limit)
        with pytest.raises(TransitivePullError, match='deeper than 1'):
            pull_assembly(at_the_limit)
        assert any(r['depth_stopped'] for r in rows)

    def test_no_recursive_is_not_a_depth_stop(self, at_the_limit):
        """Every row holds unwalked pins then, and the user asked for
        that. Flagging it would make the flag look like a fault."""
        rows = status_assembly(at_the_limit, recursive=False)
        assert len(rows) == 1
        assert rows[0]['depth_stopped'] is False

    def test_a_leaf_at_the_limit_is_not_a_stop(self, three_levels,
                                               monkeypatch):
        """Reaching the limit is not the problem; having somewhere left
        to go is."""
        from kenforma.collab import _pull as pull_mod

        pull_assembly(three_levels, update=True)
        monkeypatch.setattr(pull_mod, 'MAX_PULL_DEPTH', 2)
        rows = status_assembly(three_levels)
        assert [r['depth'] for r in rows] == [0, 1, 2]
        assert rows[-1]['nested'] == 0
        assert all(r['depth_stopped'] is False for r in rows)
        # And the pull agrees: nothing is deeper than the limit.
        pull_assembly(three_levels)


# ── What a user sees (C2.c) ───────────────────────────────────────────────────

class TestStatusSurveysTheTree:
    """``--status`` answers "what does this depend on" offline.

    Everything here reads the cache and nothing else: no network, no
    execution. A branch ends where the cache does, because there is
    nothing on this disk to read past that point — which is itself the
    answer to "what would a pull have to fetch".
    """

    def test_every_row_says_how_many_pins_it_holds(self, nested_top):
        pull_assembly(nested_top, update=True)
        (row, _nested) = status_assembly(nested_top)
        assert row['nested'] == 1
        assert row['depth'] == 0
        assert row['line'] is not None

    def test_no_recursive_stops_at_one_level(self, three_levels):
        pull_assembly(three_levels, update=True)
        rows = status_assembly(three_levels, recursive=False)
        assert len(rows) == 1

    def test_the_cached_tree_is_reported(self, three_levels):
        pull_assembly(three_levels, update=True)
        rows = status_assembly(three_levels)
        assert [r['depth'] for r in rows] == [0, 1, 2]
        assert [r['part'].path for r in rows] == [
            'asm/outer.kenforma', 'asm/sub.kenforma',
            'parts/l_bracket.kenforma',
        ]
        assert all(r['cached'] is not None for r in rows)

    def test_a_row_that_was_fully_walked_says_so(self, three_levels):
        pull_assembly(three_levels, update=True)
        rows = status_assembly(three_levels)
        assert [r['depth_stopped'] for r in rows] == [False, False, False]

    def test_a_nested_row_is_not_a_line_in_this_file(self, three_levels):
        pull_assembly(three_levels, update=True)
        rows = status_assembly(three_levels)
        assert rows[0]['line'] is not None
        assert all(r['line'] is None for r in rows[1:])

    def test_a_branch_ends_where_the_cache_does(self, three_levels):
        # Only the top level was fetched, so the survey can see one pin
        # inside it and no further. That is the honest answer, and it is
        # also what a pull would have to go and get.
        pull_assembly(three_levels, update=True, recursive=False)
        rows = status_assembly(three_levels)
        assert len(rows) == 2
        assert rows[1]['cached'] is None
        assert rows[1]['nested'] == 0

    def test_it_survives_a_cache_with_nothing_in_it(self, nested_top):
        # No pull at all: one row, uncached, and no exception. `--status`
        # is the command you run when you do not know what state you are
        # in, so it must work in the worst one.
        rows = status_assembly(nested_top)
        assert len(rows) == 1
        assert rows[0]['cached'] is None

    def test_a_diamond_is_surveyed_once(self, tmp_path, repo_a, inner,
                                        empty_cache):
        repo = _Upstream(tmp_path / 'repo_diamond')
        repo.write('asm/left.kenforma', _assembly_source(inner), message='l')
        repo.write('asm/right.kenforma', _assembly_source(inner), message='r')
        left = pull_part(RemotePart(url=repo.url, path='asm/left.kenforma',
                                    ref='main'), update=True).part
        right = pull_part(RemotePart(url=repo.url, path='asm/right.kenforma',
                                     ref='main'), update=True).part
        empty_cache()
        path = tmp_path / 'diamond.kenforma'
        path.write_text(_assembly_source(left, extra_pin=right),
                        encoding='utf-8')
        pull_assembly(path, update=True)

        rows = status_assembly(path)
        bracket = [r for r in rows
                   if r['part'].path == 'parts/l_bracket.kenforma']
        assert len(bracket) == 1


# ── The CLI ───────────────────────────────────────────────────────────────────

class TestTheExitCodeTellsTheTruth:

    def _args(self, path, *, no_recursive: bool = False, **kw):
        return SimpleNamespace(
            assembly_path=str(path), update=True, status=False,
            record_geometry=False, rerecord=False,
            no_recursive=no_recursive, purge_controlled=False,
            timeout=_git.DEFAULT_TIMEOUT, **kw,
        )

    def test_a_plain_pull_is_unchanged(self, tmp_path, repo_a, empty_cache,
                                       capsys):
        empty_cache()
        path = tmp_path / 'plain.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_a.url,
                                        path='parts/l_bracket.kenforma',
                                        ref='main')),
            encoding='utf-8',
        )
        assert run_pull_subcommand(self._args(path)) == 0
        captured = capsys.readouterr()
        assert '1 part(s) pulled' in captured.out
        assert captured.err == ''

    def test_an_unbuildable_tree_exits_one(self, nested_top, capsys):
        # It used to print "1 part(s) pulled" and exit 0. Reachable only
        # with --no-recursive now, which is the point of the default.
        code = run_pull_subcommand(self._args(nested_top,
                                              no_recursive=True))
        captured = capsys.readouterr()
        assert code == 1
        assert 'pins 1 part(s) of its own' in captured.err
        assert 'parts/l_bracket.kenforma' in captured.err

    def test_the_message_names_a_fix_that_works(self, nested_top, capsys):
        # The run-time error this replaces names `kenforma pull`, which
        # is the command that produced the state. This one names the
        # flag that resolves the tree, and the older workaround beside
        # it — both of which have a test above proving they work.
        run_pull_subcommand(self._args(nested_top, no_recursive=True))
        err = capsys.readouterr().err
        assert 'this run was asked not to' in err
        assert 'those parts in your own assembly' in err
        assert 'classification of the' in err

    def test_the_parts_are_still_cached(self, nested_top):
        # Reporting, not refusing: the sub-assembly is on disk either way,
        # which is what keeps the workaround reachable.
        run_pull_subcommand(self._args(nested_top, no_recursive=True))
        results = pull_assembly(nested_top, update=False, recursive=False)
        assert results[0].cached_path.is_file()

    def test_a_covered_tree_exits_zero_and_says_so(self, covered_top, capsys):
        code = run_pull_subcommand(self._args(covered_top,
                                              no_recursive=True))
        captured = capsys.readouterr()
        assert code == 0
        assert 'all are already in the cache' in captured.out
        assert captured.err == ''

    def test_an_unreadable_nested_pin_exits_one(self, tmp_path, repo_b,
                                                empty_cache, capsys):
        repo_b.write(
            'asm/bad.kenforma',
            '# Classification: UNCONTROLLED\n'
            'from kenforma.collab import RemotePart\n'
            "bad = RemotePart(url='file:///x', path='p.kenforma')\n",
            message='a pin with no ref',
        )
        empty_cache()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url, path='asm/bad.kenforma',
                                        ref='main')),
            encoding='utf-8',
        )
        assert run_pull_subcommand(
            self._args(path, no_recursive=True)) == 1
        assert 'could not be surveyed' in capsys.readouterr().err

    def test_a_recursive_pull_names_the_repositories_it_reached(
        self, three_levels, capsys,
    ):
        # A count is not actionable and a URL is. The list prints
        # whether or not anything went wrong, because reaching a
        # repository the file does not name is the fact, not the fault.
        assert run_pull_subcommand(self._args(three_levels)) == 0
        out = capsys.readouterr().out
        assert 'does not name:' in out
        assert out.count('file://') >= 5      # three rows plus two URLs

    def test_a_plain_pull_names_no_extra_repositories(self, nested_top,
                                                      capsys):
        run_pull_subcommand(self._args(nested_top, no_recursive=True))
        assert 'does not name:' not in capsys.readouterr().out

    def test_status_says_where_it_stopped_and_exits_one(
        self, three_levels, capsys, monkeypatch,
    ):
        """A survey that could not answer must not exit 0.

        `_report_nested` already set this convention for the pull —
        "exit 0 only when the tree can actually be built" — and a
        `--status` that prints a truncated tree and exits 0 is the same
        mistake in the verb whose whole job is to preview.
        """
        from kenforma.collab import _pull as pull_mod

        run_pull_subcommand(self._args(three_levels))
        capsys.readouterr()
        monkeypatch.setattr(pull_mod, 'MAX_PULL_DEPTH', 1)

        args = self._args(three_levels)
        args.status, args.update = True, False
        assert run_pull_subcommand(args) == 1
        captured = capsys.readouterr()
        assert 'NOT SURVEYED past here' in captured.err
        # The pull's own sentence, so the two verbs describe one limit.
        assert 'deeper than 1 levels' in captured.err
        assert 'a pull of this tree would refuse' in captured.err
        # The rows it did survey still print.
        assert 'asm/outer.kenforma' in captured.out

    def test_status_on_a_tree_within_the_limit_is_unchanged(
        self, three_levels, capsys,
    ):
        run_pull_subcommand(self._args(three_levels))
        capsys.readouterr()
        args = self._args(three_levels)
        args.status, args.update = True, False
        assert run_pull_subcommand(args) == 0
        assert 'NOT SURVEYED' not in capsys.readouterr().err

    def test_status_prints_the_tree(self, three_levels, capsys):
        run_pull_subcommand(self._args(three_levels))
        capsys.readouterr()

        args = self._args(three_levels)
        args.status, args.update = True, False
        assert run_pull_subcommand(args) == 0
        out = capsys.readouterr().out
        assert '← pinned inside' in out
        assert "pins 1 part(s) of its own" in out
        assert 'parts/l_bracket.kenforma' in out

    def test_status_with_no_recursive_stays_one_level(self, three_levels,
                                                      capsys):
        run_pull_subcommand(self._args(three_levels))
        capsys.readouterr()

        args = self._args(three_levels, no_recursive=True)
        args.status, args.update = True, False
        run_pull_subcommand(args)
        out = capsys.readouterr().out
        assert '← pinned inside' not in out
        # It still says there is more down there, which is what makes
        # the flag worth reaching for.
        assert "pins 1 part(s) of its own" in out


# ── C2.d: the boundary where the walk makes it interesting ────────────────────

ITAR = 'ITAR CONTROLLED'

NOZZLE = PART.replace('# Classification: UNCONTROLLED',
                      f'# Classification: {ITAR}').replace(
                          "name='l_bracket'", "name='nozzle'")


class TestTheBoundaryAcrossAWholeTree:
    """The cases §4 named for C2.d, and the one the walk itself created.

    A diamond is *fetched* once — that is `seen` doing its job — but the
    boundary is a property of the **edge**, not of the part. So the
    second path to the same controlled part is checked again rather than
    inheriting the verdict of whoever reached it first. Had `seen` been
    a plain set, the second edge would have been skipped in silence,
    which is the hole this class exists to keep shut.
    """

    @pytest.fixture
    def vault(self, tmp_path, monkeypatch) -> Path:
        """A configured controlled cache, and a way to empty everything."""
        root = tmp_path / 'controlled'
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(root))
        return root

    @pytest.fixture
    def wipe(self, tmp_path, vault):
        def _wipe():
            shutil.rmtree(tmp_path / 'cache', ignore_errors=True)
            shutil.rmtree(vault, ignore_errors=True)
        return _wipe

    @pytest.fixture
    def nozzle(self, tmp_path, vault) -> RemotePart:
        repo = _Upstream(tmp_path / 'repo_nozzle')
        repo.write('parts/nozzle.kenforma', NOZZLE, message='add nozzle')
        return pull_part(
            RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                       ref='main'),
            update=True,
        ).part

    def _middle(self, tmp_path, name, pin, classification) -> RemotePart:
        """A sub-assembly in its own repository, pinning ``pin``."""
        repo = _Upstream(tmp_path / f'repo_{name}')
        repo.write(f'asm/{name}.kenforma',
                   _assembly_source(pin, classification=classification),
                   message=f'add {name}')
        return pull_part(
            RemotePart(url=repo.url, path=f'asm/{name}.kenforma', ref='main'),
            update=True,
        ).part

    # ── the diamond ──────────────────────────────────────────────────────

    def _diamond(self, tmp_path, nozzle, wipe, *, first, second):
        controlled = self._middle(tmp_path, 'strict', nozzle, ITAR)
        permissive = self._middle(tmp_path, 'loose', nozzle, 'UNCONTROLLED')
        order = {'strict': controlled, 'loose': permissive}
        wipe()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(order[first], extra_pin=order[second],
                             classification=ITAR),
            encoding='utf-8',
        )
        return path

    def test_the_permissive_arm_is_refused_even_when_it_is_second(
        self, tmp_path, nozzle, wipe,
    ):
        """The case `seen` as a set would have let through.

        The controlled arm is walked first, so the nozzle is already
        fetched and already seen by the time the permissive arm reaches
        it. Skipping the second edge as "done" would let an
        UNCONTROLLED assembly hold an ITAR part on the strength of an
        entirely different assembly's clearance.
        """
        path = self._diamond(tmp_path, nozzle, wipe,
                             first='strict', second='loose')
        with pytest.raises(ClassificationBoundaryError) as excinfo:
            pull_assembly(path, update=True)
        assert 'nozzle' in str(excinfo.value)

    def test_it_is_refused_when_it_is_first_too(self, tmp_path, nozzle, wipe):
        # The uninteresting order, asserted so the interesting one is
        # not the only thing holding the rule up.
        path = self._diamond(tmp_path, nozzle, wipe,
                             first='loose', second='strict')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(path, update=True)

    def test_a_controlled_diamond_with_two_cleared_arms_is_fetched_once(
        self, tmp_path, nozzle, wipe,
    ):
        # Both arms declare ITAR, so both edges are allowed — and the
        # part is still fetched once. Checking twice is not fetching
        # twice.
        left = self._middle(tmp_path, 'left', nozzle, ITAR)
        right = self._middle(tmp_path, 'right', nozzle, ITAR)
        wipe()
        path = tmp_path / 'top.kenforma'
        path.write_text(
            _assembly_source(left, extra_pin=right, classification=ITAR),
            encoding='utf-8',
        )
        results = pull_assembly(path, update=True)
        nozzles = [r for r in results if r.part.path == 'parts/nozzle.kenforma']
        assert len(nozzles) == 1
        assert nozzles[0].classification == ITAR

    # ── depth ────────────────────────────────────────────────────────────

    def _chain(self, tmp_path, nozzle, wipe, *, last):
        """top → outer → mid → deep → nozzle, the nozzle at depth 3.

        ``last`` is what the file immediately above the nozzle declares
        — the only link that decides whether the deepest edge is
        allowed.
        """
        deep = self._middle(tmp_path, 'deep', nozzle, last)
        mid = self._middle(tmp_path, 'mid', deep, ITAR)
        outer = self._middle(tmp_path, 'outer', mid, ITAR)
        wipe()
        path = tmp_path / 'top.kenforma'
        path.write_text(_assembly_source(outer, classification=ITAR),
                        encoding='utf-8')
        return path

    def test_a_controlled_part_arrives_at_depth_three(self, tmp_path, nozzle,
                                                      wipe, vault):
        path = self._chain(tmp_path, nozzle, wipe, last=ITAR)
        results = pull_assembly(path, update=True)
        assert [r.depth for r in results] == [0, 1, 2, 3]
        deepest = results[-1]
        assert deepest.part.path == 'parts/nozzle.kenforma'
        assert deepest.classification == ITAR
        # And it landed in the vault, not the ordinary cache — the write
        # root follows the part, however deep the walk went to find it.
        assert vault in deepest.cached_path.parents

    def test_one_permissive_link_at_depth_three_refuses_the_edge_below_it(
        self, tmp_path, nozzle, wipe,
    ):
        # Everything above allows it; the last file does not. The most
        # restrictive level along the path wins, and it wins at the edge
        # rather than by anybody tracking a path minimum.
        path = self._chain(tmp_path, nozzle, wipe, last='UNCONTROLLED')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(path, update=True)

    def _cli(self, path, **kw):
        return SimpleNamespace(
            assembly_path=str(path), update=True, status=False,
            record_geometry=False, rerecord=False, no_recursive=False,
            purge_controlled=False, timeout=_git.DEFAULT_TIMEOUT, **kw,
        )

    def test_the_report_says_a_repository_became_controlled(
        self, tmp_path, nozzle, wipe, capsys,
    ):
        """Andrew's §5 answer 4, as a line the user actually reads.

        Pulling one assembly can mark a repository the user never named
        as controlled, through the per-URL escalation ``pull_part``
        already does — wanted, and surprising. So the repositories a
        recursive pull reached are not only listed: the ones this
        machine now treats as controlled say so on their own line.
        """
        mid = self._middle(tmp_path, 'mid', nozzle, ITAR)
        wipe()
        path = tmp_path / 'top.kenforma'
        path.write_text(_assembly_source(mid, classification=ITAR),
                        encoding='utf-8')

        assert run_pull_subcommand(self._cli(path)) == 0
        out = capsys.readouterr().out
        assert 'does not name:' in out
        assert 'treats the whole repository as controlled' in out
        assert ITAR in out

    def test_an_uncontrolled_repository_is_listed_without_the_note(
        self, tmp_path, repo_b, empty_cache, capsys,
    ):
        # The other half: the note means something only if it is absent
        # when nothing was escalated.
        empty_cache()
        path = tmp_path / 'plain_top.kenforma'
        path.write_text(
            _assembly_source(RemotePart(url=repo_b.url,
                                        path='asm/sub.kenforma', ref='main')),
            encoding='utf-8',
        )
        assert run_pull_subcommand(self._cli(path)) == 0
        out = capsys.readouterr().out
        assert 'does not name:' in out
        assert 'treats the whole repository as controlled' not in out

    def test_the_refusal_leaves_the_controlled_part_unfetched(
        self, tmp_path, nozzle, wipe, vault,
    ):
        # C1.d's ordering, still true three levels down: a part the
        # boundary refuses is not written to this disk at all.
        path = self._chain(tmp_path, nozzle, wipe, last='UNCONTROLLED')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(path, update=True)
        assert not list(vault.rglob('nozzle.kenforma'))


# ── The default Andrew chose ──────────────────────────────────────────────────

class TestRecursiveIsTheDefault:
    """§5 answer 1, 2026-09-09, pinned at both levels.

    The alternative default was a pull that reports success on a tree
    that cannot be built. Fetching from a repository the assembly does
    not name is a real cost, and the answer to it is that the pull says
    which repositories those were — not that it quietly leaves the tree
    broken.
    """

    def _args(self, path, *, no_recursive: bool = False):
        return SimpleNamespace(
            assembly_path=str(path), update=True, status=False,
            record_geometry=False, rerecord=False,
            no_recursive=no_recursive, purge_controlled=False,
            timeout=_git.DEFAULT_TIMEOUT,
        )

    def test_the_cli_follows_without_being_asked(self, three_levels, capsys):
        assert run_pull_subcommand(self._args(three_levels)) == 0
        assert '3 part(s) pulled' in capsys.readouterr().out

    def test_no_recursive_is_the_way_out(self, three_levels, capsys):
        assert run_pull_subcommand(
            self._args(three_levels, no_recursive=True)) == 1
        assert '1 part(s) pulled' in capsys.readouterr().out

    def test_the_library_default_matches_the_cli(self):
        import inspect

        from kenforma.collab import pull_assembly, status_assembly

        for fn in (pull_assembly, status_assembly):
            assert inspect.signature(fn).parameters[
                'recursive'].default is True, fn.__name__

    def test_the_flag_narrows_status_too(self, three_levels):
        # One flag, one meaning, both verbs: a user who gets a whole
        # tree fetched should be able to see the same tree described,
        # and narrow both with the same word.
        pull_assembly(three_levels, update=True)
        assert len(status_assembly(three_levels)) == 3
        assert len(status_assembly(three_levels, recursive=False)) == 1
