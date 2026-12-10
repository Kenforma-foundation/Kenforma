# SPDX-License-Identifier: AGPL-3.0-only
"""Drawing-set build: model, emit, partition, emit sheets, labels, checks, completeness, PDF.

``python -m kenforma.pid build-set passes/<pass-id>``.

Pipeline (every stage deterministic):

1. ``load_drawing_set``: the pass model plus ``sheets.yaml`` and ``flags.yaml``.
2. ``emit_source``: the whole system, unsplit.
3. ``partition``: tag -> process sheet and the off-sheet flags.
4. ``Context.build`` from the assignment and flags.
5. ``emit_sheet`` per process sheet, ``emit_overview`` with the same assignment.
6. ``labels.place`` per sheet (label text and leaders only).
7. ``gates.run_gates`` per sheet, text-size floors, ``completeness``.
8. Lists, DEXPI (skipped without pyDEXPI), ``drawing_set.pdf``, ``MD5SUMS``.

Outputs go to ``passes/<pass-id>/generated/`` and hold no absolute paths.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kenforma.pid.errors import PidError

EMIT_MIN_PT = 8.0  # kenforma.pid.emit.p0.DETAIL_MIN_PT


@dataclass
class BuildSetReport:
    pass_dir: Path
    sheets: list[str] = field(default_factory=list)
    gates: dict[str, Any] = field(default_factory=dict)  # sheet -> GateResult
    completeness_ok: bool = False
    issues: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # letters, FLAG_LETTERS order
    font_floor: dict[str, float] = field(default_factory=dict)  # sheet -> smallest text (pt)
    notes: list[str] = field(default_factory=list)  # informational (emit warnings, DEXPI skip)

    @property
    def ok(self) -> bool:
        return self.completeness_ok and not self.issues

    def lines(self) -> list[str]:
        out = []
        for sid in self.sheets:
            g = self.gates.get(sid)
            if g is None:
                continue
            rules = ' '.join(f'{k}={v}' for k, v in sorted(g.rules.items()))
            out.append(f'sheet {sid}: C17={g.c17} C24={g.c24} {rules} min_text={self.font_floor.get(sid)}')
        out.append(f'flags: {" ".join(self.flags) or "(none)"}')
        out.append(f'completeness: {"ok" if self.completeness_ok else "FAIL"}')
        out.extend(f'issue: {x}' for x in self.issues)
        return out


def _stem(ds) -> str:
    stem = re.sub(r'[^A-Za-z0-9_.-]+', '_', ds.project.sheet or ds.project.pass_id).strip('_')
    return stem or 'pid'


def _sheet_of_ref(assignment: dict[str, str], tag: str) -> str:
    return assignment.get(tag, '')


def write_set_lists(project, assignment: dict[str, str], directory: Path) -> list[str]:
    """Line, valve, instrument and equipment lists with a ``sheet`` column, plus BOM and C&E."""
    from kenforma.pid import generate as g

    written = []
    for stem, title, factory in (
        ('line_list', 'Line list', g.line_rows),
        ('valve_list', 'Valve list', g.valve_rows),
        ('instrument_list', 'Instrument list', g.instrument_rows),
        ('equipment_list', 'Equipment list', g.equipment_rows),
        ('bom', 'Bill of materials', g.bom_rows),
    ):
        headers, rows = factory(project)
        if stem == 'line_list':
            rows = [[*r, ';'.join(sorted({_sheet_of_ref(assignment, r[1].split('/')[0]),
                                          _sheet_of_ref(assignment, r[2].split('/')[0])} - {''}))]
                    for r in rows]
        else:
            rows = [[*r, _sheet_of_ref(assignment, r[0])] for r in rows]
        g._write_table(directory, stem, title, [*headers, 'sheet'], rows)
        written.append(stem)
    headers, rows = g.cause_effect_rows(project)
    g._write_table(directory, 'cause_and_effect', 'Cause-and-effect matrix', headers, rows)
    written.append('cause_and_effect')
    return written


def _gate_row(g) -> dict[str, Any]:
    return {'sheet': g.sheet, 'c17': g.c17, 'c24': g.c24, 'rules': dict(sorted(g.rules.items())),
            'hits': g.hits, 'clean': g.clean}


def _dump_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def build_set(pass_dir: Path, *, place_labels: bool = True) -> BuildSetReport:
    """Build the drawing set of one pass folder into ``generated/``.

    Gates: every process sheet C17 = C24 = 0 and L1-L9 = 0 with text at least
    ``max(min_pt, 8)``; the overview C17 = C24 = 0 with text at least
    ``overview_min_pt``; completeness ok. A failed gate is an ``issue``.
    """
    from kenforma.pid.dexpi import export_dexpi
    from kenforma.pid.drawing_set import load_drawing_set, write_offsheet_flags
    from kenforma.pid.emit import emit_source, sheet_filename, write_set_pdf
    from kenforma.pid.emit.overview import render_overview
    from kenforma.pid.emit.sheet import render_sheet
    from kenforma.pid.generate import write_md5sums
    from kenforma.pid.layoutopt import gates, labels
    from kenforma.pid.layoutopt.completeness import completeness
    from kenforma.pid.layoutopt.context import Context
    from kenforma.pid.layoutopt.partition import partition
    from kenforma.pid.model import generated_dir_of, refuse_forbidden_dirname

    pass_dir = Path(pass_dir)
    refuse_forbidden_dirname(pass_dir.name)
    ds = load_drawing_set(pass_dir)
    if ds.sheets is None:
        raise PidError(
            f'{pass_dir.name}: not a drawing set. '
            'Set drawing_set: true in project.yaml and add sheets.yaml, '
            'or run python -m kenforma.pid build for a single-sheet pass.'
        )
    report = BuildSetReport(pass_dir=pass_dir)
    gen = generated_dir_of(pass_dir)
    if gen.exists():
        shutil.rmtree(gen)
    (gen / 'sheets').mkdir(parents=True)
    stem = _stem(ds)

    # 2-4: source, partition, context
    source = emit_source(ds)
    (gen / f'{stem}_source.svg').write_text(source.svg, encoding='utf-8')
    part = partition(ds, source)
    write_offsheet_flags(gen / 'offsheet_flags.yaml', part.flags)
    _dump_json(gen / 'assignment.json', part.assignment)
    stats = {k: v for k, v in part.stats.items() if k != 'candidates'}
    _dump_json(gen / 'partition_stats.json', stats)
    ctx = Context.build(ds, part.assignment, part.flags, gen, stem)
    report.flags = [f.letter for f in part.flags]

    # 5-6: sheets, overview, labels
    svgs: list[tuple[str, str]] = []
    for sid in ds.sheets.all_ids():
        spec = ds.sheets.spec(sid)
        if spec.role == 'process':
            svg, _geo, problems = render_sheet(ds, sid, ctx.assignment, part.flags, source)
            report.issues.extend(f'sheet {sid}: {p}' for p in problems if 'not drawn' in p or 'no flag' in p)
            report.notes.extend(f'sheet {sid}: {p}' for p in problems)
        elif spec.role == 'overview':
            svg, _geo, problems, _tr = render_overview(ds, sid, source, part.flags, ctx.assignment)
            report.notes.extend(f'sheet {sid}: {p}' for p in problems)
        else:
            continue
        if place_labels:
            svg = labels.place(svg, sid, ctx, out_dir=gen / 'labels')
        ctx.sheet_svg(sid).write_text(svg, encoding='utf-8')
        assert ctx.sheet_svg(sid).name == sheet_filename(stem, sid)
        svgs.append((sid, svg))
        report.sheets.append(sid)

    # 7: gates, text floors, completeness
    for sid, svg in svgs:
        g = gates.run_gates(ctx.sheet_svg(sid), sid, ctx)
        report.gates[sid] = g
        sizes = [z for z, _t in gates.text_sizes(svg, sid)]
        report.font_floor[sid] = min(sizes) if sizes else 0.0
        if ctx.is_process(sid):
            floor = max(ds.sheets.min_pt, EMIT_MIN_PT)
            if not g.clean:
                report.issues.append(f'sheet {sid}: gates C17={g.c17} C24={g.c24} rules={g.rules}')
        else:
            floor = ds.sheets.overview_min_pt
            if g.c17 != 0 or g.c24 != 0:
                report.issues.append(f'sheet {sid}: gates C17={g.c17} C24={g.c24}')
        small = gates.font_min(svg, floor, sid)
        if small:
            report.issues.append(f'sheet {sid}: {len(small)} text(s) below {floor} pt')
    comp = completeness(ds, ctx)
    report.completeness_ok = comp.ok
    if not comp.ok:
        report.issues.append(f'completeness: missing={comp.missing} extra={comp.extra} '
                             f'wrong_sheet={comp.wrong_sheet} lines_missing={comp.lines_missing} '
                             f'flags_unpaired={comp.flags_unpaired}')
    _dump_json(gen / 'layout_report.json', {
        'gates': {sid: _gate_row(g) for sid, g in report.gates.items()},
        'min_text_pt': report.font_floor,
        'completeness': {'ok': comp.ok, 'missing': comp.missing, 'extra': comp.extra,
                         'wrong_sheet': comp.wrong_sheet, 'lines_missing': comp.lines_missing,
                         'flags_unpaired': comp.flags_unpaired},
        'flags': [f.to_dict() for f in part.flags],
    })

    # 8: lists, DEXPI, PDF, report, checksums
    write_set_lists(ds.project, ctx.assignment, gen)
    report.notes.append(export_dexpi(ds.project, gen).replace(str(gen), 'generated'))
    write_set_pdf(svgs, gen / 'drawing_set.pdf', title=ds.project.title)
    (gen / 'build_report.txt').write_text(
        ('OK\n' if report.ok else 'FAIL\n') + '\n'.join(report.lines()) + '\n', encoding='utf-8')
    write_md5sums(gen)
    return report
