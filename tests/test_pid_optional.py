"""Graphviz and pyDEXPI paths. Skip cleanly when the tools are absent."""

from __future__ import annotations

import pytest

pytest.importorskip('networkx')
pytest.importorskip('yaml')

from kenforma.pid.deps import graphviz_dot, pydexpi_available
from kenforma.pid.layout import build_layout
from kenforma.pid.model import load_project

from tests.test_pid_checks import mini_loop


@pytest.mark.skipif(graphviz_dot() is None, reason='Graphviz dot is not on PATH')
def test_graphviz_layout_engine():
    layout = build_layout(mini_loop(), prefer_graphviz=True)
    assert layout.engine == 'graphviz'
    assert {symbol.tag for symbol in layout.symbols} == {
        tag.tag for tag in mini_loop().live_tags()
    }


def test_fallback_layout_without_graphviz():
    layout = build_layout(mini_loop(), prefer_graphviz=False)
    assert layout.engine == 'fallback'
    assert len(layout.symbols) == 7


@pytest.mark.skipif(not pydexpi_available(), reason='pydexpi is not installed')
def test_pydexpi_export(tmp_path):
    from kenforma.pid.dexpi import XML_NAME, export_dexpi
    message = export_dexpi(mini_loop(), tmp_path)
    assert 'wrote' in message
    assert (tmp_path / XML_NAME).is_file()
    assert (tmp_path / XML_NAME).stat().st_size > 0
    text = (tmp_path / XML_NAME).read_text(encoding='utf-8')
    for tag in ('TK-1001', 'P-1001', 'V-1001', 'PSV-1001'):
        assert tag in text


def test_pydexpi_skip_message(tmp_path, monkeypatch):
    import kenforma.pid.dexpi as dexpi
    monkeypatch.setattr(dexpi, 'pydexpi_available', lambda: False)
    message = dexpi.export_dexpi(mini_loop(), tmp_path)
    assert 'pyDEXPI is not installed' in message
    assert (tmp_path / dexpi.SKIP_NAME).is_file()


def test_graphviz_skip_stays_out_of_the_process_notes(monkeypatch):
    """#4462 QA2 LOW: the Graphviz-missing message is a tool message, not a drawing note."""
    import kenforma.pid.layout as layout_mod
    from kenforma.pid.deps import GRAPHVIZ_SKIP
    monkeypatch.setattr(layout_mod, 'graphviz_dot', lambda: None)
    project = mini_loop()
    layout = build_layout(project, prefer_graphviz=True)
    assert layout.engine == 'fallback'
    assert layout.notes == [note.text for note in project.notes]
    assert GRAPHVIZ_SKIP not in layout.notes
    assert layout.engine_note == GRAPHVIZ_SKIP
    texts = [label.text for label in layout.labels]
    assert not any(GRAPHVIZ_SKIP in text for text in texts)
    footer = [label.text for label in layout.labels if label.kind == 'footer']
    assert len(footer) == 1
    assert footer[0].startswith(f'Layout: fallback ({layout_mod.GRAPHVIZ_FOOTER})')


def test_no_engine_note_when_graphviz_not_preferred():
    layout = build_layout(mini_loop(), prefer_graphviz=False)
    assert layout.engine_note == ''
    footer = [label.text for label in layout.labels if label.kind == 'footer']
    assert footer[0].startswith('Layout: fallback  ·')
