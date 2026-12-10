"""
tests/test_step_header_occ.py
=============================
What a kenforma STEP file actually says about who made it.

``StepExportConfig`` has carried ``author`` and ``organization`` since
the exporter was written, both documented as *"written into STEP
header"*. Neither was. The writer set only ``write.step.schema`` and
``write.step.unit``, so every STEP file kenforma has ever exported
shipped OpenCASCADE's defaults::

    FILE_NAME('Open CASCADE Shape Model', <ts>, ('Author'),
              ('Open CASCADE'), ...)

A field that never reaches the file cannot carry the wrong value, which
is why the working-directory defect in ``organization`` — the one PR
#101 flagged from the drawings side — was invisible from the outside.

So the assertions here read the **file**. Checking the config object
would have passed against a writer that ignored it, which is exactly
what the writer was doing.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required to write STEP')


from kenforma.config import DEFAULT_ORGANISATION
from kenforma.export.step import StepExportConfig, export_step
from tests.step_header_fields import file_name_fields


def _bracket():
    from kenforma.color import ColorRegistry
    from kenforma.part import Part
    from kenforma.units import UnitSystem, inch

    part = Part(name='header_probe', units=UnitSystem('inch', 'degree'),
                registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def profile(sk):
        a = sk.point(0.0 * inch, 0.0 * inch)
        b = sk.point(6.0 * inch, 0.0 * inch)
        c = sk.point(6.0 * inch, 4.0 * inch)
        d = sk.point(0.0 * inch, 4.0 * inch)
        sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        sk.line(c, d, name='L3')
        sk.line(d, a, name='L4')

    part.extrude(profile, depth=2.0 * inch, name='Body')
    return part


def _file_name_record(text: str) -> str:
    """The FILE_NAME entity, newlines folded out so it reads as one line."""
    start = text.index('FILE_NAME')
    return ' '.join(text[start:text.index(';', start)].split())


def _export(tmp_path, part, config=None):
    out = tmp_path / 'probe.step'
    result = export_step(part, out, config=config)
    assert result.success, result.errors
    return _file_name_record(out.read_text(errors='replace', encoding='utf-8'))


@pytest.fixture
def project(tmp_path):
    """A project naming an organisation, with a part file inside it."""
    (tmp_path / 'kenforma.toml').write_text(
        '[organisation]\nname = "Probe Aerospace"\n', encoding='utf-8')
    part_file = tmp_path / 'parts' / 'widget.kenforma'
    part_file.parent.mkdir()
    part_file.write_text('# a part\n', encoding='utf-8')
    return part_file


class TestTheHeaderCarriesWhatTheConfigSays:
    def test_the_author_and_organisation_reach_the_file(self, tmp_path):
        record = _export(tmp_path, _bracket(), StepExportConfig(
            author='A. Duggleby', organization='Contract Machining Ltd'))
        assert 'A. Duggleby' in record
        assert 'Contract Machining Ltd' in record

    def test_the_part_name_reaches_the_file(self, tmp_path):
        assert 'header_probe' in _export(tmp_path, _bracket())

    def test_open_cascades_defaults_are_gone(self, tmp_path):
        """The regression this file exists for. These are the values
        every kenforma STEP export shipped before this change, and a
        writer that quietly stopped stamping the header would put them
        straight back."""
        record = _export(tmp_path, _bracket(), StepExportConfig(
            author='A. Duggleby', organization='Contract Machining Ltd'))
        assert 'Open CASCADE Shape Model' not in record
        assert "('Author')" not in record
        assert "('Open CASCADE')" not in record


class TestTheOrganisationFollowsThePartNotTheShell:
    @pytest.mark.parametrize('where', ['project', 'above', 'unrelated'])
    def test_every_working_directory_stamps_the_same_organisation(
            self, project, tmp_path_factory, monkeypatch, where):
        """End to end, from the three places a person runs a tool. The
        part belongs to "Probe Aerospace"; the shell does not know that
        and no longer needs to."""
        cwds = {
            'project':   project.parent.parent,
            'above':     project.parent.parent.parent,
            'unrelated': tmp_path_factory.mktemp('elsewhere'),
        }
        monkeypatch.chdir(cwds[where])

        part = _bracket()
        part._source_path = project          # what the runner attaches

        out_dir = tmp_path_factory.mktemp('out')
        assert 'Probe Aerospace' in _export(out_dir, part)

    def test_an_explicit_organisation_still_wins_from_inside_a_project(
            self, project, monkeypatch, tmp_path_factory):
        monkeypatch.chdir(project.parent)
        part = _bracket()
        part._source_path = project
        record = _export(tmp_path_factory.mktemp('out'), part,
                         StepExportConfig(organization='Contract Machining Ltd'))
        assert 'Contract Machining Ltd' in record
        assert 'Probe Aerospace' not in record


class TestTheShippedOrganisationReachesTheHeader:
    """FILE_NAME's organisation parameter, parsed out of HEADER.

    The author default is already Kenforma, so a search of the whole
    record would pass while the organisation field still said something
    else. These tests read the fourth parameter.
    """

    def test_the_default_organisation_is_kenforma(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        out = tmp_path / 'default.step'
        result = export_step(_bracket(), out)
        assert result.success, result.errors
        text = out.read_text(errors='replace', encoding='utf-8')
        fields = file_name_fields(text)
        assert fields['organization'] == [DEFAULT_ORGANISATION]
        assert fields['organization'] == ['Kenforma']
        assert fields['author'] == ['Kenforma']
        assert '<org name>' not in _header_text(text)

    def test_an_explicit_organisation_wins(self, tmp_path):
        out = tmp_path / 'user.step'
        result = export_step(
            _bracket(), out,
            config=StepExportConfig(organization='Acme Engineering'))
        assert result.success, result.errors
        text = out.read_text(errors='replace', encoding='utf-8')
        fields = file_name_fields(text)
        assert fields['organization'] == ['Acme Engineering']
        assert fields['author'] == ['Kenforma']
        assert '<org name>' not in _header_text(text)


def _header_text(text: str) -> str:
    start = text.upper().index('HEADER')
    end = text.upper().index('ENDSEC', start)
    return text[start:end]


class TestAHeaderFailureDoesNotFailTheExport:
    def test_the_file_is_still_written_when_the_header_raises(self, tmp_path,
                                                              monkeypatch):
        """The header is stamped after the geometry has transferred, so
        losing it is not worth losing the file over — a customer would
        rather have a STEP file with OCC's default header than no STEP
        file. The guard is deliberate, so it is asserted rather than
        left to be discovered when some OCC build changes an API."""
        from kenforma.export import step as step_module

        def boom(*_args, **_kwargs):
            raise RuntimeError('header unavailable on this OCC build')

        monkeypatch.setattr(step_module, '_resolved_organization', boom)

        out = tmp_path / 'headerless.step'
        assert export_step(_bracket(), out).success
        assert out.stat().st_size > 0
        # And it degrades to OCC's default rather than to nothing.
        assert 'Open CASCADE' in _file_name_record(
            out.read_text(errors='replace', encoding='utf-8'))
