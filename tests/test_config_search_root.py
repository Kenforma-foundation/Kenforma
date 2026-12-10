"""
tests/test_config_search_root.py
================================
``kenforma.toml`` is found from the file being run, not from the shell.

PR #90 shipped `kenforma/config.py` and asked one question in its body:
should the runner pass the running file's directory as the search root?
It should. A ``.kenforma`` is run *by path* — from an editor, from a CI
job, from a shell parked anywhere — and the project it belongs to is the
one holding it, not the one the terminal happens to be sitting in.

Reproduced before it was fixed: a project whose ``kenforma.toml`` names
"Acme Rocketworks", a drawing inside it, and a run from ``/tmp``. Both
values that reach output — the drawing's ``customer`` and the STEP
header's ``organization`` — came out ``<org name>``, the unconfigured
placeholder. A vendor would have received a sheet stamped with nobody.

Why a ContextVar and not an argument: both values are
``default_factory`` fields on dataclasses the *user's own file*
constructs, so there is no call site between the runner and them to
thread a parameter through. What the runner can do is say where the
search starts while that file runs.

Run with:
    pytest tests/test_config_search_root.py -v
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kenforma.config import (
    DEFAULT_ORGANISATION,
    current_search_root,
    find_config_file,
    organisation_name,
    searching_from,
)
from kenforma.runner import KenformaRunner


ORG = 'Acme Rocketworks'

PART = """# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, inch
from kenforma.part import Part, Material
units = UnitSystem('inch', 'degree')
part = Part(name='widget', units=units, material=Material.steel())
@part.sketch(part.XY_plane, name='sk')
def sk(s):
    s.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                (2 * inch, 1 * inch)], name='o')
    return s
part.extrude(sk, depth=0.25 * inch, name='Body')
"""

#: Records what the two output-bound defaults resolve to *while the file
#: is running*, which is the only moment that matters — a dataclass
#: default is read at construction.
DRAWING = """
from kenforma.drawing import Drawing, Sheet, DrawingMetadata
from kenforma.export.step import StepExportConfig
d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(title='Widget'))
d.load_part(__file__, 'widget.kenforma')
step_organization = StepExportConfig().organization
"""


@pytest.fixture
def project(tmp_path) -> Path:
    """A project tree with a name of its own, nested so the walk has
    somewhere to walk from."""
    root = tmp_path / 'proj'
    (root / 'parts').mkdir(parents=True)
    (root / 'kenforma.toml').write_text(
        f'[organisation]\nname = "{ORG}"\n', encoding='utf-8')
    (root / 'parts' / 'widget.kenforma').write_text(PART, encoding='utf-8')
    (root / 'parts' / 'widget.kendraw').write_text(DRAWING, encoding='utf-8')
    return root


@pytest.fixture
def elsewhere(tmp_path, monkeypatch) -> Path:
    """A working directory outside any project — the shell the bug
    needed. Its own tree has no kenforma.toml at any depth."""
    cwd = tmp_path / 'elsewhere'
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    assert find_config_file(cwd) is None
    return cwd


# ── The bug, and that it is gone ─────────────────────────────────────────────

class TestAFileRunFromAnotherDirectoryFindsItsOwnProject:

    def test_the_drawing_is_stamped_with_the_projects_name(
            self, project, elsewhere):
        result = KenformaRunner().run(
            str(project / 'parts' / 'widget.kendraw'))
        assert result.errors == [], result.errors
        assert result.namespace['d'].metadata.customer == ORG

    def test_the_step_header_is_too(self, project, elsewhere):
        """The other value that reaches an outside reader. Read inside
        the run, because a dataclass default is resolved when the object
        is built and the .kendraw is what builds it."""
        result = KenformaRunner().run(
            str(project / 'parts' / 'widget.kendraw'))
        assert result.errors == [], result.errors
        assert result.namespace['step_organization'] == ORG

    def test_a_part_file_scopes_it_the_same_way(self, project, elsewhere):
        source = (project / 'parts' / 'widget.kenforma').read_text(encoding='utf-8')
        probe = project / 'parts' / 'probe.kenforma'
        probe.write_text(
            source + '\nfrom kenforma.config import organisation_name\n'
                     'seen = organisation_name()\n', encoding='utf-8')
        result = KenformaRunner().run(str(probe))
        assert result.errors == [], result.errors
        assert result.namespace['seen'] == ORG

    def test_without_the_scope_it_would_have_been_the_placeholder(
            self, project, elsewhere):
        """The control. This is what every one of the assertions above
        returned before the runner scoped the search."""
        assert organisation_name() == DEFAULT_ORGANISATION

    def test_kenforma_draw_finds_it_too(self, project, elsewhere, tmp_path):
        """The CLI path is a different runner — ``runpy`` in
        ``kenforma/drawing/_runner.py``, not ``KenformaRunner`` — and it
        is the documented way to produce a sheet. Fixing only the
        preview would have left every released drawing stamped with the
        placeholder."""
        from kenforma.drawing._runner import draw_kendraw_file

        result = draw_kendraw_file(
            str(project / 'parts' / 'widget.kendraw'),
            out=tmp_path / 'out.svg')
        assert result.errors == [], result.errors
        assert result.drawing.metadata.customer == ORG


# ── The scope is a scope ─────────────────────────────────────────────────────

class TestTheSearchRootIsScopedAndRestored:

    def test_nothing_is_set_by_default(self):
        assert current_search_root() is None

    def test_the_run_does_not_leak_its_root(self, project, elsewhere):
        KenformaRunner().run(str(project / 'parts' / 'widget.kendraw'))
        assert current_search_root() is None
        assert organisation_name() == DEFAULT_ORGANISATION

    def test_a_failing_run_does_not_leak_it_either(self, project, elsewhere):
        """The case a plain set-and-restore gets wrong. A .kenforma that
        raises must not leave the next run searching from its
        directory."""
        broken = project / 'parts' / 'broken.kenforma'
        broken.write_text('raise RuntimeError("boom")\n', encoding='utf-8')
        result = KenformaRunner().run(str(broken))
        assert result.errors != []
        assert current_search_root() is None

    def test_the_context_manager_restores_a_nested_value(self, tmp_path):
        outer, inner = tmp_path / 'a', tmp_path / 'b'
        outer.mkdir(); inner.mkdir()
        with searching_from(outer):
            assert current_search_root() == outer
            with searching_from(inner):
                assert current_search_root() == inner
            assert current_search_root() == outer
        assert current_search_root() is None

    def test_none_restores_the_working_directory_default(self, project,
                                                         elsewhere):
        with searching_from(project):
            assert organisation_name() == ORG
            with searching_from(None):
                assert organisation_name() == DEFAULT_ORGANISATION

    def test_it_survives_an_exception_in_the_body(self, tmp_path):
        with pytest.raises(ValueError):
            with searching_from(tmp_path):
                raise ValueError('boom')
        assert current_search_root() is None

    def test_one_thread_does_not_see_another_threads_root(self, project):
        """Why a ContextVar rather than a module global: the UI runs a
        file on a worker thread, and a global set there would follow
        every other thread out of the run."""
        import threading

        seen = {}

        def worker():
            seen['before'] = current_search_root()
            with searching_from(project):
                seen['inside'] = current_search_root()

        with searching_from(Path(os.sep)):
            thread = threading.Thread(target=worker)
            thread.start()
            thread.join()
            assert current_search_root() == Path(os.sep)

        assert seen['before'] is None      # not the caller's root
        assert seen['inside'] == project


# ── An explicit start still wins, and nothing else moved ─────────────────────

class TestTheOlderBehaviourIsIntact:

    def test_an_explicit_start_beats_the_scope(self, project, tmp_path):
        other = tmp_path / 'other'
        other.mkdir()
        (other / 'kenforma.toml').write_text(
            '[organisation]\nname = "Other Co"\n', encoding='utf-8')
        with searching_from(project):
            assert organisation_name(other) == 'Other Co'

    def test_with_no_scope_it_still_reads_the_working_directory(
            self, project, monkeypatch):
        monkeypatch.chdir(project / 'parts')
        assert organisation_name() == ORG

    def test_a_directory_with_no_config_still_gets_the_placeholder(
            self, elsewhere):
        """Scoping the search somewhere that has no kenforma.toml is
        not an error; it is the shipped default, and the placeholder is
        what says so."""
        with searching_from(elsewhere):
            assert organisation_name() == DEFAULT_ORGANISATION

    def test_find_config_file_still_takes_a_file_path(self, project):
        found = find_config_file(project / 'parts' / 'widget.kenforma')
        assert found == project / 'kenforma.toml'
