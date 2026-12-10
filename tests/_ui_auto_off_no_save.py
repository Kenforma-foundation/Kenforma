"""Shared Auto-off no-save harness (#3183 / #3221 / #3226)."""

from __future__ import annotations


def count_saves(window, monkeypatch):
    """Wrap ``save_document`` and record each call's ``modal`` flag."""
    calls = []
    real = window.save_document

    def counted(*, modal=True):
        calls.append(modal)
        return real(modal=modal)

    monkeypatch.setattr(window, 'save_document', counted)
    return calls


def arm_dirty_named(window, tmp_path, source, *, name='plate.kenforma',
                    auto=False):
    """A named file whose editor buffer is dirty. Auto as requested."""
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    window._file_path = path
    window._editor.setText(source)
    window._dirty = True
    window._update_title()
    window._auto_run_cb.setChecked(auto)
    return path
