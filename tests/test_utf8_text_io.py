"""Product text reads must survive a cp1252 locale (#3320).

``_drawing_source`` and ``check_format_spec_source_pins`` used
``Path.read_text()`` without encoding. On Windows that is cp1252, and a
UTF-8 file containing U+2550 (byte 0x90) raises UnicodeDecodeError.
This file forces ``Path.open`` to default to cp1252 so the same path
fails on main on a UTF-8 Linux box.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.drawing.commands import _drawing_source
from kenforma.geometry import format_spec
from kenforma.geometry.format_spec import check_format_spec_source_pins

BOX = '\u2550'  # ═ ; UTF-8 e2 95 90, and 0x90 is undefined in cp1252


def _force_path_open_cp1252(monkeypatch) -> None:
    """Make encoding-less Path.open() behave like Windows cp1252."""
    original = Path.open

    def open_cp1252(self, mode='r', buffering=-1, encoding=None, errors=None,
                    newline=None):
        # 3.12 Path.read_text() runs io.text_encoding(None) → 'locale'.
        if 'b' not in mode and encoding in (None, 'locale'):
            encoding = 'cp1252'
        return original(self, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(Path, 'open', open_cp1252)


def test_path_open_without_encoding_cannot_read_box_drawing(tmp_path, monkeypatch):
    """The locale stand-in really is cp1252: this is what fails on main."""
    path = tmp_path / 'box.txt'
    path.write_text(BOX, encoding='utf-8')
    _force_path_open_cp1252(monkeypatch)
    with pytest.raises(UnicodeDecodeError):
        path.read_text(encoding='locale')


def test_drawing_source_reads_utf8_box_drawings_on_cp1252(tmp_path, monkeypatch):
    path = tmp_path / 'sheet.kendraw'
    path.write_text(f'title = "{BOX}"\n', encoding='utf-8')
    _force_path_open_cp1252(monkeypatch)
    drawing = SimpleNamespace(
        kendraw_source=None,
        source_text=None,
        source_path=path,
    )
    text = _drawing_source(drawing)
    assert text is not None
    assert BOX in text


def test_format_spec_pins_read_utf8_box_drawings_on_cp1252(tmp_path, monkeypatch):
    (tmp_path / 'kenforma' / 'drawing' / 'binding').mkdir(parents=True)
    (tmp_path / 'kenforma' / 'export').mkdir(parents=True)
    (tmp_path / 'kenforma' / 'geometry').mkdir(parents=True)
    payload = f'# {BOX}\n'
    (tmp_path / 'kenforma' / 'drawing' / 'binding' / 'occ_attrs.py').write_text(
        payload, encoding='utf-8')
    (tmp_path / 'kenforma' / 'export' / 'step.py').write_text(
        payload, encoding='utf-8')
    (tmp_path / 'kenforma' / 'geometry' / '_propagation.py').write_text(
        payload, encoding='utf-8')
    monkeypatch.setattr(format_spec, '_REPO_ROOT', tmp_path)
    _force_path_open_cp1252(monkeypatch)
    findings = check_format_spec_source_pins()
    assert isinstance(findings, list)
