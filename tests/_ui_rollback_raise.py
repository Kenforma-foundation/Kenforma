"""Inject a raising rollback restore or rebuild on a real window.

Adapted from the #3928 reviewer probe. ``load_part`` is restored to the
real viewport method. The post-edit buffer fails through the real
runner result; the rollback then raises.
"""

from kenforma.runner import KenformaRunner

SEAM_LOGGER = 'kenforma.ui.rebuild_after_edit'
REBUILD_MODES = ('rebuild_runtime', 'rebuild_oserror')
RESTORE_MODES = ('restore_runtime', 'restore_keyerror')
H1_MODES = ('rebuild_oserror', 'restore_keyerror')


def restore_load_part(window) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)


def seam_warnings(caplog):
    return [
        rec for rec in caplog.records
        if rec.name == SEAM_LOGGER and rec.levelname == 'WARNING'
    ]


def arm_rollback_raise(window, monkeypatch, before, mode, err, ok_result):
    restore_load_part(window)
    real = KenformaRunner().run_source

    def runner(src, **k):
        if src != before and window._editor.text() == src:
            return ok_result(success=False, errors=[err])
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', runner)
    if mode.startswith('rebuild_'):
        orig = window._run_now_after_edit
        calls = []
        exc = RuntimeError if mode == 'rebuild_runtime' else OSError

        def wrapped():
            calls.append(1)
            if len(calls) >= 2:
                raise exc('l14 rollback boom')
            return orig()

        monkeypatch.setattr(
            window, '_run_now_after_edit', wrapped, raising=False)
    if mode.startswith('restore_'):
        exc = RuntimeError if mode == 'restore_runtime' else KeyError

        def boom(*a, **k):
            raise exc('l14 restore boom')

        monkeypatch.setattr(
            'kenforma.ui.rebuild_after_edit._restore_buffer', boom)
