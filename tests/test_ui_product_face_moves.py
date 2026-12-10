"""
tests/test_ui_product_face_moves.py
===================================
Ctrl+K Move Face… / Rotate Face… — discovery, emit, validation, dialog.

Qt-free tests pin discovery, source emit, and every spec-6 refusal.
Qt tests drive the one Move / Rotate form. Screenshots are
``widget.grab()`` under ``/tmp/batch-l8-face-moves-*.png``. Fixtures
are ordinary CAD source; no secret-like strings.
"""

from __future__ import annotations

import copy
import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_commands.cmd_23_face_moves import PRODUCT_COMMANDS
from kenforma.ui.product_face_moves import (
    AXIS_EDGE,
    AXIS_WORLD,
    FaceMoveSpec,
    KEY_MOVE_FACE,
    KEY_ROTATE_FACE,
    MODE_MOVE,
    MODE_ROTATE,
    TITLE_MOVE_FACE,
    TITLE_ROTATE_FACE,
    apply_face_move,
    apply_face_move_to_window,
    bind_move_face,
    bind_rotate_face,
    call_text,
    caption_text,
    default_rotate_axis,
    face_moves_command_enabled,
    face_moves_disabled_reason,
    list_planar_named_faces,
    preflight_face_move,
    refusal_text,
)
from kenforma.ui.source_undo import SourceUndoStack


HOST = """\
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

INCH_FIRST = HOST.replace(
    'from kenforma.units import UnitSystem, mm, degree',
    'from kenforma.units import UnitSystem, inch, mm, degree',
)

RADIAN_DOC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree, radian

part = Part(
    name='block',
    units=UnitSystem('mm', 'radian'),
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

INCH_DOC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm, degree

part = Part(
    name='block',
    units=UnitSystem('inch', 'degree'),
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

ALIAS_DOC = """\
import kenforma.units as U
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 20.0 * U.mm
zero = 0.0 * U.mm

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=10.0 * U.mm, name='Boss')
"""

DIALOG = 'kenforma.ui.product_face_moves_dialog'
SHOT_PREFIX = '/tmp/batch-l8-face-moves'
LENGTH = 'mm'
ANGLE = 'degree'

CHECK_A_FACE_COPY = 'Check at least one planar face.'
NEED_PLANAR_COPY = (
    'Move and Rotate Face need a named planar face. Run the part first.'
)
MIXED_NORMALS_COPY = 'Checked faces must face the same way to move together.'
NOT_PLANAR_COPY = 'Checked faces must be named planar faces.'
MIN_DISTANCE_COPY = 'Distance must be at least 0.001 mm.'
DISTANCE_NEEDED_MM = 'Distance must be a non-zero number in mm.'
ANGLE_NEEDED_DEG = (
    'Angle must be a non-zero number in degree, inside ±90°.'
)
ANGLE_NEEDED_RAD = (
    'Angle must be a non-zero number in radian, inside ±π/2 radian.'
)
ORIGIN_NEEDED_MM = 'Origin must be a number in mm.'
DECIMAL_COMMA_COPY = 'Use a point for decimals: 2.5, not 2,5.'
INVALID_NAME_COPY = 'A feature name must be a Python identifier.'
DUPLICATE_BOSS = "A feature named 'Boss' already exists in this part."
DUPLICATE_OUTLINE = "A feature named 'outline' already exists in this part."
ASSEMBLY_COPY = (
    'Move and Rotate Face work on a part. Open a part document first.'
)
COPY_FAILED_COPY = (
    'Could not copy the part to check this Move Face / Rotate Face.'
)
AXIS_NOT_IN_PLANE_COPY = (
    'The axis must lie in the face plane '
    '(origin on the face, direction perpendicular to the face normal).'
)
AXIS_CROSSES_COPY = (
    'The axis must lie on an edge of the face. '
    'An axis that crosses the face is not allowed.'
)
COLLAPSE_COPY = (
    'This move would collapse the solid '
    '(adjacent faces would meet or pass through each other).'
)
REBUILD_FAILED_COPY = (
    'The part did not rebuild after this Move Face / Rotate Face.'
)
STALE_FACE_COPY = 'Boss.top is not a named planar face on this part.'
HISTORY_CAPTION_COPY = (
    'History-based: adds a Move Face / Rotate Face feature after the '
    'current tree. Earlier features are not edited.'
)
MOVE_VS_OFFSET_COPY = (
    'Along the shared normal, as a Move Face feature — Offset Face… '
    'still offsets each face by a distance, including opposite faces.'
)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _compile_exec(source: str) -> dict:
    namespace = {}
    exec(compile(source, '<face_move>', 'exec'), namespace)
    return namespace


def _seed_text(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f'{value:.12g}'


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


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
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _spec(**kwargs) -> FaceMoveSpec:
    base = dict(
        mode=MODE_MOVE,
        faces=('Boss.top',),
        distance='2',
        angle='15',
        axis_kind=AXIS_WORLD,
        direction='X',
        origin_x='0',
        origin_y='0',
        origin_z='10',
        length_unit=LENGTH,
        angle_unit=ANGLE,
    )
    base.update(kwargs)
    return FaceMoveSpec(**base)


class FaceMoveHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.fail_rebuild = False
        self.rebuild_error = 'rebuild failed'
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
        if not self.replace_ok:
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        return True

    def _run_now_after_edit(self):
        if self.fail_rebuild:
            return False
        self.rebuilds += 1
        self._part = _run(self._source)
        self._last_part = self._part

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


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        found = discover_product_commands(force=True)
        move = [cmd for cmd in found if cmd.spec.key == KEY_MOVE_FACE]
        rotate = [cmd for cmd in found if cmd.spec.key == KEY_ROTATE_FACE]
        assert len(move) == 1
        assert len(rotate) == 1
        assert move[0].spec.title == 'Move Face…'
        assert rotate[0].spec.title == 'Rotate Face…'
        assert TITLE_MOVE_FACE == 'Move Face…'
        assert TITLE_ROTATE_FACE == 'Rotate Face…'
        assert move[0].origin.endswith('.cmd_23_face_moves')
        assert rotate[0].origin.endswith('.cmd_23_face_moves')
        assert move[0].spec.contexts == frozenset(('part',))
        assert rotate[0].spec.contexts == frozenset(('part',))
        assert move[0].rank == 10
        assert rotate[0].rank == 20
        assert 'offset_face' not in (
            move[0].spec.key, rotate[0].spec.key)
        assert 'Offset Face…' not in (
            move[0].spec.title, rotate[0].spec.title)
        assert TITLE_MOVE_FACE != 'Offset Face…'
        window = SimpleNamespace()
        assert callable(move[0].bind(window))
        assert callable(rotate[0].bind(window))
        assert DIALOG not in sys.modules
        assert callable(bind_move_face(SimpleNamespace()))
        assert callable(bind_rotate_face(SimpleNamespace()))
        assert DIALOG not in sys.modules

    def test_command_row_bind_is_move_then_rotate(self):
        assert PRODUCT_COMMANDS[0].bind is bind_move_face
        assert PRODUCT_COMMANDS[1].bind is bind_rotate_face
        assert PRODUCT_COMMANDS[0].spec.key == 'move_face'
        assert PRODUCT_COMMANDS[1].spec.key == 'rotate_face'


class TestDisabled:
    def test_assembly_and_missing_planar_face(self):
        assembly = SimpleNamespace(
            _last_part=object(),
            _mate_result=SimpleNamespace(assembly=object()),
        )
        assert face_moves_disabled_reason(assembly) == ASSEMBLY_COPY
        assert face_moves_command_enabled(assembly) is False
        missing = SimpleNamespace(_last_part=None)
        assert face_moves_disabled_reason(missing) == NEED_PLANAR_COPY
        assert face_moves_command_enabled(missing) is False
        empty = SimpleNamespace()
        assert face_moves_disabled_reason(empty) == NEED_PLANAR_COPY
        host = FaceMoveHost()
        assert face_moves_disabled_reason(host) == ''
        assert face_moves_command_enabled(host) is True


class TestEmit:
    def test_move_and_rotate_literals(self):
        part = _run(HOST)
        move = _spec(mode=MODE_MOVE, faces=('Boss.top',), distance='2', name='')
        assert call_text('part', move, part=part, length_unit='mm') == (
            "part.move_face('Boss.top', (0 * mm, 0 * mm, 2 * mm))"
        )
        rotate = _spec(
            mode=MODE_ROTATE, faces=('Boss.top',), angle='15',
            axis_kind=AXIS_WORLD, direction='X',
            origin_x='0', origin_y='0', origin_z='10', name='Tilt',
        )
        assert call_text(
            'part', rotate, part=part, length_unit='mm', angle_unit='degree',
        ) == (
            "part.rotate_face('Boss.top', ((0 * mm, 0 * mm, 10 * mm), "
            "(1, 0, 0)), 15 * degree, name='Tilt')"
        )
        line = caption_text(move, part=part)
        assert HISTORY_CAPTION_COPY in line
        assert 'Boss.top moves +2 mm along its normal' in line
        tilt = caption_text(rotate, part=part)
        assert 'Boss.top tilts 15° about X through (0, 0, 10) mm' in tilt
        side = _spec(mode=MODE_MOVE, faces=('Boss.side_0',), distance='2', name='')
        assert call_text('part', side, part=part, length_unit='mm') == (
            "part.move_face('Boss.side_0', (0 * mm, -2 * mm, 0 * mm))"
        )
        y_axis = _spec(
            mode=MODE_ROTATE, direction='Y', origin_x='0', origin_y='0',
            origin_z='10', angle='15', name='',
        )
        assert call_text(
            'part', y_axis, part=part, length_unit='mm', angle_unit='degree',
        ) == (
            "part.rotate_face('Boss.top', ((0 * mm, 0 * mm, 10 * mm), "
            "(0, 1, 0)), 15 * degree)"
        )


class TestValidation:
    @pytest.mark.parametrize('kwargs, message', [
        (dict(faces=()), CHECK_A_FACE_COPY),
        (dict(distance=''), DISTANCE_NEEDED_MM),
        (dict(distance='abc'), DISTANCE_NEEDED_MM),
        (dict(distance='0'), DISTANCE_NEEDED_MM),
        (dict(distance='nan'), DISTANCE_NEEDED_MM),
        (dict(distance='0.0001'), MIN_DISTANCE_COPY),
        (dict(distance='2,5'), DECIMAL_COMMA_COPY),
        (dict(distance='10²'), DISTANCE_NEEDED_MM),
        (dict(distance='\u2082'), DISTANCE_NEEDED_MM),
        (dict(distance='\u2460'), DISTANCE_NEEDED_MM),
        (dict(distance='\u00bd'), DISTANCE_NEEDED_MM),
        (dict(faces=('Boss.top', 'Boss.side_0'), distance='2'),
         MIXED_NORMALS_COPY),
        (dict(faces=('Boss.nope',), distance='2'), NOT_PLANAR_COPY),
        (dict(mode=MODE_ROTATE, angle='0'), ANGLE_NEEDED_DEG),
        (dict(mode=MODE_ROTATE, angle='1e-10'), ANGLE_NEEDED_DEG),
        (dict(mode=MODE_ROTATE, angle='90'), ANGLE_NEEDED_DEG),
        (dict(mode=MODE_ROTATE, angle='-95'), ANGLE_NEEDED_DEG),
        (dict(mode=MODE_ROTATE, angle='nan'), ANGLE_NEEDED_DEG),
        (dict(mode=MODE_ROTATE, angle='2,5'), DECIMAL_COMMA_COPY),
        (dict(mode=MODE_ROTATE, angle='5²'), ANGLE_NEEDED_DEG),
        (dict(mode=MODE_ROTATE, axis_kind=AXIS_EDGE, edge='Nope.edge_9',
              angle='15'), 'Nope.edge_9 is not a straight named edge on this part.'),
        (dict(mode=MODE_ROTATE, origin_x='abc', angle='15'),
         ORIGIN_NEEDED_MM),
        (dict(mode=MODE_ROTATE, origin_x='2,5', angle='15'),
         DECIMAL_COMMA_COPY),
        (dict(distance='1,000'), DISTANCE_NEEDED_MM),
        (dict(name='Boss'), DUPLICATE_BOSS),
        (dict(name='outline'), DUPLICATE_OUTLINE),
        (dict(name='bad name!'), INVALID_NAME_COPY),
        (dict(name='1abc'), INVALID_NAME_COPY),
        (dict(mode=MODE_ROTATE, origin_x='10', origin_y='10', origin_z='10',
              angle='15'), AXIS_CROSSES_COPY),
    ])
    def test_refusals_write_nothing(self, kwargs, message):
        host = FaceMoveHost()
        before = host._source
        spec = _spec(**kwargs)
        assert refusal_text(spec, part=host._last_part) == message
        edit = apply_face_move(before, spec, part=host._last_part)
        assert isinstance(edit, Refusal)
        assert edit.message == message
        assert host._source == before
        refused = apply_face_move_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert host._source == before
        assert host.writes == []
        assert host.rebuilds == 0
        assert host.stack.peek_undo() is None

    def test_radian_limits_use_field_unit(self):
        part = _run(RADIAN_DOC)
        spec = _spec(
            mode=MODE_ROTATE, angle='0', angle_unit='radian', origin_z='10')
        assert refusal_text(spec, part=part) == ANGLE_NEEDED_RAD
        too_big = _spec(
            mode=MODE_ROTATE, angle='1.6', angle_unit='radian', origin_z='10')
        assert refusal_text(too_big, part=part) == ANGLE_NEEDED_RAD

    def test_inch_min_distance(self):
        part = _run(INCH_DOC)
        spec = _spec(distance='0.00003', length_unit='inch')
        assert refusal_text(spec, part=part) == MIN_DISTANCE_COPY

    def test_superscript_refuses_and_folded_digits_write(self):
        host = FaceMoveHost()
        before = host._source
        move = _spec(distance='10²', name='')
        assert refusal_text(move, part=host._last_part) == DISTANCE_NEEDED_MM
        refused = apply_face_move_to_window(host, move)
        assert isinstance(refused, Refusal)
        assert refused.message == DISTANCE_NEEDED_MM
        assert host._source == before
        assert host._source.encode('utf-8') == before.encode('utf-8')
        assert host.writes == []
        rotate = _spec(
            mode=MODE_ROTATE, angle='5²', origin_z='10', name='')
        assert refusal_text(rotate, part=host._last_part) == ANGLE_NEEDED_DEG
        refused = apply_face_move_to_window(host, rotate)
        assert isinstance(refused, Refusal)
        assert refused.message == ANGLE_NEEDED_DEG
        assert host._source == before
        assert host._source.encode('utf-8') == before.encode('utf-8')
        assert host.writes == []
        fullwidth = _spec(distance='５', name='')
        edit = apply_face_move_to_window(host, fullwidth)
        assert not isinstance(edit, Refusal), edit
        line = [
            row for row in host._source.splitlines() if 'move_face' in row
        ][-1]
        assert line == "part.move_face('Boss.top', (0 * mm, 0 * mm, 5 * mm))"
        host2 = FaceMoveHost()
        before2 = host2._source
        arabic = _spec(distance='\u0662', name='')
        edit2 = apply_face_move_to_window(host2, arabic)
        assert not isinstance(edit2, Refusal), edit2
        aline = [
            row for row in host2._source.splitlines() if 'move_face' in row
        ][-1]
        assert aline == "part.move_face('Boss.top', (0 * mm, 0 * mm, 2 * mm))"
        assert host2._source != before2

    def test_rotate_also_refuses_a_non_planar_face(self, monkeypatch):
        part = _run(HOST)

        class _NotPlane:
            is_plane = False
            normal = (0.0, 0.0, 1.0)
            point = (0.01, 0.01, 0.01)

        def fake_frame(_part, ident):
            if ident == 'Boss.top':
                return _NotPlane()
            raise KeyError(ident)

        monkeypatch.setattr(
            'kenforma.ui.product_face_moves.named_face_frame', fake_frame)
        spec = _spec(mode=MODE_ROTATE, faces=('Boss.top',), angle='15')
        assert refusal_text(spec, part=part) == NOT_PLANAR_COPY


class TestPlanarFilter:
    def test_list_drops_a_non_plane_named_face(self, monkeypatch):
        from kenforma.geometry.face_frame import named_face_frame as real_frame

        part = _run(HOST)
        real = list_planar_named_faces(part)
        assert 'Boss.top' in real

        class _NotPlane:
            is_plane = False
            normal = (0.0, 0.0, 1.0)
            point = (0.01, 0.01, 0.01)

        def fake_frame(_part, ident):
            if ident == 'Boss.top':
                return _NotPlane()
            return real_frame(_part, ident)

        monkeypatch.setattr(
            'kenforma.ui.product_face_moves.named_face_frame', fake_frame)
        listed = list_planar_named_faces(part)
        assert 'Boss.top' not in listed


class TestPreflight:
    def test_deepcopy_raise_refuses_and_writes_nothing(self, monkeypatch):
        host = FaceMoveHost()
        before = host._source

        def boom(_obj):
            raise RuntimeError('no copy')

        monkeypatch.setattr(copy, 'deepcopy', boom)
        spec = _spec(distance='2', name='')
        assert preflight_face_move(host._last_part, spec) == COPY_FAILED_COPY
        refused = apply_face_move_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert refused.message == COPY_FAILED_COPY
        assert host._source == before
        assert host.writes == []
        assert host.rebuilds == 0

    def test_preflight_actually_deepcopies(self):
        host = FaceMoveHost()
        spec = _spec(distance='2', name='')
        n_features = len(host._last_part.features)
        assert preflight_face_move(host._last_part, spec) is None
        assert len(host._last_part.features) == n_features
        edit = apply_face_move(host._source, spec, part=host._last_part)
        assert not isinstance(edit, Refusal), edit
        assert len(host._last_part.features) == n_features

    def test_stale_face_is_not_written(self):
        host = FaceMoveHost()
        before = host._source
        spec = _spec(faces=('Boss.nope',), distance='2')
        refused = apply_face_move_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert refused.message == NOT_PLANAR_COPY
        assert host._source == before
        assert 'Boss.nope' not in host._source

    def test_axis_not_in_plane_and_rotate_about_normal(self):
        part = _run(HOST)
        off_plane = _spec(
            mode=MODE_ROTATE, origin_x='0', origin_y='0', origin_z='0',
            direction='X', angle='15', name='')
        assert preflight_face_move(part, off_plane) == AXIS_NOT_IN_PLANE_COPY
        about_normal = _spec(
            mode=MODE_ROTATE, origin_x='0', origin_y='0', origin_z='10',
            direction='Z', angle='15', name='')
        assert preflight_face_move(part, about_normal) == AXIS_NOT_IN_PLANE_COPY
        on_plane = _spec(
            mode=MODE_ROTATE, origin_x='0', origin_y='0', origin_z='10',
            direction='X', angle='15', name='')
        assert preflight_face_move(part, on_plane) is None

    def test_collapse_move_refuses(self):
        part = _run(HOST)
        collapse = _spec(distance='-12', name='')
        assert preflight_face_move(part, collapse) == COLLAPSE_COPY
        ok = _spec(distance='-2', name='')
        assert preflight_face_move(part, ok) is None

    def test_seeded_origin_is_on_the_face(self):
        part = _run(HOST)
        origin, letter = default_rotate_axis(part, ('Boss.top',), 'mm')
        assert origin == pytest.approx((0.0, 0.0, 10.0), abs=1e-6)
        assert letter == 'X'
        spec = _spec(
            mode=MODE_ROTATE,
            origin_x=_seed_text(origin[0]),
            origin_y=_seed_text(origin[1]),
            origin_z=_seed_text(origin[2]),
            direction=letter,
            angle='15',
            name='',
        )
        assert preflight_face_move(part, spec) is None
        crossing = _spec(
            mode=MODE_ROTATE, origin_x='10', origin_y='10', origin_z='10',
            direction='X', angle='15', name='')
        assert preflight_face_move(part, crossing) == AXIS_CROSSES_COPY
        assert refusal_text(crossing, part=part) == AXIS_CROSSES_COPY

    def test_empty_message_exceptions_refuse_closed(self, monkeypatch):
        host = FaceMoveHost()
        before = host._source
        spec = _spec(
            mode=MODE_ROTATE, origin_x='0', origin_y='0', origin_z='10',
            angle='15', name='')
        cases = (
            (ValueError('x'), 'x'),
            (ValueError(), COPY_FAILED_COPY),
            (TypeError(), COPY_FAILED_COPY),
            (RuntimeError(), COPY_FAILED_COPY),
            (KeyError('Boss.top'), STALE_FACE_COPY),
            (KeyError(), COPY_FAILED_COPY),
        )
        for raised, message in cases:
            def boom(_part, _spec, exc=raised):
                raise exc

            monkeypatch.setattr(
                'kenforma.ui.product_face_moves._invoke_api', boom)
            assert preflight_face_move(host._last_part, spec) == message
            refused = apply_face_move_to_window(host, spec)
            assert isinstance(refused, Refusal)
            assert refused.message == message
            assert host._source == before
            assert host.writes == []

    def test_try_build_surfaces_evaluate_error(self, monkeypatch):
        class Boom:
            def __init__(self, _part):
                pass

            def evaluate(self):
                raise RuntimeError('kernel refused this rotate')

        monkeypatch.setattr('kenforma.export.step.FeatureEvaluator', Boom)
        host = FaceMoveHost()
        before = host._source
        spec = _spec(
            mode=MODE_ROTATE, origin_x='0', origin_y='0', origin_z='10',
            angle='15', name='')
        assert preflight_face_move(host._last_part, spec) == (
            'kernel refused this rotate')
        refused = apply_face_move_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert refused.message == 'kernel refused this rotate'
        assert host._source == before
        assert host.writes == []

    def test_preflight_none_part_is_copy_failed(self):
        assert preflight_face_move(None, _spec()) == COPY_FAILED_COPY


class TestApply:
    def test_move_apply_and_undo_restore_bytes(self):
        host = FaceMoveHost()
        before = host._source
        spec = _spec(mode=MODE_MOVE, distance='2', name='')
        edit = apply_face_move_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert "part.move_face('Boss.top', (0 * mm, 0 * mm, 2 * mm))" in host._source
        assert host.rebuilds == 1
        assert host._dirty is True
        assert host.undo() is not None
        assert host._source == before

    def test_blank_name_is_omitted(self):
        part = _run(HOST)
        spec = _spec(name='   ')
        text = call_text('part', spec, part=part, length_unit='mm')
        assert 'name=' not in text

    def test_mm_document_with_inch_imported_first_emits_mm(self):
        host = FaceMoveHost(INCH_FIRST)
        before = host._source
        spec = _spec(distance='2', name='')
        edit = apply_face_move_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert "part.move_face('Boss.top', (0 * mm, 0 * mm, 2 * mm))" in host._source
        line = [
            row for row in host._source.splitlines()
            if 'move_face' in row
        ][-1]
        assert '* inch' not in line
        assert host._source != before
        _compile_exec(host._source)

    def test_radian_document_with_degree_imported_emits_radian(self):
        host = FaceMoveHost(RADIAN_DOC)
        spec = _spec(
            mode=MODE_ROTATE, angle='0.2', angle_unit='radian',
            origin_x='0', origin_y='0', origin_z='10', direction='X',
            name='')
        edit = apply_face_move_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert '0.2 * radian' in host._source
        line = [
            row for row in host._source.splitlines()
            if 'rotate_face' in row
        ][-1]
        assert '* degree' not in line
        _compile_exec(host._source)

    def test_inch_document_emits_inch(self):
        host = FaceMoveHost(INCH_DOC)
        spec = _spec(distance='0.5', length_unit='inch', name='')
        edit = apply_face_move_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        line = [
            row for row in host._source.splitlines() if 'move_face' in row
        ][-1]
        assert line == "part.move_face('Boss.top', (0 * inch, 0 * inch, 0.5 * inch))"
        _compile_exec(host._source)
        origin, letter = default_rotate_axis(host._last_part, ('Boss.top',), 'inch')
        rotate = _spec(
            mode=MODE_ROTATE, angle='15', length_unit='inch',
            origin_x=_seed_text(origin[0]), origin_y=_seed_text(origin[1]),
            origin_z=_seed_text(origin[2]), direction=letter, name='')
        host2 = FaceMoveHost(INCH_DOC)
        edit2 = apply_face_move_to_window(host2, rotate)
        assert not isinstance(edit2, Refusal), edit2
        rline = [
            row for row in host2._source.splitlines() if 'rotate_face' in row
        ][-1]
        assert '* inch' in rline
        assert '* mm' not in rline
        _compile_exec(host2._source)

    def test_alias_import_emits_bound_spelling(self):
        host = FaceMoveHost(ALIAS_DOC)
        spec = _spec(distance='2', name='')
        edit = apply_face_move_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        line = [
            row for row in host._source.splitlines() if 'move_face' in row
        ][-1]
        assert line == "part.move_face('Boss.top', (0 * U.mm, 0 * U.mm, 2 * U.mm))"
        _compile_exec(host._source)
        rotate = _spec(
            mode=MODE_ROTATE, origin_x='0', origin_y='0', origin_z='10',
            direction='X', angle='15', name='')
        host2 = FaceMoveHost(ALIAS_DOC)
        edit2 = apply_face_move_to_window(host2, rotate)
        assert not isinstance(edit2, Refusal), edit2
        rline = [
            row for row in host2._source.splitlines() if 'rotate_face' in row
        ][-1]
        assert '* U.degree' in rline
        assert '* U.mm' in rline
        _compile_exec(host2._source)

    def test_rebuild_failure_rolls_back_and_keeps_prior_dirty(self):
        host = FaceMoveHost()
        before = host._source
        host._dirty = False
        host.fail_rebuild = True
        spec = _spec(distance='2', name='')
        refused = apply_face_move_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert refused.message == 'Nothing was written.'
        assert refused.fix == (
            'The rebuild stopped with an error before it finished.')
        assert host._source == before
        assert host._dirty is False
        assert host.stack.peek_undo() is None
        assert host.stack.peek_redo() is None


@pytest.mark.occ
def test_move_rebuilds_volume_and_undo_restores_source():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for move-face B-rep')
    from kenforma.export.step import FeatureEvaluator

    host = FaceMoveHost()
    before = host._source
    shape, _solids = FeatureEvaluator(host._last_part).evaluate()
    assert shape is not None
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    def volume(part):
        built, _ = FeatureEvaluator(part).evaluate()
        props = GProp_GProps()
        brepgprop.VolumeProperties(built, props)
        return props.Mass()

    vol_before = volume(host._last_part)
    top_area = 20.0 * 20.0
    spec = _spec(mode=MODE_MOVE, distance='2', name='')
    edit = apply_face_move_to_window(host, spec)
    assert not isinstance(edit, Refusal), edit
    vol_after = volume(host._last_part)
    expected = vol_before + top_area * 2.0
    assert vol_after == pytest.approx(expected, rel=1e-6)
    host.undo()
    assert host._source == before


@pytest.mark.occ
def test_dialog_default_rotate_axis_builds(qapp):
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for rotate-face B-rep')
    from kenforma.export.step import FeatureEvaluator
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost()
    dlg = FaceMovesDialog(window=host, mode=MODE_ROTATE)
    try:
        dlg.set_checked_faces(['Boss.top'])
        dlg.set_angle('15')
        assert dlg._ok.isEnabled() is True
        assert dlg.commit() is True
        shape, _solids = FeatureEvaluator(host._last_part).evaluate()
        assert shape is not None
        assert "part.rotate_face('Boss.top'" in host._source
        assert '(10 * mm, 10 * mm, 10 * mm)' not in host._source
        dlg.set_origin(10, 10, 10)
        dlg.set_direction('X')
        dlg.set_angle('15')
        assert dlg._ok.isEnabled() is False
        assert dlg.commit() is False
    finally:
        _teardown(dlg)


def test_mode_switch_drops_stale_rotate_values(qapp):
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost()
    dlg = FaceMovesDialog(window=host, mode=MODE_MOVE)
    try:
        dlg.set_checked_faces(['Boss.top'])
        dlg.set_distance('2')
        dlg.set_angle('15')
        dlg.set_name('Tilt')
        dlg.set_origin(0, 0, 10)
        dlg.set_mode(MODE_ROTATE)
        dlg.set_mode(MODE_MOVE)
        dlg.set_name('')
        assert dlg.commit() is True
        assert "part.move_face('Boss.top', (0 * mm, 0 * mm, 2 * mm))" in host._source
        assert 'rotate_face' not in host._source
        assert '15 * degree' not in host._source
        assert "name='Tilt'" not in host._source
    finally:
        _teardown(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_shift_tab_and_esc(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost()
    before = host._source
    dlg = FaceMovesDialog(window=host, mode=MODE_MOVE)
    try:
        dlg.show()
        qapp.processEvents()
        dlg.set_checked_faces(['Boss.top'])
        dlg.set_distance('2')
        dlg._faces.setFocus()
        qapp.processEvents()
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        assert dlg.focusWidget() is not None
        names = []
        widget = dlg.focusWidget()
        if widget is not None:
            names.append(widget.objectName())
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
        if dlg.focusWidget() is not None:
            names.append(dlg.focusWidget().objectName())
        QTest.keyClick(dlg, Qt.Key.Key_Backtab)
        qapp.processEvents()
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert host._source == before
        assert host.writes == []
        assert dlg.committed is False
    finally:
        _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
def test_offscreen_screenshots_both_palettes(qapp):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog
    from kenforma.ui.theme import (
        PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
    )

    app = qapp
    app.setPalette(app.style().standardPalette())
    saved_ss = app.styleSheet()
    saved_pal = QPalette(app.palette())
    saved_theme = current_theme()
    shots = []
    dialogs = []
    try:
        for theme, tag in (
                (PALETTE_A_NAME, 'futuristic_blue'),
                (PALETTE_B_NAME, 'ubuntu_purple')):
            set_current_theme(theme, settings=None)
            ss_now = app.styleSheet()
            pal_now = QPalette(app.palette())
            theme_now = current_theme()
            host = FaceMoveHost()
            dlg = FaceMovesDialog(window=host, mode=MODE_MOVE)
            dialogs.append(dlg)
            dlg.set_checked_faces(['Boss.top'])
            dlg.set_distance('2')
            dlg.show()
            app.processEvents()
            shots.append(_shot(dlg, f'move-{tag}'))
            dlg.set_mode(MODE_ROTATE)
            dlg.set_origin(0, 0, 10)
            dlg.set_angle('15')
            dlg.set_name('Tilt')
            app.processEvents()
            shots.append(_shot(dlg, f'rotate-{tag}'))
            dlg.set_checked_faces([])
            assert dlg.commit() is False
            app.processEvents()
            shots.append(_shot(dlg, f'refusal-{tag}'))
            dlg.close()
            dlg.deleteLater()
            QApplication.sendPostedEvents(
                None, QEvent.Type.DeferredDelete.value)
            assert app.styleSheet() == ss_now
            assert app.palette() == pal_now
            assert current_theme().name == theme_now.name
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    finally:
        set_current_theme(saved_theme, settings=None)
        app.setPalette(saved_pal)
        app.setStyleSheet(saved_ss)
        for dlg in dialogs:
            _teardown(dlg)
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    assert len(shots) == 6


def test_dialog_validation_focus(qapp):
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost()
    before = host._source
    dlg = FaceMovesDialog(
        window=host, mode=MODE_MOVE, length_unit=LENGTH, angle_unit=ANGLE)
    try:
        assert dlg._ok.isEnabled() is False
        assert dlg.commit() is False
        assert dlg.last_error == CHECK_A_FACE_COPY
        assert host._source == before
        dlg.set_checked_faces(['Boss.top'])
        dlg.set_distance('abc')
        assert dlg.commit() is False
        assert dlg.last_error == DISTANCE_NEEDED_MM
        dlg.set_distance('2')
        assert dlg.last_error == ''
        assert dlg._ok.isEnabled() is True
        dlg.set_mode(MODE_ROTATE)
        dlg.set_angle('90')
        assert dlg.commit() is False
        assert dlg.last_error == ANGLE_NEEDED_DEG
        assert host._source == before
        assert host.writes == []
    finally:
        _teardown(dlg)


def test_dialog_axis_radios_and_seeded_origin(qapp):
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost()
    dlg = FaceMovesDialog(window=host, mode=MODE_ROTATE)
    try:
        assert dlg._dir_x.text() == 'X'
        assert dlg._dir_y.text() == 'Y'
        assert dlg._dir_z.text() == 'Z'
        assert dlg._dir_x.property('axisLetter') == 'X'
        assert dlg._dir_y.property('axisLetter') == 'Y'
        assert dlg._dir_z.property('axisLetter') == 'Z'
        assert int(dlg._dir_x.property('worldDirectionX')) == 1
        assert int(dlg._dir_x.property('worldDirectionY')) == 0
        assert int(dlg._dir_x.property('worldDirectionZ')) == 0
        assert int(dlg._dir_y.property('worldDirectionX')) == 0
        assert int(dlg._dir_y.property('worldDirectionY')) == 1
        assert int(dlg._dir_y.property('worldDirectionZ')) == 0
        assert int(dlg._dir_z.property('worldDirectionX')) == 0
        assert int(dlg._dir_z.property('worldDirectionY')) == 0
        assert int(dlg._dir_z.property('worldDirectionZ')) == 1
        assert dlg._axis_edge.property('axisKind') == 'edge'
        assert dlg._axis_world.property('axisKind') == 'world'
        dlg.set_checked_faces(['Boss.top'])
        spec = dlg.current_spec()
        assert spec.axis_kind == 'world'
        assert float(dlg._origin_x.text()) == pytest.approx(0.0, abs=1e-6)
        assert float(dlg._origin_y.text()) == pytest.approx(0.0, abs=1e-6)
        assert float(dlg._origin_z.text()) == pytest.approx(10.0, abs=1e-6)
        assert spec.direction == 'X'
        assert 'edge of the face' in dlg._axis_world.toolTip()
        dlg.set_direction('Y')
        assert dlg.current_spec().direction == 'Y'
        dlg.set_axis_kind('edge')
        assert dlg.current_spec().axis_kind == 'edge'
        dlg.set_axis_kind('world')
        assert dlg.current_spec().axis_kind == 'world'
        dlg.set_direction('Y')
        dlg.set_angle('15')
        emitted = call_text(
            'part', dlg.current_spec(), part=host._last_part,
            length_unit='mm', angle_unit='degree')
        assert '(0, 1, 0)' in emitted
        assert dlg._move_vs_offset.text() == MOVE_VS_OFFSET_COPY
    finally:
        _teardown(dlg)


def test_dialog_prefill_selected_face_and_refusal_ink(qapp):
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost()
    host._selected_face_identifier = 'Boss.top'
    dlg = FaceMovesDialog(window=host, mode=MODE_MOVE)
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg.checked_faces() == ('Boss.top',)
        ss = dlg._note.styleSheet().replace(' ', '')
        assert 'font-weight:600' in ss
        assert dlg._schematic.wordWrap() is True
        assert dlg._schematic.minimumHeight() >= 72
        dlg.set_distance('2,5')
        assert dlg.commit() is False
        assert dlg.last_error == DECIMAL_COMMA_COPY
        dlg.set_distance('2')
        assert dlg.last_error == ''
        assert dlg._ok.isEnabled() is True
        from kenforma.ui.offset_face_dialog import _refusal_color
        from kenforma.ui.theme import PALETTE_A_NAME, current_theme, set_current_theme
        saved_theme = current_theme()
        try:
            set_current_theme(PALETTE_A_NAME, settings=None)
            dlg._apply_chrome()
            dlg._paint_refusal()
            qapp.processEvents()
            ink = _refusal_color(dlg).name()
            assert ink.lower() in dlg._note.styleSheet().lower()
        finally:
            set_current_theme(saved_theme, settings=None)
        assert dlg._note.minimumHeight() >= 28
        dlg.resize(520, 620)
        font = dlg.font()
        font.setPointSize(14)
        dlg.setFont(font)
        dlg._move_vs_offset.setFont(font)
        qapp.processEvents()
        dlg._fit_caption()
        qapp.processEvents()
        label = dlg._move_vs_offset
        needed = int(label.heightForWidth(max(int(label.width()), 1)) or 0)
        assert label.minimumHeight() >= needed
        assert label.height() >= needed or label.minimumHeight() >= needed
    finally:
        _teardown(dlg)


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path
