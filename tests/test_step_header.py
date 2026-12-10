"""
tests/test_step_header.py
=========================
Which organisation a STEP export stamps, and where it looks to decide.

``kenforma.toml``'s own comment says it is found "the way git finds
.git, by walking up from the file being run", so that "two people
working on the same repository stamp identical output". That did not
hold for a STEP export: ``StepExportConfig.organization`` resolved
through a ``default_factory``, which reads from the *working directory*,
because a bare dataclass has no idea which part it is about to be used
for. PR #101 fixed the same defect for a drawing's title block; this is
the export side of it, and the resolution logic is tested here.

Whether the value then reaches the file is a separate question with a
separate answer, and it lives in ``tests/test_step_header_occ.py``:
until this round nothing wrote these fields at all.

Nothing here needs OCC — the resolution is dataclass and path logic.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.config import DEFAULT_ORGANISATION, organisation_name
from kenforma.export.step import (
    StepExportConfig,
    _part_source_path,
    _resolved_organization,
)
from tests.step_header_fields import file_name_fields


class _Part:
    """Stand-in for a Part: the exporter reads only these two off it."""

    def __init__(self, name='widget', source_path=None):
        self.name = name
        if source_path is not None:
            self._source_path = source_path


@pytest.fixture
def project(tmp_path):
    """A project directory with a ``kenforma.toml`` and a part inside it."""
    (tmp_path / 'kenforma.toml').write_text(
        '[organisation]\nname = "Probe Aerospace"\n', encoding='utf-8')
    nested = tmp_path / 'parts'
    nested.mkdir()
    part_file = nested / 'widget.kenforma'
    part_file.write_text('# a part\n', encoding='utf-8')
    return part_file


class TestTheConfigRecordsWhereItsValueCameFrom:
    def test_an_unset_organization_still_resolves_to_a_string(self):
        """Three existing tests read ``StepExportConfig().organization``
        and compare it to ``organisation_name()``. Resolving in
        ``__post_init__`` rather than a factory keeps that true — the
        field is not left as ``None`` for callers to trip over."""
        config = StepExportConfig()
        assert isinstance(config.organization, str)
        assert config.organization == organisation_name()
        assert config.organization_from_config is True

    def test_an_explicit_organization_is_kept_and_marked(self):
        config = StepExportConfig(organization='Contract Machining Ltd')
        assert config.organization == 'Contract Machining Ltd'
        assert config.organization_from_config is False

    def test_an_explicit_value_equal_to_the_configured_one_still_counts(self):
        """The reason for a flag rather than a string comparison. A
        caller who types the project's own name has still chosen it, and
        must not have it silently re-resolved against some other
        project's ``kenforma.toml``."""
        config = StepExportConfig(organization=organisation_name())
        assert config.organization_from_config is False


class TestTheOrganisationFollowsThePartNotTheShell:
    def test_it_resolves_from_the_parts_own_project(self, project, monkeypatch,
                                                    tmp_path):
        """The point of the change. The part lives in a project naming
        "Probe Aerospace"; the shell is somewhere else entirely."""
        elsewhere = tmp_path.parent
        monkeypatch.chdir(elsewhere)
        part = _Part(source_path=project)
        assert _resolved_organization(part, StepExportConfig()) == 'Probe Aerospace'

    def test_every_working_directory_gives_the_same_answer(self, project,
                                                           monkeypatch):
        """"Two people working on the same repository stamp identical
        output" — the property `kenforma.toml` claims for itself, over
        the three places a person actually runs a tool from: the project
        root, one directory up, and somewhere unrelated."""
        part = _Part(source_path=project)
        seen = set()
        for cwd in (project.parent.parent, project.parent.parent.parent,
                    Path('/tmp')):
            monkeypatch.chdir(cwd)
            seen.add(_resolved_organization(part, StepExportConfig()))
        assert seen == {'Probe Aerospace'}

    def test_an_explicit_organization_is_never_re_resolved(self, project,
                                                           monkeypatch):
        monkeypatch.chdir(project.parent)
        part = _Part(source_path=project)
        config = StepExportConfig(organization='Contract Machining Ltd')
        assert _resolved_organization(part, config) == 'Contract Machining Ltd'

    def test_a_part_with_no_source_keeps_the_working_directory_answer(
            self, project, monkeypatch):
        """A part built in a test, a notebook or the REPL has no file to
        walk up from. That is the one case where the working directory
        is the best available answer, and it keeps it."""
        monkeypatch.chdir(project.parent)
        part = _Part()
        assert _part_source_path(part) is None
        config = StepExportConfig()
        assert _resolved_organization(part, config) == config.organization

    def test_a_part_outside_any_project_gets_the_placeholder(self, tmp_path,
                                                             monkeypatch,
                                                             project):
        """Walking up from a file with no ``kenforma.toml`` above it
        finds nothing, and the placeholder is the honest answer — not
        whatever project the shell happens to be sitting in."""
        monkeypatch.chdir(project.parent)          # inside Probe Aerospace
        orphan = tmp_path.parent / 'orphan_widget.kenforma'
        orphan.write_text('# no project above me\n', encoding='utf-8')
        stray = _Part(source_path=orphan)
        resolved = _resolved_organization(stray, StepExportConfig())
        assert resolved != 'Probe Aerospace'
        assert resolved == DEFAULT_ORGANISATION


class TestTheRunnerHandsThePathOver:
    def test_the_attribute_the_exporter_reads_is_the_one_it_sets(self):
        """A contract between two files, asserted so a rename in either
        does not quietly turn the resolution back into a cwd lookup.
        ``kenforma/runner.py`` sets ``part._source_path`` beside
        ``part._classification``; ``_part_source_path`` reads it."""
        source = Path('/projects/thing/widget.kenforma')
        assert _part_source_path(_Part(source_path=source)) == source

    def test_the_runner_sets_it(self):
        import inspect

        from kenforma import runner

        body = inspect.getsource(runner)
        assert 'part._source_path' in body, (
            'the runner no longer attaches the part source path, so a '
            'STEP export has nothing to resolve the organisation from')


class TestFileNameParsingReadsTheHeader:
    def test_organization_is_the_fourth_field_not_a_data_entity(self):
        sample = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION((''),'2;1');
FILE_NAME('part','2026-09-26T00:00:00',('Kenforma'),('O''Brien Machining'),
'preprocessor','origin','auth');
FILE_SCHEMA(('AP214'));
ENDSEC;
DATA;
FILE_NAME('not this','x',('nope'),('Wrong Co'),'','','');
ENDSEC;
END-ISO-10303-21;
"""
        fields = file_name_fields(sample)
        assert fields['organization'] == ["O'Brien Machining"]
        assert fields['author'] == ['Kenforma']
        assert fields['name'] == ['part']
        assert fields['time_stamp'] == ['2026-09-26T00:00:00']
