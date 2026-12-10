"""Unit tests for P&ID graph, drawing, and consistency checks.

Each required failure has its own fixture. The happy path is a tiny
loop that still has a tank, a pump, a relief-to-vent, and an off-sheet
line.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip('networkx')
pytest.importorskip('yaml')

from kenforma.pid.changelog import ChangelogRow, assert_prefix_unchanged, write_changelog
from kenforma.pid.checks import CheckReport, check_drawing, run_checks
from kenforma.pid.errors import ChangelogRewriteError
from kenforma.pid.layout import LabelBox, Layout, Point, Segment, Symbol
from kenforma.pid.model import (
    Connection,
    Interlock,
    Note,
    PidProject,
    PortRef,
    RetiredTag,
    Tag,
    TagConvention,
    load_project,
)

FIXTURES = Path(__file__).resolve().parent / 'pid_fixtures'


def _tag(name, type_, **kwargs) -> Tag:
    data = dict(
        tag=name,
        type=type_,
        service='cooling water',
        size='2 in (50 mm) (ASSUMED)',
        rating='150 lb (PN20) (ASSUMED)',
        model='Generic placeholder (TBD)',
        status='PROPOSED',
        citation='TBD',
        ports=('inlet', 'outlet'),
    )
    data.update(kwargs)
    return Tag(**data)


def _edge(a, ap, b, bp, line='2"-CW-1001', **kwargs) -> Connection:
    data = dict(
        from_ref=PortRef(a, ap),
        to_ref=PortRef(b, bp),
        service='cooling water',
        size='2 in (50 mm) (ASSUMED)',
        rating='150 lb (PN20) (ASSUMED)',
        line_number=line,
        kind='process',
        off_sheet=False,
        citation='ASSUMED',
    )
    data.update(kwargs)
    return Connection(**data)


CONVENTION = TagConvention(
    pattern=r'^(?P<prefix>[A-Z]+)-(?P<number>\d{4})$',
    prefixes={
        'OS': 'off-sheet',
        'TK': 'tank',
        'P': 'pump',
        'V': 'valve',
        'PSV': 'relief',
        'VENT': 'vent',
        'TSHH': 'switch',
        'FI': 'indicator',
        'ZZ': 'test',
    },
    loop_digits=4,
)


def mini_loop() -> PidProject:
    tags = [
        _tag('OS-1001', 'off_sheet', service='makeup water', size='1 in (25 mm) (ASSUMED)'),
        _tag('TK-1001', 'tank', size='50 gal (189 L) (ENGINEERING ESTIMATE)', rating='ATM (ASSUMED)', citation='ENGINEERING ESTIMATE'),
        _tag('V-1001', 'isolation_valve'),
        _tag('P-1001', 'pump'),
        _tag('PSV-1001', 'relief', size='3/4 in (20 mm) (TBD)', rating='50 psi (345 kPa) (TBD)'),
        _tag('VENT-1001', 'vent', service='atmosphere', size='3/4 in (20 mm) (ASSUMED)', rating='ATM (ASSUMED)', citation='ASSUMED'),
        _tag('TSHH-1001', 'temperature_switch', size='signal (TBD)', rating='signal (TBD)'),
    ]
    return PidProject(
        pass_id='pass-test',
        title='Mini loop',
        tags={tag.tag: tag for tag in tags},
        connections=[
            _edge('OS-1001', 'outlet', 'TK-1001', 'makeup', line='1"-MU-1001', service='makeup water', off_sheet=True),
            _edge('TK-1001', 'outlet', 'V-1001', 'inlet'),
            _edge('V-1001', 'outlet', 'P-1001', 'inlet'),
            _edge('P-1001', 'outlet', 'TK-1001', 'return', line='2"-CW-1002'),
            _edge('P-1001', 'outlet', 'PSV-1001', 'inlet', line='3/4"-PSV-1001', size='3/4 in (20 mm) (TBD)', citation='TBD'),
            _edge('PSV-1001', 'outlet', 'VENT-1001', 'inlet', line='3/4"-VENT-1001', size='3/4 in (20 mm) (TBD)', citation='TBD'),
        ],
        interlocks=[
            Interlock('I-1001', 'High temperature trips the pump.', ('TSHH-1001',), ('P-1001',)),
        ],
        notes=[Note('High temperature at TSHH-1001 trips pump P-1001.', ('TSHH-1001', 'P-1001'))],
        changelog=[ChangelogRow('001', '2026-11-26', 'Initial mini loop.')],
        retired=[],
        convention=CONVENTION,
    )


def _codes(report: CheckReport) -> set[str]:
    return {issue.code for issue in report.issues}


def test_mini_loop_graph_and_consistency_pass():
    report = run_checks(mini_loop(), layout=None)
    assert report.ok, report.lines()


def test_dead_end_fails():
    project = mini_loop()
    project.tags['V-9001'] = _tag('V-9001', 'isolation_valve')
    report = run_checks(project, layout=None)
    assert 'dead_end' in _codes(report)
    assert any('V-9001' in issue.message for issue in report.issues)


def test_relief_not_to_vent_fails():
    project = mini_loop()
    project.connections = [
        edge for edge in project.connections
        if not (edge.from_ref.tag == 'PSV-1001' and edge.to_ref.tag == 'VENT-1001')
    ]
    report = run_checks(project, layout=None)
    assert 'relief_not_to_vent' in _codes(report)


def test_retired_tag_connection_fails():
    project = mini_loop()
    project.tags['V-1001'] = replace(project.tags['V-1001'], status='RETIRED')
    project.retired.append(RetiredTag('V-1001', '1001', 'V', 'pass-test', 'fixture'))
    report = run_checks(project, layout=None)
    assert 'retired_connection' in _codes(report)


def test_missing_interlock_member_fails():
    project = mini_loop()
    project.interlocks = [
        Interlock('I-1001', 'ghost cause', ('ZZ-9999',), ('P-1001',)),
    ]
    report = run_checks(project, layout=None)
    assert 'missing_interlock_member' in _codes(report)
    assert any('ZZ-9999' in issue.message for issue in report.issues)


def test_retired_number_reuse_fails():
    project = mini_loop()
    project.retired.append(RetiredTag('V-2001', '2001', 'V', 'pass-00', 'retired'))
    project.tags['V-2001'] = _tag('V-2001', 'isolation_valve')
    project.connections.append(_edge('P-1001', 'tap', 'V-2001', 'inlet', line='2"-CW-2001'))
    project.connections.append(_edge('V-2001', 'outlet', 'TK-1001', 'spare', line='2"-CW-2001'))
    report = run_checks(project, layout=None)
    assert 'retired_number_reuse' in _codes(report)


def _layout_for(project: PidProject) -> Layout:
    symbols = []
    x = 40.0
    for tag in project.live_tags():
        symbols.append(Symbol(
            tag=tag.tag,
            kind=tag.type,
            x=x,
            y=80.0,
            w=30.0,
            h=30.0,
            is_vent=tag.type == 'vent',
            is_off_sheet=tag.type == 'off_sheet',
        ))
        x += 80.0
    labels = [
        LabelBox(text=symbol.tag, x=symbol.x, y=40.0, w=50.0, h=10.0)
        for symbol in symbols
    ]
    flags = [
        edge.line_number for edge in project.connections if edge.off_sheet
    ]
    for tag in project.live_tags():
        if tag.type == 'off_sheet':
            flags.append(tag.tag)
    segments = [
        Segment(Point(0, 100), Point(20, 100), 'stub'),
    ]
    return Layout(
        symbols=symbols,
        segments=segments,
        labels=labels,
        off_sheet_flags=flags,
        engine='test',
        notes=[note.text for note in project.notes],
    )


def test_note_tag_not_drawn_fails():
    project = mini_loop()
    layout = _layout_for(project)
    layout.symbols = [s for s in layout.symbols if s.tag != 'P-1001']
    layout.labels = [lab for lab in layout.labels if lab.text != 'P-1001']
    report = CheckReport()
    check_drawing(layout, project, report)
    assert 'note_tag_not_drawn' in _codes(report)


def test_overlap_fails():
    project = mini_loop()
    layout = _layout_for(project)
    layout.labels.append(LabelBox(text='dup', x=layout.labels[0].x, y=layout.labels[0].y, w=50.0, h=10.0))
    report = CheckReport()
    check_drawing(layout, project, report)
    assert 'overlap' in _codes(report)
    assert any('text/text' in issue.message for issue in report.issues)


def test_symbol_symbol_overlap_fails():
    project = mini_loop()
    layout = _layout_for(project)
    layout.symbols[0].x = layout.symbols[1].x
    layout.symbols[0].y = layout.symbols[1].y
    report = CheckReport()
    check_drawing(layout, project, report)
    assert any('symbol/symbol' in issue.message for issue in report.issues)


def test_text_symbol_overlap_fails():
    project = mini_loop()
    layout = _layout_for(project)
    target = layout.symbols[0]
    layout.labels.append(LabelBox(
        text='on-bubble',
        x=target.x,
        y=target.y,
        w=target.w,
        h=target.h,
        kind='tag',
    ))
    report = CheckReport()
    check_drawing(layout, project, report)
    assert any('text/symbol' in issue.message for issue in report.issues)


def test_text_line_overlap_fails():
    project = mini_loop()
    layout = _layout_for(project)
    layout.labels.append(LabelBox(
        text='on-line',
        x=0.0,
        y=96.0,
        w=24.0,
        h=10.0,
        kind='line',
    ))
    report = CheckReport()
    check_drawing(layout, project, report)
    assert any('text/line' in issue.message for issue in report.issues)


def test_truncated_label_fails():
    project = mini_loop()
    layout = _layout_for(project)
    layout.labels.append(LabelBox(
        text='50 gal (189 L) (ENGINEERING ESTIM...',
        x=200.0,
        y=10.0,
        w=120.0,
        h=14.0,
        kind='size',
    ))
    report = CheckReport()
    check_drawing(layout, project, report)
    assert 'truncated_label' in _codes(report)


def _layout_from_json(path: Path) -> Layout:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return Layout(
        symbols=[
            Symbol(
                tag=item['tag'],
                kind=item['kind'],
                x=item['x'],
                y=item['y'],
                w=item['w'],
                h=item['h'],
                is_vent=item.get('is_vent', False),
                is_off_sheet=item.get('is_off_sheet', False),
            )
            for item in data['symbols']
        ],
        segments=[
            Segment(
                a=Point(item['ax'], item['ay']),
                b=Point(item['bx'], item['by']),
                line_id=item['line_id'],
                kind=item.get('kind', 'process'),
            )
            for item in data['segments']
        ],
        labels=[
            LabelBox(
                text=item['text'],
                x=item['x'],
                y=item['y'],
                w=item['w'],
                h=item['h'],
                kind=item.get('kind', 'tag'),
            )
            for item in data['labels']
        ],
        off_sheet_flags=list(data.get('off_sheet_flags') or []),
        engine=data.get('engine', 'fixture'),
        notes=list(data.get('notes') or []),
    )


def test_pass02_overlap_cluster_fixture_fails():
    """Today's overlapping HX cluster, vent labels, notes/footer, truncated size."""
    project = load_project(
        Path(__file__).resolve().parent.parent / 'examples' / 'pid' / 'demo_loop' / 'passes' / 'pass-02'
    )
    layout = _layout_from_json(FIXTURES / 'pass02_overlap_cluster.json')
    report = CheckReport()
    check_drawing(layout, project, report)
    assert not report.ok
    messages = '\n'.join(report.lines())
    assert 'overlap' in _codes(report)
    assert 'truncated_label' in _codes(report)
    assert 'TE-1001' in messages and 'TT-1001' in messages
    assert 'VENT-1001' in messages
    assert any('text/text' in issue.message or 'text/symbol' in issue.message for issue in report.issues)
    assert any('symbol/symbol' in issue.message for issue in report.issues)


def test_missing_citation_fails():
    project = mini_loop()
    project.tags['P-1001'] = replace(project.tags['P-1001'], citation='')
    report = run_checks(project, layout=None)
    assert 'missing_citation' in _codes(report)


def test_contradiction_is_reported_not_resolved():
    project = mini_loop()
    project.connections[1] = replace(project.connections[1], service='hot oil')
    report = run_checks(project, layout=None)
    assert 'contradiction' in _codes(report)
    assert any('hot oil' in issue.message for issue in report.issues)


def test_changelog_rewrite_is_refused(tmp_path):
    path = tmp_path / 'changelog.yaml'
    rows = [
        ChangelogRow('001', '2026-11-26', 'First row.'),
        ChangelogRow('002', '2026-11-26', 'Second row.'),
    ]
    write_changelog(path, rows)
    rewritten = [
        ChangelogRow('001', '2026-11-26', 'First row, with a spelling fix.'),
        ChangelogRow('002', '2026-11-26', 'Second row.'),
    ]
    with pytest.raises(ChangelogRewriteError, match='append-only'):
        write_changelog(path, rewritten)
    with pytest.raises(ChangelogRewriteError, match='append-only'):
        assert_prefix_unchanged(rows, rewritten)
    # Appending is allowed.
    write_changelog(path, rows + [ChangelogRow('003', '2026-11-27', 'Third row.')])
