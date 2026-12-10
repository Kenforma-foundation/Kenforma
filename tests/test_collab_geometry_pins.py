"""
tests/test_collab_geometry_pins.py
===================================
The C1 field that shipped empty: ``RemotePart.geometry_hash``.

The pin format has carried it since C1.a and **nothing has ever
computed one**, so ``Assembly._verify_geometry_pin`` — the load-time
check added in round nine — has been inert on every pin the project has
written. A check that cannot fail is not a check.

Two halves, and both were missing:

  1. **A producer.** ``kenforma pull --record-geometry`` builds each
     pinned part out of the cache and writes its hash back into the
     file, and ``--rerecord`` replaces one when the part has changed
     shape on purpose. It is the one pull path that executes, because
     the hash is of the *evaluated* part and no parse can know it. That
     is no new exposure — it is the same code ``kenforma run`` on the
     assembly executes — and it records nothing for a part that did not
     build.

  2. **Tests for the consumer.** The round-nine check had none: a grep
     for ``geometry_hash`` across ``tests/`` found nothing in any
     collab file. So the refusal, the silence on an unpinned part, and
     the "this is not a reformat" wording are all asserted here for the
     first time.

Everything is pure Python over throwaway ``file://`` git repositories in
``tmp_path``, the pattern ``tests/test_collab_pull.py`` established.

Run with:
    pytest tests/test_collab_geometry_pins.py -v
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.collab import _git
from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    CollabError,
    PinVerificationError,
    RemotePart,
    observed_geometry_hashes,
    pull_part,
    record_geometry_pins,
    run_pull_subcommand,
    status_assembly,
)
from kenforma.collab._pins import WRITABLE_FIELDS, parse_pins, rewrite_pins
from kenforma.geometry import part_geometry_hash
from kenforma.runner import KenformaRunner


BRACKET = (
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

#: The same part, three millimetres taller. Same source *shape*, a
#: different evaluated solid — which is exactly what a geometry pin is
#: for and what a file hash cannot see once the commit moves.
TALLER = BRACKET.replace("depth=3*mm", "depth=6*mm")


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """A cache and a home inside tmp_path, and CI explicitly cleared."""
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


@pytest.fixture
def upstream(tmp_path) -> _Upstream:
    repo = _Upstream(tmp_path / 'upstream')
    repo.write('parts/l_bracket.kenforma', BRACKET, message='add l_bracket')
    return repo


@pytest.fixture
def pulled(upstream) -> RemotePart:
    """An uncontrolled pin, already in the local cache."""
    pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                     ref='main')
    return pull_part(pin, update=True).part


def _assembly_source(pin: RemotePart, *, geometry_hash=None) -> str:
    """An assembly file that inserts one pinned part."""
    extra = (f",\n        geometry_hash={geometry_hash!r}"
             if geometry_hash else '')
    return (
        '# Classification: UNCONTROLLED\n'
        'from kenforma.assembly import Assembly\n'
        'from kenforma.collab import RemotePart\n'
        'from kenforma.units import UnitSystem\n'
        "assembly = Assembly(name='rig', units=UnitSystem('mm', 'degree'))\n"
        'bracket = assembly.insert(\n'
        '    RemotePart(\n'
        f'        url={pin.url!r},\n'
        f'        path={pin.path!r},\n'
        f'        ref={pin.ref!r},\n'
        f'        commit={pin.commit!r},\n'
        f'        file_hash={pin.file_hash!r}{extra},\n'
        '    ),\n'
        "    name='bracket',\n"
        ')\n'
        'bracket.fixed()\n'
    )


@pytest.fixture
def rig(tmp_path, pulled) -> Path:
    """An assembly file with one pin and no geometry hash."""
    path = tmp_path / 'rig.kenforma'
    path.write_text(_assembly_source(pulled), encoding='utf-8')
    return path


def _expected_hash(pulled: RemotePart) -> str:
    from kenforma.collab import resolve_cached_part

    result = KenformaRunner().run(str(resolve_cached_part(pulled)))
    assert result.errors == [], result.errors
    return part_geometry_hash(result.part)


# ── The producer ──────────────────────────────────────────────────────────────

class TestRecordingWhatTheRunBuilt:

    def test_the_pin_starts_with_no_geometry(self, rig):
        (pin,) = [r.part for r in parse_pins(rig.read_text(encoding='utf-8'))]
        assert pin.geometry_hash is None

    def test_it_writes_the_hash_the_part_actually_has(self, rig, pulled):
        rows = record_geometry_pins(rig)
        assert [r.action for r in rows] == ['recorded']

        (pin,) = [r.part for r in parse_pins(rig.read_text(encoding='utf-8'))]
        assert pin.geometry_hash == _expected_hash(pulled)
        assert pin.geometry_hash.startswith('sha256:')

    def test_the_recorded_file_still_runs(self, rig):
        # The point of recording: the next load checks it, and passes.
        record_geometry_pins(rig)
        result = KenformaRunner().run(str(rig))
        assert result.errors == [], result.errors
        assert result.exception is None

    def test_it_leaves_everything_else_in_the_file_alone(self, rig):
        before = rig.read_text(encoding='utf-8')
        record_geometry_pins(rig)
        after = rig.read_text(encoding='utf-8')
        assert after != before
        # One added keyword, nothing else moved.
        assert len(after.splitlines()) == len(before.splitlines()) + 1
        for line in before.splitlines():
            if 'geometry_hash' not in line:
                assert line.rstrip(',') in after

    def test_recording_twice_changes_nothing(self, rig):
        record_geometry_pins(rig)
        once = rig.read_text(encoding='utf-8')
        rows = record_geometry_pins(rig)
        assert [r.action for r in rows] == ['already recorded']
        assert rig.read_text(encoding='utf-8') == once

    def test_a_dry_run_writes_nothing(self, rig):
        before = rig.read_text(encoding='utf-8')
        rows = record_geometry_pins(rig, write=False)
        assert [r.action for r in rows] == ['recorded']
        assert rig.read_text(encoding='utf-8') == before

    def test_a_file_with_no_pins_records_nothing(self, tmp_path):
        path = tmp_path / 'plain.kenforma'
        path.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.units import UnitSystem\n'
            "assembly = Assembly(name='plain', units=UnitSystem('mm', 'degree'))\n",
            encoding='utf-8',
        )
        assert record_geometry_pins(path) == []


class TestWhatCannotBeHashed:
    """A hash from a build that did not finish is worse than no hash.

    The rule did not change; where it applies did. Recording used to
    build the whole assembly, so *anything* wrong with the assembly
    stopped every pin being recorded. Each part is now built on its own,
    so only the part that failed goes unrecorded — and the assembly
    around it can be as broken as it likes.
    """

    def test_a_broken_assembly_no_longer_blocks_recording(self, rig):
        # Deliberately reversed. It is the pinned parts that are hashed,
        # and this file's own code is not one of them.
        rig.write_text(
            rig.read_text(encoding='utf-8') + 'raise ValueError("boom")\n',
            encoding='utf-8',
        )
        rows = record_geometry_pins(rig)
        assert [r.action for r in rows] == ['recorded']

    def test_a_part_file_has_no_pins(self, tmp_path):
        path = tmp_path / 'just_a_part.kenforma'
        path.write_text(BRACKET, encoding='utf-8')
        assert record_geometry_pins(path) == []

    def test_an_uncached_pin_is_reported_not_recorded(self, tmp_path, rig):
        rig.write_text(
            rig.read_text(encoding='utf-8').replace(
                'bracket.fixed()',
                'missing = RemotePart(\n'
                "    url='file:///nowhere', path='parts/x.kenforma',\n"
                "    ref='main', commit='" + 'a' * 40 + "',\n"
                ')\n'
                'bracket.fixed()',
            ),
            encoding='utf-8',
        )
        rows = record_geometry_pins(rig)
        actions = [r.action for r in rows]
        assert actions == ['recorded', 'unreadable']
        assert 'kenforma pull' in rows[1].problem
        assert rows[1].ok is False

    def test_a_part_that_does_not_build_is_reported(self, tmp_path, upstream):
        upstream.write('parts/broken.kenforma',
                       BRACKET + 'raise ValueError("boom")\n',
                       message='add a broken part')
        broken = pull_part(
            RemotePart(url=upstream.url, path='parts/broken.kenforma',
                       ref='main'),
            update=True,
        ).part
        path = tmp_path / 'broken_rig.kenforma'
        path.write_text(_assembly_source(broken), encoding='utf-8')

        before = path.read_text(encoding='utf-8')
        (row,) = record_geometry_pins(path)
        assert row.action == 'unreadable'
        assert 'did not build' in row.problem
        assert path.read_text(encoding='utf-8') == before


class TestObservedHashes:

    def test_it_reports_the_pin_it_built(self, rig, pulled):
        observed = observed_geometry_hashes(rig)
        assert list(observed.values()) == [_expected_hash(pulled)]
        (key,) = observed
        assert key == (pulled.url, pulled.path, pulled.ref, pulled.commit)

    def test_the_commit_is_part_of_the_key(self, rig, pulled, upstream):
        # Two pins on the same path at different commits are two
        # different parts; recording one's hash against the other would
        # be worse than recording nothing.
        upstream.write('parts/l_bracket.kenforma', TALLER, message='taller')
        moved = pull_part(
            RemotePart(url=pulled.url, path=pulled.path, ref='main'),
            update=True,
        ).part
        assert moved.commit != pulled.commit

        observed = observed_geometry_hashes(rig)
        assert (moved.url, moved.path, moved.ref,
                moved.commit) not in observed


# ── The consumer, which had no tests at all ───────────────────────────────────

class TestTheLoadTimeCheck:
    """``Assembly._verify_geometry_pin``, asserted for the first time.

    Shipped in round nine and never exercised: nothing produced a
    ``geometry_hash``, so every pin took the "no hash recorded" branch
    and the refusal below had never run outside its author's head.
    """

    def test_a_matching_hash_loads(self, tmp_path, pulled):
        path = tmp_path / 'ok.kenforma'
        path.write_text(
            _assembly_source(pulled, geometry_hash=_expected_hash(pulled)),
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors

    def test_a_wrong_hash_refuses(self, tmp_path, pulled):
        path = tmp_path / 'wrong.kenforma'
        path.write_text(
            _assembly_source(pulled, geometry_hash='sha256:' + '0' * 64),
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path))
        assert result.exception is not None
        assert 'does not match its pin' in result.exception

    def test_the_refusal_says_it_is_not_a_reformat(self, tmp_path, pulled):
        # The message's job: the source hash matched, so the user must
        # not go looking for a whitespace change.
        from kenforma.assembly import Assembly
        from kenforma.units import UnitSystem

        asm = Assembly(name='rig', units=UnitSystem('mm', 'degree'),
                       base_path=tmp_path)
        wrong = RemotePart(
            url=pulled.url, path=pulled.path, ref=pulled.ref,
            commit=pulled.commit, file_hash=pulled.file_hash,
            geometry_hash='sha256:' + '1' * 64,
        )
        with pytest.raises(PinVerificationError) as excinfo:
            asm.insert(wrong, name='bracket')
        message = str(excinfo.value)
        assert 'not a reformat' in message
        assert 'sha256:' + '1' * 64 in message      # what was pinned
        assert _expected_hash(pulled) in message    # what was found

    def test_an_unpinned_geometry_is_silent(self, rig):
        # Every pin written before round nine is this case, and it must
        # keep loading — a missing hash is not a failure, it is a check
        # that has nothing to compare against.
        result = KenformaRunner().run(str(rig))
        assert result.errors == [], result.errors

    def test_the_check_catches_an_upstream_that_changed_shape(
        self, tmp_path, upstream, pulled,
    ):
        """The case the whole field exists for.

        The part moves to a new commit whose *source* hashes fine —
        `--update` would accept it without comment — but whose
        evaluated solid is a different part. Only the geometry pin sees
        that.
        """
        path = tmp_path / 'rig.kenforma'
        path.write_text(
            _assembly_source(pulled, geometry_hash=_expected_hash(pulled)),
            encoding='utf-8',
        )
        assert KenformaRunner().run(str(path)).errors == []

        upstream.write('parts/l_bracket.kenforma', TALLER, message='taller')
        moved = pull_part(
            RemotePart(url=pulled.url, path=pulled.path, ref='main'),
            update=True,
        ).part
        path.write_text(
            _assembly_source(moved, geometry_hash=_expected_hash(pulled)),
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path))
        assert result.exception is not None
        assert 'does not match its pin' in result.exception


# ── Reporting ─────────────────────────────────────────────────────────────────

class TestStatusSaysWhetherTheCheckIsLive:

    def test_an_unrecorded_pin_says_so(self, rig):
        (row,) = status_assembly(rig)
        assert row['part'].geometry_hash is None

    def test_a_recorded_pin_reports_its_hash(self, rig, pulled):
        record_geometry_pins(rig)
        (row,) = status_assembly(rig)
        assert row['part'].geometry_hash == _expected_hash(pulled)


class TestTheRewriteWhitelist:

    def test_geometry_hash_is_writable(self):
        assert 'geometry_hash' in WRITABLE_FIELDS

    def test_the_users_stated_intent_still_is_not(self, rig):
        source = rig.read_text(encoding='utf-8')
        for field in ('url', 'path', 'ref'):
            with pytest.raises(Exception) as excinfo:
                rewrite_pins(source, {0: {field: 'nope'}})
            assert 'refusing to rewrite' in str(excinfo.value)


# ── The update loop, which had no way out ─────────────────────────────────────

class TestAcceptingADeliberateShapeChange:
    """The dead end ``--record-geometry`` shipped with, and its way out.

    Recorded a hash, then ``--update`` moved the pin to a commit whose
    part is a different solid. The next build refuses — correct, and the
    whole point of the field. But recording used to build the *whole
    assembly*, which meant going through the very check that was
    refusing: the stale hash blocked the only command that could replace
    it, and hand-editing the file was the only way forward.

    Two things fix it. Each part is now hashed on its own, out of the
    cache, so a stale pin does not block its own correction; and
    ``rerecord`` is the deliberate act of accepting the new shape.
    """

    @pytest.fixture
    def moved(self, rig, upstream, pulled):
        """A rig whose recorded pin has been updated out from under it."""
        from kenforma.collab import pull_assembly

        record_geometry_pins(rig)
        assert KenformaRunner().run(str(rig)).errors == []
        upstream.write('parts/l_bracket.kenforma', TALLER, message='taller')
        pull_assembly(rig, update=True)
        return rig

    def test_the_build_refuses_after_the_update(self, moved):
        # Unchanged, and it must stay that way: this refusal is the
        # feature, not the problem.
        result = KenformaRunner().run(str(moved))
        assert result.exception is not None
        assert 'does not match its pin' in result.exception

    def test_recording_still_sees_the_new_shape(self, moved):
        # The dead end: this used to raise, because observing the hash
        # went through the check that was refusing.
        (row,) = record_geometry_pins(moved, write=False)
        assert row.observed is not None
        assert row.observed != row.part.geometry_hash

    def test_without_rerecord_nothing_is_written(self, moved):
        before = moved.read_text(encoding='utf-8')
        (row,) = record_geometry_pins(moved)
        assert row.action == 'already recorded'
        assert moved.read_text(encoding='utf-8') == before

    def test_rerecord_accepts_the_new_shape(self, moved):
        (row,) = record_geometry_pins(moved, rerecord=True)
        assert row.action == 're-recorded'
        result = KenformaRunner().run(str(moved))
        assert result.errors == [], result.errors
        assert result.exception is None

    def test_rerecord_on_an_unchanged_pin_writes_nothing(self, rig):
        record_geometry_pins(rig)
        once = rig.read_text(encoding='utf-8')
        (row,) = record_geometry_pins(rig, rerecord=True)
        assert row.action == 'already recorded'
        assert rig.read_text(encoding='utf-8') == once


# ── The CLI ───────────────────────────────────────────────────────────────────

class TestTheRecordGeometryCli:

    def _args(self, path, **kw):
        return SimpleNamespace(
            assembly_path=str(path), update=False, status=False,
            record_geometry=True, rerecord=False, purge_controlled=False,
            timeout=_git.DEFAULT_TIMEOUT, **kw,
        )

    def test_it_reports_what_it_recorded(self, rig, capsys):
        code = run_pull_subcommand(self._args(rig))
        out = capsys.readouterr().out
        assert code == 0
        assert '1 pin(s) recorded' in out
        assert 'sha256:' in out

    def test_a_second_run_records_nothing_and_still_succeeds(self, rig, capsys):
        run_pull_subcommand(self._args(rig))
        capsys.readouterr()
        code = run_pull_subcommand(self._args(rig))
        assert code == 0
        assert 'already records its geometry' in capsys.readouterr().out

    def test_an_unreadable_pin_exits_one(self, rig, capsys):
        # A pin that cannot be hashed is a pin whose check stays inert,
        # which is a failure of this command's own purpose rather than a
        # note in passing.
        rig.write_text(
            rig.read_text(encoding='utf-8').replace(
                'bracket.fixed()',
                'missing = RemotePart(\n'
                "    url='file:///nowhere', path='parts/x.kenforma',\n"
                "    ref='main', commit='" + 'a' * 40 + "',\n"
                ')\n'
                'bracket.fixed()',
            ),
            encoding='utf-8',
        )
        code = run_pull_subcommand(self._args(rig))
        out = capsys.readouterr().out
        assert code == 1
        assert 'unreadable' in out
        assert 'kenforma pull' in out

    def test_rerecord_without_record_geometry_is_refused(self, rig, capsys):
        # It changes nothing on its own, and a flag that is silently
        # ignored is a flag someone will believe they used.
        args = self._args(rig)
        args.record_geometry = False
        args.rerecord = True
        assert run_pull_subcommand(args) == 1
        assert 'only means something with' in capsys.readouterr().err

    def test_a_stale_pin_exits_one_and_says_how(self, rig, upstream, capsys):
        from kenforma.collab import pull_assembly

        record_geometry_pins(rig)
        upstream.write('parts/l_bracket.kenforma', TALLER, message='taller')
        pull_assembly(rig, update=True)
        before = rig.read_text(encoding='utf-8')

        code = run_pull_subcommand(self._args(rig))
        captured = capsys.readouterr()
        assert code == 1
        assert '--rerecord' in captured.err
        assert rig.read_text(encoding='utf-8') == before

    def test_rerecord_reports_both_hashes(self, rig, upstream, capsys):
        from kenforma.collab import pull_assembly

        record_geometry_pins(rig)
        was = [r.part for r in parse_pins(rig.read_text(encoding='utf-8'))
               ][0].geometry_hash
        upstream.write('parts/l_bracket.kenforma', TALLER, message='taller')
        pull_assembly(rig, update=True)

        args = self._args(rig)
        args.rerecord = True
        code = run_pull_subcommand(args)
        out = capsys.readouterr().out
        assert code == 0
        assert was in out and 'shape changed, accepted' in out
