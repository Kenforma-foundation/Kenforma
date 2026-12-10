"""Sweep captions and the create block follow the file's length unit.

``display_length_unit`` reports the canonical kind (``'meter'`` for both
``import meter`` and ``meter as m``, ``'um'`` for micrometres). On main
``sweep_dialog`` put that raw kind into every caption (``Length (meter)``,
``Radius (um)``, ``x (inch)``) while Pattern (#4444) and Conic (#4449)
say ``(m)`` / ``(µm)`` / ``(in)``. Worse, the create block wrote the
canonical kind as the multiplier, so placing a helix or polyline sweep in
a ``meter as m`` file wrote ``radius=0.02 * meter``: ``meter`` is not
bound there and the file stops with ``NameError``. Captions now go
through ``unit_label`` and the create block writes the bound spelling
(``resolve_bound_spelling``). The edit path already wrote ``* m``.
Offscreen.

=====  =============================================  =========================
id     mutant                                          killed by
=====  =============================================  =========================
mA     create block writes the raw kind again          ``*_bound_spelling*``,
                                                       ``test_window_place_*``
mB     ``unit_label('meter')`` returns ``'meter'``     ``test_unit_label``,
                                                       ``*_captions*[meter*]``
mC     ``unit_label('um')`` returns ``'um'``           ``test_unit_label``,
                                                       ``*_captions*[um]``
mD     Edit-sweep length row keeps the raw kind        ``test_length_form_*``
=====  =============================================  =========================
"""
from __future__ import annotations

import ast
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QFormLayout, QLabel,
)

from kenforma.ui import sweep_dialog  # noqa: E402
from kenforma.ui.feature_edit import SweepEdit  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sweep_dialog import (  # noqa: E402
    SweepDialog,
    SweepPlaceDialog,
    append_sweep_source,
    unit_label,
)

from ._ui_window import closing, without_gl  # noqa: E402

HEAD = (
    "from kenforma.part import Part\n"
    "from kenforma.units import {imp}\n"
    "part = Part(name='coil')\n"
)
# (import line, display kind, spelling the file binds)
FILES = {
    'meter': ('meter', 'meter', 'meter'),
    'meter as m': ('meter as m', 'meter', 'm'),
    'um': ('um', 'um', 'um'),
    'mm': ('mm', 'mm', 'mm'),
    'inch': ('inch', 'inch', 'inch'),
}
LABEL = {'meter': 'm', 'meter as m': 'm', 'um': '\u00b5m', 'mm': 'mm',
         'inch': 'in'}


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _bound_names(text):
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom):
            names.update(a.asname or a.name for a in node.names)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.add(t.id)
    return names


def _multipliers(text):
    out = set()
    for node in ast.walk(ast.parse(text)):
        if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)
                and isinstance(node.right, ast.Name)):
            out.add(node.right.id)
    return out


# --- pure -----------------------------------------------------------------

@pytest.mark.parametrize('unit, want', [
    ('meter', 'm'), ('um', '\u00b5m'), ('mm', 'mm'), ('cm', 'cm'),
    ('m', 'm'), ('inch', 'in'), ('in', 'in'), ('', 'mm')])
def test_unit_label(unit, want):
    assert unit_label(unit) == want


@pytest.mark.parametrize('key', list(FILES))
@pytest.mark.parametrize('kind', ['helix', 'polyline'])
def test_create_block_writes_the_bound_spelling(key, kind):
    imp, unit, spelling = FILES[key]
    src = HEAD.format(imp=imp)
    edit = SweepEdit(
        name='Coil', sketch_start='profile', path_kind=kind, creating=True,
        helix_radius=0.02, helix_pitch=0.015, helix_turns=2.0,
        polyline_points=((0.0, 0.0, 0.0), (0.04, 0.0, 0.015)))
    text = append_sweep_source(src, edit, unit=unit).text
    used = _multipliers(text)
    assert used == {spelling}
    assert used <= _bound_names(text)


def test_meter_as_m_create_block_runs_its_unit_lines():
    src = HEAD.format(imp='meter as m')
    edit = SweepEdit(name='Coil', sketch_start='profile', path_kind='helix',
                     creating=True, helix_radius=0.02, helix_pitch=0.015)
    text = append_sweep_source(src, edit, unit='meter').text
    line = next(ln for ln in text.splitlines() if 'part.helix(' in ln)
    assert 'radius=0.02 * m,' in line and 'pitch=0.015 * m,' in line
    scope = {}
    exec('from kenforma.units import meter as m\n', scope)
    for arg in ('0.02 * m', '0.015 * m'):
        eval(arg, scope)  # NameError on main (``* meter``)


# --- captions --------------------------------------------------------------

def _form_label_texts(dialog):
    texts = []
    for form in dialog.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            if item is not None and isinstance(item.widget(), QLabel):
                texts.append(item.widget().text())
    return texts


@pytest.mark.parametrize('key', list(FILES))
def test_length_form_captions(qapp, key):
    unit = FILES[key][1]
    dialog = SweepDialog(None, unit=unit, sketch_start='a', spine='p')
    try:
        want = f'Length ({LABEL[key]})'
        assert want in _form_label_texts(dialog)
        assert dialog._length.placeholderText() == want
        dialog.accept()  # empty length refuses with the note
        # l39_440: inch spells the word out ("in inches", not "in in").
        assert dialog._note.text() == (
            'Sweep needs a length in inches.' if key == 'inch'
            else f'Sweep needs a length in {LABEL[key]}.')
        if key != 'mm':
            assert f'({unit})' not in ' '.join(_form_label_texts(dialog))
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('key', list(FILES))
def test_place_form_captions(qapp, key):
    unit = FILES[key][1]
    lab = LABEL[key]
    form = SweepPlaceDialog(None, unit=unit, sketches=('a', 'p'))
    dialog = form._build()
    try:
        texts = _form_label_texts(dialog)
        for want in (f'Radius ({lab})', f'Pitch (rise per turn) ({lab})',
                     f'End radius ({lab})'):
            assert want in texts
        w = form._widgets
        assert w['radius'].placeholderText() == f'Radius ({lab})'
        assert w['pitch'].placeholderText() == f'Pitch ({lab})'
        assert w['end_radius'].placeholderText() == (
            f'End radius ({lab}), optional')
        heads = [w['table'].horizontalHeaderItem(c).text() for c in range(3)]
        assert heads == [f'x ({lab})', f'y ({lab})', f'z ({lab})']
    finally:
        dialog.deleteLater()


# --- real window --------------------------------------------------------------

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sweep-meter.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    qapp.processEvents()


@pytest.mark.parametrize('key', ['meter', 'meter as m', 'um'])
def test_window_place_helix_writes_bound_unit(window, qapp, monkeypatch, key):
    imp, unit, spelling = FILES[key]
    seen = {}

    def fake_place(parent, *, unit='mm', sketches=(), taken_names=()):
        form = SweepPlaceDialog(parent, unit=unit, sketches=('a',))
        dialog = form._build()
        seen['unit'] = unit
        seen['radius_row'] = [
            t for t in _form_label_texts(dialog) if t.startswith('Radius')]
        w = form._widgets
        w['path_helix'].setChecked(True)
        w['radius'].setText('0.5')
        w['pitch'].setText('0.25')
        w['turns'].setText('3')
        edit = form.collect()
        dialog.close()
        dialog.deleteLater()
        return edit

    monkeypatch.setattr(sweep_dialog, 'ask_sweep_place', fake_place)
    window._editor.setText(HEAD.format(imp=imp))
    qapp.processEvents()
    window._place_sweep_from_menu()
    qapp.processEvents()
    text = window._editor.text()
    assert seen['unit'] == unit
    assert seen['radius_row'] == [f'Radius ({LABEL[key]})']
    line = next(ln for ln in text.splitlines() if 'part.helix(' in ln)
    assert f'radius=0.5 * {spelling},' in line
    assert f'pitch=0.25 * {spelling},' in line
    assert _multipliers(text) <= _bound_names(text)
