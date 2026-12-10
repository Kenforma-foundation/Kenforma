"""#4410 follow-ups: a micrometre document reads ``µm`` and seeds sensibly.

* MED (UXC #4410): Modelled Thread's length seed was 10 µm (1000x too
  small) because ``DEFAULT_LENGTH_BY_UNIT`` had no ``um`` row.
* LOW (UXC #4410): user copy said the ASCII identifier ``um``
  (``(30000 um > 20000 um)``, ``in um``). Refusal copy now reads ``µm``
  (U+00B5) through ``shown_length_unit``; emitted source keeps ``um``.
  The dialog field labels wait for open PRs on those dialog files.
* LOW (UI #4410): Extrude-with-conditions ``default_depth`` /
  ``default_thickness`` keyed on the raw string, so ``µm`` /
  ``micrometer`` / ``meter`` fell to the mm seed.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

import kenforma.ui.product_extrude_conditions as ec
import kenforma.ui.product_knit as knit
import kenforma.ui.product_modelled_thread as thread
import kenforma.ui.product_snap_hook as snap
from kenforma.runner import KenformaRunner

MICRO = '\u00b5m'
_UM_SPELLINGS = ['um', 'UM', '\u00b5m', '\u03bcm', 'micrometer',
                 'micrometre', 'micron']

UM_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, um

part = Part(
    name='shaft',
    units=UnitSystem(length=um, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * um, 0 * um)
    sk.circle(c, radius=3000 * um)
    return sk

part.extrude(outline, depth=20000 * um, name='Boss')
"""


@pytest.mark.parametrize('unit', _UM_SPELLINGS)
def test_shown_length_unit_reads_micro_sign(unit):
    assert ec.shown_length_unit(unit) == MICRO
    assert ec._canonical_length_name(unit) == 'um'


@pytest.mark.parametrize('unit, shown', [
    ('mm', 'mm'), ('cm', 'cm'), ('m', 'meter'), ('meter', 'meter'),
    ('metre', 'meter'), ('in', 'inch'), ('inch', 'inch'), ('', 'mm'),
    ('parsec', 'parsec'),
])
def test_shown_length_unit_leaves_other_units_alone(unit, shown):
    assert ec.shown_length_unit(unit) == shown
    assert ec.shown_length_unit(unit) == ec._canonical_length_name(unit)


@pytest.mark.parametrize('unit', _UM_SPELLINGS)
def test_extrude_conditions_seeds_canonicalise_micrometre(unit):
    assert ec.default_depth(unit) == 10000.0
    assert ec.default_thickness(unit) == 1000.0


@pytest.mark.parametrize('unit', ['m', 'meter', 'metre', 'METER'])
def test_extrude_conditions_seeds_canonicalise_metre(unit):
    assert ec.default_depth(unit) == 0.01
    assert ec.default_thickness(unit) == 0.001


@pytest.mark.parametrize('unit, depth, thickness', [
    ('mm', 10.0, 1.0), ('cm', 1.0, 0.1), ('inch', 0.25, 0.04),
    ('in', 0.25, 0.04), ('parsec', 10.0, 1.0), ('', 10.0, 1.0),
])
def test_extrude_conditions_other_seeds_unchanged(unit, depth, thickness):
    assert ec.default_depth(unit) == depth
    assert ec.default_thickness(unit) == thickness


@pytest.mark.parametrize('unit', _UM_SPELLINGS)
def test_thread_length_seed_is_10_mm_in_micrometres(unit):
    assert thread.default_thread_length(unit) == 10000.0


@pytest.mark.parametrize('unit, seed', [
    ('mm', 10.0), ('cm', 1.0), ('m', 0.01), ('meter', 0.01),
    ('inch', 0.4), ('in', 0.4), ('parsec', 10.0),
])
def test_thread_other_length_seeds_unchanged(unit, seed):
    assert thread.default_thread_length(unit) == seed


def test_thread_span_copy_reads_micro_sign():
    assert thread.span_exceeded_message(30000, 20000, 'um') == (
        'Length plus offset must fit the cylinder '
        f'(30000 {MICRO} > 20000 {MICRO}).')
    draft = thread.ThreadDraft(
        selector='Shaft.side', spec='M6x1', length=30000, method='cut',
        length_unit='um')
    text = 'Part.thread(offset+length) is too long (30 mm > 20 mm).'
    assert thread._user_facing_host_error(text, draft) == (
        'Length plus offset must fit the cylinder '
        f'(30000 {MICRO} > 20000 {MICRO}).')


def test_thread_field_refusals_read_micro_sign():
    assert thread.bad_length_message('um') == (
        f'Length must be a positive number in {MICRO}.')
    assert thread.bad_offset_message('um') == (
        f'Offset must be 0 or a positive number in {MICRO}.')
    assert thread.bad_length_message('inch') == (
        'Length must be a positive number in inch.')


def test_knit_and_snap_hook_refusals_read_micro_sign():
    assert knit.bad_tol_message('um') == (
        f'Tolerance must be a number in {MICRO}, 0 or more.')
    assert MICRO in snap.bad_length_message('Width', 'um')
    assert MICRO in snap.bad_at_message('um')
    spec = SimpleNamespace(at_u=1000.0, at_v=2000.0, length_unit='um',
                           face='Boss.top')
    off = snap.off_face_message(spec)
    assert f'(1000, 2000) {MICRO} on Boss.top' in off
    for text in (snap.bad_length_message('Width', 'um'),
                 snap.bad_at_message('um'), off,
                 knit.bad_tol_message('um'),
                 thread.bad_length_message('um')):
        assert ' um' not in text and '(um' not in text


@pytest.mark.parametrize('module', [thread, knit, snap])
def test_source_identifier_stays_ascii_um(module):
    # Emitted Python must keep the kenforma.units name, never the symbol.
    assert module.length_unit_label('\u00b5m') == 'um'
    assert module.length_unit_label('micrometer') == 'um'


def test_thread_dialog_seeds_10000_in_um_doc():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_modelled_thread_dialog import (
        ModelledThreadDialog,
    )

    app = QApplication.instance() or QApplication([])
    result = KenformaRunner().run_source(UM_SOURCE)
    assert result.success and result.part is not None, list(
        result.errors or [])
    host = SimpleNamespace(
        _source=UM_SOURCE, _part=result.part, _last_part=result.part,
        _editor=SimpleNamespace(text=lambda: UM_SOURCE,
                                go_to_line=lambda _line: None),
    )
    dlg = ModelledThreadDialog(window=host)
    try:
        assert dlg._unit == 'um'
        assert dlg._length.text() == '10000'
    finally:
        dlg.close()
        dlg.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
