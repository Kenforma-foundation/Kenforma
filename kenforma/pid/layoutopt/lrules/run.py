# SPDX-License-Identifier: AGPL-3.0-only
"""Run the layout rules over a drawing set. Owner: KP-3."""

from __future__ import annotations

from kenforma.pid.layoutopt.context import Context
from kenforma.pid.layoutopt.lrules.hit import Hit

RULES = ('L1', 'L2', 'L3', 'L4', 'L5', 'L6', 'L7', 'L8', 'L9')


def run(ctx: Context, sheets: list[str] | None = None, rules: tuple[str, ...] = RULES) -> list[Hit]:
    """Hits for every requested rule on every requested sheet (default: all process and
    overview sheets), sorted by (sheet, rule, key). L4 is checked against
    ``ctx.assignment``: a connection whose ends are on different sheets needs a flag pair."""
    from kenforma.pid.layoutopt.lrules.geom import SheetGeom

    sheets = list(sheets) if sheets is not None else list(ctx.process_sheets) + list(ctx.overview_sheets)
    geoms = {}
    for s in sheets:
        p = ctx.sheet_svg(s)
        if p.is_file():
            geoms[s] = SheetGeom.from_path(p, s, ctx)
    return check_geoms(ctx, geoms, rules)


def check_geoms(ctx: Context, geoms: dict, rules: tuple[str, ...] = RULES, l4_sheets: set[str] | None = None) -> list[Hit]:
    """Run ``rules`` on already-built sheet geometries. L4 needs every process sheet, so it
    loads the process sheets missing from ``geoms`` from ``ctx.sheet_svg`` (when they exist)
    and reports only hits on ``l4_sheets`` (default: the sheets in ``geoms``)."""
    from kenforma.pid.layoutopt.lrules import l1, l2, l3, l4, l5, l6, l7, l8, l9
    from kenforma.pid.layoutopt.lrules.geom import SheetGeom

    per_sheet = {'L1': l1.check, 'L2': l2.check, 'L3': l3.check, 'L5': l5.check, 'L6': l6.check,
                 'L7': l7.check, 'L8': l8.check, 'L9': l9.check}
    run_map = dict(geoms)
    if 'L4' in rules or 'L2' in rules:
        for s in ctx.process_sheets:
            if s not in run_map and ctx.sheet_svg(s).is_file():
                run_map[s] = SheetGeom.from_path(ctx.sheet_svg(s), s, ctx)
    for g in run_map.values():
        g.run = run_map
    hits: list[Hit] = []
    for s in sorted(geoms):
        g = geoms[s]
        for r in rules:
            if r in per_sheet:
                hits += per_sheet[r](g, ctx)
    if 'L4' in rules:
        want = set(geoms) if l4_sheets is None else set(l4_sheets)
        proc = {s: g for s, g in run_map.items() if g.process}
        hits += [h for h in l4.check_all(ctx, proc) if h.sheet in want]
    uniq: dict[str, Hit] = {}
    for h in hits:
        uniq.setdefault(h.key, h)
    return sorted(uniq.values(), key=lambda h: (h.sheet, h.rule, h.key))
