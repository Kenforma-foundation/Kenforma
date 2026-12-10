# SPDX-License-Identifier: AGPL-3.0-only
"""One detail (process) sheet. Owner: KP-2."""

from __future__ import annotations

from kenforma.pid.drawing_set import DrawingSet, Flag
from kenforma.pid.emit.frame import page_geometry, sheet_document, view_geometry
from kenforma.pid.emit.grid import GridPlan, build_grid
from kenforma.pid.emit.plan import Cut, realize
from kenforma.pid.emit.svgw import Transform
from kenforma.pid.emit.types import SourceDrawing


def sheet_filename(stem: str, sheet_id: str) -> str:
    """File name of a sheet SVG inside ``generated/sheets/``."""
    return f'{stem}_sheet{sheet_id}.svg'


def full_assignment(ds: DrawingSet, gp: GridPlan, assignment: dict[str, str]) -> dict[str, str]:
    """``assignment`` completed with pins, and satellites without a sheet on their host's sheet."""
    out = {t: s for t, s in ds.pinned().items() if t in gp.tags}
    out.update({t: s for t, s in assignment.items() if t in gp.tags})
    for s in gp.sat_order:
        if s not in out:
            host = gp.host[s][0]
            if host in out:
                out[s] = out[host]
    return out


def sheet_cuts(ds: DrawingSet, gp: GridPlan, sheet_id: str, home: dict[str, str],
               flags: list[Flag]) -> tuple[list[Cut], list[str]]:
    """Cut connections with one end on ``sheet_id``, each with its flag. Second list: problems."""
    cuts: list[Cut] = []
    problems: list[str] = []
    flagged_here: set[str] = set()
    for c in gp.conns:
        sa, sb = home.get(c.a), home.get(c.b)
        if sa is None or sb is None or sa == sb or sheet_id not in (sa, sb):
            continue
        flag = next((f for f in flags if c.id in f.edges), None)
        if flag is None:
            flag = next((f for f in flags if f.line == c.line and {f.a, f.b} == {sa, sb}), None)
        if flag is None:
            problems.append(f'{c.id} ({c.line}) is cut between {sa} and {sb} but has no flag')
            continue
        if flag.letter in flagged_here:
            problems.append(f'flag {flag.letter}: second cut edge {c.id} on sheet {sheet_id} is not drawn')
            continue
        flagged_here.add(flag.letter)
        here_is_from = sa == sheet_id
        tag, port = (c.a, c.ap) if here_is_from else (c.b, c.bp)
        mate = sb if here_is_from else sa
        end = 'a' if flag.a == sheet_id else 'b'
        phrase = flag.phrase or c.service
        cuts.append(Cut(conn=c, tag=tag, port=port, letter=flag.letter, end=end, mate=mate,
                        flag_role='src' if here_is_from else 'dst', phrase=phrase, edges=';'.join(flag.edges)))
    return cuts, problems


def emit_sheet(
    ds: DrawingSet,
    sheet_id: str,
    assignment: dict[str, str],
    flags: list[Flag],
    source: SourceDrawing,
) -> str:
    """Draw the tags assigned to ``sheet_id`` with a flag at every cut connection.

    Returns SVG text: ANSI D page from ``ds.sheets.paper_pt``, frame, title block
    (with ``ds.sheets.label(sheet_id)``), one clipped process view, P0 attributes.
    """
    return render_sheet(ds, sheet_id, assignment, flags, source)[0]


def render_sheet(ds, sheet_id, assignment, flags, source):
    """(svg, realized geometry, problems) for one detail sheet."""
    gp = build_grid(ds)
    home = full_assignment(ds, gp, assignment)
    subset = {t for t, s in home.items() if s == sheet_id}
    cuts, problems = sheet_cuts(ds, gp, sheet_id, home, flags)
    _page, frame, tb = page_geometry(ds)
    view = view_geometry(frame, tb)
    geo = realize(ds, gp, source.style, subset, view, tuple(cuts))
    svg = sheet_document(ds, sheet_id, geo.items(), Transform(), view, source.style.font_family)
    return svg, geo, problems + geo.warnings
