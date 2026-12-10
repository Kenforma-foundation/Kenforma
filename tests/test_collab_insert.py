"""
tests/test_collab_insert.py
===========================
Phase C1.c — resolving a pinned part at run time.

The two kernel call sites the collaboration design leaves to this seat:
``Assembly.insert(RemotePart)`` and ``RunResult.remote_parts``. The cache
read itself shipped with C1.b as ``resolve_cached_part``; what is here is
the wiring, and the behaviour a user meets when a pin is wrong.

Everything is pure Python. The upstream repositories are throwaway git
repos in ``tmp_path`` pulled over ``file://`` — real git, real commits,
no network — which is the pattern ``tests/test_collab_pull.py``
established and the reason ``file://`` is a first-class transport rather
than a test-only affordance.

Run with:
    pytest tests/test_collab_insert.py -v
"""

from __future__ import annotations

import dataclasses
import subprocess
from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.collab import (
    ALLOW_CONTROLLED_IN_CI_ENV,
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    ClassificationBoundaryError,
    PinVerificationError,
    RemotePart,
    RemotePartSpecError,
    RemotePartUnavailableError,
    cache_root,
    part_cache_path,
    pull_part,
)
from kenforma.runner import Classification, KenformaRunner
from kenforma.units import UnitSystem


UNCONTROLLED_PART = (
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

ITAR_PART = UNCONTROLLED_PART.replace(
    '# Classification: UNCONTROLLED',
    '# Classification: ITAR CONTROLLED',
).replace("name='l_bracket'", "name='nozzle'")

CLASSIFIED_PART = UNCONTROLLED_PART.replace(
    '# Classification: UNCONTROLLED',
    '# Classification: CLASSIFIED',
).replace("name='l_bracket'", "name='secret'")


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """A cache and a home inside tmp_path, and CI explicitly cleared.

    This suite runs *on* a CI runner, where the controlled-part refusal
    would otherwise fire in tests that are not about it. Tests that care
    set ``CI`` themselves.
    """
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


@pytest.fixture
def upstream(tmp_path) -> _Upstream:
    repo = _Upstream(tmp_path / 'upstream')
    repo.write('parts/l_bracket.kenforma', UNCONTROLLED_PART,
               message='add l_bracket')
    return repo


@pytest.fixture
def pulled(upstream) -> RemotePart:
    """An uncontrolled pin, already in the local cache."""
    pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                     ref='main')
    return pull_part(pin, update=True).part


def _assembly(tmp_path) -> Assembly:
    """An Assembly built in code, so it declares no classification."""
    return Assembly(name='remote_asm', units=UnitSystem('mm', 'degree'),
                    base_path=tmp_path)


def _declared_assembly(tmp_path, classification) -> Assembly:
    """An Assembly the runner built from a file with a header.

    The C1.d boundary is checked against what the assembly *declares*,
    which only the runner can know — so these go through a real file
    rather than setting the private attribute, and the wiring from
    header to gate is under test along with the gate.
    """
    name = f'declared_{classification.name.lower()}'
    path = tmp_path / f'{name}.kenforma'
    path.write_text(
        f'# Classification: {classification.value}\n'
        'from kenforma.assembly import Assembly\n'
        'from kenforma.units import UnitSystem\n'
        f"assembly = Assembly(name={name!r}, "
        "units=UnitSystem('mm', 'degree'))\n"
    , encoding='utf-8')
    result = KenformaRunner().run(str(path))
    assert result.errors == [], result.errors
    assert result.assembly is not None
    return result.assembly


# ── Inserting a pinned part ───────────────────────────────────────────────────

class TestInsertRemotePart:

    def test_a_pulled_part_inserts(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        inst = asm.insert(pulled, name='bracket')
        assert inst.part is not None
        assert inst.part.name == 'l_bracket'

    def test_the_instance_remembers_its_pin(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        inst = asm.insert(pulled, name='bracket')
        assert inst.remote is pulled

    def test_a_local_insert_has_no_pin(self, tmp_path, pulled):
        local = tmp_path / 'local.kenforma'
        local.write_text(UNCONTROLLED_PART, encoding='utf-8')
        asm = _assembly(tmp_path)
        inst = asm.insert('local.kenforma', name='local')
        assert inst.remote is None

    def test_the_source_path_is_the_cached_file(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        inst = asm.insert(pulled, name='bracket')
        expected = part_cache_path(pulled.commit, pulled.path,
                                   root=cache_root())
        assert inst.source_path == expected

    def test_the_pins_name_is_the_default_instance_name(self, tmp_path,
                                                        upstream):
        pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                         ref='main', name='from_the_pin')
        pin = pull_part(pin, update=True).part
        asm = _assembly(tmp_path)
        assert asm.insert(pin).name == 'from_the_pin'

    def test_an_explicit_name_wins_over_the_pins(self, tmp_path, upstream):
        pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                         ref='main', name='from_the_pin')
        pin = pull_part(pin, update=True).part
        asm = _assembly(tmp_path)
        assert asm.insert(pin, name='explicit').name == 'explicit'

    def test_a_pin_with_no_name_falls_back_to_the_stem(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        assert asm.insert(pulled).name == 'l_bracket_1'

    def test_the_same_pin_can_be_inserted_twice(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        a = asm.insert(pulled, name='left')
        b = asm.insert(pulled, name='right')
        assert a.name != b.name
        assert asm.n_instances == 2

    def test_mixing_local_and_remote(self, tmp_path, pulled):
        local = tmp_path / 'local.kenforma'
        local.write_text(UNCONTROLLED_PART, encoding='utf-8')
        asm = _assembly(tmp_path)
        asm.insert('local.kenforma', name='local')
        asm.insert(pulled, name='remote')
        assert asm.n_instances == 2

    def test_something_that_is_neither_a_path_nor_a_pin(self, tmp_path):
        asm = _assembly(tmp_path)
        with pytest.raises(TypeError, match='RemotePart'):
            asm.insert(object(), name='nonsense')


# ── The refusal paths ─────────────────────────────────────────────────────────

class TestInsertRefusals:
    """What a user meets when a pin cannot be honoured.

    Each message names the command that fixes it, and `insert` passes
    them through unwrapped for that reason.
    """

    def test_an_unpinned_part_is_refused(self, tmp_path, upstream):
        """No commit recorded: there is nothing to resolve."""
        pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                         ref='main')
        asm = _assembly(tmp_path)
        with pytest.raises(RemotePartSpecError, match='kenforma pull'):
            asm.insert(pin, name='bracket')

    def test_an_uncached_part_is_refused_and_does_not_fetch(self, tmp_path,
                                                            upstream):
        """Resolving must never be a surprise network call."""
        pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                         ref='main', commit='a' * 40)
        asm = _assembly(tmp_path)
        with pytest.raises(RemotePartUnavailableError, match='kenforma pull'):
            asm.insert(pin, name='bracket')

    def test_a_tampered_cache_is_refused(self, tmp_path, pulled):
        """Decision 5's load-time half: the cache is the only copy read."""
        cached = part_cache_path(pulled.commit, pulled.path,
                                 root=cache_root())
        cached.write_text(UNCONTROLLED_PART + '\n# edited by hand\n', encoding='utf-8')

        asm = _assembly(tmp_path)
        with pytest.raises(PinVerificationError, match='does not match its pin'):
            asm.insert(pulled, name='bracket')

    def test_a_cache_whose_classification_changed_is_refused(self, tmp_path,
                                                             pulled):
        """The ITAR refusal path at load time.

        A cached file that now declares ITAR while its pin records
        UNCONTROLLED is refused — the case a hash check alone would not
        describe usefully, and the one that matters for export control.
        """
        cached = part_cache_path(pulled.commit, pulled.path,
                                 root=cache_root())
        cached.write_text(ITAR_PART, encoding='utf-8')
        # Repin the (new) hash so only the classification disagrees.
        from kenforma.collab import source_file_hash
        pin = RemotePart(
            url=pulled.url, path=pulled.path, ref=pulled.ref,
            commit=pulled.commit,
            file_hash=source_file_hash(cached.read_bytes()),
            classification='UNCONTROLLED',
        )

        asm = _assembly(tmp_path)
        with pytest.raises(PinVerificationError) as excinfo:
            asm.insert(pin, name='bracket')
        message = str(excinfo.value)
        assert 'ITAR CONTROLLED' in message
        assert 'UNCONTROLLED' in message

    def test_a_refused_insert_adds_no_instance(self, tmp_path, upstream):
        pin = RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                         ref='main')
        asm = _assembly(tmp_path)
        with pytest.raises(RemotePartSpecError):
            asm.insert(pin, name='bracket')
        assert asm.n_instances == 0
        assert asm.remote_parts == []


# ── Controlled parts: the C1.d boundary ───────────────────────────────────────

class TestControlledParts:
    """A controlled part is refused unless the assembly declares itself.

    Phase C1.d, ``docs/phase-c1-collaboration-design.md``, "The rule":

    ==================  ==========================  =========
    Part                Assembly                    Behaviour
    ==================  ==========================  =========
    UNCONTROLLED        any                         proceeds
    ITAR / CLASSIFIED   same or higher              proceeds
    ITAR / CLASSIFIED   UNCONTROLLED or undeclared  refused
    ==================  ==========================  =========

    These tests pinned *escalation* when C1.c landed, because that was
    all that existed: the assembly silently became as controlled as its
    most controlled part. Escalation was never the rule, only what held
    until the rule was built — the design doc has said "refused" since
    it was written, and Andrew locked "no flag override" as decision 1
    on 2026-09-06. So they are rewritten here to pin the refusal.

    Escalation is not gone. It is what happens to everything that
    *passes* the boundary, and the last class below pins that too.
    """

    @pytest.fixture
    def controlled_pin(self, tmp_path, monkeypatch) -> RemotePart:
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        repo = _Upstream(tmp_path / 'upstream_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART, message='add nozzle')
        pin = RemotePart(url=repo.url, path='parts/nozzle.kenforma',
                         ref='main')
        return pull_part(pin, update=True).part

    def test_the_pin_records_the_classification(self, controlled_pin):
        assert controlled_pin.classification == 'ITAR CONTROLLED'

    def test_an_undeclared_assembly_is_refused(self, tmp_path,
                                               controlled_pin):
        """An Assembly built in code declares nothing, and silence is not
        a claim to hold controlled data."""
        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(controlled_pin, name='nozzle')

    def test_an_uncontrolled_assembly_is_refused(self, tmp_path,
                                                 controlled_pin):
        asm = _declared_assembly(tmp_path, Classification.UNCONTROLLED)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(controlled_pin, name='nozzle')

    def test_the_refusal_names_both_classifications(self, tmp_path,
                                                    controlled_pin):
        asm = _declared_assembly(tmp_path, Classification.UNCONTROLLED)
        with pytest.raises(ClassificationBoundaryError) as excinfo:
            asm.insert(controlled_pin, name='nozzle')
        message = str(excinfo.value)
        assert 'ITAR CONTROLLED' in message
        assert 'UNCONTROLLED' in message

    def test_the_refusal_names_the_part(self, tmp_path, controlled_pin):
        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError) as excinfo:
            asm.insert(controlled_pin, name='nozzle')
        assert 'parts/nozzle.kenforma' in str(excinfo.value)

    def test_the_message_says_the_header_is_the_way_through(
        self, tmp_path, controlled_pin,
    ):
        """Decision 1 is 'no flag override'. A refusal that does not say
        what *would* work teaches the reader to go looking for a flag."""
        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError) as excinfo:
            asm.insert(controlled_pin, name='nozzle')
        message = str(excinfo.value)
        assert '# Classification: ITAR CONTROLLED' in message
        assert 'no flag' in message

    def test_a_declared_assembly_takes_it(self, tmp_path, controlled_pin):
        asm = _declared_assembly(tmp_path, Classification.ITAR)
        inst = asm.insert(controlled_pin, name='nozzle')
        assert inst.part is not None

    def test_a_more_controlled_assembly_takes_it(self, tmp_path,
                                                 controlled_pin):
        """'same or higher' — CLASSIFIED may hold ITAR."""
        asm = _declared_assembly(tmp_path, Classification.CLASSIFIED)
        assert asm.insert(controlled_pin, name='nozzle') is not None

    def test_a_less_controlled_assembly_may_not(self, tmp_path,
                                                monkeypatch):
        """...and not the other way round: ITAR may not hold CLASSIFIED."""
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        repo = _Upstream(tmp_path / 'upstream_secret')
        repo.write('parts/secret.kenforma', CLASSIFIED_PART, message='add')
        pin = pull_part(RemotePart(url=repo.url, path='parts/secret.kenforma',
                                   ref='main'), update=True).part

        asm = _declared_assembly(tmp_path, Classification.ITAR)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(pin, name='secret')

    def test_an_uncontrolled_part_needs_no_declaration(self, tmp_path,
                                                       pulled):
        """The first row of the table: UNCONTROLLED into anything."""
        asm = _assembly(tmp_path)
        assert asm.insert(pulled, name='bracket') is not None


class TestARefusedInsertLeavesNothing:
    """A refusal that half-happened would be worse than none."""

    @pytest.fixture
    def controlled_pin(self, tmp_path, monkeypatch) -> RemotePart:
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        repo = _Upstream(tmp_path / 'upstream_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART, message='add nozzle')
        return pull_part(RemotePart(url=repo.url, ref='main',
                                    path='parts/nozzle.kenforma'),
                         update=True).part

    def test_no_instance_is_added(self, tmp_path, controlled_pin):
        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(controlled_pin, name='nozzle')
        assert asm.n_instances == 0

    def test_no_pin_is_reported(self, tmp_path, controlled_pin):
        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(controlled_pin, name='nozzle')
        assert asm.remote_parts == []

    def test_the_assembly_is_not_escalated_by_the_attempt(self, tmp_path,
                                                          controlled_pin):
        """The failure mode this replaces: a refused part that still
        moved the assembly's classification would be the worst of both."""
        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(controlled_pin, name='nozzle')
        assert asm.classification_level == Classification.UNCONTROLLED

    def test_the_part_source_is_never_executed(self, tmp_path, monkeypatch):
        """The refusal comes before the file runs. A controlled part's
        source is itself controlled; running it in an uncontrolled
        context is the thing being prevented, not a detail of when."""
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        marker = tmp_path / 'it_ran'
        repo = _Upstream(tmp_path / 'upstream_loud')
        repo.write('parts/loud.kenforma',
                   ITAR_PART + f'\nopen({str(marker)!r}, "w").close()\n',
                   message='add loud')
        pin = pull_part(RemotePart(url=repo.url, path='parts/loud.kenforma',
                                   ref='main'), update=True).part

        asm = _assembly(tmp_path)
        with pytest.raises(ClassificationBoundaryError):
            asm.insert(pin, name='loud')
        assert not marker.exists()

    def test_and_the_same_file_does_run_when_it_is_allowed(self, tmp_path,
                                                           monkeypatch):
        """The control for the test above: the marker is reachable."""
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        marker = tmp_path / 'it_ran_allowed'
        repo = _Upstream(tmp_path / 'upstream_loud2')
        repo.write('parts/loud.kenforma',
                   ITAR_PART + f'\nopen({str(marker)!r}, "w").close()\n',
                   message='add loud')
        pin = pull_part(RemotePart(url=repo.url, path='parts/loud.kenforma',
                                   ref='main'), update=True).part

        asm = _declared_assembly(tmp_path, Classification.ITAR)
        asm.insert(pin, name='loud')
        assert marker.exists()


class TestEscalationStillAppliesToWhatPasses:
    """The boundary decides admission; escalation still decides the label.

    An ITAR assembly that inserts an ITAR part is ITAR, and the STEP
    export gate reads that value — so nothing that gets through the
    boundary is quietly downgraded on the way out.
    """

    @pytest.fixture
    def controlled_pin(self, tmp_path, monkeypatch) -> RemotePart:
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV,
                           str(tmp_path / 'controlled'))
        repo = _Upstream(tmp_path / 'upstream_itar')
        repo.write('parts/nozzle.kenforma', ITAR_PART, message='add nozzle')
        return pull_part(RemotePart(url=repo.url, ref='main',
                                    path='parts/nozzle.kenforma'),
                         update=True).part

    def test_the_assembly_stays_itar(self, tmp_path, controlled_pin):
        asm = _declared_assembly(tmp_path, Classification.ITAR)
        asm.insert(controlled_pin, name='nozzle')
        assert asm.classification_level == Classification.ITAR
        assert asm.classification == 'ITAR'

    def test_the_part_itself_carries_itar(self, tmp_path, controlled_pin):
        asm = _declared_assembly(tmp_path, Classification.ITAR)
        inst = asm.insert(controlled_pin, name='nozzle')
        assert inst.part.classification == Classification.ITAR

    def test_an_uncontrolled_neighbour_does_not_dilute_it(self, tmp_path,
                                                          controlled_pin,
                                                          pulled):
        asm = _declared_assembly(tmp_path, Classification.ITAR)
        asm.insert(pulled, name='bracket')
        asm.insert(controlled_pin, name='nozzle')
        assert asm.classification_level == Classification.ITAR

    def test_a_classified_assembly_holding_an_itar_part_stays_classified(
        self, tmp_path, controlled_pin,
    ):
        """most_restrictive, not last-write-wins."""
        asm = _declared_assembly(tmp_path, Classification.CLASSIFIED)
        asm.insert(controlled_pin, name='nozzle')
        assert asm.classification_level == Classification.CLASSIFIED


# ── Reporting what was resolved ───────────────────────────────────────────────

class TestRemotePartsReporting:

    def test_an_assembly_lists_its_pins(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        asm.insert(pulled, name='bracket')
        assert asm.remote_parts == [pulled]

    def test_local_inserts_are_not_listed(self, tmp_path, pulled):
        local = tmp_path / 'local.kenforma'
        local.write_text(UNCONTROLLED_PART, encoding='utf-8')
        asm = _assembly(tmp_path)
        asm.insert('local.kenforma', name='local')
        asm.insert(pulled, name='remote')
        assert asm.remote_parts == [pulled]

    def test_the_same_pin_twice_is_reported_twice(self, tmp_path, pulled):
        """What the build used, not what the file declares."""
        asm = _assembly(tmp_path)
        asm.insert(pulled, name='left')
        asm.insert(pulled, name='right')
        assert asm.remote_parts == [pulled, pulled]

    def test_insert_order_is_preserved(self, tmp_path, pulled, upstream):
        second = upstream.write('parts/other.kenforma', UNCONTROLLED_PART,
                                message='add other')
        other = pull_part(
            RemotePart(url=upstream.url, path='parts/other.kenforma',
                       ref='main'), update=True).part
        assert other.commit == second

        asm = _assembly(tmp_path)
        asm.insert(other, name='b')
        asm.insert(pulled, name='a')
        assert [p.path for p in asm.remote_parts] == \
               ['parts/other.kenforma', 'parts/l_bracket.kenforma']

    def test_a_run_result_reports_them(self, tmp_path, pulled):
        """The runner-side half of C1.c."""
        assembly_file = tmp_path / 'asm.kenforma'
        assembly_file.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.collab import RemotePart\n'
            'from kenforma.units import UnitSystem\n'
            "units = UnitSystem('mm', 'degree')\n"
            "assembly = Assembly(name='asm', units=units)\n"
            'assembly.insert(RemotePart(\n'
            f'    url={pulled.url!r},\n'
            f'    path={pulled.path!r},\n'
            f'    ref={pulled.ref!r},\n'
            f'    commit={pulled.commit!r},\n'
            f'    file_hash={pulled.file_hash!r},\n'
            f'    classification={pulled.classification!r},\n'
            "), name='bracket')\n"
        , encoding='utf-8')

        result = KenformaRunner().run(str(assembly_file))
        assert result.errors == []
        assert len(result.remote_parts) == 1
        assert result.remote_parts[0].commit == pulled.commit

    def test_a_local_assembly_reports_none(self):
        examples = Path(__file__).parent.parent / 'examples'
        result = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        assert result.remote_parts == []

    def test_a_part_file_reports_none(self):
        examples = Path(__file__).parent.parent / 'examples'
        result = KenformaRunner().run(str(examples / 'bracket.kenforma'))
        assert result.remote_parts == []


# ── The geometry pin ──────────────────────────────────────────────────────────

class TestTheGeometryPinIsCheckedAtInsert:
    """``RemotePart.geometry_hash`` became computable in round 9
    (``kenforma/geometry/hashing.py``), so the field the C1 design
    reserved can finally be verified.

    Not at pull time: computing it means *building* the part, and a pull
    deliberately never executes a pulled file. Insert is the first
    moment a Part exists, which is where the content and classification
    re-checks already happen.
    """

    @staticmethod
    def _pinned(pulled, value: str) -> RemotePart:
        return dataclasses.replace(pulled, geometry_hash=value)

    @staticmethod
    def _hash_of(pulled) -> str:
        from kenforma.geometry import part_geometry_hash
        path = part_cache_path(pulled.commit, pulled.path, root=cache_root())
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        return part_geometry_hash(result.part)

    def test_a_pin_with_no_geometry_hash_still_inserts(self, tmp_path,
                                                       pulled):
        """Every pin written before round 9. Silence, not a refusal."""
        assert pulled.geometry_hash is None
        assert _assembly(tmp_path).insert(pulled, name='b').part is not None

    def test_a_matching_pin_inserts(self, tmp_path, pulled):
        pin = self._pinned(pulled, self._hash_of(pulled))
        assert _assembly(tmp_path).insert(pin, name='b').part is not None

    def test_a_stale_pin_is_refused(self, tmp_path, pulled):
        pin = self._pinned(pulled, 'sha256:' + '0' * 64)
        with pytest.raises(PinVerificationError):
            _assembly(tmp_path).insert(pin, name='b')

    def test_the_refusal_shows_both_hashes(self, tmp_path, pulled):
        pin = self._pinned(pulled, 'sha256:' + '0' * 64)
        with pytest.raises(PinVerificationError) as excinfo:
            _assembly(tmp_path).insert(pin, name='b')
        message = str(excinfo.value)
        assert 'sha256:' + '0' * 64 in message
        assert self._hash_of(pulled) in message
        assert pulled.path in message

    def test_a_refused_insert_adds_no_instance(self, tmp_path, pulled):
        asm = _assembly(tmp_path)
        with pytest.raises(PinVerificationError):
            asm.insert(self._pinned(pulled, 'sha256:' + '0' * 64), name='b')
        assert asm.n_instances == 0

    def test_a_reformat_upstream_does_not_move_it(self, tmp_path, upstream):
        """The reason this is a second hash rather than a second use of
        ``file_hash``: whitespace moves the source hash and must not move
        this one. Re-pulled at the reformatted commit, the geometry hash
        recorded against the original still verifies."""
        before = pull_part(
            RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                       ref='main'), update=True).part
        geometry = self._hash_of(before)

        upstream.write('parts/l_bracket.kenforma',
                       UNCONTROLLED_PART.replace('\npart.extrude',
                                                 '\n\n# a comment\npart.extrude'),
                       message='reformat')
        after = pull_part(
            RemotePart(url=upstream.url, path='parts/l_bracket.kenforma',
                       ref='main'), update=True).part

        assert after.file_hash != before.file_hash
        inst = _assembly(tmp_path).insert(
            self._pinned(after, geometry), name='b')
        assert inst.part is not None
