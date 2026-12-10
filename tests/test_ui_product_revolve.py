"""
tests/test_ui_product_revolve.py
===============================
Ctrl+K Revolved Boss/Base… and Revolved Cut… — discovery, emit, form.

Qt-free tests pin discovery, emit kwarg order, refusals, undo, and
the Edit Feature round trip. Qt tests drive the property form.
Screenshots are ``widget.grab()`` under
``/tmp/batch-l7-revolve-*.png``. The preview is a labelled schematic,
not a GPU viewport. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import math
import os
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.feature_edit import revolve_edit_from_source
from kenforma.ui.picking import Refusal
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_extrude_conditions import list_sketches, parse_finite
from kenforma.ui.product_revolve import (
    apply_revolve,
    apply_revolve_to_window,
    revolve_command_enabled,
    revolve_disabled_reason,
    schematic_caption,
    validate_spec,
)
from kenforma.ui.product_revolve import RevolveSpec
from kenforma.ui.source_undo import SourceUndoStack


HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    return sk
"""

STAR_HOST = """\
from kenforma.units import *
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part

part = Part(
    name='revolve_pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    return sk
"""

STAR_MM_HOST = """\
from kenforma.units import *
from kenforma.units import mm
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part

part = Part(
    name='revolve_pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    return sk
"""

STAR_REBIND_HOST = STAR_HOST.rstrip() + '\nmm = inch\n'

STAR_REFUSAL_MSG = (
    'Star-import of kenforma.units is refused '
    '(line 1: from kenforma.units import *).'
)
STAR_REFUSAL_FIX = 'Import each unit under its own name.'

RADIAN_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, radian

part = Part(
    name='revolve_pad',
    units=UnitSystem('mm', 'radian'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    return sk
"""

CROSSING_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_cross',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [
            (-5.0 * mm, 0.0 * mm),
            (10.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm),
            (-5.0 * mm, 10.0 * mm),
        ],
        name='crosser',
    )
    return sk
"""

OPEN_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_open',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h)],
        closed=False,
        name='open_path',
    )
    return sk
"""

RING_PLUS_OPEN_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_ring_open',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h)],
        closed=False,
        name='open_path',
    )
    return sk
"""

RING_PLUS_CONST_OPEN_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_const_open',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    sk.construction(sk.polyline(
        [(r0, zero), (r1, zero), (r1, h)],
        closed=False,
        name='open_path',
    ))
    return sk
"""

RING_PLUS_CONST_CROSS_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_const_cross',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    sk.construction(sk.polyline(
        [
            (-5.0 * mm, 0.0 * mm),
            (10.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm),
            (-5.0 * mm, 10.0 * mm),
        ],
        name='cross_box',
    ))
    return sk
"""

CROSSING_X_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_cross_x',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [
            (10.0 * mm, -5.0 * mm),
            (20.0 * mm, -5.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (10.0 * mm, 10.0 * mm),
        ],
        name='cross_x',
    )
    return sk
"""

CROSSING_Y_HOST = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_cross_y',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [
            (-5.0 * mm, 0.0 * mm),
            (10.0 * mm, 0.0 * mm),
            (10.0 * mm, 10.0 * mm),
            (-5.0 * mm, 10.0 * mm),
        ],
        name='cross_y',
    )
    return sk
"""

FULL_TURN_RAD = 2.0 * math.pi
FULL_TURN_RAD_TEXT = repr(FULL_TURN_RAD)
ANGLE2_RAD = math.radians(30.0)
ANGLE2_RAD_TEXT = repr(ANGLE2_RAD)
CROSSING_MSG = (
    'The profile crosses the rotation axis. '
    'Move it to one side, then revolve.'
)
COMMA_25 = 'Use a point for decimals: 2.5, not 2,5.'

DIALOG = 'kenforma.ui.product_revolve_dialog'
SHOT_PREFIX = '/tmp/batch-l7-revolve'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _feature_call(source: str, method: str) -> str:
    for line in source.splitlines():
        stripped = line.strip()
        if f'.{method}(' in stripped:
            return stripped
    raise AssertionError(method)


def _lineno(source: str, token: str, part=None) -> int:
    for option in list_sketches(source, part):
        if option.token == token:
            return option.lineno
    raise AssertionError(token)


def _boss_spec(**kwargs):
    source = kwargs.pop('source', HOST)
    part = kwargs.pop('part', None)
    fields = dict(
        kind='boss',
        sketch_token='profile',
        sketch_lineno=_lineno(source, 'profile', part),
        axis='Z',
        angle=360.0,
        direction2=False,
        thin_on=False,
        length_unit='mm',
        angle_unit='degree',
        sketch_name='profile',
    )
    fields.update(kwargs)
    return RevolveSpec(**fields)


def _cut_spec(**kwargs):
    fields = dict(
        kind='cut',
        axis='X',
        angle=90.0,
        angle2=30.0,
        thin=1.0,
        direction2=True,
        thin_on=True,
        length_unit='mm',
        angle_unit='degree',
        sketch_name='profile',
    )
    fields.update(kwargs)
    return _boss_spec(**fields)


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


class RevolveHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = HOST, *, document_id='doc-a', rebuild=True):
        self._source = source
        self._rebuild = rebuild
        self._part = _run(source) if rebuild else None
        self._warm_document_id = document_id
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(text=lambda: self._source)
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
        if not self._rebuild:
            return
        self._part = _run(self._source)
        self._last_part = self._part

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        if self._rebuild:
            self._part = _run(self._source)
            self._last_part = self._part
        return command


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        found = discover_product_commands(force=True)
        bosses = [cmd for cmd in found if cmd.spec.key == 'revolve_boss']
        cuts = [cmd for cmd in found if cmd.spec.key == 'revolve_cut']
        assert len(bosses) == 1
        assert len(cuts) == 1
        boss = bosses[0]
        cut = cuts[0]
        assert boss.spec.title == 'Revolved Boss/Base…'
        assert cut.spec.title == 'Revolved Cut…'
        assert boss.origin.endswith('.cmd_02_revolve')
        assert cut.origin.endswith('.cmd_02_revolve')
        assert boss.spec.contexts == frozenset(('part',))
        assert cut.spec.contexts == frozenset(('part',))
        trigger = boss.bind(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_revolve_dialog' not in sys.modules
        cut_trigger = cut.bind(SimpleNamespace())
        assert callable(cut_trigger)
        assert 'kenforma.ui.product_revolve_dialog' not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before

    def test_assembly_disabled_reason(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
        )
        assert revolve_disabled_reason(assembly) == (
            'Revolve works on a part. Open a part document first.')
        assert revolve_command_enabled(assembly) is False
        part = SimpleNamespace(_mate_result=None)
        assert revolve_disabled_reason(part) == ''
        assert revolve_command_enabled(part) is True


class TestEmit:
    def test_emit_boss_360_z_and_cut_kwarg_order(self):
        source = HOST
        boss = apply_revolve(source, _boss_spec(source=source))
        assert not isinstance(boss, Refusal), boss
        assert _feature_call(boss.text, 'revolve') == (
            'part.revolve(profile, angle=360 * degree)')
        assert "axis='Z'" not in boss.text
        along_x = apply_revolve(
            source, _boss_spec(source=source, axis='X', angle=90.0))
        assert not isinstance(along_x, Refusal), along_x
        assert _feature_call(along_x.text, 'revolve') == (
            "part.revolve(profile, angle=90 * degree, axis='X')")
        along_y = apply_revolve(
            source, _boss_spec(source=source, axis='Y', angle=90.0))
        assert not isinstance(along_y, Refusal), along_y
        assert _feature_call(along_y.text, 'revolve') == (
            "part.revolve(profile, angle=90 * degree, axis='Y')")
        cut = apply_revolve(source, _cut_spec(source=source))
        assert not isinstance(cut, Refusal), cut
        assert _feature_call(cut.text, 'cut_revolve') == (
            "part.cut_revolve(profile, angle=90 * degree, axis='X', "
            "angle2=30 * degree, thin=1 * mm)")

    def test_apply_writes_arabic_fold_and_refuses_underscore(self):
        part = _run(HOST)
        folded = apply_revolve(
            HOST, _boss_spec(source=HOST, angle='٢٫٥'), part=part)
        assert not isinstance(folded, Refusal), folded
        assert 'angle=2.5 * degree' in folded.text
        back = apply_revolve(
            HOST,
            _boss_spec(
                source=HOST, angle=90.0, direction2=True, angle2='٢٫٥'),
            part=part)
        assert not isinstance(back, Refusal), back
        assert 'angle2=2.5 * degree' in back.text
        thin = apply_revolve(
            HOST,
            _boss_spec(
                source=HOST, angle=90.0, thin_on=True, thin='٢٫٥'),
            part=part)
        assert not isinstance(thin, Refusal), thin
        assert 'thin=2.5 * mm' in thin.text
        angle_msg = (
            'Revolve angle must be a number in degree, '
            'greater than 0 and at most 360°.')
        angle2_msg = 'Angle 2 must be a number in degree, greater than 0.'
        thin_msg = 'Thin thickness must be a positive number in mm.'
        for raw in ('1_0', '1_000', '10²'):
            refused = apply_revolve(
                HOST, _boss_spec(source=HOST, angle=raw), part=part)
            assert isinstance(refused, Refusal), raw
            assert refused.message == angle_msg
            dir2 = apply_revolve(
                HOST,
                _boss_spec(
                    source=HOST, angle=90.0, direction2=True, angle2=raw),
                part=part)
            assert isinstance(dir2, Refusal), raw
            assert dir2.message == angle2_msg
        for raw in ('1_0', '10²'):
            thin_refused = apply_revolve(
                HOST,
                _boss_spec(
                    source=HOST, angle=90.0, thin_on=True, thin=raw),
                part=part)
            assert isinstance(thin_refused, Refusal), raw
            assert thin_refused.message == thin_msg

    def test_schematic_caption_matches_spec(self):
        caption = schematic_caption(_boss_spec())
        assert caption == 'Schematic only — Boss, 360° about Z'
        caption = schematic_caption(_cut_spec())
        assert caption == (
            'Schematic only — Cut, 90° about X, 30° back, thin 1 mm')


class TestRefusals:
    def test_refusal_literals_leave_source_unwritten(self):
        host = RevolveHost(rebuild=False)
        host._part = None
        host._last_part = None
        before = host._source
        empty = RevolveSpec(
            kind='boss',
            sketch_token='',
            sketch_lineno=0,
            angle=360.0,
            length_unit='mm',
            angle_unit='degree',
        )
        refused = apply_revolve(before, empty)
        assert isinstance(refused, Refusal)
        assert refused.message == (
            'Revolve needs a sketch. Add a sketch on the XZ plane first.')
        host.writes.clear()
        again = apply_revolve_to_window(host, empty)
        assert isinstance(again, Refusal)
        assert host._source == before
        assert host.writes == []

        angle_unit = 'degree'
        angle_msg = (
            f'Revolve angle must be a number in {angle_unit}, '
            f'greater than 0 and at most 360°.'
        )
        for raw in ('2,5', 'nan', ''):
            if raw == 'nan':
                spec = _boss_spec(angle=float('nan'))
            else:
                spec = _boss_spec(angle=parse_finite(raw))
            refused = apply_revolve(before, spec)
            assert isinstance(refused, Refusal), raw
            assert refused.message == angle_msg, raw
            host.writes.clear()
            windowed = apply_revolve_to_window(host, spec)
            assert isinstance(windowed, Refusal)
            assert host._source == before
            assert host.writes == []

        zero = apply_revolve(before, _boss_spec(angle=0.0))
        assert isinstance(zero, Refusal)
        assert zero.message == angle_msg

        dir2_msg = 'Direction 2 needs an angle greater than 0.'
        bad_dir2 = apply_revolve(
            before, _boss_spec(angle=90.0, direction2=True, angle2=-1.0))
        assert isinstance(bad_dir2, Refusal)
        assert bad_dir2.message == dir2_msg
        zero_dir2 = apply_revolve(
            before, _boss_spec(angle=90.0, direction2=True, angle2=0.0))
        assert isinstance(zero_dir2, Refusal)
        assert zero_dir2.message == dir2_msg
        blank_dir2 = apply_revolve(
            before, _boss_spec(angle=90.0, direction2=True, angle2=None))
        assert isinstance(blank_dir2, Refusal)
        assert blank_dir2.message == dir2_msg
        nan_dir2 = apply_revolve(
            before, _boss_spec(angle=90.0, direction2=True, angle2=float('nan')))
        assert isinstance(nan_dir2, Refusal)
        assert nan_dir2.message == (
            'Angle 2 must be a number in degree, greater than 0.')

        over = apply_revolve(
            before,
            _boss_spec(angle=360.0, direction2=True, angle2=30.0),
        )
        assert isinstance(over, Refusal)
        assert over.message == 'Angle + Angle 2 must not exceed 360°.'

        thin_msg = 'Thin thickness must be a positive number in mm.'
        thin = apply_revolve(
            before, _boss_spec(thin_on=True, thin=0.0, angle=90.0))
        assert isinstance(thin, Refusal)
        assert thin.message == thin_msg
        assert host._source == before
        assert host.writes == []

    def test_angle_zero_is_refused(self):
        refused = validate_spec(_boss_spec(angle=0.0))
        assert isinstance(refused, Refusal)
        assert refused.message == (
            'Revolve angle must be a number in degree, '
            'greater than 0 and at most 360°.')

    def test_angle_over_360_and_negative_are_refused(self):
        degree_msg = (
            'Revolve angle must be a number in degree, '
            'greater than 0 and at most 360°.')
        over = validate_spec(_boss_spec(angle=400.0))
        assert isinstance(over, Refusal)
        assert over.message == degree_msg
        assert apply_revolve(HOST, _boss_spec(angle=400.0)).message == degree_msg
        neg = validate_spec(_boss_spec(angle=-90.0))
        assert isinstance(neg, Refusal)
        assert neg.message == degree_msg
        assert apply_revolve(HOST, _boss_spec(angle=-90.0)).message == degree_msg
        assert validate_spec(_boss_spec(angle=360.0)) is None

    def test_radian_document_converts_before_the_360_cap(self):
        part = _run(RADIAN_HOST)
        lineno = _lineno(RADIAN_HOST, 'profile', part)
        radian_msg = (
            'Revolve angle must be a number in radian, '
            'greater than 0 and at most 2π (6.283185) radian.')
        full = RevolveSpec(
            kind='boss',
            sketch_token='profile',
            sketch_lineno=lineno,
            axis='Z',
            angle=FULL_TURN_RAD,
            length_unit='mm',
            angle_unit='radian',
            sketch_name='profile',
        )
        assert validate_spec(full, part=part) is None
        seven = RevolveSpec(
            kind='boss',
            sketch_token='profile',
            sketch_lineno=lineno,
            axis='Z',
            angle=7.0,
            length_unit='mm',
            angle_unit='radian',
            sketch_name='profile',
        )
        refused = validate_spec(seven, part=part)
        assert isinstance(refused, Refusal)
        assert refused.message == radian_msg
        written = apply_revolve(RADIAN_HOST, seven, part=part)
        assert isinstance(written, Refusal)
        assert written.message == radian_msg
        as_degree = RevolveSpec(
            kind='boss',
            sketch_token='profile',
            sketch_lineno=lineno,
            axis='Z',
            angle=7.0,
            length_unit='mm',
            angle_unit='degree',
            sketch_name='profile',
        )
        assert validate_spec(as_degree, part=part) is None
        # B7: 4 rad + 3 rad exceeds 360° only after conversion.
        over = RevolveSpec(
            kind='boss',
            sketch_token='profile',
            sketch_lineno=lineno,
            axis='Z',
            angle=4.0,
            angle2=3.0,
            direction2=True,
            length_unit='mm',
            angle_unit='radian',
            sketch_name='profile',
        )
        over_refused = validate_spec(over, part=part)
        assert isinstance(over_refused, Refusal)
        assert over_refused.message == 'Angle + Angle 2 must not exceed 360°.'

    def test_radian_document_emits_radian_call_and_executes(self):
        part = _run(RADIAN_HOST)
        full = apply_revolve(
            RADIAN_HOST,
            _boss_spec(
                source=RADIAN_HOST,
                part=part,
                angle=FULL_TURN_RAD,
                angle_unit='radian',
                name='Full',
            ),
            part=part,
        )
        assert not isinstance(full, Refusal), full
        assert _feature_call(full.text, 'revolve') == (
            f"part.revolve(profile, angle={FULL_TURN_RAD_TEXT} * radian, "
            "name='Full')")
        assert '* degree' not in _feature_call(full.text, 'revolve')
        built = _run(full.text)
        node = built.get_feature('Full')
        assert node is not None
        assert node.params['angle_deg'] == pytest.approx(360.0)

        two_dir = apply_revolve(
            RADIAN_HOST,
            _boss_spec(
                source=RADIAN_HOST,
                part=part,
                angle=math.pi / 2.0,
                angle_unit='radian',
                direction2=True,
                angle2=ANGLE2_RAD,
                name='TwoDir',
            ),
            part=part,
        )
        assert not isinstance(two_dir, Refusal), two_dir
        call = _feature_call(two_dir.text, 'revolve')
        assert call == (
            f"part.revolve(profile, angle={repr(math.pi / 2.0)} "
            f"* radian, angle2={ANGLE2_RAD_TEXT} * radian, name='TwoDir')")
        assert '* degree' not in call
        built_two = _run(two_dir.text)
        two_node = built_two.get_feature('TwoDir')
        assert two_node is not None
        assert two_node.params['angle_deg'] == pytest.approx(90.0)
        assert two_node.params['angle2_deg'] == pytest.approx(30.0)

    def test_duplicate_name_literal(self):
        first = apply_revolve(HOST, _boss_spec(name='Boss'))
        assert not isinstance(first, Refusal), first
        part = _run(first.text)
        refused = validate_spec(
            _boss_spec(source=first.text, name='Boss', part=part),
            part=part, source=first.text)
        assert isinstance(refused, Refusal)
        assert refused.message == (
            "A feature named 'Boss' already exists in this part.")

    def test_open_and_crossing_profiles_are_refused_before_write(self):
        crossing_host = RevolveHost(CROSSING_HOST)
        before = crossing_host._source
        crossing = _boss_spec(
            source=CROSSING_HOST,
            part=crossing_host._last_part,
            angle=90.0,
            thin_on=True,
            thin=1.0,
        )
        refused = apply_revolve(
            before, crossing, part=crossing_host._last_part)
        assert isinstance(refused, Refusal)
        assert refused.message == CROSSING_MSG
        windowed = apply_revolve_to_window(crossing_host, crossing)
        assert isinstance(windowed, Refusal)
        assert windowed.message == CROSSING_MSG
        assert crossing_host._source == before
        assert crossing_host.writes == []

        open_host = RevolveHost(OPEN_HOST)
        open_before = open_host._source
        opened = _boss_spec(
            source=OPEN_HOST,
            part=open_host._last_part,
            angle=90.0,
        )
        open_refused = apply_revolve(
            open_before, opened, part=open_host._last_part)
        assert isinstance(open_refused, Refusal)
        assert open_refused.message == (
            'Revolve needs a closed profile. Close the polyline, then revolve.')
        open_windowed = apply_revolve_to_window(open_host, opened)
        assert isinstance(open_windowed, Refusal)
        assert open_host._source == open_before
        assert open_host.writes == []

    def test_closed_ring_ignores_open_and_construction_geometry(self):
        for source in (
                RING_PLUS_OPEN_HOST,
                RING_PLUS_CONST_OPEN_HOST,
                RING_PLUS_CONST_CROSS_HOST,
        ):
            edited = apply_revolve(
                source, _boss_spec(source=source, name='Boss', angle=90.0))
            assert not isinstance(edited, Refusal), (source[:40], edited)
            built = _run(edited.text)
            assert built.get_feature('Boss') is not None
            assert _feature_call(edited.text, 'revolve') == (
                "part.revolve(profile, angle=90 * degree, name='Boss')")

    def test_crossing_is_checked_on_x_y_and_z(self):
        z_spec = _boss_spec(
            source=CROSSING_HOST, angle=90.0, axis='Z')
        assert validate_spec(
            z_spec, source=CROSSING_HOST).message == CROSSING_MSG
        assert validate_spec(
            _boss_spec(source=CROSSING_HOST, angle=90.0, axis='X'),
            source=CROSSING_HOST) is None

        x_spec = _boss_spec(
            source=CROSSING_X_HOST, angle=90.0, axis='X')
        assert validate_spec(
            x_spec, source=CROSSING_X_HOST).message == CROSSING_MSG
        assert validate_spec(
            _boss_spec(source=CROSSING_X_HOST, angle=90.0, axis='Z'),
            source=CROSSING_X_HOST) is None

        y_spec = _boss_spec(
            source=CROSSING_Y_HOST, angle=90.0, axis='Y')
        assert validate_spec(
            y_spec, source=CROSSING_Y_HOST).message == CROSSING_MSG
        assert validate_spec(
            _boss_spec(source=CROSSING_Y_HOST, angle=90.0, axis='X'),
            source=CROSSING_Y_HOST) is None

    def test_star_import_refused_like_offset_face(self):
        for source in (STAR_HOST, STAR_REBIND_HOST):
            original = source
            part = _run(source)
            spec = _boss_spec(source=source, part=part, angle=90.0, name='Boss')
            got = apply_revolve(source, spec, part=part)
            assert isinstance(got, Refusal), got
            assert got.message == STAR_REFUSAL_MSG
            assert got.fix == STAR_REFUSAL_FIX
            assert source == original
            host = RevolveHost(source)
            window_got = apply_revolve_to_window(host, spec)
            assert isinstance(window_got, Refusal), window_got
            assert window_got.message == STAR_REFUSAL_MSG
            assert window_got.fix == STAR_REFUSAL_FIX
            assert host._source == original
            assert host.writes == []
            assert host.stack.peek_undo() is None
            assert source.startswith('from kenforma.units import *')
        assert STAR_REBIND_HOST.endswith('mm = inch\n')

    def test_star_import_with_named_mm_refuses_on_angle_bind(self):
        original = STAR_MM_HOST
        part = _run(STAR_MM_HOST)
        spec = _boss_spec(
            source=STAR_MM_HOST, part=part, angle=90.0, name='Boss')
        got = apply_revolve(STAR_MM_HOST, spec, part=part)
        assert isinstance(got, Refusal), got
        assert got.message == STAR_REFUSAL_MSG
        assert got.fix == STAR_REFUSAL_FIX
        assert STAR_MM_HOST == original
        host = RevolveHost(STAR_MM_HOST)
        window_got = apply_revolve_to_window(host, spec)
        assert isinstance(window_got, Refusal), window_got
        assert window_got.message == STAR_REFUSAL_MSG
        assert window_got.fix == STAR_REFUSAL_FIX
        assert host._source == original
        assert host.writes == []
        assert host.stack.peek_undo() is None
        assert STAR_MM_HOST.startswith('from kenforma.units import *')
        assert 'from kenforma.units import mm' in STAR_MM_HOST
        named = [
            line for line in STAR_MM_HOST.splitlines()
            if line.startswith('from kenforma.units import') and '*' not in line
        ]
        assert named == ['from kenforma.units import mm']


class TestRebuild:
    def test_rebuild_emitted_feature_and_thin_volume(self):
        source = HOST
        solid = apply_revolve(
            source, _boss_spec(source=source, name='Solid'))
        assert not isinstance(solid, Refusal), solid
        part = _run(solid.text)
        node = part.get_feature('Solid')
        assert node is not None
        assert node.kind == 'revolve'
        from kenforma.geometry._propagation import revolve_volume_si
        solid_vol = revolve_volume_si(part, node)
        thin = apply_revolve(
            source,
            _boss_spec(
                source=source,
                name='ThinBody',
                angle=90.0,
                direction2=True,
                angle2=30.0,
                thin_on=True,
                thin=1.0,
            ),
        )
        assert not isinstance(thin, Refusal), thin
        thin_part = _run(thin.text)
        thin_node = thin_part.get_feature('ThinBody')
        assert thin_node is not None
        thin_vol = revolve_volume_si(thin_part, thin_node)
        assert thin_vol < solid_vol

    @pytest.mark.occ
    def test_occ_rebuild_emitted_solid(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for revolve STEP volume')
        from kenforma.export.step import FeatureEvaluator

        source = HOST
        edited = apply_revolve(
            source, _boss_spec(source=source, name='Body'))
        assert not isinstance(edited, Refusal), edited
        part = _run(edited.text)
        node = part.get_feature('Body')
        assert node is not None
        shapes = FeatureEvaluator(part).evaluate()[1]
        assert shapes, 'emitted revolve built no solid'


class TestEditRoundTrip:
    def test_revolve_edit_preserves_angle2_and_thin(self):
        source = HOST
        edited = apply_revolve(
            source,
            _boss_spec(
                source=source,
                name='Washer',
                angle=90.0,
                axis='X',
                direction2=True,
                angle2=30.0,
                thin_on=True,
                thin=1.0,
            ),
        )
        assert not isinstance(edited, Refusal), edited
        parsed = revolve_edit_from_source(edited.text, 'Washer')
        assert not isinstance(parsed, Refusal), parsed
        assert parsed.angle2 == 30
        assert parsed.thin == 1


class TestUndo:
    def test_one_undo_restores_original_source_byte_equal(self):
        host = RevolveHost()
        before = host._source
        spec = _boss_spec(source=before, part=host._last_part, name='Boss')
        edit = apply_revolve_to_window(host, spec)
        assert not isinstance(edit, Refusal), edit
        assert host._source != before
        assert 'part.revolve(' in host._source
        taken = host.undo()
        assert taken is not None
        assert host._source == before


class TestRollback:
    def test_failed_kernel_run_clears_redo_and_restores_dirty(self):
        host = RevolveHost()
        before = host._source
        host._dirty = False
        spec = _boss_spec(source=before, part=host._last_part, name='Boss')

        def boom():
            host.rebuilds += 1
            raise RuntimeError('kernel refused')

        host._run_now_after_edit = boom
        refused = apply_revolve_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert host._source == before
        assert host.stack.peek_undo() is None
        assert host.stack.peek_redo() is None
        assert host._dirty is False

        host = RevolveHost()
        before = host._source
        host._dirty = False
        spec = _boss_spec(source=before, part=host._last_part, name='Boss')
        host._run_now_after_edit = lambda: False
        refused = apply_revolve_to_window(host, spec)
        assert isinstance(refused, Refusal)
        assert host._source == before
        assert host.stack.peek_undo() is None
        assert host.stack.peek_redo() is None
        assert host._dirty is False


def test_palette_opens_revolve(qapp, monkeypatch):
    from PyQt6.QtWidgets import QDialog

    from kenforma.ui.command_palette import bind_catalog

    host = RevolveHost()
    opened = []

    def fake_exec(self):
        opened.append(self)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    sys.modules.pop(DIALOG, None)
    bound = bind_catalog(host, context='part')
    drawing = bind_catalog(host, context='drawing')
    assert all(row.spec.key != 'revolve_boss' for row in drawing)
    assert all(row.spec.key != 'revolve_cut' for row in drawing)
    boss = next(item for item in bound if item.spec.key == 'revolve_boss')
    cut = next(item for item in bound if item.spec.key == 'revolve_cut')
    assert boss.spec.title == 'Revolved Boss/Base…'
    assert cut.spec.title == 'Revolved Cut…'
    assert DIALOG not in sys.modules
    boss.trigger()
    cut.trigger()
    assert len(opened) == 2
    assert opened[0].windowTitle() == 'Revolved Boss/Base…'
    assert opened[1].windowTitle() == 'Revolved Cut…'
    for dialog in opened:
        _teardown(dialog)


def _dialog(host, *, kind='boss'):
    from kenforma.ui.product_revolve_dialog import RevolveCreateDialog
    return RevolveCreateDialog(
        None,
        kind=kind,
        source=host._source,
        part=host._last_part,
        window=host,
        source_get=lambda: host._source,
    )


@pytest.mark.xdist_group('real_display_focus')
def test_esc_closes_with_no_write(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    host = RevolveHost()
    before = host._source
    dlg = _dialog(host)
    dlg.show()
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source == before
    assert host.writes == []
    assert host.stack.peek_undo() is None
    _teardown(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_and_shift_tab_cycle_spec_order(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    host = RevolveHost()
    dlg = _dialog(host)
    dlg.show()
    dlg._angle.setText('90')
    dlg._dir2.setChecked(True)
    dlg._angle2.setText('30')
    dlg._thin_box.setChecked(True)
    dlg._thickness.setText('1')
    qapp.processEvents()
    dlg._sketch.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    expected = [
        'revolveSketch',
        'revolveAxis',
        'revolveAngle',
        'revolveDirection2',
        'revolveAngle2',
        'revolveThin',
        'revolveThickness',
        'featureName',
        'revolveOk',
        'revolveCancel',
    ]
    seen = [dlg.focusWidget().objectName() if dlg.focusWidget() else None]
    for _ in expected[1:]:
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        QApplication.processEvents()
        widget = dlg.focusWidget()
        seen.append(widget.objectName() if widget is not None else None)
    assert seen == expected, seen
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    QApplication.processEvents()
    back = dlg.focusWidget()
    assert back is not None
    assert back.objectName() == 'revolveOk'
    _teardown(dlg)


def test_dialog_defaults_tooltips_and_refusals(qapp):
    host = RevolveHost()
    dlg = _dialog(host)
    assert dlg._angle.text() == '360'
    assert dlg._angle2.text() == '30'
    assert dlg._thickness.text() == '1'
    assert dlg._angle2.isEnabled() is False
    assert dlg._thickness.isEnabled() is False
    assert dlg._axis.toolTip() == (
        'Profile revolves around this world axis, right-hand rule: '
        'thumb along +axis.')
    assert dlg._angle2.toolTip() == (
        'Sweeps the opposite way. Angle + Angle 2 must not exceed 360°.')
    assert dlg._thin_box.toolTip() == (
        'Revolves a wall of this thickness instead of a solid.')
    assert dlg._schematic.objectName() == 'revolveSchematic'
    assert dlg._schematic.text() == 'Schematic only — Boss, 360° about Z'
    before = host._source
    dlg._angle.setText('2,5')
    assert dlg.commit() is False
    assert dlg.last_error == COMMA_25
    assert host._source == before
    dlg._angle.setText('nan')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Revolve angle must be a number in degree, '
        'greater than 0 and at most 360°.')
    dlg._angle.setText('')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Revolve angle must be a number in degree, '
        'greater than 0 and at most 360°.')
    dlg._angle.setText('90')
    dlg._dir2.setChecked(True)
    dlg._angle2.setText('-1')
    assert dlg.commit() is False
    assert dlg.last_error == 'Direction 2 needs an angle greater than 0.'
    dlg._angle2.setText('0')
    assert dlg.commit() is False
    assert dlg.last_error == 'Direction 2 needs an angle greater than 0.'
    dlg._angle2.setText('')
    assert dlg.commit() is False
    assert dlg.last_error == 'Direction 2 needs an angle greater than 0.'
    dlg._angle2.setText('abc')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Angle 2 must be a number in degree, greater than 0.')
    dlg._angle2.setText('2,5')
    assert dlg.commit() is False
    assert dlg.last_error == COMMA_25
    dlg._angle.setText('360')
    dlg._angle2.setText('30')
    assert dlg.commit() is False
    assert dlg.last_error == 'Angle + Angle 2 must not exceed 360°.'
    dlg._dir2.setChecked(False)
    dlg._thin_box.setChecked(True)
    dlg._thickness.setText('2,5')
    assert dlg.commit() is False
    assert dlg.last_error == COMMA_25
    dlg._thickness.setText('0')
    assert dlg.commit() is False
    assert dlg.last_error == 'Thin thickness must be a positive number in mm.'
    assert host._source == before
    _teardown(dlg)

    empty = RevolveHost()
    empty_dlg = _dialog(empty)
    empty_dlg._sketch.clear()
    assert empty_dlg.commit() is False
    assert empty_dlg.last_error == (
        'Revolve needs a sketch. Add a sketch on the XZ plane first.')
    assert empty._source == HOST
    _teardown(empty_dlg)


def test_dialog_apply_writes_one_call(qapp):
    host = RevolveHost()
    dlg = _dialog(host)
    dlg._angle.setText('360')
    dlg._name.edit.setText('Boss')
    assert dlg.commit() is True, dlg.last_error
    assert _feature_call(host._source, 'revolve') == (
        "part.revolve(profile, angle=360 * degree, name='Boss')")
    taken = host.undo()
    assert taken is not None
    assert host._source == HOST
    _teardown(dlg)


def _select_combo_text(combo, text: str) -> None:
    for index in range(combo.count()):
        if combo.itemText(index) == text:
            combo.setCurrentIndex(index)
            return
    raise AssertionError(text)


def test_dialog_axis_combo_emits_exact_kwarg(qapp):
    host = RevolveHost()
    dlg = _dialog(host)
    assert [dlg._axis.itemText(i) for i in range(dlg._axis.count())] == [
        'Z (default)', 'X', 'Y']
    assert [dlg._axis.itemData(i) for i in range(dlg._axis.count())] == [
        'Z', 'X', 'Y']
    dlg._angle.setText('90')
    dlg._name.edit.setText('Boss')
    _select_combo_text(dlg._axis, 'X')
    assert dlg.commit() is True, dlg.last_error
    assert _feature_call(host._source, 'revolve') == (
        "part.revolve(profile, angle=90 * degree, axis='X', name='Boss')")
    host.undo()
    _teardown(dlg)

    host = RevolveHost()
    dlg = _dialog(host)
    dlg._angle.setText('90')
    dlg._name.edit.setText('Boss')
    _select_combo_text(dlg._axis, 'Y')
    assert dlg.commit() is True, dlg.last_error
    assert _feature_call(host._source, 'revolve') == (
        "part.revolve(profile, angle=90 * degree, axis='Y', name='Boss')")
    host.undo()
    _teardown(dlg)

    host = RevolveHost()
    dlg = _dialog(host)
    dlg._angle.setText('90')
    dlg._name.edit.setText('Boss')
    _select_combo_text(dlg._axis, 'Z (default)')
    assert dlg.commit() is True, dlg.last_error
    assert _feature_call(host._source, 'revolve') == (
        "part.revolve(profile, angle=90 * degree, name='Boss')")
    assert "axis=" not in _feature_call(host._source, 'revolve')
    _teardown(dlg)


def test_dialog_duplicate_and_stale_source_literals(qapp):
    first = apply_revolve(HOST, _boss_spec(name='Boss'))
    assert not isinstance(first, Refusal), first
    host = RevolveHost(first.text)
    dlg = _dialog(host)
    dlg._angle.setText('90')
    dlg._name.edit.setText('Boss')
    assert dlg.commit() is False
    assert dlg.last_error == (
        "A feature named 'Boss' already exists in this part.")
    assert host._source == first.text
    _teardown(dlg)

    host = RevolveHost()
    dlg = _dialog(host)
    host._source = HOST + '\n# changed while open\n'
    assert dlg.commit() is False
    assert dlg.last_error == (
        'The file changed while this dialog was open. '
        'Cancel, then open the revolve command again.')
    _teardown(dlg)


def test_dialog_crossing_keeps_open_and_unwritten(qapp):
    host = RevolveHost(CROSSING_HOST)
    before = host._source
    dlg = _dialog(host)
    dlg.show()
    qapp.processEvents()
    dlg._angle.setText('90')
    dlg._thin_box.setChecked(True)
    dlg._thickness.setText('1')
    assert dlg.commit() is False
    assert dlg.last_error == CROSSING_MSG
    assert dlg.isVisible() is True
    assert host._source == before
    assert host.writes == []
    _teardown(dlg)


def test_dialog_radian_default_emits_full_turn(qapp):
    host = RevolveHost(RADIAN_HOST)
    dlg = _dialog(host)
    assert dlg._angle.text() == FULL_TURN_RAD_TEXT
    assert dlg._angle2.text() == ANGLE2_RAD_TEXT
    dlg._name.edit.setText('Boss')
    assert dlg.commit() is True, dlg.last_error
    assert _feature_call(host._source, 'revolve') == (
        f"part.revolve(profile, angle={FULL_TURN_RAD_TEXT} * radian, "
        "name='Boss')")
    built = _run(host._source)
    node = built.get_feature('Boss')
    assert node is not None
    assert node.params['angle_deg'] == pytest.approx(360.0)
    _teardown(dlg)

    host = RevolveHost(RADIAN_HOST)
    dlg = _dialog(host)
    dlg._angle.setText('7')
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Revolve angle must be a number in radian, '
        'greater than 0 and at most 2π (6.283185) radian.')
    _teardown(dlg)


@pytest.mark.xdist_group('app_chrome')
def test_refusal_ink_contrast_and_note_unclipped(qapp):
    from PyQt6.QtGui import QPalette

    from kenforma.ui.product_revolve_dialog import _theme_colors
    from kenforma.ui.theme import (
        PALETTE_A_NAME, PALETTE_B_NAME, contrast_ratio, current_theme,
        set_current_theme,
    )

    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    host = RevolveHost()
    dialogs = []
    try:
        for theme_name in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(theme_name, settings=None)
            dlg = _dialog(host)
            dialogs.append(dlg)
            dlg.show()
            qapp.processEvents()
            colors = _theme_colors()
            assert contrast_ratio(colors['error'], colors['bg']) >= 4.5
            assert colors['error'].lower() != '#8b1a1a'
            assert colors['error'] in dlg.styleSheet()
            dlg.set_status(
                'Revolve angle must be a number in degree, '
                'greater than 0 and at most 360°.')
            qapp.processEvents()
            note = dlg._note
            assert note.wordWrap() is True
            needed = note.heightForWidth(max(note.width(), 1))
            assert needed > 8
            assert note.height() >= needed
            assert note.minimumHeight() >= needed
    finally:
        _cleanup(dialogs)
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)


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


def _cleanup(dialogs) -> None:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    for dialog in dialogs:
        if dialog is None:
            continue
        try:
            dialog.close()
            dialog.deleteLater()
        except RuntimeError:
            pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _restore_chrome(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import set_current_theme

    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.processEvents()


@contextmanager
def _no_leak(app, dialogs):
    from PyQt6.QtGui import QPalette

    from kenforma.ui.theme import current_theme, set_current_theme

    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    try:
        yield
    finally:
        _cleanup(dialogs)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
def test_offscreen_screenshots_both_palettes(qapp):
    from PyQt6.QtGui import QPalette
    from kenforma.ui.theme import (
        PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
    )

    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialogs = []
    shots = []
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        host = RevolveHost()
        for theme in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(theme, settings=None)
            dlg = _dialog(host)
            dialogs.append(dlg)
            dlg.show()
            qapp.processEvents()
            shots.append(_shot(dlg, f'normal-{theme}'))
            dlg._angle.setText('0')
            dlg.commit()
            qapp.processEvents()
            shots.append(_shot(dlg, f'refusal-{theme}'))
            dlg._angle.setText('90')
            dlg._dir2.setChecked(True)
            dlg._angle2.setText('30')
            dlg._thin_box.setChecked(True)
            dlg._thickness.setText('1')
            qapp.processEvents()
            assert dlg._schematic.text() == (
                'Schematic only — Boss, 90° about Z, 30° back, thin 1 mm')
            shots.append(_shot(dlg, f'thin-dir2-{theme}'))
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        _cleanup(dialogs)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        _restore_chrome(app, previous_sheet, previous_palette, previous_theme)
    assert len(shots) == 6
