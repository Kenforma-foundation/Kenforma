"""
tests/test_export_path.py
=========================
Qt-free Export ▸ STEP / IGES file-name helpers.
"""

from __future__ import annotations

from kenforma.ui.export_path import (
    default_export_path,
    export_written_message,
    suffix_was_added,
    with_export_suffix,
)


class TestWithExportSuffix:
    def test_appends_when_missing(self, tmp_path):
        assert with_export_suffix(tmp_path / 'housing', '.igs') == (
            tmp_path / 'housing.igs')
        assert with_export_suffix(tmp_path / 'housing', 'step') == (
            tmp_path / 'housing.step')

    def test_keeps_an_existing_suffix(self, tmp_path):
        assert with_export_suffix(tmp_path / 'housing.iges', '.igs') == (
            tmp_path / 'housing.iges')
        assert with_export_suffix(tmp_path / 'housing.stp', '.step') == (
            tmp_path / 'housing.stp')

    def test_a_versioned_stem_keeps_the_dot_and_gets_igs(self, tmp_path):
        assert with_export_suffix(tmp_path / 'housing.v2', '.igs') == (
            tmp_path / 'housing.v2.igs')

    def test_a_step_name_in_the_iges_dialog_becomes_igs(self, tmp_path):
        assert with_export_suffix(tmp_path / 'a.step', '.igs') == (
            tmp_path / 'a.igs')

    def test_a_trailing_dot_does_not_double(self, tmp_path):
        assert with_export_suffix(tmp_path / 'housing.', '.igs') == (
            tmp_path / 'housing.igs')


class TestDefaultExportPath:
    def test_uses_the_part_name(self, tmp_path):
        assert default_export_path(tmp_path, 'bracket', '.igs') == (
            tmp_path / 'bracket.igs')

    def test_blank_name_is_part(self, tmp_path):
        assert default_export_path(tmp_path, '', '.step') == (
            tmp_path / 'part.step')


class TestSuffixWasAdded:
    def test_only_when_we_appended(self, tmp_path):
        raw = tmp_path / 'housing'
        final = with_export_suffix(raw, '.igs')
        assert suffix_was_added(raw, final)
        assert not suffix_was_added(final, final)

    def test_a_replaced_family_counts_as_added(self, tmp_path):
        raw = tmp_path / 'a.step'
        final = with_export_suffix(raw, '.igs')
        assert suffix_was_added(raw, final)


class TestExportWrittenMessage:
    def test_the_basename_is_first(self, tmp_path):
        path = tmp_path / 'a.igs'
        text = export_written_message(path, 1234)
        assert text.startswith('Wrote a.igs\n')
        assert str(path) in text
        assert '1,234 bytes' in text
