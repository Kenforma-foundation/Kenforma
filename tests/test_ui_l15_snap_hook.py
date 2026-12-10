"""
tests/test_ui_l15_snap_hook.py
==============================
Ctrl+K Snap Hook… — discovery, emit, dialog, rebuild seam.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots land under ``tmp_path``.
Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.part._fastening import (
    SNAP_HOOK_NEEDS_FRAME,
    SNAP_HOOK_NOT_PLANAR,
    SNAP_HOOK_OFF_FACE,
)
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands, spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_snap_hook import (
    ASSEMBLY_REFUSAL,
    BAD_AT,
    BAD_LENGTH,
    HOOK_NOT_BELOW,
    KEY_SNAP_HOOK,
    NEED_FACE,
    NEED_FRAMED_FACE,
    NO_FIT,
    SNAP_HOOK_KEYWORDS,
    TITLE_SNAP_HOOK,
    UNCHANGED,
    SnapHookSpec,
    apply_snap_hook,
    apply_snap_hook_to_window,
    echoed_numeric_text,
    emit_snap_hook_call,
    off_face_message,
    parse_length_text,
    preflight_snap_hook,
    seed_size_texts,
    snap_hook_command_enabled,
    snap_hook_disabled_reason,
    validate_snap_hook_input,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_snap_hook_dialog'
SNAP_FILTER_KEYS = [
    'snap_hook', 'back', 'bottom', 'front', 'isometric', 'left', 'right', 'top',
]
MM_DOCSTRING = (
    "part.snap_hook('Pad.top', (10 * mm, 5 * mm), "
    "width=4 * mm, height=8 * mm, depth=2 * mm, lip=1.5 * mm)"
)
INCH_DOCSTRING = (
    "part.snap_hook('Pad.top', (0.4 * inch, 0.2 * inch), "
    "width=0.16 * inch, height=0.32 * inch, depth=0.08 * inch, lip=0.06 * inch)"
)
KERNEL_OFF_FACE = "Part.snap_hook(at=...) is not on face 'Pad.top'."
KERNEL_NEEDS_FRAME = (
    "Part.snap_hook needs a framed planar face; 'Pad.side_0' has no frame."
)
NO_FIT_1 = (
    'The hook does not fit at (1, 1) mm on Pad.top. '
    'Move it so the whole hook sits on the face.'
)
NO_FIT_500 = (
    'The hook does not fit at (500, 500) mm on Pad.top. '
    'Move it so the whole hook sits on the face.'
)
FRAMED_SIDE = (
    'Pad.side_0 is not a flat sketch face. '
    'Pick a flat face such as a top face.'
)
RUNNER_SEAM_ERROR = 'Execution error: l15 snap boom'
SNAP_STATUS = (
    'The feature was not added. The feature tree is unchanged. '
    'Execution error: l15 snap boom'
)
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'

PAD_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
"""

INCH_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='pad',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.6 * inch
zero = 0.0 * inch

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

part.extrude(pad_profile, depth=0.32 * inch, name='Pad')
"""

SKETCH_ONLY_SOURCE = """\
# Classification: UNCONTROLLED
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


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs) -> SnapHookSpec:
    values = dict(
        face='Pad.top', at_u=10.0, at_v=5.0, width=4.0, height=8.0,
        depth=2.0, lip=1.5, length_unit='mm',
    )
    values.update(kwargs)
    return SnapHookSpec(**values)


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
        errors=list(errors),
    )


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✗ '):
        return raw[2:]
    return raw


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


class SnapHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = PAD_SOURCE, *, document_id='doc-a'):
        self._source = source
        self._part = _run(source)
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.fail_rebuild = False
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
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
        if self.fail_rebuild:
            raise RuntimeError('')
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing, without_gl

    settings_file = tmp_path / 'l15-snap-hook.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def fake_run(source, **kwargs):
        return _ok_result()

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    yield built
    closing(built, destroy=True)


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _poison_run(src: str):
    poisoned = src.rstrip('\n') + "\nraise ValueError('l15 snap boom')\n"
    return KenformaRunner().run_source(poisoned)


def _arm_real_failing_rebuild(window, monkeypatch, before: str) -> None:
    """Unstubbed load_part; KenformaRunner fails only the post-write buffer."""
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    real = KenformaRunner().run_source

    def runner(src, **kwargs):
        if src != before and window._editor.text() == src:
            return _poison_run(src)
        return real(src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', runner)


def _real(window, monkeypatch) -> None:
    from kenforma.ui.viewport import KenformaViewport
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda src, **k: KenformaRunner().run_source(src))


def _feature_stack(window):
    getter = getattr(window, '_feature_source_undo', None)
    marked = getter() if callable(getter) else None
    if callable(getattr(marked, 'peek_redo', None)):
        return marked
    return getattr(window, '_source_undo', None)


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_SNAP_HOOK == 'snap_hook'
        assert TITLE_SNAP_HOOK == 'Snap Hook…'
        assert SNAP_HOOK_KEYWORDS == (
            'snap', 'snap fit', 'cantilever', 'clip', 'latch', 'fastening',
        )
        assert ASSEMBLY_REFUSAL == 'Open a part document first.'
        assert NEED_FACE == 'Run the part first.'
        assert UNCHANGED == (
            'The feature was not added. The feature tree is unchanged.')
        assert BAD_LENGTH == '{field} must be a positive number in {length_unit}.'
        assert BAD_AT == (
            'Hook position must be two numbers in {length_unit} '
            '(U and V on the face sketch).')
        assert HOOK_NOT_BELOW == 'Hook height must be less than the body height.'
        assert NO_FIT == (
            'The hook does not fit at ({u}, {v}) {length_unit} on {face}. '
            'Move it so the whole hook sits on the face.')
        assert NEED_FRAMED_FACE == (
            '{face} is not a flat sketch face. '
            'Pick a flat face such as a top face.')
        assert NO_FIT_1 == (
            'The hook does not fit at (1, 1) mm on Pad.top. '
            'Move it so the whole hook sits on the face.')
        assert NO_FIT_500 == (
            'The hook does not fit at (500, 500) mm on Pad.top. '
            'Move it so the whole hook sits on the face.')
        assert FRAMED_SIDE == (
            'Pad.side_0 is not a flat sketch face. '
            'Pick a flat face such as a top face.')
        assert KERNEL_OFF_FACE == SNAP_HOOK_OFF_FACE.format(face='Pad.top')
        assert KERNEL_OFF_FACE == "Part.snap_hook(at=...) is not on face 'Pad.top'."
        assert KERNEL_NEEDS_FRAME == SNAP_HOOK_NEEDS_FRAME.format(
            face='Pad.side_0')
        assert KERNEL_NEEDS_FRAME == (
            "Part.snap_hook needs a framed planar face; 'Pad.side_0' has no frame.")
        assert off_face_message(_spec(at_u=1.0, at_v=1.0)) == NO_FIT_1
        assert off_face_message(_spec(at_u=500.0, at_v=500.0)) == NO_FIT_500
        assert NEED_FRAMED_FACE.format(face='Pad.side_0') == FRAMED_SIDE

    def test_docstring_emits_mm_and_inch(self):
        mm = emit_snap_hook_call(_spec())
        assert mm == MM_DOCSTRING
        inch = emit_snap_hook_call(_spec(
            at_u=0.4, at_v=0.2, width=0.16, height=0.32, depth=0.08,
            lip=0.06, length_unit='inch',
        ))
        assert inch == INCH_DOCSTRING
        assert 'width=0.16 * inch' in inch
        blank_hook = emit_snap_hook_call(_spec(hook_height=None))
        assert 'hook_height=' not in blank_hook
        named = emit_snap_hook_call(_spec(hook_height=1.0, name='Clip'))
        assert 'hook_height=1 * mm' in named
        assert "name='Clip'" in named


class TestDiscovery:
    def test_exactly_one_snap_hook_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'snap_hook']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.key == KEY_SNAP_HOOK
        assert cmd.spec.title == TITLE_SNAP_HOOK
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == SNAP_HOOK_KEYWORDS
        assert cmd.spec.enabled is snap_hook_command_enabled
        assert cmd.disabled_reason is snap_hook_disabled_reason
        assert cmd.origin.endswith('.cmd_39_snap_hook')

    def test_palette_snap_keys(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        keys = [cmd.key for cmd in filter_commands('snap', specs)]
        assert keys == SNAP_FILTER_KEYS


class TestGreyRows:
    def test_assembly_no_part_no_named_face(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        missing = SimpleNamespace(_last_part=None, _mate_result=None)
        sketch_only = SimpleNamespace(
            _last_part=_run(SKETCH_ONLY_SOURCE), _mate_result=None)
        ready = SimpleNamespace(
            _last_part=_run(PAD_SOURCE), _mate_result=None)
        assert snap_hook_disabled_reason(None) == NEED_FACE
        assert snap_hook_disabled_reason(None) == 'Run the part first.'
        assert snap_hook_command_enabled(None) is False
        assert snap_hook_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert snap_hook_disabled_reason(assembly) == (
            'Open a part document first.')
        assert snap_hook_command_enabled(assembly) is False
        assert snap_hook_disabled_reason(missing) == NEED_FACE
        assert snap_hook_disabled_reason(sketch_only) == NEED_FACE
        assert snap_hook_command_enabled(sketch_only) is False
        assert snap_hook_disabled_reason(ready) == ''
        assert snap_hook_command_enabled(ready) is True
        found = discover_product_commands()
        cmd = next(c for c in found if c.spec.key == KEY_SNAP_HOOK)
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, sketch_only) is True
        assert spec_should_grey(cmd.spec, ready) is False


def _valid_texts(**overrides):
    values = dict(
        face='Pad.top', at_u_text='10', at_v_text='5',
        width_text='4', height_text='8', depth_text='2', lip_text='1.5',
        hook_height_text='', length_unit='mm',
    )
    values.update(overrides)
    return values


NUMERIC_FIELDS = (
    ('at_u_text', 'at',
     'Hook position must be two numbers in mm (U and V on the face sketch).',
     '٢٫٥', 2.5, 'at_u'),
    ('at_v_text', 'at',
     'Hook position must be two numbers in mm (U and V on the face sketch).',
     '٢٫٥', 2.5, 'at_v'),
    ('width_text', 'width',
     'Width must be a positive number in mm.',
     '٤', 4.0, 'width'),
    ('height_text', 'height',
     'Height must be a positive number in mm.',
     '٤', 4.0, 'height'),
    ('depth_text', 'depth',
     'Depth must be a positive number in mm.',
     '٤', 4.0, 'depth'),
    ('lip_text', 'lip',
     'Lip must be a positive number in mm.',
     '٤', 4.0, 'lip'),
    ('hook_height_text', 'hook_height',
     'Hook height must be a positive number in mm.',
     '٤', 4.0, 'hook_height'),
)


class TestNumericRuling:
    def test_strip_echo_and_parse_length_text_underscore(self):
        bad = 'Width must be a positive number in mm.'
        assert echoed_numeric_text(' 4 ') == '4'
        spec, error, field = validate_snap_hook_input(
            **_valid_texts(width_text=' 4 '))
        assert error == ''
        assert spec is not None
        assert spec.width == 4.0
        parsed, msg = parse_length_text(
            '1_0', positive=True, empty_ok=False, bad_message=bad)
        assert parsed is None
        assert msg == bad

    @pytest.mark.parametrize(
        'key,field,message,eastern,eastern_value,attr', NUMERIC_FIELDS)
    def test_normalize_pins_every_numeric_field(
            self, key, field, message, eastern, eastern_value, attr):
        spec, error, got = validate_snap_hook_input(
            **_valid_texts(**{key: '1_0'}))
        assert spec is None
        assert got == field
        assert error == message
        spec, error, got = validate_snap_hook_input(
            **_valid_texts(**{key: '10²'}))
        assert spec is None
        assert got == field
        assert error == message
        spec, error, got = validate_snap_hook_input(
            **_valid_texts(**{key: eastern}))
        assert error == ''
        assert spec is not None
        assert getattr(spec, attr) == eastern_value
        spec, error, got = validate_snap_hook_input(
            **_valid_texts(**{key: '2,5'}))
        assert spec is None
        assert got == field
        assert error == COMMA_HINT
        assert error == 'Use a point for decimals: 2.5, not 2,5.'


class TestPreflight:
    def test_maps_frame_and_not_planar_kernel_sentences(self):
        from kenforma.ui.product_snap_hook import _map_kernel_preflight

        spec = _spec(face='Pad.side_0')
        planar = SNAP_HOOK_NOT_PLANAR.format(
            name='SnapHook1', face='Pad.side_0')
        other = 'Part.snap_hook(hook_height=...) must be shorter than height.'
        assert _map_kernel_preflight(spec, KERNEL_NEEDS_FRAME) == FRAMED_SIDE
        assert _map_kernel_preflight(spec, planar) == FRAMED_SIDE
        assert _map_kernel_preflight(spec, other) == other
        assert KERNEL_NEEDS_FRAME != FRAMED_SIDE
        assert planar != FRAMED_SIDE

    def test_off_face_is_no_fit_copy_and_writes_nothing(self):
        part = _run(PAD_SOURCE)
        before = PAD_SOURCE.encode()
        one = _spec(at_u=1.0, at_v=1.0)
        far = _spec(at_u=500.0, at_v=500.0)
        message_one = preflight_snap_hook(part, one)
        message_far = preflight_snap_hook(part, far)
        assert message_one == NO_FIT_1
        assert message_one == (
            'The hook does not fit at (1, 1) mm on Pad.top. '
            'Move it so the whole hook sits on the face.')
        assert message_far == NO_FIT_500
        assert message_far == (
            'The hook does not fit at (500, 500) mm on Pad.top. '
            'Move it so the whole hook sits on the face.')
        assert message_one != KERNEL_OFF_FACE
        assert message_far != KERNEL_OFF_FACE
        assert message_far != SNAP_HOOK_OFF_FACE.format(face='Pad.top')
        host = SnapHost()
        refused = apply_snap_hook_to_window(host, far)
        assert isinstance(refused, Refusal)
        assert refused.message == NO_FIT_500
        assert KERNEL_OFF_FACE not in str(refused)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0
        source = apply_snap_hook(PAD_SOURCE, far, part=part)
        assert isinstance(source, Refusal)
        assert PAD_SOURCE.encode() == before

    def test_side_face_is_framed_copy_and_writes_nothing(self):
        part = _run(PAD_SOURCE)
        before = PAD_SOURCE.encode()
        spec = _spec(face='Pad.side_0')
        message = preflight_snap_hook(part, spec)
        assert message == FRAMED_SIDE
        assert message == (
            'Pad.side_0 is not a flat sketch face. '
            'Pick a flat face such as a top face.')
        assert message != KERNEL_NEEDS_FRAME
        assert message != SNAP_HOOK_NEEDS_FRAME.format(face='Pad.side_0')
        host = SnapHost()
        refused = apply_snap_hook_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert refused.message == FRAMED_SIDE
        assert KERNEL_NEEDS_FRAME not in str(refused)
        assert host._source.encode() == before
        assert host.writes == []
        assert host.rebuilds == 0

    def test_hook_height_equal_refuses_before_kernel(self, monkeypatch):
        part = _run(PAD_SOURCE)
        calls = []

        def boom(*_a, **_k):
            calls.append(1)
            raise AssertionError('kernel must not run')

        monkeypatch.setattr(
            'kenforma.ui.product_snap_hook.copy.deepcopy', boom)
        spec, error, field = validate_snap_hook_input(
            face='Pad.top', at_u_text='10', at_v_text='5',
            width_text='4', height_text='8', depth_text='2', lip_text='1.5',
            hook_height_text='8', length_unit='mm',
        )
        assert spec is None
        assert field == 'hook_height'
        assert error == HOOK_NOT_BELOW
        assert error == 'Hook height must be less than the body height.'
        assert calls == []
        refused = apply_snap_hook(
            PAD_SOURCE, _spec(hook_height=8.0), part=part)
        assert isinstance(refused, Refusal)
        assert refused.message == HOOK_NOT_BELOW
        assert calls == []


class TestApply:
    def test_mm_write_and_one_undo(self):
        host = SnapHost()
        before = host._source
        edit = apply_snap_hook_to_window(host, _spec())
        assert not isinstance(edit, Refusal), edit
        assert MM_DOCSTRING in host._source
        assert host._source.count('part.snap_hook(') == 1
        assert host.rebuilds == 1
        assert 'SnapHook1' in [f.name for f in host._last_part.features]
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()
        assert host._source == before

    def test_inch_emit_in_source(self):
        part = _run(INCH_SOURCE)
        edit = apply_snap_hook(
            INCH_SOURCE,
            _spec(
                at_u=0.4, at_v=0.2, width=0.16, height=0.32, depth=0.08,
                lip=0.06, length_unit='inch',
            ),
            part=part,
        )
        assert not isinstance(edit, Refusal), edit
        assert INCH_DOCSTRING in edit.text
        assert edit.text.count('part.snap_hook(') == 1
        assert 'width=0.16 * inch' in edit.text
        assert 'hook_height=' not in [
            ln for ln in edit.text.splitlines() if 'snap_hook' in ln][0]


class TestImportHygiene:
    def test_cmd_39_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_39_snap_hook\n'
            'from types import SimpleNamespace\n'
            'from kenforma.ui.product_snap_hook import bind_snap_hook\n'
            'bind_snap_hook(SimpleNamespace())\n'
            'assert "kenforma.ui.product_snap_hook_dialog" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'kenforma.ui.product_snap_hook_dialog' not in proc.stdout
        assert 'PyQt6.QtWidgets' not in proc.stdout

    def test_bind_is_lazy_in_process(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        found = discover_product_commands(force=True)
        cmd = next(c for c in found if c.spec.key == KEY_SNAP_HOOK)
        trigger = cmd.bind(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules
        assert 'kenforma.ui.product_snap_hook_dialog' not in sys.modules


def test_drawing_context_omits_command():
    from kenforma.ui.command_palette import bind_catalog

    rows = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_SNAP_HOOK for row in rows)
    assert all(row.spec.title != TITLE_SNAP_HOOK for row in rows)


def test_dialog_live_validation_and_echo(qapp):
    from kenforma.ui.product_snap_hook_dialog import SnapHookDialog

    dlg = SnapHookDialog(window=SnapHost())
    dlg.show()
    qapp.processEvents()
    assert dlg.width_text() == '4'
    assert dlg.height_text() == '8'
    assert dlg.depth_text() == '2'
    assert dlg.lip_text() == '1.5'
    assert dlg.at_u_text() == ''
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == BAD_AT.format(length_unit='mm')
    dlg.set_at_u('10')
    dlg.set_at_v('5')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_width('10²')
    qapp.processEvents()
    assert dlg.last_error == 'Width must be a positive number in mm.'
    assert dlg._ok.isEnabled() is False
    dlg.set_width('1_0')
    qapp.processEvents()
    assert dlg.last_error == 'Width must be a positive number in mm.'
    dlg.set_width(' 4 ')
    qapp.processEvents()
    assert dlg.width_text() == '4'
    dlg.set_width('٤')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_width('2,5')
    qapp.processEvents()
    assert dlg.last_error == COMMA_HINT
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    assert dlg._ok.isEnabled() is False
    dlg.set_width('4')
    dlg.set_hook_height('8')
    qapp.processEvents()
    assert dlg.last_error == HOOK_NOT_BELOW
    assert dlg._ok.isEnabled() is False
    dlg.set_hook_height('')
    setters = {
        'at_u_text': dlg.set_at_u,
        'at_v_text': dlg.set_at_v,
        'width_text': dlg.set_width,
        'height_text': dlg.set_height,
        'depth_text': dlg.set_depth,
        'lip_text': dlg.set_lip,
        'hook_height_text': dlg.set_hook_height,
    }
    getters = {
        'at_u_text': dlg.at_u_text,
        'at_v_text': dlg.at_v_text,
        'width_text': dlg.width_text,
        'height_text': dlg.height_text,
        'depth_text': dlg.depth_text,
        'lip_text': dlg.lip_text,
        'hook_height_text': dlg.hook_height_text,
    }
    restore = {
        'at_u_text': '10',
        'at_v_text': '5',
        'width_text': '4',
        'height_text': '8',
        'depth_text': '2',
        'lip_text': '1.5',
        'hook_height_text': '',
    }
    for key, _field, message, _eastern, _value, _attr in NUMERIC_FIELDS:
        setters[key]('10²')
        qapp.processEvents()
        assert dlg.last_error == message, (key, dlg.last_error)
        assert dlg._ok.isEnabled() is False
        setters[key](restore[key])
        qapp.processEvents()
        setters[key]('1_0')
        qapp.processEvents()
        assert dlg.last_error == message, (key, dlg.last_error)
        assert dlg._ok.isEnabled() is False
        setters[key](restore[key])
        qapp.processEvents()
        setters[key](' 4 ')
        qapp.processEvents()
        assert getters[key]() == '4'
        setters[key](restore[key])
        qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    _teardown(dlg)


def _grab_dialog(dialog, tmp_path, name: str) -> Path:
    from ._qt import shots_dir

    shot = Path(shots_dir(tmp_path)) / name
    grabbed = dialog.grab()
    assert not grabbed.isNull()
    assert grabbed.save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    return shot


def test_dialog_no_fit_commit_writes_nothing(qapp, tmp_path):
    from kenforma.ui.product_snap_hook_dialog import SnapHookDialog

    host = SnapHost()
    before = host._source.encode()
    dlg = SnapHookDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_at_u('1')
    dlg.set_at_v('1')
    qapp.processEvents()
    assert dlg.last_error == NO_FIT_1
    assert dlg.last_error == (
        'The hook does not fit at (1, 1) mm on Pad.top. '
        'Move it so the whole hook sits on the face.')
    assert dlg.last_error != KERNEL_OFF_FACE
    assert dlg._ok.isEnabled() is False
    _grab_dialog(dlg, tmp_path, 'snap-hook-no-fit-1-1.png')
    dlg.set_at_u('500')
    dlg.set_at_v('500')
    qapp.processEvents()
    assert dlg.last_error == NO_FIT_500
    assert dlg.last_error == (
        'The hook does not fit at (500, 500) mm on Pad.top. '
        'Move it so the whole hook sits on the face.')
    assert dlg.last_error != KERNEL_OFF_FACE
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert dlg.last_error == NO_FIT_500
    assert dlg._ok.isEnabled() is False
    assert host._source.encode() == before
    assert host.writes == []
    assert host.rebuilds == 0
    _grab_dialog(dlg, tmp_path, 'snap-hook-no-fit-500-500.png')
    _teardown(dlg)


def test_dialog_side_face_commit_writes_nothing(qapp, tmp_path):
    from kenforma.ui.product_snap_hook_dialog import SnapHookDialog

    host = SnapHost()
    before = host._source.encode()
    dlg = SnapHookDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg.set_at_u('10')
    dlg.set_at_v('5')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_face('Pad.side_0')
    qapp.processEvents()
    assert dlg.selected_face() == 'Pad.side_0'
    assert dlg.last_error == FRAMED_SIDE
    assert dlg.last_error == (
        'Pad.side_0 is not a flat sketch face. '
        'Pick a flat face such as a top face.')
    assert dlg.last_error != KERNEL_NEEDS_FRAME
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert dlg.last_error == FRAMED_SIDE
    assert dlg._ok.isEnabled() is False
    assert host._source.encode() == before
    assert host.writes == []
    assert host.rebuilds == 0
    _grab_dialog(dlg, tmp_path, 'snap-hook-framed-side.png')
    _teardown(dlg)


def test_dialog_seeds_inch(qapp):
    from kenforma.ui.product_snap_hook_dialog import SnapHookDialog

    host = SnapHost(INCH_SOURCE)
    dlg = SnapHookDialog(window=host)
    assert seed_size_texts('inch') == ('0.16', '0.32', '0.08', '0.06')
    assert dlg.width_text() == '0.16'
    assert dlg.height_text() == '0.32'
    assert dlg.depth_text() == '0.08'
    assert dlg.lip_text() == '0.06'
    _teardown(dlg)


def test_real_window_success_one_undo(window, monkeypatch):
    from ._ui_auto_off_no_save import count_saves

    _real(window, monkeypatch)
    part = _run(PAD_SOURCE)
    before = _load_source(window, PAD_SOURCE, part)
    saves = count_saves(window, monkeypatch)
    result = apply_snap_hook_to_window(window, _spec())
    assert isinstance(result, SourceEdit), _status_error(window)
    assert MM_DOCSTRING in window._editor.text()
    assert window._editor.text().count('part.snap_hook(') == 1
    names = [f.name for f in window._last_part.features]
    assert 'SnapHook1' in names
    assert window._dirty is True
    assert saves == []
    window._undo()
    assert window._editor.text().encode() == before.encode()
    assert window._editor.text() == before


def test_failed_rebuild_rolls_back_clean_and_dirty(window, tmp_path, monkeypatch):
    from ._ui_auto_off_no_save import arm_dirty_named, count_saves

    part = _run(PAD_SOURCE)
    before = _load_source(window, PAD_SOURCE, part)
    preview = apply_snap_hook(before, _spec(), part=part)
    assert isinstance(preview, SourceEdit)
    after = preview.text
    _arm_real_failing_rebuild(window, monkeypatch, before)
    saves = count_saves(window, monkeypatch)
    refused = apply_snap_hook_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert UNCHANGED == (
        'The feature was not added. The feature tree is unchanged.')
    assert _status_error(window) == SNAP_STATUS
    assert _status_error(window) == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: l15 snap boom')
    assert 'The feature was not added.' in _status_error(window)
    assert window._editor.text() == before
    assert window._dirty is False
    assert saves == []

    arm_dirty_named(window, tmp_path, PAD_SOURCE, name='snap.kenforma')
    window._last_part = part
    before = window._editor.text()
    _arm_real_failing_rebuild(window, monkeypatch, before)
    saves = count_saves(window, monkeypatch)
    refused = apply_snap_hook_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert _status_error(window) == SNAP_STATUS
    assert _status_error(window) == (
        'The feature was not added. The feature tree is unchanged. '
        'Execution error: l15 snap boom')
    assert window._editor.text() == before
    assert window._dirty is True
    assert saves == []
    stack = _feature_stack(window)
    command = stack.peek_undo()
    assert command is None or command.after != after


def test_rollback_raise_one_sentence(window, monkeypatch, caplog):
    from ._ui_rollback_raise import REBUILD_MODES, arm_rollback_raise, seam_warnings

    caplog.set_level('WARNING')
    part = _run(PAD_SOURCE)
    before = _load_source(window, PAD_SOURCE, part)
    apply_snap_hook(before, _spec(), part=part)
    prior_dirty = window._dirty
    mode = REBUILD_MODES[0]
    arm_rollback_raise(
        window, monkeypatch, before, mode, RUNNER_SEAM_ERROR, _ok_result)
    refused = apply_snap_hook_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert str(refused) == SNAP_STATUS
    assert _status_error(window) == SNAP_STATUS
    assert _status_error(window) != RUNNER_SEAM_ERROR
    assert 'Rollback' not in _status_error(window)
    assert window._editor.text() == before
    assert window._dirty is prior_dirty
    records = seam_warnings(caplog)
    assert len(records) == 1
    assert records[0].exc_info is not None


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('css,pixel,point', (
    ('12px', 12, None),
    ('14pt', None, 14),
))
def test_dialog_no_clip_at_420(qapp, tmp_path, css, pixel, point):
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from PyQt6.QtWidgets import QApplication, QLabel

    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.product_snap_hook_dialog import SnapHookDialog
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_font = QFont(app.font())
    previous_theme = current_theme()
    dialog = None
    probe_sheet = previous_sheet
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        probe_sheet = application_stylesheet(PALETTE_A)
        font = QFont(app.font())
        if pixel is not None:
            probe_sheet = probe_sheet.replace(
                'font-size: 13px;', f'font-size: {css};')
            font.setPixelSize(pixel)
        else:
            probe_sheet = probe_sheet.replace(
                'font-size: 13px;', f'font-size: {css};')
            font.setPointSize(point)
        app.setStyleSheet(probe_sheet)
        app.setFont(font)
        app.processEvents()
        dialog = SnapHookDialog(window=SnapHost())
        dialog.setFont(font)
        dialog.show()
        dialog.resize(420, max(dialog.height(), 1))
        dialog.set_status(
            'Hook position must be two numbers in mm '
            '(U and V on the face sketch).')
        dialog._fit_wrapped_labels()
        qapp.processEvents()
        dialog.resize(420, max(dialog.height(), dialog.sizeHint().height()))
        dialog._fit_wrapped_labels()
        qapp.processEvents()
        note = dialog._note
        assert note.wordWrap() is True
        width = max(1, note.width())
        hfw = note.heightForWidth(width)
        assert note.height() >= hfw
        for label in dialog.findChildren(QLabel):
            if not label.isVisible() or not label.text():
                continue
            if label.wordWrap():
                lw = max(1, label.width())
                assert label.height() >= label.heightForWidth(lw), (
                    label.objectName(), label.text())
            else:
                metrics = QFontMetrics(label.font())
                text_w = metrics.horizontalAdvance(label.text())
                assert text_w <= max(label.width(), dialog.width()), (
                    label.objectName(), label.text(), text_w, label.width())
        shot = Path(tmp_path) / f'snap-hook-420-{css}.png'
        grabbed = dialog.grab()
        assert not grabbed.isNull()
        assert grabbed.save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setFont(previous_font)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setFont(previous_font)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(
        f'no row {key!r} in {[row.spec.key for row in pal._visible]}')


def _apply_list_font(pal, qapp, *, css: str, pixel=None, point=None):
    from PyQt6.QtGui import QFont
    previous_sheet = pal.styleSheet()
    previous_font = QFont(pal._list.font())
    font = QFont(pal._list.font())
    if pixel is not None:
        font.setPixelSize(pixel)
    if point is not None:
        font.setPointSize(point)
    pal._list.setFont(font)
    pal.setStyleSheet(
        previous_sheet.replace('font-size: 12px;', f'font-size: {css};'))
    pal._rebuild_list()
    _pump(qapp)
    return previous_sheet, previous_font


def _restore_list_font(pal, qapp, previous_sheet, previous_font):
    pal._list.setFont(previous_font)
    pal.setStyleSheet(previous_sheet)
    pal._rebuild_list()
    _pump(qapp)


def _assert_full_or_elided_fill(item, pal, *, title: str, reason: str,
                                expect_full=None):
    from PyQt6.QtGui import QFontMetrics
    shown = item.text()
    metrics = QFontMetrics(pal._list.font())
    available = max(0, pal._list.viewport().width() - 20)
    full = f'{title}    {reason}'
    full_width = metrics.horizontalAdvance(full)
    shown_width = metrics.horizontalAdvance(shown)
    elided = shown.endswith('…') or shown.endswith('...')
    assert item.toolTip() == reason
    if expect_full is True or (expect_full is None and full_width <= available):
        assert shown == full
        assert not elided
        assert full_width <= available
        assert shown_width <= available
    else:
        assert elided
        assert shown != full
        cut = shown[:-1] if shown.endswith('…') else shown[:-3]
        assert full.startswith(cut), (shown, full)
    bar = pal._list.horizontalScrollBar()
    assert bar is not None
    assert not bar.isVisible()
    return shown, full, available


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('css,pixel,point,reason,full_pin,prep', (
    ('12px', 12, None, 'Run the part first.',
     'Snap Hook…    Run the part first.', 'no_part'),
    ('14pt', None, 14, 'Run the part first.',
     'Snap Hook…    Run the part first.', 'no_part'),
    ('12px', 12, None, 'Open a part document first.',
     'Snap Hook…    Open a part document first.', 'assembly'),
    ('14pt', None, 14, 'Open a part document first.',
     'Snap Hook…    Open a part document first.', 'assembly'),
))
def test_grey_rows_fit_at_520px(
        window, qapp, tmp_path, css, pixel, point, reason, full_pin, prep):
    from PyQt6.QtGui import QFontMetrics, QPalette

    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        if prep == 'assembly':
            window._mate_result = SimpleNamespace(assembly=object())
            window._last_part = object()
        else:
            window._last_part = None
            window._mate_result = None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        _pump(qapp)
        previous = _apply_list_font(
            pal, qapp, css=css, pixel=pixel, point=point)
        try:
            pal._query.setText('cantilever')
            _pump(qapp)
            item, row = _row_item(pal, KEY_SNAP_HOOK)
            assert row.spec.title == TITLE_SNAP_HOOK
            assert full_pin == f'{TITLE_SNAP_HOOK}    {reason}'
            expect_full = True if css == '12px' else None
            shown, full, available = _assert_full_or_elided_fill(
                item, pal, title=TITLE_SNAP_HOOK, reason=reason,
                expect_full=expect_full)
            if css == '12px':
                assert shown == full_pin
                if prep == 'no_part':
                    assert shown == 'Snap Hook…    Run the part first.'
                else:
                    assert shown == (
                        'Snap Hook…    Open a part document first.')
                assert '…' not in shown.split('    ', 1)[1]
                metrics = QFontMetrics(pal._list.font())
                assert metrics.horizontalAdvance(full) <= available
            shot = (
                Path(shots_dir(tmp_path))
                / f'snap-hook-palette-520-{css}-{prep}.png')
            pal.grab().save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        finally:
            _restore_list_font(pal, qapp, *previous)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
