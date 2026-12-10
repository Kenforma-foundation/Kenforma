"""
tests/test_ui_l39_name_note_grow_fit.py
=======================================
L39 #71 (#4053 FU1 as ruled, bundled with the #4069 Loft NITs): a
wrapped note that a dialog writes after it is shown gets the height its
text needs, the window only grows to fit, and the growth is given back
when the note clears -- never from a window the user resized.

* ``FeatureNameField`` (Place hole, fillet, chamfer, draft, shell,
  thicken, boundary, offset / delete face, product Revolve): on main the
  Name note stayed one line tall, so the duplicate-name sentence was cut.
* ``LoftDialog``: on main the refusal fit called ``adjustSize()``, which
  snapped a stretched window back to its size hint (UXC #4069 N1); the
  clear left the grown band (N2); and a later Advanced options try whose
  sections parse kept the old error on screen (UI #4069 FU).

Offscreen, no grab, no display marker.

=====  =================================================  ==========================================
id     mutant                                             pin
=====  =================================================  ==========================================
F1     no fit (main)                                      ``test_the_name_note_is_shown_whole``
F2     measured without dropping the old minimum          ``test_a_shorter_note_lowers_the_minimum``
F3     fit not re-run on resize                           ``test_a_narrower_window_refits_the_note``
F4     clear does not give the height back                ``test_clearing_the_note_gives_the_height_back``
F5     give-back ignores a user resize                    ``test_clearing_never_shrinks_a_window_resized_since``
F6     window grown with adjustSize                       ``test_a_stretched_window_is_never_shrunk``
L1     Loft adjustSize (main)                             ``test_loft_refusal_keeps_a_stretched_width``
L2     Loft clear keeps the band (main)                   ``test_loft_clear_gives_the_height_back``
L3     Loft give-back ignores a user resize               ``test_loft_clear_never_shrinks_a_resized_window``
L4     Loft _open_advanced keeps a stale error (main)     ``test_loft_advanced_clears_a_stale_error``
L5     Loft measured without dropping the old minimum     ``test_loft_a_shorter_refusal_lowers_the_minimum``
L6     grow to minimumSizeHint (squeezes the explain note) ``test_loft_refusal_leaves_the_buttons_clear``
=====  =================================================  ==========================================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QFormLayout, QLineEdit,
    QVBoxLayout,
)

from kenforma.ui.feature_name_field import FeatureNameField   # noqa: E402

NAME = 'Very long feature name Pad_with_a_long_tail_123'
NOTE = (
    "A feature named 'Very long feature name Pad_with_a_long_tail_123' "
    "already exists in this part."
)
LOFT_SECTION_REFUSAL = (
    "Section 'Nope Zed' is not a sketch name. "
    "Use comma-separated identifiers (or quoted names)."
)


@pytest.fixture
def qapp():
    app = QApplication.instance() or QApplication([])
    font = app.font()
    yield app
    app.setFont(font)


def _pt(app, size):
    font = app.font()
    font.setPointSize(size)
    app.setFont(font)


def _settle(app):
    for _ in range(3):
        app.processEvents()


@pytest.fixture
def field(qapp):
    made = []

    def make(size=10, names=(NAME,)):
        _pt(qapp, size)
        dlg = QDialog()
        outer = QVBoxLayout(dlg)
        form = QFormLayout()
        outer.addLayout(form)
        form.addRow('Depth', QLineEdit())
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        outer.addWidget(buttons)
        f = FeatureNameField(dlg, form, buttons, list(names))
        dlg.show()
        _settle(qapp)
        made.append(dlg)
        return dlg, f

    yield make
    for dlg in made:
        dlg.close()
        dlg.deleteLater()
    _settle(qapp)


def _whole(label):
    return label.height() >= label.heightForWidth(label.width()) > 0


@pytest.mark.parametrize('size', [10, 12, 14])
def test_the_name_note_is_shown_whole(qapp, field, size):
    dlg, f = field(size)
    width = dlg.width()
    f.edit.setText(NAME)
    _settle(qapp)
    assert f.note.text() == NOTE
    assert _whole(f.note)
    assert f.note.heightForWidth(f.note.width()) > f.note.fontMetrics(
        ).height() * 2
    assert dlg.width() >= width


@pytest.mark.parametrize('size', [10, 14])
def test_clearing_the_note_gives_the_height_back(qapp, field, size):
    dlg, f = field(size)
    height = dlg.height()
    f.edit.setText(NAME)
    _settle(qapp)
    assert dlg.height() > height
    f.edit.setText('Fresh1')
    _settle(qapp)
    assert f.note.text() == ''
    # Back to where it was (or the window's own minimum, if that is
    # taller now that the note is empty).
    assert dlg.height() == max(height, dlg.minimumSizeHint().height())
    assert dlg.height() < height + f.note.fontMetrics().height()
    assert f.note.minimumHeight() == 0


def test_a_shorter_note_lowers_the_minimum(qapp, field):
    dlg, f = field(10, names=(NAME,))
    f.edit.setText(NAME)
    _settle(qapp)
    long_min = f.note.minimumHeight()
    f.edit.setText('   ')
    _settle(qapp)
    assert f.note.text() != ''
    assert f.note.minimumHeight() == f.note.heightForWidth(f.note.width())
    assert f.note.minimumHeight() < long_min


def test_a_stretched_window_is_never_shrunk(qapp, field):
    dlg, f = field(12)
    dlg.resize(900, 500)
    _settle(qapp)
    f.edit.setText(NAME)
    _settle(qapp)
    assert (dlg.width(), dlg.height()) == (900, 500)
    assert _whole(f.note)
    f.edit.setText('Fresh1')
    _settle(qapp)
    assert (dlg.width(), dlg.height()) == (900, 500)


def test_clearing_never_shrinks_a_window_resized_since(qapp, field):
    dlg, f = field(10)
    f.edit.setText(NAME)
    _settle(qapp)
    dlg.resize(dlg.width(), dlg.height() + 40)
    _settle(qapp)
    tall = dlg.height()
    f.edit.setText('Fresh1')
    _settle(qapp)
    assert dlg.height() == tall


def test_a_narrower_window_refits_the_note(qapp, field):
    dlg, f = field(10)
    dlg.resize(700, dlg.height())
    _settle(qapp)
    f.edit.setText(NAME)
    _settle(qapp)
    dlg.resize(dlg.minimumSizeHint().width(), dlg.height())
    _settle(qapp)
    assert _whole(f.note)


def test_revolve_name_note_is_shown_whole(qapp):
    from kenforma.ui.product_revolve_dialog import RevolveCreateDialog

    _pt(qapp, 14)
    dlg = RevolveCreateDialog(source='', taken_names=[NAME])
    try:
        dlg.show()
        _settle(qapp)
        dlg._name.edit.setText(NAME)
        _settle(qapp)
        assert dlg._name.note.text() == NOTE
        assert _whole(dlg._name.note)
    finally:
        dlg.close()
        dlg.deleteLater()
        _settle(qapp)


@pytest.fixture
def loft(qapp):
    from kenforma.ui.loft_dialog import LoftDialog

    made = []

    def make(size=10, *, px=None):
        if px is not None:
            font = qapp.font()
            font.setPixelSize(px)
            qapp.setFont(font)
        else:
            _pt(qapp, size)
        d = LoftDialog(sketches=('A', 'B'), live_sketches=('A', 'B'))
        d.show()
        _settle(qapp)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()
        d.deleteLater()
    _settle(qapp)


def _refuse(qapp, d, text='Nope Zed'):
    # A token that is not an identifier uses the longer "is not a
    # sketch name" remedy, which wraps at 10 pt. "Nope, Zed" is two
    # identifiers, so the refusal names only the first missing sketch
    # and stays one line.
    d._sections.setText(text)
    d.accept()
    _settle(qapp)
    assert d.isVisible() and d._error.isVisible()


@pytest.mark.parametrize('size', [10, 13])
def test_loft_refusal_keeps_a_stretched_width(qapp, loft, size):
    d = loft(size)
    d.resize(900, d.height())
    _settle(qapp)
    _refuse(qapp, d)
    assert d.width() == 900
    assert _whole(d._error)


def test_loft_refusal_is_shown_whole_at_the_default_size(qapp, loft):
    d = loft(10)
    width = d.width()
    _refuse(qapp, d)
    assert d._error.text() == LOFT_SECTION_REFUSAL
    assert d.width() == width
    assert _whole(d._error)


def test_loft_a_shorter_refusal_lowers_the_minimum(qapp, loft):
    d = loft(10)
    _refuse(qapp, d, 'Nope Zed, ' + ', '.join(f'Missing{i}' for i in range(12)))
    long_min = d._error.minimumHeight()
    _refuse(qapp, d, 'Nope')
    assert d._error.minimumHeight() == d._error.heightForWidth(
        d._error.width())
    assert d._error.minimumHeight() < long_min


def test_loft_clear_gives_the_height_back(qapp, loft):
    d = loft(10)
    height = d.height()
    _refuse(qapp, d)
    assert d.height() > height
    d._clear_error()
    _settle(qapp)
    assert d.height() == max(height, d.minimumSizeHint().height())
    assert d.height() < height + d._error.fontMetrics().height()


def test_loft_clear_never_shrinks_a_resized_window(qapp, loft):
    d = loft(10)
    _refuse(qapp, d)
    d.resize(d.width(), d.height() + 40)
    _settle(qapp)
    tall = d.height()
    d._clear_error()
    _settle(qapp)
    assert d.height() == tall


def test_loft_advanced_clears_a_stale_error(qapp, loft, monkeypatch):
    import kenforma.ui.product_loft_options_dialog as opts

    d = loft(10)
    _refuse(qapp, d)
    d._feature_name = 'Loft1'
    monkeypatch.setattr(opts, 'open_loft_advanced_from_host',
                        lambda *a, **k: False)
    d._sections.setText('A, B')
    d._open_advanced()
    _settle(qapp)
    assert d.isVisible()
    assert not d._error.isVisible()
    assert d._error.text() == ''


@pytest.mark.parametrize('font', [
    {'px': 13},
    {'size': 12},
    {'size': 14},
])
def test_loft_refusal_leaves_the_buttons_clear(qapp, loft, font):
    d = loft(**font)
    width = d.width()
    _refuse(qapp, d)
    box = d.findChild(QDialogButtonBox)
    assert box is not None
    assert d._error.geometry().bottom() <= box.geometry().top()
    assert abs(d._note.height() - d._note.heightForWidth(d._note.width())) <= 1
    assert d.width() == width
    assert _whole(d._error)


def test_loft_advanced_refusal_is_shown_whole(qapp, loft):
    d = loft(13)
    d.resize(900, d.height())
    _settle(qapp)
    d._sections.setText('Nope Zed')
    d._open_advanced()
    _settle(qapp)
    assert d._error.isVisible()
    assert d.width() == 900
    assert _whole(d._error)
