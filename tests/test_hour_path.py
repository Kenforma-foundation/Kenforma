"""
tests/test_hour_path.py
=======================
Seat 5 bet #1: scripted hour-path tour.

Pins the guided 0.1-gate walk — sample → sketch on a named face →
extrude → real Union → drawing on the same face name — and the
Decision 5 behaviour strings the dock and ``kenforma tour`` share.

What is in this slice
---------------------
* ``examples/first_hour.kenforma`` sketches on ``Pad.top``.
* The union changes the solid (taller than the pad alone).
* The teaching sheet names ``Pad.top``.
* ``kenforma tour`` prints those claims and exits 0.
* DualBrep / CADFS stay parked. No stub-warn chrome.

What is not
-----------
* Bets 2–5 (mate-mode, icon+stem, camera pack, named-face HUD).
* DualBrep / CADFS.
* Chat-exec AI.
"""

from __future__ import annotations

import argparse
import json

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.runner import KenformaRunner
from kenforma.units import execute_kenforma_source
from kenforma.ui.first_hour import FIRST_HOUR_HTML, PARKED_SYSTEMS
from kenforma.ui.hour_path import (
    ACTION_BUTTON_MIN_PX,
    BOOLEAN_ACTION,
    BOOLEAN_DISABLED_TOOLTIP,
    BOOLEAN_DISABLED_VERBS,
    BOOLEAN_FEATURE,
    BOOLEAN_VERBS,
    BRACKET_SAMPLE,
    CLI_COMMAND,
    CLI_HELP,
    CURRENT_SUFFIX,
    DONE_KEY,
    DONE_PREFIX,
    EXTRUDE_ACTION,
    EXTRUDE_FEATURE,
    EXTRUDE_THE_SKETCH,
    FINISH_ACTION,
    FIRST_RUN_KEY,
    HOUR_PATH_BANNER,
    HOUR_PATH_BOOLEAN_OP,
    HOUR_PATH_DRAWING,
    HOUR_PATH_FINISHED,
    HOUR_PATH_MENU,
    HOUR_PATH_PARKED,
    HOUR_PATH_SAMPLE,
    HOUR_PATH_TITLE,
    NO_DUALBREP,
    NO_STUB_WARN,
    OPEN_BRACKET_ACTION,
    OPEN_SAMPLE_ACTION,
    OUT_OF_ORDER,
    PLANE_FROM_FACE,
    READ_MORE_LABEL,
    REAL_BOOLEAN,
    REAL_BOOLEAN_OPS,
    SAME_FACE_DRAWING,
    SAMPLE_VISIBLE,
    SKETCH_ACTION,
    SKETCH_FACE,
    SKETCH_ON_NAMED_FACE,
    TEACHING_DEPTH,
    TOUR_STEPS,
    VISIBLE_KEY,
    HourPathTour,
    action_for_step,
    add_tour_subparser,
    apply_boolean_op,
    coerce_setting_flag,
    current_boolean_op,
    drawing_binds_face,
    extrude_depth_token,
    format_step_label,
    format_tour_script,
    has_boss_extrude,
    has_joined_boolean,
    hour_path_boolean_completes,
    hour_path_paths,
    insert_boss_extrude,
    inspect_hour_path,
    is_teaching_boss,
    resolve_first_run,
    rewrite_boolean_op,
    run_hour_path,
    run_tour_subcommand,
    solid_fingerprint,
    startup_document,
    strip_teaching_dims,
    strip_teaching_tail,
)


PATHS = hour_path_paths()


class TestTheTourBeatsAreTheGate:

    def test_there_are_five_beats(self):
        assert [s.key for s in TOUR_STEPS] == [
            'sample', 'sketch', 'extrude', 'boolean', 'drawing',
        ]

    def test_the_critical_strings_promise_the_path(self):
        script = format_tour_script()
        assert HOUR_PATH_TITLE in script
        assert SAMPLE_VISIBLE in script
        assert SKETCH_FACE in script
        assert SKETCH_ON_NAMED_FACE in script
        assert EXTRUDE_THE_SKETCH in script
        assert REAL_BOOLEAN in script
        assert REAL_BOOLEAN == (
            'Union Pad and Boss into one solid (24 mm tall).'
        )
        assert 'real Union' in CLI_HELP
        assert 'Union/Difference/Intersection' not in CLI_HELP
        assert SAME_FACE_DRAWING in script
        assert NO_STUB_WARN in script
        assert NO_DUALBREP in script
        assert PLANE_FROM_FACE in script
        assert HOUR_PATH_SAMPLE in script
        assert HOUR_PATH_DRAWING in script

    def test_the_menu_labels_are_stable(self):
        assert HOUR_PATH_MENU == '&Hour path'
        assert OPEN_SAMPLE_ACTION == 'Open hour-path sample'
        assert OPEN_BRACKET_ACTION == 'Open sample bracket'
        assert SKETCH_ACTION == 'Show sketch Pad.top'
        assert EXTRUDE_ACTION == 'Extrude'
        assert BOOLEAN_ACTION == 'Boolean'
        assert SKETCH_ON_NAMED_FACE.startswith('Show a sketch on')
        assert BOOLEAN_VERBS == ('Union', 'Difference', 'Intersection')
        assert BOOLEAN_DISABLED_VERBS == ('Difference', 'Intersection')
        assert BOOLEAN_DISABLED_TOOLTIP == 'no overlap with Pad'
        assert HOUR_PATH_BOOLEAN_OP == 'union'
        assert FINISH_ACTION == 'Finish'
        assert CLI_COMMAND == 'tour'
        assert FIRST_RUN_KEY == 'hourPathFirstRun'
        assert VISIBLE_KEY == 'hourPathVisible'
        assert DONE_KEY == 'hourPathDone'
        assert ACTION_BUTTON_MIN_PX == 32
        assert 28 <= ACTION_BUTTON_MIN_PX <= 32
        assert HOUR_PATH_BANNER == (
            'Sample → sketch → extrude → boolean → drawing'
        )
        assert READ_MORE_LABEL == 'Read more'
        assert HOUR_PATH_PARKED.startswith('Hour path is parked')
        assert TEACHING_DEPTH == 'BOSS_T'

    def test_the_gate_strings_are_stable(self):
        assert OUT_OF_ORDER == (
            'Hour path is step-gated — finish the current beat first.'
        )
        assert HOUR_PATH_FINISHED == 'Hour path complete.'
        assert CURRENT_SUFFIX == '  (current)'
        assert DONE_PREFIX == '✓ '
        assert EXTRUDE_FEATURE == 'Boss'
        assert BOOLEAN_FEATURE == 'Joined'


class TestTheTourCursor:

    def test_it_starts_on_the_sample(self):
        tour = HourPathTour()
        assert tour.step.key == 'sample'
        assert tour.at_start
        assert not tour.at_end
        assert tour.frontier == 0

    def test_next_refuses_until_the_beat_is_done(self):
        tour = HourPathTour()
        tour.next()
        assert tour.index == 0
        assert not tour.is_completed(0)

    def test_complete_auto_advances_until_the_last_beat(self):
        tour = HourPathTour()
        for key in ('sample', 'sketch', 'extrude', 'boolean'):
            assert tour.step.key == key
            tour.mark_complete(key)
        assert tour.step.key == 'drawing'
        assert tour.at_end
        tour.mark_complete('drawing')
        assert tour.at_end
        assert tour.finished
        tour.next()
        assert tour.index == len(TOUR_STEPS) - 1
        tour.reset()
        assert tour.step.key == 'sample'
        assert not tour.finished
        tour.park()
        assert tour.parked
        tour.unpark()
        assert not tour.parked

    def test_it_refuses_skipping_ahead(self):
        tour = HourPathTour()
        assert not tour.can_select(2)
        tour.go(2)
        assert tour.index == 0
        tour.go(0)
        assert tour.index == 0

    def test_step_labels_mark_current_and_done(self):
        step = TOUR_STEPS[0]
        assert format_step_label(step, current=True) == (
            f'{step.title}{CURRENT_SUFFIX}'
        )
        assert format_step_label(step, done=True).startswith(DONE_PREFIX)
        assert action_for_step(TOUR_STEPS[2]) == EXTRUDE_ACTION
        assert action_for_step(TOUR_STEPS[3]) == BOOLEAN_ACTION


class TestStartupDocument:

    def test_cold_launch_opens_the_sample(self):
        path = startup_document(['kenforma-ui'], first_run=True)
        assert path == PATHS['sample']

    def test_a_cli_file_wins(self, tmp_path):
        part = tmp_path / 'mine.kenforma'
        part.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
        path = startup_document(
            ['kenforma-ui', str(part)], first_run=False)
        assert path == part.resolve()

    def test_empty_recents_are_not_first_run(self):
        path = startup_document(
            ['kenforma-ui'],
            recent_files=[],
            first_run=False,
        )
        assert path is None

    def test_cleared_recents_still_need_the_flag(self):
        path = startup_document(
            ['kenforma-ui'],
            recent_files=[],
        )
        assert path is None

    def test_the_flag_coerces_qsettings_strings(self):
        assert coerce_setting_flag('false') is False
        assert coerce_setting_flag('true', default=False) is True
        assert coerce_setting_flag(None, default=True) is True

    def test_missing_flag_with_recents_is_not_first_run(self):
        assert resolve_first_run(
            None, ['/tmp/part.kenforma'], key_present=False) is False

    def test_missing_flag_without_recents_is_first_run(self):
        assert resolve_first_run(None, [], key_present=False) is True

    def test_stored_flag_wins_when_the_key_is_present(self):
        assert resolve_first_run(
            True, ['/tmp/part.kenforma'], key_present=True) is True
        assert resolve_first_run(
            'false', [], key_present=True) is False


class TestHonestBooleanRewrite:

    def test_it_swaps_union_for_difference(self):
        source = PATHS['sample'].read_text(encoding='utf-8')
        out = rewrite_boolean_op(source, 'difference')
        assert 'part.difference(' in out
        assert out.count('part.union(') == source.count('part.union(') - 1

    def test_it_refuses_smooth_union(self):
        source = PATHS['sample'].read_text(encoding='utf-8')
        try:
            rewrite_boolean_op(source, 'smooth_union')
        except ValueError as exc:
            assert 'Wave 209' in str(exc)
        else:
            raise AssertionError('smooth_union must not rewrite')


class TestHonestTeachingTail:

    def test_the_shipped_sample_has_the_teaching_tail(self):
        source = PATHS['sample'].read_text(encoding='utf-8')
        assert has_boss_extrude(source)
        assert has_joined_boolean(source)
        assert is_teaching_boss(source)
        assert extrude_depth_token(source) == TEACHING_DEPTH
        assert current_boolean_op(source) == 'union'

    def test_strip_removes_boss_and_joined(self):
        source = PATHS['sample'].read_text(encoding='utf-8')
        stripped = strip_teaching_tail(source)
        assert not has_boss_extrude(stripped)
        assert not has_joined_boolean(stripped)
        assert 'def boss_profile' in stripped
        assert 'Pad = part.extrude' in stripped

    def test_insert_boss_is_a_literal_depth(self):
        source = strip_teaching_tail(
            PATHS['sample'].read_text(encoding='utf-8'))
        out = insert_boss_extrude(source, '20.0 * mm')
        assert has_boss_extrude(out)
        assert extrude_depth_token(out) == '20.0'
        assert not is_teaching_boss(out)

    def test_apply_boolean_inserts_when_missing(self):
        source = strip_teaching_tail(
            PATHS['sample'].read_text(encoding='utf-8'),
            boss=False, joined=True)
        source = insert_boss_extrude(source, '16.0 * mm')
        out = apply_boolean_op(source, 'difference')
        assert current_boolean_op(out) == 'difference'
        assert 'part.difference(' in out

    def test_drawing_binds_pad_top(self):
        drawing = PATHS['drawing'].read_text(encoding='utf-8')
        assert drawing_binds_face(drawing, SKETCH_FACE)
        assert not drawing_binds_face('# no face here', SKETCH_FACE)

    def test_strip_teaching_dims_removes_pad_top_bind(self):
        drawing = PATHS['drawing'].read_text(encoding='utf-8')
        stripped = strip_teaching_dims(drawing, SKETCH_FACE)
        assert drawing_binds_face(drawing, SKETCH_FACE)
        assert not drawing_binds_face(stripped, SKETCH_FACE)
        assert "named_face('Pad.side_0')" in stripped

    def test_solid_fingerprint_changes_with_source(self):
        a = solid_fingerprint(source='Pad')
        b = solid_fingerprint(source='Pad + Boss')
        assert a != b


class TestTheSampleIsTheHonestPath:

    def test_the_report_is_ok(self):
        report = run_hour_path()
        assert report.ok, report.messages
        assert report.sketch_face == SKETCH_FACE
        assert report.boolean_kind in REAL_BOOLEAN_OPS
        assert report.solid_changed
        assert SKETCH_FACE in report.drawing_faces

    def test_the_union_is_taller_than_the_pad(self):
        result = KenformaRunner().run(str(PATHS['sample']))
        assert result.errors == []
        lo, hi = result.part.bbox_si()
        height_mm = (hi[2] - lo[2]) * 1000.0
        assert height_mm == 24.0

    def test_smooth_union_is_still_unbuilt(self):
        assert 'smooth_union' in UNBUILT_FEATURE_KINDS
        source = PATHS['sample'].read_text(encoding='utf-8')
        assert 'part.smooth_union' not in source

    def test_the_bracket_sample_is_on_disk(self):
        assert PATHS['bracket'].is_file()
        assert BRACKET_SAMPLE in str(PATHS['bracket'])

    def test_difference_and_intersection_fail_step_four(self):
        drawing = PATHS['drawing'].read_text(encoding='utf-8')
        shipped = PATHS['sample'].read_text(encoding='utf-8')
        union_part = KenformaRunner().run(str(PATHS['sample'])).part
        assert hour_path_boolean_completes('union', union_part)
        union_report = inspect_hour_path(union_part, shipped, drawing)
        assert union_report.ok, union_report.messages

        for op in ('difference', 'intersection'):
            swapped = apply_boolean_op(shipped, op)
            part = execute_kenforma_source(swapped)['part']
            report = inspect_hour_path(part, swapped, drawing)
            assert report.ok is False, op
            assert report.boolean_kind == op
            assert hour_path_boolean_completes(op, part) is False
            assert hour_path_boolean_completes(op, union_part) is False


class TestTheCli:

    def test_the_subparser_help_is_the_gate(self):
        parser = argparse.ArgumentParser()
        subs = parser.add_subparsers(dest='command')
        add_tour_subparser(subs)
        args = parser.parse_args([CLI_COMMAND])
        assert args.command == CLI_COMMAND
        help_text = parser.format_help()
        assert CLI_COMMAND in help_text
        assert 'named face' in CLI_HELP

    def test_tour_exits_zero(self, capsys):
        args = argparse.Namespace(json=False)
        assert run_tour_subcommand(args) == 0
        out = capsys.readouterr().out
        assert HOUR_PATH_TITLE in out
        assert SKETCH_FACE in out
        assert 'union' in out
        assert 'OK' in out
        assert NO_STUB_WARN in out

    def test_tour_json_names_the_report(self, capsys):
        args = argparse.Namespace(json=True)
        assert run_tour_subcommand(args) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload['report']['ok'] is True
        assert payload['report']['boolean_kind'] == 'union'
        assert payload['title'] == HOUR_PATH_TITLE


class TestTheInAppSheetAgrees:

    def test_the_html_names_the_tour(self):
        sheet = FIRST_HOUR_HTML
        assert 'Help → Hour path' in sheet
        assert 'Hour path tour' not in sheet
        assert 'Help → First hour' not in sheet
        assert '<h3>Hour path</h3>' in sheet
        assert 'kenforma tour' in sheet
        assert 'plane_from_face' in sheet
        assert SKETCH_FACE in sheet
        assert 'never stub-warn' in sheet.lower() or 'Never stub-warn' in sheet

    def test_inspect_reads_the_shipped_files(self):
        source = PATHS['sample'].read_text(encoding='utf-8')
        drawing = PATHS['drawing'].read_text(encoding='utf-8')
        part = KenformaRunner().run(str(PATHS['sample'])).part
        report = inspect_hour_path(part, source, drawing)
        assert report.ok, report.messages


class TestParkedStayOut:

    def test_dualbrep_and_cadfs_stay_parked(self):
        assert PARKED_SYSTEMS == frozenset({'DualBrep', 'CADFS'})
        from kenforma.ui.hour_path import PARKED_SYSTEMS as tour_parked
        assert tour_parked == PARKED_SYSTEMS
        source = PATHS['sample'].read_text(encoding='utf-8')
        assert 'DualBrep(' not in source
        assert 'CADFS(' not in source
