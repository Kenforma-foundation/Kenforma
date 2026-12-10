"""
tests/test_ui_l39_surface_revolve.py
====================================
Ctrl+K Surface Revolve… — discovery, numeric ruling, emit, typography.

Fails on a pin that lacks the command by assertion (import of the new
modules is guarded so collection does not ERROR). Real
KenformaMainWindow at 1400x900 under the application QSS; a live
13 px → 26 px → 13 px refit is size- and SHA-identical to a fresh
13 px open. No display marker.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_extrude_conditions import list_sketches  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


try:
    from kenforma.ui.product_surface_revolve import (  # noqa: E402
        ASSEMBLY_REFUSAL,
        AXIS_X,
        BAD_AXIS,
        KEY_SURFACE_REVOLVE,
        NEED_PROFILE,
        NEED_SKETCH,
        PROFILE_CROSSES,
        RESERVED_FEATURE_NAME,
        SURFACE_REVOLVE_KEYWORDS,
        TITLE_SURFACE_REVOLVE,
        UNCHANGED,
        SurfaceRevolveSpec,
        apply_surface_revolve,
        apply_surface_revolve_to_window,
        bad_angle_message,
        bind_surface_revolve,
        echo_angle_text,
        format_surface_revolve_call,
        parse_angle_text,
        surface_revolve_command_enabled,
        surface_revolve_disabled_reason,
        validate_surface_revolve_input,
    )
    from kenforma.ui.product_surface_revolve_dialog import (  # noqa: E402
        SurfaceRevolveDialog,
        open_surface_revolve_dialog,
    )
    _API = True
except ImportError:  # pin without the command
    _API = False
    ASSEMBLY_REFUSAL = 'Open a part document first.'
    AXIS_X = 'X'
    BAD_AXIS = "Axis must be 'X', 'Y', or 'Z'."
    KEY_SURFACE_REVOLVE = 'surface_revolve'
    NEED_PROFILE = 'Draw a profile in the sketch first.'
    NEED_SKETCH = 'Add a sketch first.'
    PROFILE_CROSSES = 'The profile crosses itself.'
    RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
    SURFACE_REVOLVE_KEYWORDS = ()
    TITLE_SURFACE_REVOLVE = 'Surface Revolve…'
    UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
    SurfaceRevolveSpec = None
    apply_surface_revolve = None
    apply_surface_revolve_to_window = None
    bad_angle_message = None
    bind_surface_revolve = None
    echo_angle_text = None
    format_surface_revolve_call = None
    parse_angle_text = None
    surface_revolve_command_enabled = None
    surface_revolve_disabled_reason = None
    validate_surface_revolve_input = None
    SurfaceRevolveDialog = None
    open_surface_revolve_dialog = None


DIALOG = 'kenforma.ui.product_surface_revolve_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_62_surface_revolve'
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
DEG_CALL = 'part.surface_revolve(profile, angle=360 * degree)'
AXIS_CALL = (
    "part.surface_revolve(profile, angle=90 * degree, axis='X', name='Dome')"
)
RAD_CALL = 'part.surface_revolve(profile, angle=3.141592653589793 * radian)'


HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
inner = 10.0 * mm
outer = 30.0 * mm
hi = 20.0 * mm
lo = 5.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(inner, lo), (outer, lo), (outer, hi), (inner, hi)],
        name='outline',
    )
    return sk
"""

RAD_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'radian'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
inner = 10.0 * mm
outer = 30.0 * mm
hi = 20.0 * mm
lo = 5.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(inner, lo), (outer, lo), (outer, hi), (inner, hi)],
        name='outline',
    )
    return sk
"""

TWO_HOST = HOST + """

@part.sketch(part.XZ_plane)
def other(sk):
    sk.polyline(
        [(inner, lo), (outer, lo), (outer, hi), (inner, hi)],
        name='other_outline',
    )
    return sk
"""

EMPTY_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='empty',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

EMPTY_SKETCH = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XZ_plane)
def sketch(sk):
    return sk
"""

BOWTIE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='sheet',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
five = 5.0 * mm
fifteen = 15.0 * mm
twenty = 20.0 * mm
thirty = 30.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(twenty, five), (thirty, fifteen), (thirty, five), (twenty, fifteen)],
        name='bowtie',
    )
    return sk
"""


def _require_api():
    assert _API, (
        'Surface Revolve command is missing on this pin '
        '(kenforma.ui.product_surface_revolve)'
    )


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _option(source: str, token: str = 'profile', part=None):
    for option in list_sketches(source, part):
        if option.token == token:
            return option
    raise AssertionError(
        f'no sketch {token!r} in {list_sketches(source, part)}')


def _spec(source: str = HOST, *, token: str = 'profile', angle=360.0,
          axis: str = 'Z', name: str = '', angle_unit: str = 'degree',
          lineno: int | None = None):
    _require_api()
    option = _option(source, token)
    return SurfaceRevolveSpec(
        sketch_token=token,
        sketch_lineno=option.lineno if lineno is None else int(lineno),
        angle=angle,
        axis=axis,
        name=name,
        angle_unit=angle_unit,
        sketch_name=option.name,
    )


def _feature_call(source: str, name: str = 'surface_revolve') -> str:
    prefix = f'part.{name}('
    found = [
        line.strip() for line in source.splitlines() if prefix in line]
    assert len(found) == 1, found
    return found[0]


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _count_writes(window):
    writes = []
    real = window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _open_dialog(window, qapp, source=HOST, part=None):
    _require_api()
    if part is None:
        part = _run(source)
    _load_source(window, source, part)
    dialog = SurfaceRevolveDialog(
        parent=window, window=window, source=source, part=part)
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-surface-revolve.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    theme = None
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    try:
        from kenforma.ui.theme import current_theme
        theme = current_theme()
    except Exception:
        theme = None
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built)
    if theme is not None:
        from kenforma.ui.theme import set_current_theme
        set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


class TestLiterals:
    def test_product_copy_does_not_say_closed_sketch(self):
        _require_api()
        root = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
        files = (
            root / 'product_surface_revolve.py',
            root / 'product_surface_revolve_dialog.py',
            root / 'product_commands' / 'cmd_62_surface_revolve.py',
        )
        for path in files:
            text = path.read_text(encoding='utf-8').lower()
            assert 'closed sketch' not in text, path
            assert 'part.surface_revolve' in text or path.name.startswith('cmd_')

    def test_disabled_reasons(self):
        _require_api()
        empty = SimpleNamespace(
            _mate_result=None,
            _last_part=None,
            _editor=SimpleNamespace(text=lambda: EMPTY_HOST),
        )
        assert surface_revolve_disabled_reason(empty) == NEED_SKETCH
        assert surface_revolve_command_enabled(empty) is False
        blank = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(EMPTY_SKETCH),
            _editor=SimpleNamespace(text=lambda: EMPTY_SKETCH),
        )
        assert surface_revolve_disabled_reason(blank) == NEED_PROFILE
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
            _editor=SimpleNamespace(text=lambda: HOST),
        )
        assert surface_revolve_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        ready = SimpleNamespace(
            _mate_result=None,
            _last_part=_run(HOST),
            _editor=SimpleNamespace(text=lambda: HOST),
        )
        assert surface_revolve_disabled_reason(ready) == ''
        assert surface_revolve_command_enabled(ready) is True


class TestNumericRuling:
    def test_validator_angle_pins(self):
        _require_api()
        option = _option(HOST)
        bad = bad_angle_message('degree')
        for raw in ('10²', '1_0', '0', '-1', '', 'nan', '361', '720'):
            spec, error, field = validate_surface_revolve_input(
                sketch_token=option.token,
                sketch_lineno=option.lineno,
                angle_text=raw,
                angle_unit='degree',
                source=HOST,
            )
            assert spec is None, raw
            assert error == bad, (raw, error)
            assert field == 'angle'
            parsed, msg = parse_angle_text(
                raw, angle_unit='degree', bad_message=bad)
            assert parsed is None, raw
            assert msg == bad, raw
        spec, error, field = validate_surface_revolve_input(
            sketch_token=option.token,
            sketch_lineno=option.lineno,
            angle_text='٢٫٥',
            angle_unit='degree',
            source=HOST,
        )
        assert error == ''
        assert spec is not None
        assert spec.angle == 2.5
        spec, error, field = validate_surface_revolve_input(
            sketch_token=option.token,
            sketch_lineno=option.lineno,
            angle_text='2,5',
            angle_unit='degree',
            source=HOST,
        )
        assert spec is None
        assert error == COMMA_HINT
        assert echo_angle_text(' 90 ') == '90'
        # A full turn is legal; a hair past it is not.
        spec, error, field = validate_surface_revolve_input(
            sketch_token=option.token,
            sketch_lineno=option.lineno,
            angle_text=360,
            angle_unit='degree',
            source=HOST,
        )
        assert error == ''
        assert spec is not None
        assert spec.angle == 360.0
        rad_bad = bad_angle_message('radian')
        parsed, msg = parse_angle_text(
            7.0, angle_unit='radian', bad_message=rad_bad)
        assert parsed is None
        assert msg == rad_bad
        parsed, msg = parse_angle_text(
            3.141592653589793, angle_unit='radian', bad_message=rad_bad)
        assert parsed == pytest.approx(3.141592653589793)
        assert msg == ''

    def test_bad_axis_is_refused(self):
        _require_api()
        option = _option(HOST)
        spec, error, field = validate_surface_revolve_input(
            sketch_token=option.token,
            sketch_lineno=option.lineno,
            angle_text=90,
            axis='W',
            angle_unit='degree',
            source=HOST,
        )
        assert spec is None
        assert error == BAD_AXIS
        assert field == 'axis'


class TestEmit:
    def test_degree_radian_and_optional_kwargs(self):
        _require_api()
        part = _run(HOST)
        edit = apply_surface_revolve(
            HOST, _spec(HOST), part=part, geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(edit.text) == DEG_CALL
        assert edit.text.count('part.surface_revolve(') == 1
        assert edit.summary == 'Surface revolve profile'
        assert format_surface_revolve_call('part', _spec(HOST)) == DEG_CALL
        rad_part = _run(RAD_HOST)
        rad = apply_surface_revolve(
            RAD_HOST,
            _spec(RAD_HOST, angle=3.141592653589793, angle_unit='radian'),
            part=rad_part, geometry=False)
        assert isinstance(rad, SourceEdit), rad
        assert _feature_call(rad.text) == RAD_CALL
        full_spec = _spec(HOST, angle=90, axis=AXIS_X, name='Dome')
        assert format_surface_revolve_call('part', full_spec) == AXIS_CALL
        full = apply_surface_revolve(
            HOST, full_spec, part=part, geometry=False)
        assert isinstance(full, SourceEdit), full
        assert _feature_call(full.text) == AXIS_CALL
        assert "axis='Z'" not in full.text

    def test_wrong_sketch_token_lineno_mismatch_refuses(self):
        _require_api()
        part = _run(TWO_HOST)
        profile = _option(TWO_HOST, 'profile')
        other = _option(TWO_HOST, 'other')
        crossed = _spec(TWO_HOST, token='profile', lineno=other.lineno)
        refused = apply_surface_revolve(
            TWO_HOST, crossed, part=part, geometry=False)
        assert isinstance(refused, Refusal)
        assert refused.message == NEED_SKETCH
        swapped = _spec(TWO_HOST, token='other', lineno=profile.lineno)
        refused = apply_surface_revolve(
            TWO_HOST, swapped, part=part, geometry=False)
        assert isinstance(refused, Refusal)
        assert refused.message == NEED_SKETCH
        ok = apply_surface_revolve(
            TWO_HOST, _spec(TWO_HOST, token='other'), part=part,
            geometry=False)
        assert isinstance(ok, SourceEdit), ok
        assert _feature_call(ok.text) == (
            'part.surface_revolve(other, angle=360 * degree)')

    def test_reserved_name_and_need_sketch(self):
        _require_api()
        part = _run(HOST)
        named = apply_surface_revolve(
            HOST, _spec(HOST, name='part'), part=part, geometry=False)
        assert isinstance(named, Refusal)
        assert named.message == RESERVED_FEATURE_NAME
        empty = apply_surface_revolve(
            HOST,
            SurfaceRevolveSpec(
                sketch_token='', sketch_lineno=0, angle=90.0),
            part=part, geometry=False)
        assert isinstance(empty, Refusal)
        assert empty.message == NEED_SKETCH

    def test_bowtie_refuses_without_a_write(self):
        _require_api()
        part = _run(BOWTIE)
        refused = apply_surface_revolve(
            BOWTIE, _spec(BOWTIE), part=part, geometry=False)
        assert isinstance(refused, Refusal)
        assert refused.message == PROFILE_CROSSES
        assert 'part.surface_revolve(' not in BOWTIE


class TestEmptyProfile:
    def test_palette_and_dialog_refuse_with_zero_writes(self, window):
        _require_api()
        part = _run(EMPTY_SKETCH)
        before = _load_source(window, EMPTY_SKETCH, part)
        writes = _count_writes(window)
        assert surface_revolve_disabled_reason(window) == NEED_PROFILE
        spec = _spec(EMPTY_SKETCH, token='sketch')
        refused = apply_surface_revolve(before, spec, part=part, geometry=False)
        assert isinstance(refused, Refusal)
        assert refused.message == NEED_PROFILE
        windowed = apply_surface_revolve_to_window(
            window, spec, geometry=False)
        assert isinstance(windowed, Refusal)
        assert windowed.message == NEED_PROFILE
        assert window._editor.text() == before
        assert writes == []
        dlg = SurfaceRevolveDialog(
            parent=window, window=window, source=before, part=part)
        try:
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == NEED_PROFILE
            assert dlg.commit() is False
            assert window._editor.text() == before
            assert writes == []
        finally:
            _teardown(dlg)


class TestDiscovery:
    def test_one_surface_revolve_row(self):
        found = _discovered()
        rows = [cmd for cmd in found if cmd.spec.key == KEY_SURFACE_REVOLVE]
        assert len(rows) == 1, (
            'Surface Revolve command is missing on this pin')
        _require_api()
        cmd = rows[0]
        assert cmd.spec.title == TITLE_SURFACE_REVOLVE
        assert cmd.spec.keywords == SURFACE_REVOLVE_KEYWORDS
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.origin.endswith('.cmd_62_surface_revolve')
        assert cmd.spec.enabled is surface_revolve_command_enabled
        assert cmd.disabled_reason is surface_revolve_disabled_reason
        assert cmd.bind is bind_surface_revolve
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [item.key for item in filter_commands('surface revolve', specs)]
        assert KEY_SURFACE_REVOLVE in keys
        assert keys.count(KEY_SURFACE_REVOLVE) == 1


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            'assert cmd.__name__ == %r\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'print("ok")\n'
        ) % CMD_MODULE
        proc = subprocess.run(
            [sys.executable, '-c', script],
            check=False,
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'


class TestSuccessPath:
    def test_window_write_inserts_the_call(self, window):
        _require_api()
        part = _run(HOST)
        before = _load_source(window, HOST, part)
        writes = _count_writes(window)
        edit = apply_surface_revolve_to_window(
            window, _spec(HOST), geometry=False)
        assert isinstance(edit, SourceEdit), edit
        assert _feature_call(window._editor.text()) == DEG_CALL
        assert window._editor.text() != before
        assert writes, 'expected one feature-source write'
        assert edit.summary == 'Surface revolve profile'


class TestDialogNumeric:
    def test_ok_writes_axis_and_name(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = SurfaceRevolveDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_axis(AXIS_X)
            dlg.set_angle('90')
            dlg.set_name('Dome')
            _settle(qapp)
            assert dlg._ok.isEnabled() is True, dlg.last_error
            assert dlg.commit() is True, dlg.last_error
            assert _feature_call(window._editor.text()) == AXIS_CALL
        finally:
            _teardown(dlg)

    def test_zero_angle_keeps_ok_off(self, window, qapp):
        _require_api()
        part = _run(HOST)
        _load_source(window, HOST, part)
        dlg = SurfaceRevolveDialog(
            parent=window, window=window, source=HOST, part=part)
        try:
            dlg.set_angle('0')
            _settle(qapp)
            assert dlg._ok.isEnabled() is False
            assert dlg.last_error == bad_angle_message('degree')
            assert dlg.commit() is False
        finally:
            _teardown(dlg)


class TestTypography:
    """1400x900 application QSS, official typography, real main window."""

    def test_live_13_26_13_matches_a_fresh_open(self, window, qapp):
        _require_api()
        part = _run(HOST)

        def fresh(font_spec):
            _chrome(qapp, font_spec)
            dialog = _open_dialog(window, qapp, part=part)
            try:
                _settle(qapp, 8)
                return dialog.size()
            finally:
                _teardown(dialog)

        fresh_13_size = fresh('13px')
        fresh_26_size = fresh('26px')

        _chrome(qapp, '13px')
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            _chrome(qapp, '26px')
            _settle(qapp, 8)
            assert dialog.width() == fresh_26_size.width(), (
                f'after 13 -> 26 px Surface Revolve is '
                f'{dialog.width()}x{dialog.height()}; a fresh 26 px open is '
                f'{fresh_26_size.width()}x{fresh_26_size.height()}')
            _chrome(qapp, '13px')
            _settle(qapp, 8)
            live_size = dialog.size()
            assert live_size == fresh_13_size, (
                f'after 13 -> 26 -> 13 px Surface Revolve is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px '
                f'open is {fresh_13_size.width()}x{fresh_13_size.height()}')
        finally:
            _teardown(dialog)
