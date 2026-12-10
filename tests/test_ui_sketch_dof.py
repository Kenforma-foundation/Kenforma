"""
tests/test_ui_sketch_dof.py
===========================
Backlog 9b plus 9c. Chip copy, per-entity colour keys, jump, Tab, the
generation gate, the conflict list, and Remove's source edit. No Qt.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.runner import KenformaRunner
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSystemStatus, entity_dof
from kenforma.solver.config import EntityDof, EntityDofFinding, EntityDofReport
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_dof import (
    DOF_AUTO_DIAGNOSIS_MAX_ENTITIES,
    UNSOLVABLE_EMPTY_LINE,
    DofSession,
    conflict_findings,
    conflict_list_row_label,
    conflict_list_title,
    conflict_list_title_for_rows,
    document_filename,
    drawn_entity_count,
    finding_overlay_name,
    mixed_finding_warning,
    mixed_warning_may_replace,
    next_underconstrained,
    remove_constraint,
    reveal_entity_camera,
    tab_cycles,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_status import (
    chip_label_color_key,
    chip_text_jumps,
    entity_color_key,
    is_dimension_finding,
    report_chip_secondary,
    report_chip_text,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, inch, mm


UNDER = ConstraintSystemStatus.UNDERCONSTRAINED
WELL = ConstraintSystemStatus.WELL_CONSTRAINED
OVER = ConstraintSystemStatus.OVERCONSTRAINED
UNKNOWN = ConstraintSystemStatus.UNKNOWN


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )


def _lines(n):
    sketch = _sketch()
    for i in range(n):
        start = sketch.point(float(i) * inch, 0.0 * inch, name=f'A{i}')
        end = sketch.point(float(i) * inch, 1.0 * inch, name=f'B{i}')
        sketch.line(start, end, name=f'L{i}')
    return sketch


def _free_line():
    sketch = _sketch()
    start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
    end = sketch.point(2.0 * inch, 1.0 * inch, name='B')
    line = sketch.line(start, end, name='L1')
    return sketch, start, end, line


def _under_report(total=4):
    return EntityDofReport(
        by_id={'a': EntityDof(2, UNDER)},
        total_dof=total,
        status=UNDER,
    )


def _boom(sketch):
    raise AssertionError(f'entity_dof called on {sketch!r}')


def _session(**kw):
    """DofSession with a frozen clock so #2868's 200 ms wall-clock
    should_stop cannot starve under checkpoint xdist. The budget pin
    keeps its own Clock.
    """
    kw.setdefault('clock', lambda: 0.0)
    return DofSession(**kw)


class TestChipStrings:

    def test_a_free_line_reads_4_dof_left(self):
        sketch, _start, _end, _line = _free_line()
        assert report_chip_text(entity_dof(sketch)) == '4 DOF left'

    def test_horizontal_reads_3_dof_left(self):
        sketch, _start, _end, line = _free_line()
        sketch.constrain(sketch.horizontal(line))
        assert report_chip_text(entity_dof(sketch)) == '3 DOF left'

    def test_both_endpoints_fixed_reads_fully_constrained(self):
        sketch, start, end, _line = _free_line()
        sketch.constrain(sketch.fixed_point(start), sketch.fixed_point(end))
        text = report_chip_text(entity_dof(sketch))
        assert text == 'Fully constrained'

    def test_horizontal_twice_reads_over_constrained(self):
        sketch, _start, _end, line = _free_line()
        sketch.constrain(sketch.horizontal(line), sketch.horizontal(line))
        report = entity_dof(sketch)
        assert report_chip_text(report) == 'Over-defined'
        assert {finding.code for finding in report.findings} == {'redundant'}

    def test_origin_only_is_fully_constrained(self):
        assert report_chip_text(entity_dof(_sketch())) == 'Fully constrained'

    def test_unranked_report_is_silent(self):
        report = EntityDofReport(by_id={}, total_dof=-1, status=UNKNOWN)
        assert report_chip_text(report) == ''

    def test_chip_is_not_fully_defined_when_an_entity_is_unknown(self):
        """9b: never 'Fully defined' / 'Fully constrained' with UNKNOWN."""
        report = EntityDofReport(
            by_id={
                'origin': EntityDof(0, WELL),
                'arc': EntityDof(0, UNKNOWN),
            },
            total_dof=0,
            status=WELL,
        )
        text = report_chip_text(report)
        assert text != 'Fully constrained'
        assert text != 'Fully defined'
        assert 'Fully' not in text
        assert text == '0 DOF left · 1 unknown'

    def test_chip_is_not_fully_defined_when_an_entity_is_wrong(self):
        """9b: never fully-defined copy while any entity is under or over."""
        under = EntityDofReport(
            by_id={
                'a': EntityDof(0, WELL),
                'b': EntityDof(1, UNDER),
            },
            total_dof=0,
            status=WELL,
        )
        over = EntityDofReport(
            by_id={
                'a': EntityDof(0, WELL),
                'b': EntityDof(0, OVER),
            },
            total_dof=0,
            status=WELL,
        )
        under_text = report_chip_text(under)
        assert under_text != 'Fully constrained'
        assert under_text != 'Fully defined'
        assert 'Fully' not in under_text
        assert under_text == ''
        over_text = report_chip_text(over)
        assert over_text != 'Fully constrained'
        assert over_text != 'Fully defined'
        assert 'Fully' not in over_text
        assert over_text == 'Over-defined'

    def test_fixed_arc_chip_is_not_fully_defined(self):
        """A WELL total with an UNKNOWN arc must not read fully defined."""
        sketch = _sketch()
        center = sketch.point(1.0 * inch, 1.0 * inch, name='O')
        arc = sketch.arc(
            center, 0.5 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sketch.constrain(
            sketch.radius(arc) == 0.5 * inch,
            sketch.fixed_point(center),
        )
        report = entity_dof(sketch)
        assert report.status is WELL
        assert report.total_dof == 0
        assert report.fully_defined is False
        assert report[arc].state is UNKNOWN
        text = report_chip_text(report)
        assert text != 'Fully constrained'
        assert text != 'Fully defined'
        assert 'Fully' not in text
        assert text == '0 DOF left · 1 unknown'

    def test_chip_names_dof_left_and_unknown_when_both(self):
        """N>0 and M>0 is '{N} DOF left · {M} unknown'."""
        report = EntityDofReport(
            by_id={
                'a': EntityDof(2, UNDER),
                'b': EntityDof(0, UNKNOWN),
                'c': EntityDof(0, UNKNOWN),
            },
            total_dof=3,
            status=UNDER,
        )
        text = report_chip_text(report)
        assert text == '3 DOF left · 2 unknown'
        assert 'Fully' not in text

    def test_chip_hit_width_covers_twelve_unknown(self):
        """Hit plate is sized for '12 DOF left · 12 unknown', not 140."""
        pytest.importorskip('PyQt6')
        import kenforma.ui.sketch_dimension_paint as paint
        assert paint.DOF_CHIP_HIT_WIDTH_PX >= 220
        assert paint.DOF_CHIP_HIT_WIDTH_PX >= paint.dof_chip_hit_rect()[2]

    def test_unknown_chip_colour_is_never_well_constrained(self):
        assert chip_label_color_key('3 DOF left · 2 unknown') == (
            'underconstrained'
        )
        assert chip_label_color_key('0 DOF left · 1 unknown') == (
            'underconstrained'
        )
        assert chip_label_color_key('0 DOF left · 1 unknown') != (
            'well_constrained'
        )
        assert chip_label_color_key('4 DOF left') == 'underconstrained'
        assert chip_label_color_key('Fully constrained') == 'well_constrained'
        assert chip_label_color_key('Over-defined') == 'conflict'
        assert chip_label_color_key('Over-defined ⚠ · 2 redundant') == (
            'conflict')
        assert chip_label_color_key('DOF pending') == 'active'


class TestColourKeys:

    def test_states_use_the_existing_theme_keys(self):
        assert entity_color_key(UNDER) == 'underconstrained'
        assert entity_color_key(WELL) == 'well_constrained'
        assert entity_color_key(OVER) == 'overconstrained'
        assert entity_color_key(UNKNOWN) == 'active'

    def test_a_line_that_only_shares_an_endpoint_stays_under(self):
        sketch = _sketch()
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(2.0 * inch, 1.0 * inch, name='B')
        c = sketch.point(3.0 * inch, 2.0 * inch, name='C')
        line = sketch.line(a, b, name='L1')
        other = sketch.line(b, c, name='L2')
        sketch.constrain(sketch.horizontal(line), sketch.horizontal(line))
        report = entity_dof(sketch)
        assert entity_color_key(report[line].state) == 'overconstrained'
        assert entity_color_key(report[a].state) == 'overconstrained'
        assert entity_color_key(report[other].state) == 'underconstrained'
        assert entity_color_key(report[c].state) == 'underconstrained'
        assert {finding.code for finding in report.findings} == {'redundant'}

    def test_conflicting_lengths_paint_overconstrained(self):
        """Item 10 ``conflicting`` still paints EntityDof.state over."""
        sketch = _sketch()
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(1.0 * inch, 0.0 * inch, name='B')
        line = sketch.line(a, b, name='L1')
        sketch.constrain(
            sketch.length(line) == 1.0 * inch,
            sketch.length(line) == 1.2 * inch,
        )
        report = entity_dof(sketch)
        assert {finding.code for finding in report.findings} == {'conflicting'}
        assert entity_color_key(report[line].state) == 'overconstrained'
        assert report_chip_text(report) == 'Over-defined'


class TestCycle:

    def _report(self):
        return EntityDofReport(
            by_id={
                'origin': EntityDof(0, UNDER),
                'a': EntityDof(2, UNDER),
                'b': EntityDof(2, UNDER),
                'L1': EntityDof(4, UNDER),
                'fixed': EntityDof(0, WELL),
            },
            total_dof=4,
            status=UNDER,
        )

    def test_next_underconstrained_wraps_forward_and_skips_origin(self):
        report = self._report()
        assert next_underconstrained(
            report, None, origin_id='origin') == 'a'
        assert next_underconstrained(
            report, 'a', origin_id='origin') == 'b'
        assert next_underconstrained(
            report, 'b', origin_id='origin') == 'L1'
        assert next_underconstrained(
            report, 'L1', origin_id='origin') == 'a'

    def test_next_underconstrained_wraps_backward(self):
        report = self._report()
        assert next_underconstrained(
            report, None, direction=-1, origin_id='origin') == 'L1'
        assert next_underconstrained(
            report, 'a', direction=-1, origin_id='origin') == 'L1'
        assert next_underconstrained(
            report, 'b', direction=-1, origin_id='origin') == 'a'
        assert next_underconstrained(
            report, 'L1', direction=-1, origin_id='origin') == 'b'

    def test_tab_cycles_only_for_a_current_underconstrained_report(self):
        report = self._report()
        well = EntityDofReport(
            by_id={'a': EntityDof(0, WELL)},
            total_dof=0,
            status=WELL,
        )
        assert tab_cycles(report, 3, 3) is True
        assert tab_cycles(report, 2, 3) is False
        assert tab_cycles(None, 3, 3) is False
        assert tab_cycles(well, 3, 3) is False

    def test_status_line_is_name_and_dof_left(self):
        sketch, _start, _end, line = _free_line()
        sketch.constrain(sketch.horizontal(line))
        session = _session()
        source = 'L1 = sk.line(A, B)\n'
        session.select_sketch(sketch)
        session.flush()
        assert session.click_chip(source) == source
        assert source == 'L1 = sk.line(A, B)\n'
        assert session.status_line == 'A: 2 DOF left'
        session.click_chip(source)
        assert session.status_line == 'B: 2 DOF left'
        session.click_chip(source)
        assert session.status_line == 'L1: 3 DOF left'
        assert source == 'L1 = sk.line(A, B)\n'

    def test_fully_constrained_click_does_nothing(self):
        sketch, start, end, _line = _free_line()
        sketch.constrain(sketch.fixed_point(start), sketch.fixed_point(end))
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Fully constrained'
        session.click_chip()
        assert session.highlight_id is None
        assert session.status_line == ''

    def test_dof_left_with_unknown_click_jumps_and_arms_tab(self):
        sketch, start, end, _line = _free_line()
        report = EntityDofReport(
            by_id={
                start.id: EntityDof(2, UNDER),
                end.id: EntityDof(0, UNKNOWN),
            },
            total_dof=3,
            status=UNDER,
        )
        session = _session()
        session.bind_sketch(sketch)
        session.accept_report(report, session.generation)
        assert session.chip_text() == '3 DOF left · 1 unknown'
        assert chip_text_jumps(session.chip_text()) is True
        assert session.tab_should_cycle() is True
        source = 'kept'
        assert session.click_chip(source) == source
        assert session.status_line == 'A: 2 DOF left'
        assert session.cycle(forward=True) is True

    def test_zero_dof_with_unknown_click_is_noop(self):
        sketch, start, end, _line = _free_line()
        report = EntityDofReport(
            by_id={
                start.id: EntityDof(0, WELL),
                end.id: EntityDof(0, UNKNOWN),
            },
            total_dof=0,
            status=WELL,
        )
        session = _session()
        session.bind_sketch(sketch)
        session.accept_report(report, session.generation)
        assert session.chip_text() == '0 DOF left · 1 unknown'
        assert chip_text_jumps(session.chip_text()) is False
        assert session.tab_should_cycle() is False
        session.click_chip()
        assert session.highlight_id is None
        assert session.status_line == ''
        assert session.cycle(forward=True) is False

    def test_session_cycle_follows_tab_cycles(self):
        sketch, _start, _end, _line = _free_line()
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.tab_should_cycle() is True
        assert session.cycle(forward=True) is True
        assert session.status_line == 'A: 2 DOF left'
        assert session.cycle(forward=False) is True
        assert session.status_line == 'L1: 4 DOF left'
        session._report_generation = session.generation - 1
        assert session.tab_should_cycle() is False
        assert session.cycle(forward=True) is False


class TestDiagnosisGate:

    def test_constant_is_24(self):
        assert DOF_AUTO_DIAGNOSIS_MAX_ENTITIES == 24
        assert drawn_entity_count(_lines(24)) == 24
        assert drawn_entity_count(_lines(25)) == 25

    def test_auto_diagnosis_at_or_under_max_entities(self):
        for count in (1, DOF_AUTO_DIAGNOSIS_MAX_ENTITIES):
            sketch = _lines(count)
            selected = _session()
            selected.select_sketch(sketch)
            assert selected.diagnosed == []
            selected.flush()
            assert selected.diagnosed == [sketch]
            assert selected.chip_text() != 'DOF pending'
            assert selected.chip_text().endswith(' DOF left')

            loaded = _session()
            loaded.load_part(sketch)
            loaded.flush()
            assert loaded.diagnosed == [sketch]
            assert loaded.chip_text() != 'DOF pending'

        fresh = _lines(2)
        for arm in ('commit_stroke', 'commit_constraint', 'commit_remove'):
            session = _session()
            getattr(session, arm)()
            assert session.diagnosed == []
            assert session.requests == []
            session.load_part(fresh)
            assert [request.sketch for request in session.requests] == [fresh]
            assert len(session.requests) == 1
            session.flush()
            assert session.diagnosed == [fresh]
            assert session.chip_text() != 'DOF pending'

    def test_above_max_entities_stays_pending_until_click(self):
        big = _lines(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1)
        events = (
            ('select_sketch', lambda session: session.select_sketch(big)),
            ('commit_stroke', lambda session: (
                session.bind_sketch(big), session.commit_stroke())),
            ('commit_constraint', lambda session: (
                session.bind_sketch(big), session.commit_constraint())),
            ('load_part', lambda session: session.load_part(big)),
            ('commit_remove', lambda session: (
                session.bind_sketch(big), session.commit_remove())),
        )
        for _name, fire in events:
            calls = []

            def diagnose(sketch, should_stop=None, _calls=calls):
                _calls.append(sketch)
                return _under_report()

            session = _session(diagnose=diagnose)
            before = session.generation
            fire(session)
            assert session.generation == before + 1
            assert calls == []
            assert session.requests == []
            chip = session.chip_text()
            assert chip == 'DOF pending'
        session.click_chip()
        assert calls == [big]
        assert session.chip_text() == '4 DOF left'

    def test_automatic_stop_at_200ms_click_completes(self):
        """200 ms is not a terminal automatic stop (worker / 5 s bound)."""
        class Clock:
            def __init__(self):
                self.now = 0.0

            def __call__(self):
                return self.now

        clock = Clock()
        calls = []
        hooks = []

        def diagnose(sketch, should_stop=None):
            calls.append(sketch)
            hooks.append(should_stop)
            clock.now = 0.201
            return entity_dof(sketch, should_stop=should_stop)

        sketch = _lines(1)
        session = DofSession(clock=clock, diagnose=diagnose)
        session.select_sketch(sketch)
        session.flush()
        assert calls == [sketch]
        assert hooks[0] is not None
        assert hooks[0]() is False
        assert session.chip_text() == '4 DOF left'
        assert session.status_line == ''

    def _primed(self):
        big = _lines(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1)
        session = _session(diagnose=_boom)
        session.bind_sketch(big)
        report = _under_report()
        assert session.accept_report(report, session.generation) is True
        return session, big, report

    def test_select_bumps_generation_above_limit(self):
        session = _session(diagnose=_boom)
        report = _under_report()
        assert session.accept_report(report, session.generation) is True
        big = _lines(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1)
        session.select_sketch(big)
        assert session.generation == 1
        assert session.requests == []
        assert session.current_report() is None
        assert session.cached_report() is report
        assert session.chip_text() == 'DOF pending'

    def test_stroke_bumps_generation_above_limit(self):
        session, _big, report = self._primed()
        session.commit_stroke()
        assert session.generation == 1
        assert session.requests == []
        assert session.current_report() is None
        assert session.cached_report() is report

    def test_constraint_bumps_generation_above_limit(self):
        session, _big, report = self._primed()
        session.commit_constraint()
        assert session.generation == 1
        assert session.requests == []
        assert session.current_report() is None
        assert session.cached_report() is report

    def test_remove_bumps_generation_above_limit(self):
        session, _big, report = self._primed()
        session.commit_remove()
        assert session.generation == 1
        assert session.requests == []
        assert session.current_report() is None
        assert session.cached_report() is report

    def test_load_part_bumps_generation_above_limit(self):
        session = _session(diagnose=_boom)
        report = _under_report()
        assert session.accept_report(report, session.generation) is True
        big = _lines(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1)
        session.load_part(big)
        assert session.generation == 1
        assert session.requests == []
        assert session.current_report() is None
        assert session.cached_report() is report
        assert session.chip_text() == 'DOF pending'

    def test_stroke_and_rerun_is_one_request_on_the_new_sketch(self):
        old = _lines(1)
        new = _lines(2)
        session = _session()
        session.select_sketch(old)
        session.flush()
        assert session.diagnosed == [old]
        diagnosed_before = list(session.diagnosed)
        session.commit_stroke()
        assert session.diagnosed == diagnosed_before
        session.load_part(new)
        assert [request.sketch for request in session.requests] == [old, new]
        assert session.requests[-1].generation == session.generation
        assert session.requests[-1].automatic is True
        assert session.requests[-1].kind == 'stroke'
        session.flush()
        assert session.diagnosed == [old, new]

    def test_constraint_and_rerun_is_one_request_on_the_new_sketch(self):
        old = _lines(1)
        new = _lines(3)
        session = _session()
        session.bind_sketch(old)
        session.commit_constraint()
        assert session.requests == []
        session.load_part(new)
        assert len(session.requests) == 1
        assert session.requests[0].sketch is new
        assert session.requests[0].kind == 'constraint'
        session.flush()
        assert session.diagnosed == [new]
        assert old not in session.diagnosed

    def test_older_generation_report_is_dropped(self):
        sketch = _lines(1)
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        kept = session.cached_report()
        assert kept is not None
        generation = session.generation
        session.commit_stroke()
        other = _under_report(9)
        assert session.accept_report(other, generation) is False
        assert session.cached_report() is kept
        assert session.current_report() is None

    def test_in_flight_report_dropped_by_load_part_above_limit(self):
        small = _lines(1)
        big = _lines(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1)
        session = _session(diagnose=_boom)
        session.select_sketch(small)
        held = session.hold_in_flight()
        assert held is not None
        assert session.diagnosed == []
        session.load_part(big)
        assert session.generation > held.generation
        assert len(session.requests) == 1
        assert session.deliver_held(_under_report()) is False
        assert session.current_report() is None
        assert session.cached_report() is None
        assert session.chip_text() == 'DOF pending'

    def test_summary_and_repr_do_not_call_entity_dof(self, monkeypatch):
        calls = []

        def spy(sketch):
            calls.append(sketch)
            return _under_report()

        monkeypatch.setattr('kenforma.solver.solver.entity_dof', spy)
        monkeypatch.setattr('kenforma.solver.entity_dof', spy)
        sketch = _lines(1)
        sketch.summary()
        repr(sketch)
        sketch.degrees_of_freedom()
        assert calls == []


class TestRunnerWarning:

    def test_warning_follows_system_status_not_the_estimate(self):
        sketch = _sketch()
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(2.0 * inch, 0.0 * inch, name='B')
        sketch.constrain(
            sketch.fixed_point(a),
            sketch.fixed_point(b),
            sketch.coincident(a, b),
        )
        assert sketch.degrees_of_freedom() >= 0
        result = KenformaRunner()._check_sketch(sketch)
        assert result.system_status is OVER
        assert 'Sketch may be overconstrained' in result.errors
        assert not any('estimated 0' in e for e in result.errors)

    def test_underconstrained_sketch_does_not_warn_over(self):
        sketch, _start, _end, _line = _free_line()
        result = KenformaRunner()._check_sketch(sketch)
        assert result.system_status is not OVER
        assert result.errors == []


class TestNoQt:

    def test_sketch_dof_does_not_import_qt(self):
        path = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'sketch_dof.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        assert not any(name.startswith('PyQt') for name in imported)
        text = path.read_text(encoding='utf-8')
        assert 'emit_aidl' not in text


def test_events_do_not_call_entity_dof_on_their_stack():
    """Stroke, constraint, and load_part queue. flush is the call."""
    seen = []

    def diagnose(sketch, should_stop=None):
        seen.append('flush' in ''.join(
            frame.function for frame in inspect.stack()))
        return _under_report()

    session = _session(diagnose=diagnose)
    sketch = _lines(1)
    session.commit_stroke()
    session.load_part(sketch)
    assert seen == []
    session.flush()
    assert seen == [True]


def _xy():
    return place_on_standard('xy')


def _run_source(source: str, filename: str = 'doc.kenforma'):
    text = textwrap.dedent(source).strip() + '\n'
    namespace = execute_kenforma_source(text, filename=filename)
    sketch = namespace['part'].get_feature('profile').params['sketch']
    return text, sketch


class TestConflictList:

    def test_header_is_n_conflicting(self):
        from kenforma.ui.icon_ink import (
            ENABLED_ICON_INK, SURFACE, contrast_ratio,
        )

        assert conflict_list_title(1) == '1 conflicting'
        assert conflict_list_title(2) == '2 conflicting'
        assert conflict_list_title_for_rows([
            EntityDofFinding('conflicting', 'length(L)'),
        ]) == '1 conflicting'
        assert conflict_list_title_for_rows([
            EntityDofFinding('redundant', 'coincident(A,B)'),
        ]) == '0 conflicting'
        assert conflict_list_title_for_rows([
            EntityDofFinding('conflicting', 'distance(A,B)'),
            EntityDofFinding('redundant', 'horizontal(L2)'),
        ]) == '1 conflicting'
        assert conflict_list_row_label(
            EntityDofFinding('conflicting', 'distance(A,B)'),
        ) == 'distance(A,B)'
        assert conflict_list_row_label(
            EntityDofFinding('redundant', 'coincident(A,B)'),
        ) == 'coincident(A,B) redundant'
        assert contrast_ratio(ENABLED_ICON_INK, SURFACE) >= 3.0

    def test_click_opens_the_list_for_conflicting_lengths(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(11 * mm, 0 * mm, name='B')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.length(line) == 10 * mm)
                sk.constrain(sk.length(line) == 12 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        rows = conflict_findings(session.current_report())
        assert rows
        assert {finding.code for finding in rows} == {'conflicting'}
        assert session.click_chip(source) == source
        assert session.list_open is True
        labels = [finding.label for finding in session.conflict_rows()]
        assert labels
        assert all(isinstance(label, str) and label for label in labels)
        assert session.click_chip(source) == source
        assert session.list_open is False

    def test_fully_constrained_offers_no_navigation(self):
        sketch, start, end, _line = _free_line()
        sketch.constrain(sketch.fixed_point(start), sketch.fixed_point(end))
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Fully constrained'
        assert session.tab_should_cycle() is False
        session.click_chip()
        assert session.highlight_id is None
        assert session.list_open is False

    def test_unsolvable_empty_line_is_the_literal(self):
        assert UNSOLVABLE_EMPTY_LINE == (
            'The solver could not place this sketch. '
            'Undo the last change or remove a relation.'
        )

    def test_click_chip_opens_list_on_unsolvable(self):
        sketch, _start, _end, _line = _free_line()
        report = EntityDofReport(
            by_id={'L': EntityDof(3, UNDER)},
            total_dof=3,
            status=UNDER,
            findings=(),
            provisional=True,
            complete=True,
        )
        session = _session()
        session.bind_sketch(sketch)
        assert session.accept_report(report, session.generation) is True
        assert session.chip_text() == 'Unsolvable'
        assert session.click_chip('src') == 'src'
        assert session.list_open is True
        assert session.conflict_rows() == []
        assert session.unsolvable_notice() == UNSOLVABLE_EMPTY_LINE
        assert session.click_chip('src') == 'src'
        assert session.list_open is False

    def test_click_chip_opens_list_on_conflict(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(11 * mm, 0 * mm, name='B')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.length(line) == 10 * mm)
                sk.constrain(sk.length(line) == 12 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        assert session.click_chip(source) == source
        assert session.list_open is True
        assert session.conflict_rows()
        assert session.unsolvable_notice() == ''

    def test_click_chip_does_nothing_on_dangling(self):
        from kenforma.ui.sketch_dangling import dangling_relations

        host = _sketch()
        other = _sketch()
        foreign = other.point(0.0 * inch, 0.0 * inch, name='A')
        host.constrain(host.fixed_point(foreign))
        assert len(dangling_relations(host)) == 1
        report = EntityDofReport(
            by_id={'A': EntityDof(0, WELL)},
            total_dof=0,
            status=WELL,
            findings=(),
            provisional=False,
            complete=True,
        )
        session = _session()
        session.bind_sketch(host)
        assert session.accept_report(report, session.generation) is True
        assert session.chip_text() == 'Dangling · 1'
        session.click_chip()
        assert session.list_open is False
        assert session.highlight_id is None

    def test_redundant_horizontals_open_the_list(self):
        """Decision 5 same-class: two horizontals list and stay listed.

        Kernel N2 on #3005: the chip must read Lead's ``N redundant``
        (here ``2 redundant``). The click opens the list; it does not
        hide either extra. The line is already on X so both
        horizontals are extras (a slanted free line only names one).
        """
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(10 * mm, 0 * mm, name='B')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
                sk.constrain(sk.horizontal(line), sk.horizontal(line))
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        assert session.chip_secondary() == '2 redundant'
        listed = [
            (finding.code, finding.label)
            for finding in conflict_findings(session.current_report())]
        assert listed == [
            ('redundant', 'horizontal(L)'),
            ('redundant', 'horizontal(L)'),
        ]
        assert report_chip_secondary(session.current_report()) == '2 redundant'
        assert session.click_chip(source) == source
        assert session.list_open is True
        assert [(finding.code, finding.label)
                for finding in session.conflict_rows()] == listed
        assert conflict_list_title_for_rows(session.conflict_rows()) == (
            '0 conflicting')
        assert [
            conflict_list_row_label(finding)
            for finding in session.conflict_rows()
        ] == ['horizontal(L) redundant', 'horizontal(L) redundant']

    def test_zero_dof_left_with_unknown_does_not_jump(self):
        sketch, _start, _end, _line = _free_line()
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        session.chip_text = lambda: '0 DOF left · 2 unknown'
        session.click_chip()
        assert session.highlight_id is None
        assert session.list_open is False

    def test_n_dof_left_with_unknown_jumps(self):
        sketch, _start, _end, _line = _free_line()
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        session.chip_text = lambda: '4 DOF left · 1 unknown'
        session.click_chip()
        assert session.highlight_name() == 'A'

    def test_finding_has_no_overlay_name(self):
        finding = EntityDofFinding(code='conflicting', label='length(L)')
        assert finding_overlay_name(finding) is None

    def test_remove_reopens_the_list_when_conflicts_remain(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(11 * mm, 0 * mm, name='B')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.length(line) == 10 * mm)
                sk.constrain(sk.length(line) == 12 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.click_chip(source) == source
        assert session.list_open is True
        session.commit_remove()
        assert session.list_open is False
        session.load_part(sketch)
        session.flush()
        assert session.list_open is True
        assert conflict_findings(session.current_report())


class TestMixedCaseConflictFindings:
    """#2992 / #2993: mixed extras must reach conflict_findings.

    Without the filter fix, only ``code == 'conflicting'`` rows are
    kept, so a redundant coincident next to a redundant length is
    hidden (QA B2 / UI N1 on #2987). Each mixed case below fails
    on that old filter.
    """

    def _over(self, *findings):
        return EntityDofReport(
            by_id={'L': EntityDof(0, OVER)},
            total_dof=0,
            status=OVER,
            findings=findings,
        )

    def test_redundant_coincident_plus_length_is_listed(self):
        """#2993: mixed-case redundant coincident is not hidden."""
        report = self._over(
            EntityDofFinding('redundant', 'coincident(A,B)'),
            EntityDofFinding('redundant', 'length(L1)'),
        )
        rows = conflict_findings(report)
        assert [(finding.code, finding.label) for finding in rows] == [
            ('redundant', 'coincident(A,B)'),
            ('redundant', 'length(L1)'),
        ]
        assert mixed_finding_warning(report) == 'coincident(A,B): redundant'
        assert report_chip_secondary(report) == '2 redundant'
        assert conflict_list_title_for_rows(rows) == '0 conflicting'
        assert conflict_list_row_label(rows[0]) == 'coincident(A,B) redundant'
        assert conflict_list_row_label(rows[1]) == 'length(L1) redundant'

    def test_redundant_horizontal_plus_length_is_listed(self):
        report = self._over(
            EntityDofFinding('redundant', 'horizontal(L)'),
            EntityDofFinding('redundant', 'length(L)'),
        )
        rows = conflict_findings(report)
        assert [(finding.code, finding.label) for finding in rows] == [
            ('redundant', 'horizontal(L)'),
            ('redundant', 'length(L)'),
        ]
        assert mixed_finding_warning(report) == 'horizontal(L): redundant'

    def test_conflicting_distance_plus_redundant_horizontal_lists_both(self):
        report = self._over(
            EntityDofFinding('conflicting', 'distance(A,B)'),
            EntityDofFinding('redundant', 'horizontal(L2)'),
        )
        rows = conflict_findings(report)
        assert [(finding.code, finding.label) for finding in rows] == [
            ('conflicting', 'distance(A,B)'),
            ('redundant', 'horizontal(L2)'),
        ]
        assert mixed_finding_warning(report) == 'horizontal(L2): redundant'
        assert conflict_list_title_for_rows(rows) == '1 conflicting'
        assert conflict_list_row_label(rows[1]) == 'horizontal(L2) redundant'

    def test_pure_redundant_horizontal_is_listed(self):
        """Decision 5 same-class: a non-dimension redundant lists."""
        report = self._over(EntityDofFinding('redundant', 'horizontal(L)'))
        rows = conflict_findings(report)
        assert [(finding.code, finding.label) for finding in rows] == [
            ('redundant', 'horizontal(L)'),
        ]
        assert mixed_finding_warning(report) == 'horizontal(L): redundant'
        assert conflict_list_title_for_rows(rows) == '0 conflicting'
        assert conflict_list_row_label(rows[0]) == 'horizontal(L) redundant'

    def test_is_dimension_finding_is_public(self):
        """N4: dimension kinds are public; coincident is not."""
        assert is_dimension_finding(EntityDofFinding('redundant', 'length(L)'))
        assert is_dimension_finding(EntityDofFinding('conflicting', 'distance(A,B)'))
        assert not is_dimension_finding(
            EntityDofFinding('redundant', 'coincident(A,B)'))

    def test_pure_conflicting_lengths_stay_conflicts_only(self):
        report = self._over(EntityDofFinding('conflicting', 'length(L)'))
        rows = conflict_findings(report)
        assert [finding.label for finding in rows] == ['length(L)']
        assert mixed_finding_warning(report) == ''

    def test_redundant_dimension_alone_selects_and_has_no_list(self):
        """N1: one redundant length. Click selects it; no list; no warning."""
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(10 * mm, 0 * mm, name='B')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.length(line) == 10 * mm)
                sk.constrain(sk.length(line) == 10 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        assert conflict_findings(session.current_report()) == []
        assert mixed_finding_warning(session.current_report()) == ''
        assert session.status_line == ''
        assert session.click_chip(source) == source
        assert session.list_open is False
        selected = session.selected_dimension
        assert selected is not None
        assert selected.label.startswith('length(L)')

    def test_conflict_plus_redundant_length_selects_the_length(self):
        """N1: list is the conflict; secondary still selects the length."""
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(11 * mm, 0 * mm, name='B')
                sk.line(a, b, name='L1')
                c = sk.point(0 * mm, 5 * mm, name='C')
                d = sk.point(10 * mm, 5 * mm, name='D')
                other = sk.line(c, d, name='L2')
                sk.constrain(sk.distance(a, b) == 10 * mm)
                sk.constrain(sk.distance(a, b) == 12 * mm)
                sk.constrain(sk.fixed_point(c), sk.fixed_point(d))
                sk.constrain(sk.length(other) == 10 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        rows = [(finding.code, finding.label) for finding in session.conflict_rows()]
        assert rows == [('conflicting', 'distance(A,B)')]
        assert session.click_chip(source) == source
        assert session.list_open is True
        selected = session.selected_dimension
        assert selected is not None
        assert selected.label.startswith('length(L2)')

    def test_redundant_coincident_plus_horizontal_is_listed(self):
        """N2 Lead: Decision 5 is same-class; both non-dimension extras list."""
        report = self._over(
            EntityDofFinding('redundant', 'coincident(A,B)'),
            EntityDofFinding('redundant', 'horizontal(L)'),
        )
        rows = conflict_findings(report)
        assert [(finding.code, finding.label) for finding in rows] == [
            ('redundant', 'coincident(A,B)'),
            ('redundant', 'horizontal(L)'),
        ]
        assert mixed_finding_warning(report) == '2 redundant constraints'
        assert conflict_list_title_for_rows(rows) == '0 conflicting'
        assert conflict_list_row_label(rows[0]) == 'coincident(A,B) redundant'
        assert conflict_list_row_label(rows[1]) == 'horizontal(L) redundant'

    def test_live_coincident_plus_horizontal_opens_the_list(self):
        """N2 live: same-class non-dimension extras reach the list."""
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(10 * mm, 0 * mm, name='B')
                pin = sk.point(10 * mm, 0 * mm, name='P')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.fixed_point(pin))
                sk.constrain(sk.coincident(b, pin))
                sk.constrain(sk.horizontal(line))
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        rows = [(finding.code, finding.label) for finding in session.conflict_rows()]
        assert ('redundant', 'coincident(B,P)') in rows
        assert ('redundant', 'horizontal(L)') in rows
        assert session.click_chip(source) == source
        assert session.list_open is True
        assert conflict_list_title_for_rows(session.conflict_rows()) == (
            '0 conflicting')
        assert {conflict_list_row_label(finding) for finding in session.conflict_rows()} >= {
            'coincident(B,P) redundant',
            'horizontal(L) redundant',
        }

    def test_live_coincident_plus_length_opens_the_list(self):
        """Live #2993 sketch: chip click lists the coincident and the length."""
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='A')
                b = sk.point(10 * mm, 0 * mm, name='B')
                pin = sk.point(10 * mm, 0 * mm, name='P')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.fixed_point(pin))
                sk.constrain(sk.coincident(b, pin))
                sk.constrain(sk.length(line) == 10 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        rows = [(finding.code, finding.label) for finding in session.conflict_rows()]
        assert rows == [
            ('redundant', 'coincident(B,P)'),
            ('redundant', 'length(L)'),
        ]
        assert session.status_line == 'coincident(B,P): redundant'
        assert session.click_chip(source) == source
        assert session.list_open is True
        assert [(finding.code, finding.label) for finding in session.conflict_rows()] == rows
        selected = session.selected_dimension
        assert selected is not None
        assert selected.label.startswith('length(L)')
        assert conflict_list_title_for_rows(session.conflict_rows()) == (
            '0 conflicting')
        assert conflict_list_row_label(session.conflict_rows()[0]) == (
            'coincident(B,P) redundant')
        assert conflict_list_row_label(session.conflict_rows()[1]).endswith(
            ' redundant')
        assert session.click_conflict_row(0) is True
        entity = session.selected_entity
        assert getattr(entity, 'name', None) == 'B'
        assert session.selected_dimension is None
        assert session.click_conflict_row(1) is True
        entity = session.selected_entity
        assert getattr(entity, 'label', '').startswith('length(L)')
        assert session.selected_dimension is entity
        assert session.click_chip(source) == source
        assert session.list_open is False
        assert session.status_line == ''

    def test_live_conflict_plus_redundant_horizontal_lists_both(self):
        sketch = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(11.0 * mm, 0.0 * mm, name='B')
        sketch.line(a, b, name='L1')
        c = sketch.point(0.0 * mm, 5.0 * mm, name='C')
        d = sketch.point(10.0 * mm, 7.0 * mm, name='D')
        other = sketch.line(c, d, name='L2')
        sketch.constrain(
            sketch.distance(a, b) == 10.0 * mm,
            sketch.distance(a, b) == 12.0 * mm,
            sketch.horizontal(other),
            sketch.horizontal(other),
        )
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        rows = [(finding.code, finding.label) for finding in session.conflict_rows()]
        assert rows == [
            ('conflicting', 'distance(A,B)'),
            ('redundant', 'horizontal(L2)'),
        ]
        assert session.status_line == 'horizontal(L2): redundant'
        assert conflict_list_title_for_rows(session.conflict_rows()) == (
            '1 conflicting')
        assert conflict_list_row_label(session.conflict_rows()[1]) == (
            'horizontal(L2) redundant')

    def test_live_horizontal_plus_length_lists_the_horizontal(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='c', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                start = sk.point(0 * mm, 0 * mm, name='A')
                end = sk.point(10 * mm, 0 * mm, name='B')
                line = sk.line(start, end, name='L')
                sk.constrain(sk.fixed_point(start), sk.fixed_point(end))
                sk.constrain(sk.horizontal(line))
                sk.constrain(sk.length(line) == 10 * mm)
                return sk
            profile()
        ''')
        session = _session()
        session.select_sketch(sketch)
        session.flush()
        rows = [(finding.code, finding.label) for finding in session.conflict_rows()]
        assert rows == [
            ('redundant', 'horizontal(L)'),
            ('redundant', 'length(L)'),
        ]
        assert session.status_line == 'horizontal(L): redundant'
        assert session.click_chip(source) == source
        assert session.list_open is True
        assert conflict_list_title_for_rows(session.conflict_rows()) == (
            '0 conflicting')
        assert conflict_list_row_label(session.conflict_rows()[0]) == (
            'horizontal(L) redundant')
        assert session.click_conflict_row(0) is True
        entity = session.selected_entity
        assert getattr(entity, 'name', None) == 'L'
        assert session.selected_dimension is None
        assert session.click_conflict_row(1) is True
        entity = session.selected_entity
        assert getattr(entity, 'label', '').startswith('length(L)')
        assert session.selected_dimension is entity

    def test_deliver_held_sets_the_warning_and_esc_clears_it(self):
        """N5: deliver_held writes the warning; Esc after a list close clears it."""
        report = self._over(
            EntityDofFinding('redundant', 'coincident(A,B)'),
            EntityDofFinding('redundant', 'length(L1)'),
        )
        session = _session()
        session.select_sketch(_sketch())
        held = session.hold_in_flight()
        assert held is not None
        assert session.deliver_held(report) is True
        assert session.status_line == 'coincident(A,B): redundant'
        assert session.click_chip() == ''
        assert session.list_open is True
        assert session.clear_highlight() is True
        assert session.list_open is False
        assert session.status_line == ''

    def test_mixed_warning_yields_to_edit_diverged(self):
        """QA D1 / Lead: the run summary wins the status bar."""
        report = self._over(
            EntityDofFinding('redundant', 'horizontal(L)'),
            EntityDofFinding('redundant', 'length(L)'),
        )
        diverged = (
            'Edit diverged at Body (extrude) changed. 1 feature changed.')
        assert mixed_warning_may_replace(diverged) is False
        assert mixed_warning_may_replace(diverged, list_open=True) is True
        assert mixed_warning_may_replace('') is True
        assert mixed_warning_may_replace('horizontal(L): redundant') is True
        session = _session()
        session.select_sketch(_sketch())
        held = session.hold_in_flight()
        assert held is not None
        assert session.deliver_held(report) is True
        session._status_line = diverged
        session._apply_mixed_warning(report)
        assert session.status_line == diverged


class _RevealCam:
    def __init__(self):
        self.azimuth = 0.0
        self.elevation = 90.0
        self.distance = 0.5
        self.target = [0.025, 0.012, 0.0]
        self.fov = 45.0

    def position(self):
        return [self.target[0], self.target[1], self.target[2] + self.distance]


class TestReveal:

    def test_on_screen_box_leaves_the_camera(self):
        cam = _RevealCam()
        before = (cam.distance, tuple(cam.target))
        lo = (0.02, 0.01, -0.001)
        hi = (0.03, 0.014, 0.001)
        assert reveal_entity_camera(cam, (lo, hi), width=800, height=600) is False
        assert (cam.distance, tuple(cam.target)) == before

    def test_off_screen_box_pans_without_zooming(self):
        cam = _RevealCam()
        distance = cam.distance
        lo = (0.4, 0.0, -0.001)
        hi = (0.41, 0.01, 0.001)
        assert reveal_entity_camera(cam, (lo, hi), width=800, height=600) is True
        assert cam.distance == distance
        assert tuple(cam.target) != (0.025, 0.012, 0.0)

    def test_a_point_does_not_zoom_in(self):
        cam = _RevealCam()
        distance = cam.distance
        lo = (0.4, 0.0, 0.0)
        hi = (0.4001, 0.0001, 0.0001)
        reveal_entity_camera(cam, (lo, hi), width=800, height=600)
        assert cam.distance >= distance

    def test_failed_projection_writes_nothing(self):
        cam = _RevealCam()
        before = (cam.distance, tuple(cam.target))
        assert reveal_entity_camera(cam, None, width=800, height=600) is False
        assert reveal_entity_camera(
            cam, ((0, 0, 0), (1, 1, 1)), width=0, height=0) is False
        assert (cam.distance, tuple(cam.target)) == before


class TestRemove:

    def test_remove_happy_path_untouched_lines_byte_identical(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='happy', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.horizontal(line)); sk.constrain(sk.vertical(line))
                return sk
            profile()
        ''')
        first = sketch.constraints[0]
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)', origin=first.origin)
        edit = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert not isinstance(edit, Refusal)
        assert len(edit.edits) == 1
        assert edit.edits[0][3] == ''
        assert 'sk.constrain(sk.horizontal(line))' not in edit.text
        assert 'sk.constrain(sk.vertical(line))' in edit.text
        before = source.encode('utf-8')
        after = edit.text.encode('utf-8')
        start, end, expected, _rep = edit.edits[0]
        assert source[start:end] == expected
        kept = before[:len(source[:start].encode('utf-8'))] + before[
            len(source[:end].encode('utf-8')):]
        assert kept == after

    def test_remove_multiline_call_happy_path(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='multi', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                kept = sk.point(1 * mm, 2 * mm, name='c')
                sk.constrain(
                    sk.horizontal(line)
                )
                sk.constrain(sk.coincident(a, kept))
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        edit = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert not isinstance(edit, Refusal)
        assert 'sk.horizontal(line)' not in edit.text
        assert 'sk.constrain(sk.coincident(a, kept))' in edit.text

    def test_loop_shared_site_refuses(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='loop', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                for _ in (0, 1):
                    sk.constrain(sk.horizontal(line))
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        refusal = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: several constraints share this "
            "call, from a loop or a comprehension. Nothing was changed."
        )
        assert source == textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='loop', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                for _ in (0, 1):
                    sk.constrain(sk.horizontal(line))
                return sk
            profile()
        ''').strip() + '\n'

    def test_helper_refuses(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            def helper(sk, line):
                sk.constrain(sk.horizontal(line))
            part = Part(name='help', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                helper(sk, line)
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        refusal = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: the call is in a helper or "
            "another file. Nothing was changed."
        )

    def test_if_branch_counts_match_mapping_would_be_wrong(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            flag = True
            part = Part(name='branch', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                if flag:
                    sk.constrain(sk.horizontal(line))
                else:
                    sk.constrain(sk.vertical(line))
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        edit = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert not isinstance(edit, Refusal)
        assert 'sk.constrain(sk.horizontal(line))' not in edit.text
        assert 'sk.constrain(sk.vertical(line))' in edit.text

    def test_stale_file_refuses(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='stale', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(
                    sk.horizontal(line)
                )
                return sk
            profile()
        ''')
        origin = sketch.constraints[0].origin
        finding = EntityDofFinding('redundant', 'horizontal(L)', origin=origin)
        inserted = '# inserted above\n' + source
        refusal = remove_constraint(
            inserted, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: that line has changed since "
            "the sketch was run. Nothing was changed."
        )
        lines = source.splitlines(keepends=True)
        body = origin.line
        lines[body] = lines[body].replace('horizontal', 'horizontax', 1)
        edited = ''.join(lines)
        span_refusal = remove_constraint(
            edited, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert isinstance(span_refusal, Refusal)
        assert span_refusal.message == (
            "Can't remove this constraint: the call changed since the "
            "sketch was run. Nothing was changed."
        )

    def test_stale_byte_column_refuses(self):
        from kenforma.sketch import ConstraintOrigin

        source = "mark = '°'\nsk.constrain(sk.horizontal(L))\n"
        mid = ConstraintOrigin(
            file='doc.kenforma',
            line=1,
            column=8,
            call_index=0,
            end_line=1,
            end_column=9,
            span_digest='c' * 64,
        )
        finding = EntityDofFinding('conflicting', 'horizontal(L)', origin=mid)
        original = source
        refusal = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=None)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: that line has changed since "
            "the sketch was run. Nothing was changed."
        )
        assert source == original

    def test_origin_unset_refuses(self):
        source = 'part = None\n'
        finding = EntityDofFinding('conflicting', 'horizontal(L)', origin=None)
        refusal = remove_constraint(
            source, finding, filename='<unsaved>', placed=_xy(), sketch=None)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: its source was not recorded. "
            "Nothing was changed."
        )

    def test_assignment_is_not_its_own_statement(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='asg', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                held = sk.constrain(sk.horizontal(line))
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        refusal = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: the call is not its own "
            "statement. Nothing was changed."
        )

    def test_multi_argument_call_refuses(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='many', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.horizontal(line), sk.vertical(line))
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        refusal = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert isinstance(refusal, Refusal)
        assert refusal.message == (
            "Can't remove this constraint: that call registers several "
            "constraints. Nothing was changed."
        )

    def test_unsaved_buffer_is_this_document(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='unsaved', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.horizontal(line))
                return sk
            profile()
        ''', filename='<unsaved>')
        assert document_filename(None) == '<unsaved>'
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        assert finding.origin.file == '<unsaved>'
        edit = remove_constraint(
            source, finding, filename='<unsaved>',
            placed=_xy(), sketch=sketch)
        assert not isinstance(edit, Refusal)
        assert 'sk.constrain(sk.horizontal(line))' not in edit.text

    def test_non_ascii_before_call(self):
        source, sketch = _run_source('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='utf', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                mark = '°'; sk.constrain(sk.horizontal(line))
                return sk
            profile()
        ''')
        finding = EntityDofFinding(
            'redundant', 'horizontal(L)',
            origin=sketch.constraints[0].origin)
        edit = remove_constraint(
            source, finding, filename='doc.kenforma',
            placed=_xy(), sketch=sketch)
        assert not isinstance(edit, Refusal)
        assert '°' in edit.text
        assert 'sk.constrain(sk.horizontal(line))' not in edit.text
        start, end, expected, _rep = edit.edits[0]
        assert source[start:end] == expected
