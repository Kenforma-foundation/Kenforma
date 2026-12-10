# SPDX-License-Identifier: AGPL-3.0-only
"""Label placement on one sheet SVG (0/1 ILP with a C17 guard). Owner: KP-4.

Only label text (``data-role`` ``tag`` or ``label``), the halo copies drawn
under it and its own leaders move; every other element is byte-identical,
and the element count never changes. Each round solves the placement ILP
(:mod:`.solve`), applies the moves with :mod:`kenforma.pid.layoutopt.svgedit`
and checks ``gates.c17_count``. Moves that add a C17 pair are banned and the
round is solved again. Rounds continue while they improve (fewer C17 pairs,
or fewer blocked labels at equal C17); the result never has more C17 pairs
than the input.

``SETTINGS`` holds the work limits. The MILP is bounded by a HiGHS node
limit, so a loaded machine returns the same answer; ``time_limit`` is only a
backstop (env ``KENFORMA_LABELS_TIME_LIMIT``, seconds).
"""

from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass
from pathlib import Path

from kenforma.pid.layoutopt import gates, svgedit
from kenforma.pid.layoutopt.context import Context


@dataclass(frozen=True)
class Placement:
    sheet: str
    owner: str
    text: str
    dx: float
    dy: float
    leader: bool
    cost: float


@dataclass
class LabelSettings:
    time_limit: float = float(os.environ.get('KENFORMA_LABELS_TIME_LIMIT', '20'))
    node_limit: int = 20000
    max_rounds: int = 4
    max_guard: int = 5
    neigh: float = 60.0
    guard_pad: float = 10.0  # pt around a new C17 pair box that bans a moved label
    c17_pad: float = 2.0  # pt of extra clearance per round for a label the C17 gate still reports


SETTINGS = LabelSettings()

CSV_FIELDS = ('sheet', 'owner', 'text', 'dx', 'dy', 'leader', 'cost')

last_stats: dict = {}  # stats of the most recent place() call (rounds, guard bans, solver status)


def _pair_keys(detail: dict) -> set[tuple]:
    out = set()
    for p in (detail or {}).get('pairs') or []:
        bb = p.get('bbox') or ()
        out.add((str(p.get('a', '')), str(p.get('b', '')), tuple(round(float(v)) for v in bb)))
    return out


def _round(svg: str, sheet_id: str, ctx: Context, c17_base: int, keys_base: set, settings: LabelSettings,
           pads: dict[str, float]):
    """One placement round with the C17 guard. Returns (svg, c17, keys, moved rows, blocked, stats) or None."""
    from shapely.affinity import translate
    from shapely.geometry import LineString, box

    from kenforma.pid.layoutopt.labels import geom, solve

    sheet = geom.read(svg)
    if sheet.counts != svgedit.counts(svg):
        return None
    frame = solve.frame_box(ctx)
    keepouts = solve.keepout_boxes(ctx)
    banned: set = set()
    for guard in range(settings.max_guard + 1):
        units, rows, st = solve.solve(sheet, frame, keepouts, banned, settings, pads)
        moved = [(u, c) for u, c in rows if c is not None and (c['dx'] or c['dy'])]
        blocked_after = sum(1 for u, c in rows if c is None) + sum(1 for u in units if u.block0 and not u.active)
        if not moved:
            return None
        new = svgedit.apply(svg, solve.edits_for(moved))
        n1, d1 = gates.c17_count(new, sheet_id)
        if n1 is None:
            return None
        keys1 = _pair_keys(d1)
        fresh = keys1 - keys_base
        if n1 <= c17_base and not fresh:
            st.update(guard_rounds=guard, banned=len(banned))
            return new, n1, keys1, moved, blocked_after, st
        added = 0
        for p in (d1 or {}).get('pairs') or []:
            key = (str(p.get('a', '')), str(p.get('b', '')), tuple(round(float(v)) for v in (p.get('bbox') or ())))
            if key not in fresh and n1 <= c17_base:
                continue
            bb = p.get('bbox')
            zone = box(*bb).buffer(settings.guard_pad) if bb and len(bb) == 4 else None
            for u, c in moved:
                if u.uid in banned:
                    continue
                g = translate(u.geom0, c['dx'], c['dy'])
                hit = zone is not None and (g.intersects(zone) or any(
                    zone.intersects(LineString(s))
                    for s in c['leaders']))
                if hit or u.text in (str(p.get('a', '')), str(p.get('b', ''))) or \
                        any(m.text in (str(p.get('a', '')), str(p.get('b', ''))) for m in u.members):
                    banned.add(u.uid)
                    added += 1
        if not added:
            # widen: ban the moved label nearest to any new pair
            rest = [(u, c) for u, c in moved if u.uid not in banned]
            if not rest:
                return None
            banned.add(rest[0][0].uid if len(rest) == 1 else min(
                rest, key=lambda uc: (abs(uc[1]['dx']) + abs(uc[1]['dy']), uc[0].uid))[0].uid)
    return None


def place(svg: str, sheet_id: str, ctx: Context, out_dir: Path | None = None) -> str:
    """Return the sheet SVG with labels moved. Element count and every non-label element
    are unchanged; C17 (gates.c17_count) never rises. Writes placements_<id>.csv to out_dir."""
    global last_stats
    settings = SETTINGS
    n0, d0 = gates.c17_count(svg, sheet_id)
    stats: dict = {'sheet': sheet_id, 'c17_in': n0, 'rounds': []}
    totals: dict[tuple, dict] = {}
    cur = svg
    if n0 is not None:
        cur_n, cur_keys = n0, _pair_keys(d0)
        cur_blocked = None
        pads: dict[str, float] = {}
        for _ in range(settings.max_rounds):
            out = _round(cur, sheet_id, ctx, cur_n, cur_keys, settings, pads)
            if out is None:
                break
            new, n1, keys1, moved, blocked, st = out
            better = n1 < cur_n or (n1 == cur_n and (cur_blocked is None or blocked < cur_blocked or pads))
            if not better:
                break
            stats['rounds'].append({**st, 'c17': n1, 'moved': len(moved), 'fallback': blocked})
            for u, c in moved:
                rec = totals.setdefault(u.uid, {'owner': u.owner, 'text': u.text, 'dx': 0.0, 'dy': 0.0,
                                                'leader': bool(u.leaders), 'cost': 0.0})
                rec['dx'] += c['dx']
                rec['dy'] += c['dy']
                rec['cost'] = c['cost']
            cur, cur_n, cur_keys, cur_blocked = new, n1, keys1, blocked
            # labels the gate still reports get extra clearance next round (measure mismatch)
            for p in (gates.c17_count(cur, sheet_id)[1] or {}).get('pairs') or []:
                for t in (str(p.get('a', '')), str(p.get('b', ''))):
                    pads[t] = pads.get(t, 0.0) + settings.c17_pad
            if n1 == 0 and blocked == 0:
                break
    if svgedit.counts(cur) != svgedit.counts(svg):
        cur = svg
        totals = {}
    stats['c17_out'] = gates.c17_count(cur, sheet_id)[0] if cur is not svg else n0
    placements = sorted(
        (Placement(sheet=sheet_id, owner=r['owner'], text=r['text'], dx=round(r['dx'], 3), dy=round(r['dy'], 3),
                   leader=r['leader'], cost=round(r['cost'], 3)) for r in totals.values()),
        key=lambda p: (p.owner, p.text, p.dx, p.dy))
    stats['placements'] = placements
    last_stats = stats
    if out_dir is not None:
        write_placements(Path(out_dir) / f'placements_{sheet_id}.csv', placements)
    return cur


def write_placements(path: Path, placements: list[Placement]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    w.writerow(CSV_FIELDS)
    for p in placements:
        w.writerow([p.sheet, p.owner, p.text.replace('\n', ' / '), svgedit.fmt(p.dx), svgedit.fmt(p.dy),
                    'yes' if p.leader else 'no', svgedit.fmt(p.cost)])
    path.write_text(buf.getvalue(), encoding='utf-8')
