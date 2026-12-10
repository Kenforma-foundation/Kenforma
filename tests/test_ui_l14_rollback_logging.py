"""
Rollback seam logs a restore or rebuild that raises (#3921 / #3925 / #3926).

Fake hosts only. No QApplication. caplog only — the root logger is not
configured. A rollback failure now propagates instead of being swallowed;
that pin is the raising-runner case below.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_pipe_flange import (
    PipeFlangeSpec,
    apply_pipe_flange_to_window,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_REBUILD_RAISED,
    ROLLBACK_RESTORE_RAISED,
    roll_back_edit,
)
from kenforma.ui.source_undo import SourceUndoStack

SEAM_LOGGER = 'kenforma.ui.rebuild_after_edit'

BEFORE = '# Classification: UNCONTROLLED\npart = Part(name="pad")\n'
AFTER = BEFORE + '# after the failed write\n'

PIPE_SEAM_REFUSAL = 'The feature tree is unchanged. l14 seam boom'

EMPTY_MM_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='flange',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _seam_records(caplog):
    return [rec for rec in caplog.records if rec.name == SEAM_LOGGER]


class BufferHost:
    """No feature-undo stack. Restore goes through editor.setText."""

    def __init__(self, text: str, *, dirty=False, raise_on_run=False):
        self._buffer = text
        self._source = text
        self._dirty = dirty
        self._raise_on_run = raise_on_run
        self.rebuilds = 0
        self._editor = SimpleNamespace(
            text=lambda: self._buffer,
            setText=self._set_text,
        )

    def _set_text(self, value: str) -> None:
        self._buffer = value

    def _run_now_after_edit(self):
        self.rebuilds += 1
        if self._raise_on_run:
            raise RuntimeError('l14 rollback boom')

    def _update_title(self):
        return None


class RestoreBoomHost:
    """No feature-undo stack. setText raises so _restore_buffer reaches it."""

    def __init__(self, text: str):
        self._source = text
        self._dirty = False
        self._editor = SimpleNamespace(
            text=lambda: text,
            setText=self._boom,
        )

    def _boom(self, value: str) -> None:
        raise RuntimeError('l14 restore boom')


class FlangeHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = EMPTY_MM_SOURCE, *, document_id='doc-a'):
        self._source = source
        self._part = _run(source)
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            go_to_line=lambda _line: None,
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = None
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            self._last_source_replace_error = 'replace refused'
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        raise RuntimeError('l14 seam boom')

    def _feature_source_undo(self):
        return self.stack

    def _update_title(self):
        return None

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


def test_rollback_message_literals():
    assert ROLLBACK_RESTORE_RAISED == (
        'Rollback could not restore the editor buffer.')
    assert ROLLBACK_REBUILD_RAISED == (
        'Rollback restored the buffer, but its rebuild raised.')


def test_failed_rebuild_logs_and_propagates(caplog):
    host = BufferHost(AFTER, dirty=True, raise_on_run=True)
    caplog.set_level('WARNING', logger=SEAM_LOGGER)
    with pytest.raises(RuntimeError, match='l14 rollback boom'):
        roll_back_edit(host, BEFORE, AFTER, prior_dirty=True, rebuild=True)
    assert host._editor.text() == BEFORE
    assert host._dirty is True
    records = _seam_records(caplog)
    assert len(records) == 1
    rec = records[0]
    assert rec.levelname == 'WARNING'
    assert rec.getMessage() == ROLLBACK_REBUILD_RAISED
    assert rec.getMessage() == (
        'Rollback restored the buffer, but its rebuild raised.')
    assert rec.exc_info is not None


def test_failed_restore_logs_and_propagates(caplog):
    host = RestoreBoomHost(AFTER)
    caplog.set_level('WARNING', logger=SEAM_LOGGER)
    with pytest.raises(RuntimeError, match='l14 restore boom'):
        roll_back_edit(host, BEFORE, AFTER, prior_dirty=True, rebuild=True)
    records = _seam_records(caplog)
    assert len(records) == 1
    rec = records[0]
    assert rec.levelname == 'WARNING'
    assert rec.getMessage() == ROLLBACK_RESTORE_RAISED
    assert rec.getMessage() == 'Rollback could not restore the editor buffer.'
    assert rec.exc_info is not None


def test_rebuild_false_and_clean_rollback_emit_no_record(caplog):
    caplog.set_level('WARNING', logger=SEAM_LOGGER)
    skipped = BufferHost(AFTER, dirty=True, raise_on_run=True)
    roll_back_edit(skipped, BEFORE, AFTER, prior_dirty=False, rebuild=False)
    assert skipped._editor.text() == BEFORE
    assert skipped._dirty is False
    assert skipped.rebuilds == 0
    assert _seam_records(caplog) == []

    caplog.clear()
    clean = BufferHost(AFTER, dirty=True)
    roll_back_edit(clean, BEFORE, AFTER, prior_dirty=True, rebuild=True)
    assert clean._editor.text() == BEFORE
    assert clean._dirty is True
    assert clean.rebuilds == 1
    assert _seam_records(caplog) == []


def test_pipe_flange_raising_runner_rolls_back_and_logs(caplog):
    host = FlangeHost()
    before = host._source
    prior_dirty = host._dirty
    spec = PipeFlangeSpec(
        nps='4',
        pressure_class=150,
        face_type='RF',
        bolt_clearance=None,
        name='',
        length_unit='mm',
    )
    caplog.set_level('WARNING', logger=SEAM_LOGGER)
    refused = apply_pipe_flange_to_window(host, spec)
    assert isinstance(refused, Refusal)
    assert str(refused) == PIPE_SEAM_REFUSAL
    assert str(refused) == 'The feature tree is unchanged. l14 seam boom'
    assert host._source == before
    assert host._source.encode() == before.encode()
    assert host._dirty is prior_dirty
    records = _seam_records(caplog)
    assert len(records) == 1
    rec = records[0]
    assert rec.levelname == 'WARNING'
    assert rec.getMessage() == ROLLBACK_REBUILD_RAISED
    assert rec.exc_info is not None
