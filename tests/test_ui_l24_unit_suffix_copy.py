"""
tests.test_ui_l24_unit_suffix_copy
=================================
Unit-suffix refusal copy for Configure Mate… and Move / Rotate Face….

Copy-only: parse is unchanged (rule a). A unit suffix such as ``10mm``
still refuses; the sentence names the field unit and the typed text.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui._numeric_text import (
    UNIT_SUFFIX_HINT,
    decimal_comma_hint,
    unit_suffix_hint,
)
from kenforma.ui.product_face_moves import (
    FaceMoveSpec,
    MODE_MOVE,
    MODE_ROTATE,
    _parse_finite,
    angle_needed,
    distance_needed,
    origin_needed,
    refusal_text,
    validate_face_move,
)
from kenforma.ui.product_mate_configuration import (
    BAD_LENGTH,
    TITLE_MATE_CONFIGURATION,
    parse_value_text,
    validate_mate_configuration_input,
)
from kenforma.ui.source_undo import SourceUndoStack


PINNED_MAIN = 'a75a9fedb65558c65afb4efe610f7671c4584932'
REPO = Path(__file__).resolve().parents[1]
NUMERIC_TEXT = REPO / 'kenforma' / 'ui' / '_numeric_text.py'
MATE_ADAPTER = REPO / 'kenforma' / 'ui' / 'product_mate_configuration.py'
FACE_ADAPTER = REPO / 'kenforma' / 'ui' / 'product_face_moves.py'
WRITE_SET_KENFORMA = (NUMERIC_TEXT, MATE_ADAPTER, FACE_ADAPTER)
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
HINT_10MM = 'Enter a number (mm) without the unit. Type 10, not 10mm.'
TWENTY_CHAR_MM = '123456789012345678mm'
TWENTY_CHAR_DEG = '12345678901234567deg'
ARABIC_TWO = '\u0662'
FORBIDDEN_INK = ('_refusal_ink', '_theme_colors', '_fit_note')

_PART_BLOCK = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

HOST_PART = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=10.0 * mm, name='Boss')
"""


def _function_source(src: str, name: str) -> str:
    tree = ast.parse(src)
    node = next(
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == name)
    segment = ast.get_source_segment(src, node)
    assert segment is not None
    return segment


def _string_constants(path: Path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def _call_names(node) -> list[str]:
    names = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                names.append(func.id)
            elif isinstance(func, ast.Attribute):
                names.append(func.attr)
    return names


def _git_show(path: str) -> str:
    has_commit = subprocess.run(
        ['git', 'cat-file', '-e', f'{PINNED_MAIN}^{{commit}}'],
        cwd=REPO,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if has_commit.returncode != 0:
        pytest.skip(
            f'Pinned historical commit {PINNED_MAIN[:10]} is not present in this clone'
        )
    return subprocess.check_output(
        ['git', 'show', f'{PINNED_MAIN}:{path}'],
        cwd=REPO, text=True)


def _run_source(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success, list(result.errors or [])
    return result


def _assembly_source(tmp_path) -> str:
    (tmp_path / 'block.kenforma').write_text(_PART_BLOCK, encoding='utf-8')
    return f"""\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(
    name='stack',
    units=UnitSystem('mm', 'degree'),
    base_path={str(tmp_path)!r},
)
block_1 = assembly.insert('block.kenforma', name='block_1')
block_1.fixed()
block_2 = assembly.insert('block.kenforma', name='block_2')
block_2.translate(11.0 * mm, 0.0 * mm, 0.0 * mm)
assembly.mate_distance(
    block_1.face('+X'),
    block_2.face('-X'),
    1.0 * mm,
    name='gap',
)
assembly.add_configuration('Light')
"""


def _run_assembly(source: str):
    result = _run_source(source)
    assert result.assembly is not None
    return result.assembly


def _run_part(source: str = HOST_PART):
    result = _run_source(source)
    assert result.part is not None
    return result.part


def _value_error(assembly, text: str) -> str:
    spec, error, field = validate_mate_configuration_input(
        configuration='Light', mate='gap', value_text=text,
        assembly=assembly)
    if error:
        assert spec is None
        assert field == 'value'
    return error


def _move_spec(**kwargs) -> FaceMoveSpec:
    values = dict(
        mode=MODE_MOVE,
        faces=('Boss.top',),
        distance='2',
        angle='15',
        origin_x='0',
        origin_y='0',
        origin_z='10',
        length_unit='mm',
        angle_unit='degree',
        name='',
    )
    values.update(kwargs)
    return FaceMoveSpec(**values)


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _teardown_dialog(dialog) -> None:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    from ._ui_window import teardown_dialog

    teardown_dialog(dialog)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


class MateHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str, assembly):
        self._source = source
        self._assembly = assembly
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = SimpleNamespace(assembly=assembly)
        self._last_part = None
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.assembly is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._assembly = result.assembly
        self._mate_result = result

    def _feature_source_undo(self):
        return self.stack


class FaceMoveHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST_PART):
        self._source = source
        self._part = _run_part(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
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
        self._selected_face_identifier = ''

    def _replace_feature_source(self, after, *, label):
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        self._part = _run_part(self._source)
        self._last_part = self._part

    def _feature_source_undo(self):
        return self.stack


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
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l24_unit_suffix.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


class TestLiterals:
    def test_unit_suffix_hint_literal(self):
        assert UNIT_SUFFIX_HINT == (
            'Enter a number ({unit}) without the unit. Type {number}, not {text}.')
        for phrase in ('try again', 'press OK again', 'Fix that line'):
            assert phrase not in UNIT_SUFFIX_HINT

    def test_helper_pins(self):
        assert unit_suffix_hint('10mm', 'mm') == HINT_10MM
        assert unit_suffix_hint('10 inch', 'mm') == (
            'Enter a number (mm) without the unit. Type 10, not 10 inch.')
        assert unit_suffix_hint('-5mm', 'mm') == (
            'Enter a number (mm) without the unit. Type -5, not -5mm.')
        assert unit_suffix_hint('.5mm', 'mm') == (
            'Enter a number (mm) without the unit. Type .5, not .5mm.')
        assert unit_suffix_hint('90°', 'degree') == (
            'Enter a number (degree) without the unit. Type 90, not 90°.')
        assert unit_suffix_hint('10MM', 'mm') == (
            'Enter a number (mm) without the unit. Type 10, not 10MM.')
        for text in (
                '10', '', 'mm', '1e3mm', '10²mm', '1_0mm', '2,5mm',
                '10 mm mm', '10 apples'):
            assert unit_suffix_hint(text, 'mm') is None

    def test_numeric_helpers_byte_equal_to_pin(self):
        current = NUMERIC_TEXT.read_text(encoding='utf-8')
        pinned = _git_show('kenforma/ui/_numeric_text.py')
        for name in (
                'normalize_numeric_text',
                'decimal_comma_pointed',
                'decimal_comma_hint',
                'decimal_comma_message'):
            assert _function_source(current, name) == _function_source(
                pinned, name)

    def test_reopen_wording_not_owed(self):
        for path in (MATE_ADAPTER, FACE_ADAPTER):
            for text in _string_constants(path):
                lowered = text.lower()
                if ' ' not in text:
                    continue
                if 'script' in lowered or 'editor' in lowered:
                    assert 'then reopen ' in text and text.rstrip().endswith('…'), text
        assert 'then reopen' not in MATE_ADAPTER.read_text(encoding='utf-8')
        assert 'then reopen' not in FACE_ADAPTER.read_text(encoding='utf-8')

    def test_write_set_does_not_copy_shared_base_helpers(self):
        for path in WRITE_SET_KENFORMA:
            names = {
                node.name
                for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            assert not (names & set(FORBIDDEN_INK)), (path.name, names)

    def test_window_fixture_uses_dispose_window(self):
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        fixture = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == 'window')
        calls = [
            getattr(child.func, 'id', '')
            for child in ast.walk(fixture)
            if isinstance(child, ast.Call)
        ]
        assert 'dispose_window' in calls
        assert 'closing' not in calls

    def test_parse_value_text_calls_comma_before_suffix(self):
        src = MATE_ADAPTER.read_text(encoding='utf-8')
        tree = ast.parse(src)
        func = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == 'parse_value_text')
        names = _call_names(func)
        assert names.index('decimal_comma_hint') < names.index(
            'unit_suffix_hint')

    def test_cmd_45_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_45_mate_configuration\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr


class TestValueField:
    def test_qt_free_pins(self, tmp_path):
        assembly = _run_assembly(_assembly_source(tmp_path))
        bad = BAD_LENGTH.format(length_unit='mm')
        assert _value_error(assembly, '10²') == bad
        assert _value_error(assembly, '1_0') == bad
        assert float('1_0') == 10.0
        assert _value_error(assembly, '1_0mm') == bad
        assert _value_error(assembly, '10mm') == unit_suffix_hint('10mm', 'mm')
        assert _value_error(assembly, '10mm') == HINT_10MM
        assert _value_error(assembly, ' 10 mm ') == (
            'Enter a number (mm) without the unit. Type 10, not 10 mm.')
        assert _value_error(assembly, f'{ARABIC_TWO}mm') == (
            'Enter a number (mm) without the unit. Type 2, not ٢mm.')
        assert _value_error(assembly, '2,5mm') == bad
        assert _value_error(assembly, '2,5') == COMMA_HINT
        assert _value_error(assembly, '10 apples') == bad
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='10',
            assembly=assembly)
        assert error == ''
        assert field == ''
        assert spec is not None
        assert spec.value == 10.0
        parsed, msg = parse_value_text(
            '10mm', bad_message=bad, unit='mm')
        assert parsed is None
        assert msg == HINT_10MM

    def test_live_dialog(self, qapp, tmp_path):
        from kenforma.ui.product_mate_configuration_dialog import (
            MateConfigurationDialog,
        )

        source = _assembly_source(tmp_path)
        assembly = _run_assembly(source)
        host = MateHost(source, assembly)
        dlg = MateConfigurationDialog(window=host)
        try:
            dlg.show()
            _pump(qapp)
            dlg.set_configuration('Light')
            dlg.set_mate('gap')
            _pump(qapp)
            bad = BAD_LENGTH.format(length_unit='mm')
            dlg.set_value('10²')
            _pump(qapp)
            assert dlg.last_error == bad
            assert dlg._ok.isEnabled() is False
            dlg.set_value('1_0')
            _pump(qapp)
            assert dlg.last_error == bad
            dlg.set_value('1_0mm')
            _pump(qapp)
            assert dlg.last_error == bad
            dlg.set_value('10mm')
            _pump(qapp)
            assert dlg.last_error == HINT_10MM
            assert dlg._note.text() == HINT_10MM
            assert dlg._ok.isEnabled() is False
            dlg.set_value(' 10 mm ')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 10, not 10 mm.')
            dlg.set_value(f'{ARABIC_TWO}mm')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 2, not ٢mm.')
            dlg.set_value('2,5mm')
            _pump(qapp)
            assert dlg.last_error == bad
            dlg.set_value('2,5')
            _pump(qapp)
            assert dlg.last_error == COMMA_HINT
            dlg.set_value('10 apples')
            _pump(qapp)
            assert dlg.last_error == bad
            dlg.set_value('10')
            _pump(qapp)
            assert dlg.last_error == ''
            assert dlg._ok.isEnabled() is True
            parsed, msg = parse_value_text(
                '10', bad_message=bad, unit='mm')
            assert parsed == 10.0
            assert msg == ''
        finally:
            _teardown_dialog(dlg)


class TestDistanceAngleOrigin:
    def test_distance_qt_free(self):
        part = _run_part()
        bad = distance_needed('mm')
        assert refusal_text(_move_spec(distance='10²'), part=part) == bad
        assert refusal_text(_move_spec(distance='1_0'), part=part) == bad
        assert float('1_0') == 10.0
        assert refusal_text(_move_spec(distance='1_0mm'), part=part) == bad
        assert refusal_text(_move_spec(distance='5mm'), part=part) == (
            unit_suffix_hint('5mm', 'mm'))
        assert refusal_text(_move_spec(distance='5mm'), part=part) == (
            'Enter a number (mm) without the unit. Type 5, not 5mm.')
        assert refusal_text(_move_spec(distance=' 5 mm '), part=part) == (
            'Enter a number (mm) without the unit. Type 5, not 5 mm.')
        assert refusal_text(
            _move_spec(distance=f'{ARABIC_TWO}mm'), part=part) == (
            'Enter a number (mm) without the unit. Type 2, not ٢mm.')
        assert refusal_text(_move_spec(distance='2,5mm'), part=part) == bad
        assert refusal_text(_move_spec(distance='2,5'), part=part) == COMMA_HINT
        # l39_382: an unknown word gets Sketch Pattern's no-unit copy.
        assert refusal_text(_move_spec(distance='5 apples'), part=part) == (
            'Distance is in mm. Type a number with no unit.')
        assert _parse_finite('5') == 5.0
        assert validate_face_move(_move_spec(distance='5'), part=part) is None

    def test_angle_qt_free(self):
        part = _run_part()
        bad = angle_needed('degree')
        rotate = dict(mode=MODE_ROTATE, origin_z='10')
        assert refusal_text(
            _move_spec(angle='10²', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(angle='1_0', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(angle='1_0mm', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(angle='30deg', **rotate), part=part) == (
            unit_suffix_hint('30deg', 'degree'))
        assert refusal_text(
            _move_spec(angle='30deg', **rotate), part=part) == (
            'Enter a number (degree) without the unit. Type 30, not 30deg.')
        assert refusal_text(
            _move_spec(angle=' 30 deg ', **rotate), part=part) == (
            'Enter a number (degree) without the unit. Type 30, not 30 deg.')
        assert refusal_text(
            _move_spec(angle=f'{ARABIC_TWO}deg', **rotate), part=part) == (
            'Enter a number (degree) without the unit. Type 2, not ٢deg.')
        assert refusal_text(
            _move_spec(angle='2,5deg', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(angle='2,5', **rotate), part=part) == COMMA_HINT
        assert refusal_text(
            _move_spec(angle='30 apples', **rotate), part=part) == (
            'Angle is in degrees. Type a number with no unit.')
        assert _parse_finite('30') == 30.0
        assert validate_face_move(
            _move_spec(angle='30', **rotate), part=part) is None

    def test_origin_qt_free(self):
        part = _run_part()
        bad = origin_needed('mm')
        rotate = dict(mode=MODE_ROTATE, angle='15', origin_z='10')
        assert refusal_text(
            _move_spec(origin_x='10²', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(origin_x='1_0', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(origin_x='1_0mm', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(origin_x='12mm', **rotate), part=part) == (
            unit_suffix_hint('12mm', 'mm'))
        assert refusal_text(
            _move_spec(origin_x='12mm', **rotate), part=part) == (
            'Enter a number (mm) without the unit. Type 12, not 12mm.')
        assert refusal_text(
            _move_spec(origin_x=' 12 mm ', **rotate), part=part) == (
            'Enter a number (mm) without the unit. Type 12, not 12 mm.')
        assert refusal_text(
            _move_spec(origin_x=f'{ARABIC_TWO}mm', **rotate), part=part) == (
            'Enter a number (mm) without the unit. Type 2, not ٢mm.')
        assert refusal_text(
            _move_spec(origin_x='2,5mm', **rotate), part=part) == bad
        assert refusal_text(
            _move_spec(origin_x='2,5', **rotate), part=part) == COMMA_HINT
        assert refusal_text(
            _move_spec(origin_x='12 apples', **rotate), part=part) == (
            'Origin is in mm. Type a number with no unit.')
        assert _parse_finite('12') == 12.0
        parsed = validate_face_move(
            _move_spec(origin_x='12', **rotate), part=part)
        if parsed is not None:
            assert parsed.message != bad

    def test_live_dialog_distance_angle_origin(self, qapp):
        from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

        host = FaceMoveHost()
        dlg = FaceMovesDialog(
            window=host, mode=MODE_MOVE, length_unit='mm', angle_unit='degree')
        try:
            dlg.show()
            _pump(qapp)
            dlg.set_checked_faces(['Boss.top'])
            bad_d = distance_needed('mm')
            dlg.set_distance('10²')
            assert dlg.commit() is False
            assert dlg.last_error == bad_d
            assert host.writes == []
            dlg.set_distance('1_0')
            _pump(qapp)
            assert dlg.last_error == bad_d
            dlg.set_distance('1_0mm')
            _pump(qapp)
            assert dlg.last_error == bad_d
            dlg.set_distance('5mm')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 5, not 5mm.')
            assert dlg._ok.isEnabled() is False
            dlg.set_distance(' 5 mm ')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 5, not 5 mm.')
            dlg.set_distance(f'{ARABIC_TWO}mm')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 2, not ٢mm.')
            dlg.set_distance('2,5mm')
            _pump(qapp)
            assert dlg.last_error == bad_d
            dlg.set_distance('2,5')
            _pump(qapp)
            assert dlg.last_error == COMMA_HINT
            dlg.set_distance('5 apples')
            _pump(qapp)
            assert dlg.last_error == 'Distance is in mm. Type a number with no unit.'
            dlg.set_distance('5')
            _pump(qapp)
            assert dlg.last_error == ''
            assert dlg._ok.isEnabled() is True

            dlg.set_mode(MODE_ROTATE)
            _pump(qapp)
            bad_a = angle_needed('degree')
            dlg.set_angle('10²')
            assert dlg.commit() is False
            assert dlg.last_error == bad_a
            dlg.set_angle('1_0')
            _pump(qapp)
            assert dlg.last_error == bad_a
            dlg.set_angle('1_0mm')
            _pump(qapp)
            assert dlg.last_error == bad_a
            dlg.set_angle('30deg')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (degree) without the unit. Type 30, not 30deg.')
            dlg.set_angle(' 30 deg ')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (degree) without the unit. '
                'Type 30, not 30 deg.')
            dlg.set_angle(f'{ARABIC_TWO}deg')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (degree) without the unit. Type 2, not ٢deg.')
            dlg.set_angle('2,5deg')
            _pump(qapp)
            assert dlg.last_error == bad_a
            dlg.set_angle('2,5')
            _pump(qapp)
            assert dlg.last_error == COMMA_HINT
            dlg.set_angle('30 apples')
            _pump(qapp)
            assert dlg.last_error == 'Angle is in degrees. Type a number with no unit.'
            dlg.set_angle('30')
            _pump(qapp)
            assert dlg.last_error == ''

            bad_o = origin_needed('mm')
            dlg.set_origin('10²', '0', '10')
            assert dlg.commit() is False
            assert dlg.last_error == bad_o
            dlg.set_origin('1_0', '0', '10')
            _pump(qapp)
            assert dlg.last_error == bad_o
            dlg.set_origin('1_0mm', '0', '10')
            _pump(qapp)
            assert dlg.last_error == bad_o
            dlg.set_origin('12mm', '0', '10')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 12, not 12mm.')
            dlg.set_origin(' 12 mm ', '0', '10')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 12, not 12 mm.')
            dlg.set_origin(f'{ARABIC_TWO}mm', '0', '10')
            _pump(qapp)
            assert dlg.last_error == (
                'Enter a number (mm) without the unit. Type 2, not ٢mm.')
            dlg.set_origin('2,5mm', '0', '10')
            _pump(qapp)
            assert dlg.last_error == bad_o
            dlg.set_origin('2,5', '0', '10')
            _pump(qapp)
            assert dlg.last_error == COMMA_HINT
            dlg.set_origin('12 apples', '0', '10')
            _pump(qapp)
            assert dlg.last_error == 'Origin is in mm. Type a number with no unit.'
            dlg.set_origin('12', '0', '10')
            _pump(qapp)
            assert _parse_finite(dlg._origin_x.text()) == 12.0
        finally:
            _teardown_dialog(dlg)


@pytest.mark.xdist_group('app_chrome')
def test_configure_mate_e2e_unit_suffix_then_ok_and_undo(
        window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog
    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )
    from tests._qt import shots_dir
    from tests._ui_window import focus_for_keys, present_active

    _empty_cache(tmp_path, monkeypatch)
    env_before = dict(os.environ)
    source = _assembly_source(tmp_path)
    monkeypatch.setattr(
        QDialog, 'exec', lambda self: (self.show(), 0)[1])
    dest = tmp_path / 'stack.kenforma'
    dest.write_text(source, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._editor.setText(source)
    window._dirty = False
    window._run_now_after_edit()
    _pump(qapp)
    if getattr(getattr(window, '_mate_result', None), 'assembly', None) is None:
        window._load_file(dest)
        _pump(qapp)
    before = window._editor.text()
    writes = {'n': 0}
    real_write = window._replace_feature_source

    def write(*a, **k):
        writes['n'] += 1
        return real_write(*a, **k)

    window._replace_feature_source = write
    constructed = {'n': 0}
    real_runner = KenformaRunner.__init__

    def counting_init(self, *a, **k):
        constructed['n'] += 1
        return real_runner(self, *a, **k)

    monkeypatch.setattr(KenformaRunner, '__init__', counting_init)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'configure mate')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE_MATE_CONFIGURATION
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp)
    dlg = window._mate_configuration_dialog
    assert dlg is not None and dlg.isVisible()
    assert isinstance(dlg, MateConfigurationDialog)
    dlg.set_configuration('Light')
    dlg.set_mate('gap')
    _pump(qapp)
    dlg._value.setFocus()
    dlg._value.selectAll()
    QTest.keyClicks(dlg._value, '10mm')
    _pump(qapp)
    assert dlg.last_error == HINT_10MM
    assert dlg._note.text() == HINT_10MM
    assert dlg._ok.isEnabled() is False
    shot = Path(shots_dir(tmp_path)) / 'l24_configure_mate_10mm.png'
    dlg.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp)
    assert writes['n'] == 0
    assert constructed['n'] == 0
    assert window._editor.text() == before
    dlg._value.selectAll()
    QTest.keyClicks(dlg._value, '10')
    _pump(qapp)
    assert dlg.last_error == ''
    assert dlg._note.text() == ''
    assert dlg._ok.isEnabled() is True
    QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
    _pump(qapp)
    assert dlg.committed is True, dlg.last_error
    assert writes['n'] == 1
    text = window._editor.text()
    line = "assembly.set_mate_override('Light', 'gap', 'offset', 10 * mm)"
    assert line in text.splitlines()
    assert text.count('set_mate_override(') == 1
    rebuilt = window._mate_result.assembly
    assert rebuilt is not None
    rebuilt.activate_configuration('Light')
    solved = rebuilt.solve()
    assert getattr(solved, 'converged', True)
    assert rebuilt.resolved_mate_param(
        'gap', 'offset') == pytest.approx(0.010, abs=1e-12)
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    assert dict(os.environ) == env_before


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('size', [
    ('px', 13),
    ('pt', 14),
])
def test_hint_fits_note_at_app_font_and_14pt(qapp, tmp_path, size):
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from PyQt6.QtCore import Qt
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog
    from kenforma.ui.product_mate_configuration_dialog import (
        MateConfigurationDialog,
    )
    from kenforma.ui.theme import current_theme, set_current_theme
    from tests._qt import shots_dir

    kind, value = size
    app = qapp
    app.setPalette(app.style().standardPalette())
    _pump(qapp)
    saved_ss = app.styleSheet()
    saved_pal = QPalette(app.palette())
    saved_font = QFont(app.font())
    saved_theme = current_theme()
    font = QFont(app.font())
    if kind == 'px':
        font.setPixelSize(value)
    else:
        font.setPointSize(value)
    source = _assembly_source(tmp_path)
    assembly = _run_assembly(source)
    host = MateHost(source, assembly)
    face_host = FaceMoveHost()
    mate_dlg = None
    face_dlg = None
    flags = int(
        Qt.TextFlag.TextWordWrap
        | Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop)
    try:
        mate_dlg = MateConfigurationDialog(window=host)
        mate_dlg.setFont(font)
        mate_dlg.show()
        mate_dlg.resize(520, mate_dlg.height())
        _pump(qapp)
        mate_dlg.set_configuration('Light')
        mate_dlg.set_mate('gap')
        mate_dlg.set_value(TWENTY_CHAR_MM)
        _pump(qapp)
        note = mate_dlg._note
        note.setFont(font)
        _pump(qapp)
        assert note.text() == unit_suffix_hint(TWENTY_CHAR_MM, 'mm')
        width = max(1, note.width())
        hfw = note.heightForWidth(width)
        bounds = QFontMetrics(note.font()).boundingRect(
            0, 0, width, 10000, flags, note.text())
        assert note.height() >= max(hfw, bounds.height(), 1)
        shot = (
            Path(shots_dir(tmp_path))
            / f'l24_mate_note_{kind}{value}.png')
        mate_dlg.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0

        face_dlg = FaceMovesDialog(
            window=face_host, mode=MODE_MOVE,
            length_unit='mm', angle_unit='degree')
        face_dlg.setFont(font)
        face_dlg.show()
        face_dlg.resize(520, face_dlg.height())
        _pump(qapp)
        face_dlg.set_checked_faces(['Boss.top'])
        face_dlg.set_distance(TWENTY_CHAR_MM)
        assert face_dlg.commit() is False
        note = face_dlg._note
        note.setFont(font)
        _pump(qapp)
        assert note.text() == unit_suffix_hint(TWENTY_CHAR_MM, 'mm')
        width = max(1, note.width())
        hfw = note.heightForWidth(width)
        bounds = QFontMetrics(note.font()).boundingRect(
            0, 0, width, 10000, flags, note.text())
        assert note.height() >= max(hfw, bounds.height(), 1)
        assert app.styleSheet() == saved_ss
        assert app.palette() == saved_pal
        assert app.font() == saved_font
        assert current_theme() is saved_theme
    finally:
        set_current_theme(saved_theme, settings=None)
        app.setStyleSheet(saved_ss)
        app.setPalette(saved_pal)
        app.setFont(saved_font)
        _teardown_dialog(mate_dlg)
        _teardown_dialog(face_dlg)


def test_mutation_evidence(tmp_path):
    import kenforma.ui.product_face_moves as face_mod
    import kenforma.ui.product_mate_configuration as mate_mod
    from kenforma.ui import _numeric_text as numeric_mod

    assembly = _run_assembly(_assembly_source(tmp_path))
    part = _run_part()
    counts = {
        'm1': 0, 'm2': 0, 'm3': 0, 'm4': 0,
        'm5': 0, 'm6': 0, 'm7': 0, 'm8': 0,
    }
    bad = BAD_LENGTH.format(length_unit='mm')
    original_parse = mate_mod.parse_value_text

    def raw_float_parse(text, *, bad_message, empty_ok=True, unit=None):
        raw = '' if text is None else str(text).strip()
        if not raw:
            return (None, '') if empty_ok else (None, bad_message)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None, bad_message
        if value != value:
            return None, bad_message
        return value, ''

    mate_mod.parse_value_text = raw_float_parse
    try:
        spec, error, field = validate_mate_configuration_input(
            configuration='Light', mate='gap', value_text='1_0',
            assembly=assembly)
        try:
            assert spec is None
            assert field == 'value'
            assert error == bad
        except AssertionError:
            counts['m1'] += 1
        else:
            raise AssertionError(
                "Value '1_0' pin must fail when Value uses raw float()")
    finally:
        mate_mod.parse_value_text = original_parse

    original_finite = face_mod._parse_finite

    def raw_float_finite(text):
        raw = '' if text is None else str(text).strip()
        if not raw:
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        return value

    face_mod._parse_finite = raw_float_finite
    try:
        try:
            assert refusal_text(
                _move_spec(distance='1_0'), part=part) == distance_needed('mm')
        except AssertionError:
            counts['m2'] += 1
        else:
            raise AssertionError(
                "Distance '1_0' pin must fail when Distance uses raw float()")
        try:
            assert refusal_text(
                _move_spec(mode=MODE_ROTATE, angle='1_0', origin_z='10'),
                part=part) == angle_needed('degree')
        except AssertionError:
            counts['m3'] += 1
        else:
            raise AssertionError(
                "Angle '1_0' pin must fail when Angle uses raw float()")
        try:
            assert refusal_text(
                _move_spec(
                    mode=MODE_ROTATE, angle='15', origin_x='1_0',
                    origin_z='10'),
                part=part) == origin_needed('mm')
        except AssertionError:
            counts['m4'] += 1
        else:
            raise AssertionError(
                "Origin '1_0' pin must fail when Origin uses raw float()")
    finally:
        face_mod._parse_finite = original_finite

    original_suffix = numeric_mod.unit_suffix_hint
    original_mate_suffix = mate_mod.unit_suffix_hint

    def comma_ok(text, unit):
        folded = numeric_mod.normalize_numeric_text(text)
        if folded.endswith('mm') and ',' in folded:
            number = folded[:-2]
            original = ('' if text is None else str(text)).strip()
            return UNIT_SUFFIX_HINT.format(
                unit=unit, number=number, text=original)
        return original_suffix(text, unit)

    numeric_mod.unit_suffix_hint = comma_ok
    mate_mod.unit_suffix_hint = comma_ok
    try:
        try:
            assert _value_error(assembly, '2,5mm') == bad
        except AssertionError:
            counts['m5'] += 1
        else:
            raise AssertionError(
                "'2,5mm' pin must fail when the helper accepts a comma")
    finally:
        numeric_mod.unit_suffix_hint = original_suffix
        mate_mod.unit_suffix_hint = original_mate_suffix

    order = []
    real_comma = mate_mod.decimal_comma_hint
    real_suffix = mate_mod.unit_suffix_hint

    def comma_spy(text):
        order.append('comma')
        return real_comma(text)

    def suffix_spy(text, unit):
        order.append('suffix')
        return real_suffix(text, unit)

    def swapped(text, *, bad_message, empty_ok=True, unit=None):
        original = '' if text is None else str(text)
        raw = mate_mod.normalize_numeric_text(text)
        if not raw:
            return (None, '') if empty_ok else (None, bad_message)
        suffix = suffix_spy(original, unit) if unit else None
        if suffix is not None:
            return None, suffix
        hint = comma_spy(original)
        if hint is not None:
            return None, hint
        return None, bad_message

    mate_mod.parse_value_text = swapped
    try:
        order.clear()
        mate_mod.parse_value_text('10mm', bad_message=bad, unit='mm')
        try:
            assert order.index('comma') < order.index('suffix')
        except (AssertionError, ValueError):
            counts['m6'] += 1
        else:
            raise AssertionError(
                'precedence pin must fail when the unit hint runs first')
    finally:
        mate_mod.parse_value_text = original_parse

    def value_with_hint(text, *, bad_message, empty_ok=True, unit=None):
        suffix = unit_suffix_hint(text, unit) if unit else None
        if suffix is not None:
            return 10.0, suffix
        return original_parse(
            text, bad_message=bad_message, empty_ok=empty_ok, unit=unit)

    mate_mod.parse_value_text = value_with_hint
    try:
        parsed, msg = mate_mod.parse_value_text(
            '10mm', bad_message=bad, unit='mm')
        try:
            assert parsed is None
            assert msg == HINT_10MM
        except AssertionError:
            counts['m7'] += 1
        else:
            raise AssertionError(
                'value-stays-None pin must fail when the hint returns a value')
    finally:
        mate_mod.parse_value_text = original_parse

    tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
    fixture = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == 'window')
    calls = [
        getattr(child.func, 'id', '')
        for child in ast.walk(fixture)
        if isinstance(child, ast.Call)
    ]
    if 'closing' in calls or 'dispose_window' not in calls:
        counts['m8'] += 1
    else:
        # Rebind locally to the mutant the brief names: closing instead
        # of dispose_window. The AST pin above is the live fixture; this
        # records that replacing dispose_window(built) with closing(built)
        # kills it.
        mutant_calls = [
            'closing' if name == 'dispose_window' else name for name in calls]
        try:
            assert 'dispose_window' in mutant_calls
            assert 'closing' not in mutant_calls
        except AssertionError:
            counts['m8'] += 1
        else:
            raise AssertionError(
                'fixture AST pin must fail when dispose_window is closing')

    assert counts == {
        'm1': 1, 'm2': 1, 'm3': 1, 'm4': 1,
        'm5': 1, 'm6': 1, 'm7': 1, 'm8': 1,
    }
