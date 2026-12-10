"""
tests/test_collaboration_demo.py
================================
The collaboration walkthrough has to keep working.

``scripts/collaboration_demo.py`` is what ``docs/collaboration-walkthrough.md``
describes, step for step. A walkthrough that quietly stops working is
worse than no walkthrough: the reader follows it, hits an error the
document does not mention, and cannot tell whether they made a mistake
or the tool did. So the script runs here, end to end, on every suite.

Pure Python: two throwaway git repositories over ``file://`` in
``tmp_path``, no network, and nothing written outside it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kenforma.collab import (
    CACHE_DIR_ENV,
    CONTROLLED_CACHE_DIR_ENV,
    ClassificationBoundaryError,
    parse_pins,
    pull_assembly,
)
from kenforma.runner import KenformaRunner

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import collaboration_demo                                        # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Home, cache and CI state all pointed somewhere harmless."""
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', lambda: home)
    monkeypatch.setenv('HOME', str(home))
    # The demo sets this itself; setting it first means monkeypatch
    # restores whatever the developer had.
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'unused-cache'))
    monkeypatch.delenv(CONTROLLED_CACHE_DIR_ENV, raising=False)
    monkeypatch.delenv('CI', raising=False)


class TestCollaborationDemo:

    @pytest.fixture
    def demo(self, tmp_path):
        return collaboration_demo.run_demo(tmp_path / 'workspace')

    def test_it_runs(self, demo):
        assert demo['assembly'].is_file()
        assert demo['upstream'].is_dir()

    def test_the_pin_is_recorded_in_the_assembly(self, demo):
        # Step 3 of the walkthrough: --update writes back what it pulled.
        pin = parse_pins(demo['assembly'].read_text(encoding='utf-8'))[0].part
        assert pin.commit == demo['release_1']
        assert pin.file_hash.startswith('sha256:')
        assert pin.classification == 'UNCONTROLLED'
        assert pin.ref == 'release-1'          # intent is never rewritten

    def test_the_assembly_builds_against_the_pulled_part(self, demo):
        # Step 4. The claim the whole document rests on.
        result = KenformaRunner().run(str(demo['assembly']))
        assert result.success, result.errors
        assert result.assembly is not None
        assert [i.name for i in result.assembly.instances] == ['bracket']

    def test_the_run_reports_what_it_pulled(self, demo):
        result = KenformaRunner().run(str(demo['assembly']))
        assert [p.commit for p in result.remote_parts] == [demo['release_1']]

    def test_nothing_lands_outside_the_workspace(self, demo, tmp_path):
        # The demo redirects the cache into its own directory; a stray
        # write into the developer's home is the failure this catches.
        assert (tmp_path / 'workspace' / 'cache').is_dir()
        assert not (Path.home() / '.kenforma').exists()

    def test_the_summary_names_the_repo_and_commit(self, demo):
        # A cross-repo assembly's summary has to say where a part came
        # from. The cached file's name is an implementation detail of
        # the cache; the pin is the only place the origin exists.
        result = KenformaRunner().run(str(demo['assembly']))
        line = next(ln for ln in result.assembly.summary().splitlines()
                    if 'bracket' in ln and '←' in ln)
        assert 'parts/l_bracket.kenforma from' in line
        assert 'brackets-repo@' in line
        assert demo['release_1'][:10] in line

    def test_a_local_part_still_shows_its_file_name(self, demo, tmp_path):
        # The remote form must not change what a local insert prints.
        from kenforma.assembly import Assembly
        from kenforma.units import UnitSystem

        assembly = Assembly(name='local', units=UnitSystem('mm', 'degree'),
                            base_path=tmp_path)
        part = tmp_path / 'plate.kenforma'
        part.write_text(
            collaboration_demo.BRACKET_PART.replace('l_bracket', 'plate'),
            encoding='utf-8',
        )
        assembly.insert(str(part))
        assert 'plate.kenforma' in assembly.summary()
        assert ' from ' not in assembly.summary()

    def test_the_part_is_cached_by_commit(self, demo, tmp_path):
        cached = list(
            (tmp_path / 'workspace' / 'cache' / 'parts').rglob(
                'l_bracket.kenforma',
            )
        )
        assert len(cached) == 1
        assert demo['release_1'] in str(cached[0])


# ── The export-control boundary the walkthrough documents ────────────────────
#
# `docs/collaboration-walkthrough.md` has a section stating the C1.d rule
# and quoting the refusal verbatim. That section is the part of the page a
# reader is most likely to act on and least likely to test, so it is the
# part most worth pinning down here.


class TestExportControlBoundary:

    @pytest.fixture
    def workspace(self, tmp_path, monkeypatch):
        """The demo's workspace: it publishes a controlled part too."""
        root = tmp_path / 'controlled'
        ws   = collaboration_demo.build_workspace(root)
        monkeypatch.setenv(CACHE_DIR_ENV, str(root / 'cache'))
        monkeypatch.setenv(CONTROLLED_CACHE_DIR_ENV, str(root / 'vault'))
        ws['root']   = root
        ws['source'] = ws['controlled_assembly'].read_text(encoding='utf-8')
        return ws

    @staticmethod
    def _assembly(workspace, *, declares):
        """Write the consuming assembly with the given header."""
        source = workspace['source']
        if declares != 'UNCONTROLLED':
            source = source.replace(
                '# Classification: UNCONTROLLED',
                f'# Classification: {declares}',
            )
        path = workspace['consumer'] / f'{declares.split()[0].lower()}.kenforma'
        path.write_text(source, encoding='utf-8')
        return path

    def test_an_uncontrolled_assembly_cannot_pull_a_controlled_part(
        self, workspace,
    ):
        assembly = self._assembly(workspace, declares='UNCONTROLLED')
        with pytest.raises(ClassificationBoundaryError) as excinfo:
            pull_assembly(str(assembly), update=True)
        message = str(excinfo.value)
        # The three claims the walkthrough makes about this message.
        assert 'the part is ITAR CONTROLLED' in message
        assert 'the assembly declares UNCONTROLLED' in message
        assert 'There is no flag for this' in message

    def test_the_refusal_leaves_the_pin_alone(self, workspace):
        # --update rewrites pins. A refused pull must not have written a
        # commit for a part it would not let you have.
        assembly = self._assembly(workspace, declares='UNCONTROLLED')
        with pytest.raises(ClassificationBoundaryError):
            pull_assembly(str(assembly), update=True)
        pin = parse_pins(assembly.read_text(encoding='utf-8'))[0].part
        assert pin.commit is None

    def test_a_declared_assembly_pulls_and_builds(self, workspace):
        # The way through the rule, end to end. This is the regression
        # test for the ordering bug that made it unusable: the boundary
        # check runs inside `insert()`, i.e. while the assembly file is
        # still executing, so an assembly told its own header only after
        # the file finished saw None and refused every controlled part —
        # including one it was cleared to hold.
        assembly = self._assembly(workspace, declares='ITAR CONTROLLED')
        pull_assembly(str(assembly), update=True)

        result = KenformaRunner().run(str(assembly))
        assert result.success, result.errors
        assert [i.name for i in result.assembly.instances] == ['bracket']

    def test_downgrading_the_header_after_the_pull_is_caught_at_load(
        self, workspace,
    ):
        # The cache is the only copy a run reads, so the gate has to fire
        # on load and not only on pull — however the cache was filled.
        assembly = self._assembly(workspace, declares='ITAR CONTROLLED')
        pull_assembly(str(assembly), update=True)
        assembly.write_text(
            assembly.read_text(encoding='utf-8').replace(
                '# Classification: ITAR CONTROLLED',
                '# Classification: UNCONTROLLED',
            ),
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(assembly))
        assert not result.success
        assert any('Refusing to bring' in e for e in result.errors)

    def test_controlled_bytes_stay_in_the_configured_location(
        self, workspace, tmp_path,
    ):
        assembly = self._assembly(workspace, declares='ITAR CONTROLLED')
        pull_assembly(str(assembly), update=True)
        vault = workspace['root'] / 'vault'
        assert list(vault.rglob('nozzle_liner.kenforma'))
        # Not in the ordinary cache, and not in the developer's home.
        assert not list(
            (workspace['root'] / 'cache').rglob('nozzle_liner.kenforma')
        )
        assert not (Path.home() / '.kenforma').exists()
