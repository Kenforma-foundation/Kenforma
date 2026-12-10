"""
tests/test_ui_dialog_dirs.py
============================
Pure-Python tests for where the file dialogs open.

No PyQt6 import: ``kenforma.ui._dialog_dirs`` holds the rules and the
main window only supplies QSettings values to them, so the priority
order and the failure handling are testable headlessly.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.ui._dialog_dirs import (
    dir_to_remember,
    document_start_dir,
    export_start_dir,
    is_usable_dir,
)


@pytest.fixture
def dirs(tmp_path):
    """Two real directories and a file inside the first."""
    docs = tmp_path / 'designs'
    exports = tmp_path / 'step-out'
    docs.mkdir()
    exports.mkdir()
    part = docs / 'bracket.kenforma'
    part.write_text('# a part\n', encoding='utf-8')
    return {'docs': docs, 'exports': exports, 'part': part,
            'missing': tmp_path / 'gone'}


# ── is_usable_dir ─────────────────────────────────────────────────────────────

class TestIsUsableDir:

    def test_an_existing_directory_is_usable(self, dirs):
        assert is_usable_dir(dirs['docs'])
        assert is_usable_dir(str(dirs['docs']))

    def test_a_missing_directory_is_not(self, dirs):
        assert not is_usable_dir(dirs['missing'])

    def test_a_file_is_not_a_directory(self, dirs):
        assert not is_usable_dir(dirs['part'])

    def test_empty_and_none_are_not_usable(self):
        assert not is_usable_dir('')
        assert not is_usable_dir(None)

    def test_a_malformed_path_is_refused_rather_than_raising(self):
        # An embedded NUL raises ValueError from the OS layer on Linux.
        assert not is_usable_dir('bad\x00path')


# ── document_start_dir ────────────────────────────────────────────────────────

class TestDocumentStartDir:

    def test_the_open_file_wins(self, dirs):
        result = document_start_dir(
            current_file=dirs['part'],
            stored=dirs['exports'],
            projects_dir=dirs['missing'],
        )
        assert result == str(dirs['docs'])

    def test_the_stored_dir_is_used_with_no_open_file(self, dirs):
        result = document_start_dir(
            current_file=None, stored=dirs['exports'],
            projects_dir=dirs['docs'],
        )
        assert result == str(dirs['exports'])

    def test_a_stale_stored_dir_falls_through(self, dirs):
        """A remembered folder can vanish between sessions."""
        result = document_start_dir(
            current_file=None, stored=dirs['missing'],
            projects_dir=dirs['docs'],
        )
        assert result == str(dirs['docs'])

    def test_projects_dir_is_the_last_resort(self, dirs):
        result = document_start_dir(projects_dir=dirs['docs'])
        assert result == str(dirs['docs'])

    def test_the_projects_dir_is_used_even_if_it_does_not_exist_yet(self, dirs):
        """The app creates it on demand, so it is a valid answer."""
        assert document_start_dir(projects_dir=dirs['missing']) == \
            str(dirs['missing'])

    def test_everything_unusable_yields_empty(self):
        assert document_start_dir() == ''

    def test_a_bare_filename_yields_its_relative_parent(self, dirs):
        """Documented rather than guarded against: a current_file is
        always an absolute path from the open/save flow, but if a bare
        name ever arrived, '.' is the honest parent and Qt treats it as
        the working directory."""
        assert document_start_dir(current_file='bracket.kenforma') == '.'


# ── export_start_dir ──────────────────────────────────────────────────────────

class TestExportStartDir:

    def test_the_remembered_export_dir_wins(self, dirs):
        result = export_start_dir(
            stored_export=dirs['exports'], document_dir=dirs['docs'],
        )
        assert result == str(dirs['exports'])

    def test_the_first_export_starts_at_the_document_dir(self, dirs):
        """Before there is an export memory, opening at the process's
        working directory is what the old behaviour did and what this
        replaces."""
        result = export_start_dir(stored_export='', document_dir=dirs['docs'])
        assert result == str(dirs['docs'])

    def test_a_stale_export_dir_falls_back_to_the_document_dir(self, dirs):
        result = export_start_dir(
            stored_export=dirs['missing'], document_dir=dirs['docs'],
        )
        assert result == str(dirs['docs'])

    def test_no_candidates_yields_empty(self):
        assert export_start_dir() == ''

    def test_the_export_dir_is_independent_of_the_document_dir(self, dirs):
        """The whole point of the separate key: exporting must not send
        the next Open dialog to the STEP folder."""
        assert export_start_dir(stored_export=dirs['exports'],
                                document_dir=dirs['docs']) != \
            document_start_dir(current_file=dirs['part'])


# ── dir_to_remember ───────────────────────────────────────────────────────────

class TestDirToRemember:

    def test_returns_the_parent_directory_of_a_file(self, dirs):
        assert dir_to_remember(dirs['part']) == str(dirs['docs'].resolve())

    def test_works_for_a_path_that_does_not_exist_yet(self, dirs):
        """A Save As target does not exist when we remember its folder."""
        target = dirs['exports'] / 'bracket.step'
        assert dir_to_remember(target) == str(dirs['exports'].resolve())

    def test_resolves_symlinks(self, tmp_path, dirs):
        link = tmp_path / 'link-to-designs'
        try:
            link.symlink_to(dirs['docs'], target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip('symlinks unavailable on this filesystem')
        assert dir_to_remember(link / 'bracket.kenforma') == \
            str(dirs['docs'].resolve())

    def test_none_and_empty_return_none(self):
        assert dir_to_remember(None) is None
        assert dir_to_remember('') is None

    def test_a_relative_path_resolves_against_the_working_directory(self):
        """resolve() is what makes the stored value usable next session,
        so a relative input has to come back absolute."""
        result = dir_to_remember('sub/bracket.kenforma')
        assert result is not None
        assert Path(result).is_absolute()
        assert result.endswith('sub')

    def test_the_guard_returns_none_when_resolution_raises(self):
        """The OSError/ValueError guard exists for filesystems where
        resolve() throws; None means 'leave the stored value alone',
        which is never worth failing a save or an export over."""
        class Exploding:
            def __fspath__(self):
                raise OSError('filesystem said no')
        assert dir_to_remember(Exploding()) is None


# ── The main window's use of them ─────────────────────────────────────────────

class TestMainWindowContract:
    """How the main window uses these helpers.

    Read as text off disk rather than by importing the module: importing
    ``kenforma.ui.mainwindow`` needs PyQt6, and these assertions are
    about source content, so reading the file keeps them running on
    every tier instead of only where Qt is installed.
    """

    @staticmethod
    def _method_source(name: str) -> str:
        """The body of one method of KenformaMainWindow, by name."""
        text = (Path(__file__).parent.parent / 'kenforma' / 'ui'
                / 'mainwindow.py').read_text(encoding='utf-8')
        marker = f'    def {name}(self'
        start = text.index(marker)
        # Up to the next method at the same indentation.
        nxt = text.find('\n    def ', start + len(marker))
        return text[start:nxt if nxt != -1 else len(text)]

    def test_export_uses_its_own_settings_key(self):
        assert "'lastExportDir'" in self._method_source('_export_dir')

    def test_export_dialog_no_longer_hardcodes_an_empty_start_dir(self):
        source = self._method_source('_export_step')
        chooser = self._method_source('_choose_export_path')
        assert '_choose_export_path' in source
        assert 'self._export_dir()' in chooser
        assert "'Export STEP', ''" not in source
        assert "'Export STEP', ''" not in chooser

    def test_the_export_dir_is_only_remembered_on_success(self):
        source = self._method_source('_export_step')
        assert source.index('if result.success') < \
            source.index('_remember_export_dir')

    def test_document_and_export_keys_are_distinct(self):
        """Exporting must not move where the Open dialog starts."""
        open_source = self._method_source('_start_dir')
        assert 'lastOpenDir' in open_source
        assert 'lastExportDir' not in open_source


class TestExportImports:
    """The names ``_export_step`` imports have to exist where it looks.

    They did not: it imported ``ExportUnavailableError`` from the
    ``kenforma.export`` package, whose ``__all__`` carries only
    ``StepExporter`` and ``export_step``, so every click on Export →
    STEP raised ImportError out of a Qt slot before reaching anything
    else. Nothing caught it because no test executed the method — the
    contract tests above read the source.
    """

    def test_the_names_resolve_where_the_method_imports_them(self):
        from kenforma.export import (            # noqa: F401
            ExportUnavailableError, ITARViolationError, export_step,
        )

    def test_itar_violation_is_not_caught_by_the_unavailable_arm(self):
        """They are siblings, so ITARViolationError needs its own
        except arm; a single arm would let it escape the slot."""
        from kenforma.export.step import (
            ExportUnavailableError, ITARViolationError,
        )
        assert not issubclass(ITARViolationError, ExportUnavailableError)

    def test_the_method_imports_from_the_package(self):
        """Round seven inverted this. It used to assert the opposite --
        that the method reached past the package into
        kenforma.export.step -- because the package's __all__ carried
        only StepExporter and export_step, so the obvious import raised
        ImportError on every click. The package re-exports the error
        types now, and tests/test_ui_menu_imports.py executes this
        import rather than reading it."""
        source = TestMainWindowContract._method_source('_export_step')
        assert 'from kenforma.export import' in source
        assert 'from kenforma.export.step import' not in source

    def test_the_package_hands_back_the_module_s_own_types(self):
        """A re-export that is a different class would be worse than no
        re-export: the except arm would stop catching what step.py
        raises."""
        import kenforma.export as pkg
        from kenforma.export import step
        assert pkg.ExportUnavailableError is step.ExportUnavailableError
        assert pkg.ITARViolationError is step.ITARViolationError
        assert pkg.BooleanBuildError is step.BooleanBuildError
        assert issubclass(pkg.BooleanBuildError, step.FeatureBuildError)

    def test_the_method_handles_an_export_control_refusal(self):
        source = TestMainWindowContract._method_source('_export_step')
        assert 'except ITARViolationError' in source
