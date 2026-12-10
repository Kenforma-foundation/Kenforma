"""
tests/test_ui_clearance.py
==========================
Chrome for ``kenforma.analysis.analyze`` — no Qt.
"""

from __future__ import annotations

from types import SimpleNamespace

from kenforma.analysis import (
    KIND_INTERFERENCE,
    AnalysisError,
    AnalysisReport,
    AnalysisUnavailableError,
    Clearance,
    ContactFace,
    Interference,
    PairResult,
)
from kenforma.analysis.contract import OCC_UNAVAILABLE
from kenforma.ui.clearance import (
    DOCK_TITLE,
    MODE_CLEARANCE,
    MODE_INTERFERENCE,
    NOTICE_MANY,
    NOTICE_ONE,
    PAIR_LIST_ITEM,
    STALE_CAPTION,
    STALE_SUFFIX,
    START_FAILED,
    STATUS_PAIR,
    TITLE,
    TITLE_N_PAIRS,
    TITLE_NO_PAIRS,
    TITLE_ONE_PAIR,
    TITLE_STALE,
    TITLE_UNAVAILABLE,
    TOOLTIP_NO_VOLUME,
    VERIFYING_CAPTION,
    VERIFYING_TITLE,
    ClearanceReport,
    OccWorkGate,
    analysis_scope,
    bodies_for_analysis,
    clearance_notice,
    format_distance,
    format_volume,
    panel_title,
    pair_rows,
    report_clearance,
    should_run_clearance,
)
from kenforma.units import UnitSystem


def _pair(a, b, distance, volume=0.0, faces=(), kind=None):
    if kind is None:
        if volume > 0.0:
            kind = KIND_INTERFERENCE
        elif distance <= 0.0:
            kind = 'contact'
        else:
            kind = 'clearance'
    contacts = tuple(
        face if isinstance(face, ContactFace) else ContactFace(*face)
        for face in faces
    )
    return PairResult(
        a, b, kind,
        Clearance(distance, (0.0, 0.0, 0.0), (distance, 0.0, 0.0)),
        Interference(volume, contacts),
    )


def inst(name, *, part=True, suppressed=False):
    return SimpleNamespace(
        name=name, part=object() if part else None, suppressed=suppressed,
        transform=object(), source_path=f'{name}.kenforma',
    )


def assembly(*names):
    instances = [inst(n) for n in names]
    return SimpleNamespace(
        name='asm', instances=instances, n_instances=len(instances),
        clashes=lambda: (), _units=UnitSystem('mm', 'degree'),
    )


class TestFormatting:
    def test_five_mm_is_three_decimals(self):
        assert format_distance(5.0) == '5.000 mm'

    def test_zero_stays_three_decimals(self):
        assert format_distance(0.0) == '0.000 mm'

    def test_volume_is_cubed(self):
        assert format_volume(500.0) == '500.000 mm³'


class TestReport:
    def test_two_selected_names_win(self):
        chosen = bodies_for_analysis(assembly('a', 'b', 'c'), selected=('a', 'c'))
        assert [i.name for i in chosen] == ['a', 'c']

    def test_pairs_are_sorted_smallest_first(self):
        kernel = AnalysisReport((_pair('far', 'other', 20.0),
                                 _pair('near', 'mid', 2.0)))
        report = report_clearance(
            assembly('near', 'mid', 'far'),
            analyze_fn=lambda *a, names=None: kernel,
        )
        assert [r.distance_text for r in pair_rows(report)] == [
            '2.000 mm', '20.000 mm',
        ]

    def test_selected_names_reach_analyze(self):
        seen = []

        def _analyze(*_bodies, names=None):
            seen.append(list(names))
            return AnalysisReport((_pair(names[0], names[1], 5.0),))

        report = report_clearance(
            assembly('a', 'b', 'c'), selected=('a', 'c'), analyze_fn=_analyze,
        )
        assert seen == [['a', 'c']]
        assert pair_rows(report)[0].distance_text == '5.000 mm'

    def test_unavailable_is_the_error_text(self):
        def _analyze(*_bodies, names=None):
            raise AnalysisUnavailableError()

        report = report_clearance(assembly('a', 'b'), analyze_fn=_analyze)
        assert report.unavailable == OCC_UNAVAILABLE

    def test_analysis_error_is_the_caption(self):
        def _analyze(*_bodies, names=None):
            raise AnalysisError('boolean_failed', 'overlap is unknown.')

        report = report_clearance(assembly('a', 'b'), analyze_fn=_analyze)
        assert report.unavailable == 'overlap is unknown.'

    def test_unexpected_failure_is_named(self):
        def _analyze(*_bodies, names=None):
            raise RuntimeError('boom')

        report = report_clearance(assembly('a', 'b'), analyze_fn=_analyze)
        assert report.unavailable == 'Clearance check failed: boom'


class TestChrome:
    def test_literals_are_the_full_strings(self):
        assert TITLE == 'Clearance'
        assert TITLE_UNAVAILABLE == 'Clearance  ·  unavailable'
        assert TITLE_NO_PAIRS == 'Clearance  ·  no pairs'
        assert TITLE_ONE_PAIR == 'Clearance  ·  1 pair'
        assert TITLE_N_PAIRS == 'Clearance  ·  {n} pairs'
        assert TITLE_STALE == 'Clearance  ·  stale'
        assert STALE_SUFFIX == '  ·  stale'
        assert VERIFYING_TITLE == 'Clearance'
        assert VERIFYING_CAPTION == 'Checking clearance\u2026'
        assert STALE_CAPTION == 'stale'
        assert TOOLTIP_NO_VOLUME == 'no overlap volume'
        assert NOTICE_ONE == 'Clearance: {listed}'
        assert NOTICE_MANY == 'Clearance: {n} pairs — {listed}'
        assert PAIR_LIST_ITEM == '{a} · {b} {distance}'
        assert STATUS_PAIR == 'Clearance: {a} · {b}'
        assert START_FAILED == '{kind} check failed: {exc}'
        assert DOCK_TITLE == 'Interference / Clearance'
        assert MODE_INTERFERENCE == 'interference'
        assert MODE_CLEARANCE == 'clearance'

    def test_title_and_notice_use_the_constants(self):
        assert panel_title(None, has_assembly=False) == TITLE
        assert panel_title(ClearanceReport(), has_assembly=True) == TITLE_NO_PAIRS
        assert panel_title(
            ClearanceReport(unavailable='pythonocc-core is required.'),
            has_assembly=True,
        ) == TITLE_UNAVAILABLE
        one = ClearanceReport(pairs=(_pair('left', 'right', 5.0),))
        assert panel_title(one, has_assembly=True) == TITLE_ONE_PAIR
        two = ClearanceReport(pairs=(
            _pair('left', 'right', 5.0), _pair('near', 'far', 2.0),
        ))
        assert panel_title(two, has_assembly=True) == TITLE_N_PAIRS.format(n=2)
        listed = PAIR_LIST_ITEM.format(
            a='left', b='right', distance='5.000 mm')
        assert clearance_notice(one) == NOTICE_ONE.format(listed=listed)
        many = PAIR_LIST_ITEM.format(
            a='near', b='far', distance='2.000 mm') + '; ' + listed
        assert clearance_notice(two) == NOTICE_MANY.format(n=2, listed=many)

    def test_contact_and_volume_rows(self):
        contact = pair_rows(ClearanceReport(pairs=(_pair(
            'a', 'b', 0.0,
            faces=(ContactFace('a', 'Box.side_1'), ContactFace('b', 'Box.side_0')),
        ),)))[0]
        assert contact.distance_text == '0.000 mm'
        assert [f.face for f in contact.contact_faces] == [
            'Box.side_1', 'Box.side_0',
        ]
        hit = pair_rows(ClearanceReport(
            pairs=(_pair('a', 'b', 0.0, volume=500.0),)))[0]
        assert hit.volume_text == '500.000 mm³'
        assert hit.kind == KIND_INTERFERENCE

    def test_overlapping_pairs_sort_by_volume(self):
        rows = pair_rows(ClearanceReport(pairs=(
            _pair('small', 'x', 0.0, volume=100.0),
            _pair('large', 'y', 0.0, volume=500.0),
            _pair('gap', 'z', 2.0),
        )))
        assert [(row.a, row.volume_text or row.distance_text) for row in rows] == [
            ('large', '500.000 mm³'),
            ('small', '100.000 mm³'),
            ('gap', '2.000 mm'),
        ]


class TestCost:
    def test_analyze_only_when_dock_is_open_and_clearance_mode(self):
        assert should_run_clearance(
            dock_visible=True, mode=MODE_CLEARANCE) is True
        assert should_run_clearance(
            dock_visible=True, mode=MODE_INTERFERENCE) is False
        assert should_run_clearance(
            dock_visible=False, mode=MODE_CLEARANCE) is False
        assert should_run_clearance(
            dock_visible=False, mode=MODE_INTERFERENCE) is False


class TestPairClickScope:
    def test_a_row_click_does_not_narrow_the_next_run(self):
        assert analysis_scope(('left', 'right'), from_pair_click=True) == ()
        assert analysis_scope(('left', 'right')) == ('left', 'right')
        assert analysis_scope(('only',)) == ()
        assert analysis_scope() == ()


class TestOccWorkGate:
    def test_interference_and_clearance_do_not_run_together(self):
        started = []
        gate = OccWorkGate()
        gate.request('interference', lambda: started.append('interference'))
        gate.request('clearance', lambda: started.append('clearance'))
        assert started == ['interference']
        assert gate.busy == 'interference'
        gate.release('interference')
        assert started == ['interference', 'clearance']
        assert gate.busy == 'clearance'
        gate.release('clearance')
        assert gate.busy is None

    def test_a_raising_start_releases_and_shows_the_error(self):
        seen = []
        gate = OccWorkGate(on_error=seen.append)

        def boom():
            raise RuntimeError('boom')

        token = gate.request('clearance', boom)
        assert token is None
        assert gate.busy is None
        assert gate.job is None
        assert gate.last_error == START_FAILED.format(
            kind='clearance', exc='RuntimeError: boom')
        assert seen == [gate.last_error]
        started = []
        gate.request('interference', lambda: started.append(1))
        assert started == [1]
        assert gate.busy == 'interference'

    def test_a_raising_start_hands_off_without_deadlock(self):
        started = []
        errors = []

        def boom():
            raise RuntimeError('boom')

        gate = OccWorkGate(on_error=errors.append)
        gate.request('interference', lambda: started.append('i'))
        gate.request('clearance', boom)
        assert started == ['i']
        gate.release('interference')
        assert started == ['i']
        assert gate.busy is None
        assert errors and 'boom' in errors[0]
        gate.request('interference', lambda: started.append('i2'))
        assert started == ['i', 'i2']
        assert gate.busy == 'interference'

    def test_the_same_kind_replaces_in_place(self):
        started = []
        gate = OccWorkGate()
        first = gate.request('interference', lambda: started.append('a'))
        second = gate.request('interference', lambda: started.append('b'))
        assert started == ['a', 'b']
        assert gate.job == second
        gate.release('interference', first)
        assert gate.busy == 'interference'
        gate.release('interference', second)
        assert gate.busy is None

    def test_a_stale_token_does_not_free_the_running_job(self):
        started = []
        gate = OccWorkGate()
        first = gate.request('interference', lambda: started.append('i'))
        gate.request('clearance', lambda: started.append('c'))
        gate.release('interference', first + 99 if first else 99)
        assert started == ['i']
        assert gate.busy == 'interference'
        gate.release('interference', first)
        assert started == ['i', 'c']
        assert gate.busy == 'clearance'
