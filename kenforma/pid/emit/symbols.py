# SPDX-License-Identifier: AGPL-3.0-only
"""Symbol library: one drawing per model type, with port positions.

Coordinates are relative to the symbol centre, pt, y down. Every port lies on
a stroke or closed outline of the symbol, and its transverse coordinate is on
the routing grid (multiples of 12 pt), so a straight stub leaves the port
along its side. Sides are 'N', 'S', 'E', 'W'.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from kenforma.pid.drawing_set import NEW_EQUIPMENT_TYPES, NEW_INSTRUMENT_TYPES, NEW_VALVE_TYPES
from kenforma.pid.emit import p0
from kenforma.pid.emit.svgw import Circle, Poly, Rect, Text
from kenforma.pid.model import EQUIPMENT_TYPES, INSTRUMENT_TYPES, VALVE_TYPES

SIDE_DIR = {'N': (0.0, -1.0), 'S': (0.0, 1.0), 'E': (1.0, 0.0), 'W': (-1.0, 0.0)}
PITCH = 24.0  # spacing of several ports on one side
BUBBLE_R = 16.0

ALL_INSTRUMENTS = INSTRUMENT_TYPES | NEW_INSTRUMENT_TYPES
ALL_VALVES = VALVE_TYPES | NEW_VALVE_TYPES
ALL_EQUIPMENT = EQUIPMENT_TYPES | NEW_EQUIPMENT_TYPES
BOX_TYPES = frozenset({'tank', 'vessel', 'receiver', 'mixer', 'filter'})
EXCHANGER_TYPES = frozenset({'heat_exchanger', 'exchanger', 'cooler'})

W_NAMES = frozenset({'inlet', 'makeup', 'tube_in', 'suction', 'feed', 'in'})
E_NAMES = frozenset({'outlet', 'tube_out', 'discharge', 'out', 'product'})
S_NAMES = frozenset({'drain', 'bottom', 'shell_in'})


@dataclass(frozen=True)
class Port:
    dx: float
    dy: float
    side: str


@dataclass
class Symbol:
    kind: str
    box: tuple[float, float, float, float]  # relative extent of the symbol body
    parts: list = field(default_factory=list)
    ports: dict[str, Port] = field(default_factory=dict)
    bubble: bool = False  # ISA bubble: the tag is written inside as tag-parts
    equipment: bool = False

    @property
    def w(self) -> float:
        return self.box[2] - self.box[0]

    @property
    def h(self) -> float:
        return self.box[3] - self.box[1]


def shift(item, dx: float, dy: float):
    """Translate a primitive by (dx, dy)."""
    if isinstance(item, Poly):
        return replace(item, points=tuple((x + dx, y + dy) for x, y in item.points))
    if isinstance(item, Circle):
        return replace(item, cx=item.cx + dx, cy=item.cy + dy)
    if isinstance(item, Rect):
        return replace(item, x=item.x + dx, y=item.y + dy)
    if isinstance(item, Text):
        return replace(item, x=item.x + dx, y=item.y + dy)
    raise TypeError(type(item))


def _spread(n: int) -> list[float]:
    return [(i - (n - 1) / 2.0) * PITCH for i in range(n)]


def _side_of(name: str) -> str:
    low = name.lower()
    if low in W_NAMES:
        return 'W'
    if low in E_NAMES:
        return 'E'
    if low in S_NAMES:
        return 'S'
    return 'N'


def _group_ports(ports: tuple[str, ...], sides: dict[str, str] | None = None) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {'N': [], 'S': [], 'E': [], 'W': []}
    for name in ports:
        side = (sides or {}).get(name) or _side_of(name)
        out[side].append(name)
    return out


def _box_ports(groups: dict[str, list[str]], hw: float, hh: float, edge_y=None) -> dict[str, Port]:
    """Ports on a rectangle-like outline. ``edge_y(x, side)`` gives the outline y on N/S sides."""
    ports: dict[str, Port] = {}
    for side in ('W', 'E'):
        names = groups[side]
        # primary port on the centre line, others above then below
        offsets = [0.0]
        k = 1
        while len(offsets) < len(names):
            offsets.append(-PITCH * k)
            if len(offsets) < len(names):
                offsets.append(PITCH * k)
            k += 1
        for name, oy in zip(names, offsets):
            ports[name] = Port(-hw if side == 'W' else hw, oy, side)
    for side in ('N', 'S'):
        names = groups[side]
        for name, ox in zip(names, _spread(len(names))):
            y = edge_y(ox, side) if edge_y else (-hh if side == 'N' else hh)
            ports[name] = Port(ox, y, side)
    return ports


def _attrs(tag: str, kind: str):
    return ((p0.ATTR_TAG, tag), (p0.ATTR_KIND, kind))


def _sym(role: str, tag: str, kind: str, item):
    return replace(item, role=role, attrs=_attrs(tag, kind))


def _bowtie(tag: str, kind: str, width: float, filled_right: bool = False) -> list:
    a = _attrs(tag, kind)
    return [
        Poly(((-12, -7), (0, 0), (-12, 7)), p0.ROLE_SYMBOL, a, width, closed=True),
        Poly(((12, -7), (0, 0), (12, 7)), p0.ROLE_SYMBOL, a, width, closed=True,
             fill='#000000' if filled_right else 'none'),
    ]


def _dome(cx: float, cy: float, r: float) -> tuple[tuple[float, float], ...]:
    pts = [(cx + r * math.cos(math.pi * (1 - i / 8.0)), cy - r * math.sin(math.pi * i / 8.0)) for i in range(9)]
    return tuple((round(x, 3), round(y, 3)) for x, y in pts)


def build_symbol(tag: str, kind: str, ports: tuple[str, ...], width: float = 1.0,
                 port_sides: dict[str, str] | None = None) -> Symbol:
    """Symbol for one model tag. ``port_sides`` overrides the name-based side of a port."""
    a = _attrs(tag, kind)
    sw = width
    groups = _group_ports(ports, port_sides)

    if kind in ('isolation_valve', 'valve', 'check_valve'):
        parts = _bowtie(tag, kind, sw, filled_right=kind == 'check_valve')
        pts = _inline_ports(ports, 12.0, groups)
        x0, x1 = _below_ports(pts, [p for p in ports if p not in pts], 7.0, parts, tag, kind, sw)
        return Symbol(kind, (x0, -7, x1, 7), parts, pts)
    if kind in ('control_valve', 'actuated_valve', 'pressure_regulator'):
        parts = _bowtie(tag, kind, sw)
        parts.append(Poly(((0, 0), (0, -14)), p0.ROLE_SYMBOL, a, sw))
        if kind == 'actuated_valve':
            parts.append(Rect(-8, -24, 16, 10, p0.ROLE_SYMBOL, a, sw))
        else:
            parts.append(Poly(_dome(0, -14, 9), p0.ROLE_SYMBOL, a, sw, closed=True))
        top = -24.0 if kind == 'actuated_valve' else -23.0
        pts = _inline_ports(ports, 12.0, groups)
        extra = [p for p in ports if p not in pts]
        for name in extra[:1]:
            pts[name] = Port(0.0, top, 'N')
        x0, x1 = _below_ports(pts, extra[1:], 7.0, parts, tag, kind, sw)
        return Symbol(kind, (x0, top, x1, 7), parts, pts)
    if kind == 'relief':
        parts = [
            Poly(((-7, 12), (7, 12), (0, 0)), p0.ROLE_SYMBOL, a, sw, closed=True),
            Poly(((12, -7), (12, 7), (0, 0)), p0.ROLE_SYMBOL, a, sw, closed=True),
            Poly(((0, 0), (0, -4), (-4, -6), (4, -9), (-4, -12), (4, -15), (0, -17), (0, -20)),
                 p0.ROLE_SYMBOL, a, sw),
        ]
        pts: dict[str, Port] = {}
        names = list(ports)
        if names:
            pts[names[0]] = Port(0.0, 12.0, 'S')
        if len(names) > 1:
            pts[names[1]] = Port(12.0, 0.0, 'E')
        for name in names[2:]:
            pts[name] = Port(0.0, -20.0, 'N')
        return Symbol(kind, (-7, -20, 12, 12), parts, pts)
    if kind == 'vent':
        parts = [
            Poly(((0, 12), (0, -4)), p0.ROLE_SYMBOL, a, sw),
            Poly(((-9, -4), (9, -4), (0, -13)), p0.ROLE_SYMBOL, a, sw, closed=True),
        ]
        pts = {name: Port(0.0, 12.0, 'S') for name in ports[:1]}
        for i, name in enumerate(ports[1:]):
            pts[name] = Port(0.0, 12.0, 'S')
        return Symbol(kind, (-9, -13, 9, 12), parts, pts)
    if kind == 'flow_element':
        parts = [Rect(-4, -14, 8, 28, p0.ROLE_SYMBOL, a, sw),
                 Poly(((0, -14), (0, 14)), p0.ROLE_SYMBOL, a, sw)]
        pts = _inline_ports(ports, 4.0, groups)
        for name in [p for p in ports if p not in pts]:
            pts[name] = Port(0.0, -14.0, 'N')
        return Symbol(kind, (-4, -14, 4, 14), parts, pts)
    if kind in ALL_INSTRUMENTS:
        return _bubble(tag, kind, ports, sw, port_sides)
    if kind == 'pump':
        parts = [Circle(0, 0, 18, p0.ROLE_SYMBOL, a, sw),
                 Poly(((-6, -10), (10, 0), (-6, 10)), p0.ROLE_SYMBOL, a, sw),
                 Poly(((-14, 24), (14, 24), (10, 16), (-10, 16)), p0.ROLE_SYMBOL, a, sw, closed=True)]
        return Symbol(kind, (-18, -18, 18, 24), parts, _round_ports(groups, 18.0), equipment=True)
    if kind == 'compressor':
        parts = [Circle(0, 0, 18, p0.ROLE_SYMBOL, a, sw),
                 Poly(((-12, -12), (12, -6)), p0.ROLE_SYMBOL, a, sw),
                 Poly(((-12, 12), (12, 6)), p0.ROLE_SYMBOL, a, sw)]
        return Symbol(kind, (-18, -18, 18, 18), parts, _round_ports(groups, 18.0), equipment=True)
    if kind in EXCHANGER_TYPES:
        r = 24.0
        parts = [Circle(0, 0, r, p0.ROLE_SYMBOL, a, sw),
                 Poly(((-r, 0), (-12, -9), (-4, 9), (4, -9), (12, 9), (r, 0)), p0.ROLE_SYMBOL, a, sw)]
        return Symbol(kind, (-r, -r, r, r), parts, _round_ports(groups, r), equipment=True)
    if kind in BOX_TYPES:
        return _box_equipment(tag, kind, groups, sw)
    if kind == 'off_sheet':
        parts = [Poly(((-30, 0), (-20, -10), (20, -10), (30, 0), (20, 10), (-20, 10)),
                      p0.ROLE_SYMBOL, a, sw, closed=True)]
        pts: dict[str, Port] = {}
        for name in ports:
            side = (port_sides or {}).get(name) or ('W' if _side_of(name) in ('W', 'N', 'S') else 'E')
            pts[name] = Port(-30.0 if side == 'W' else 30.0, 0.0, side)
        return Symbol(kind, (-30, -10, 30, 10), parts, pts, equipment=True)
    if kind == 'atmosphere':
        extra = _spread(len(ports) - 1)
        x0 = min([-14.0] + [ox - 6.0 for ox in extra])
        x1 = max([10.0] + [ox + 6.0 for ox in extra])
        parts = [Poly(((x0, -10), (x1, -10), (x1, 10), (x0, 10)), p0.ROLE_SYMBOL, a, sw, closed=True),
                 Poly(((x0 + 4, -4), (x1 - 4, -4)), p0.ROLE_SYMBOL, a, sw),
                 Poly(((x0 + 4, 4), (x1 - 4, 4)), p0.ROLE_SYMBOL, a, sw)]
        pts = {name: Port(x1, 0.0, 'E') for name in ports[:1]}
        for name, ox in zip(ports[1:], extra):
            pts[name] = Port(ox, 10.0, 'S')
        return Symbol(kind, (x0, -10, x1, 10), parts, pts, equipment=True)
    # generic item: square with ports spread on its sides
    hw = max(18.0, PITCH * (max(len(groups['N']), len(groups['S'])) + 1) / 2.0)
    hh = max(18.0, PITCH * (max(len(groups['W']), len(groups['E'])) + 1) / 2.0)
    parts = [Rect(-hw, -hh, 2 * hw, 2 * hh, p0.ROLE_SYMBOL, a, sw)]
    return Symbol(kind, (-hw, -hh, hw, hh), parts, _box_ports(groups, hw, hh))


def _below_ports(pts: dict[str, Port], names: list[str], y: float, parts: list, tag: str, kind: str,
                 sw: float) -> tuple[float, float]:
    """Extra ports of an in-line item go under the bow-tie at 0, -12, +12, ... with a stem to the body."""
    x0, x1 = -12.0, 12.0
    for i, name in enumerate(names):
        k = (i + 1) // 2
        ox = 12.0 * (k if i % 2 else -k)
        body = min(abs(ox), 12.0) * y / 12.0
        if body < y:
            parts.append(Poly(((ox, body), (ox, y)), p0.ROLE_SYMBOL, _attrs(tag, kind), sw))
        pts[name] = Port(ox, y, 'S')
        x0, x1 = min(x0, ox), max(x1, ox)
    return x0, x1


def _inline_ports(ports: tuple[str, ...], half: float, groups: dict[str, list[str]]) -> dict[str, Port]:
    """In-line items: the first W-side and first E-side ports on the centre line."""
    out: dict[str, Port] = {}
    if groups['W']:
        out[groups['W'][0]] = Port(-half, 0.0, 'W')
    if groups['E']:
        out[groups['E'][0]] = Port(half, 0.0, 'E')
    return out


def _round_ports(groups: dict[str, list[str]], r: float) -> dict[str, Port]:
    def edge_y(x: float, side: str) -> float:
        y = math.sqrt(max(r * r - x * x, 0.0))
        return -y if side == 'N' else y

    ports = _box_ports(groups, r, r, edge_y)
    # W/E ports off the centre line sit on the circle too
    for name, port in list(ports.items()):
        if port.side in ('W', 'E') and port.dy:
            x = math.sqrt(max(r * r - port.dy * port.dy, 0.0))
            ports[name] = Port(-x if port.side == 'W' else x, port.dy, port.side)
    return ports


def _box_equipment(tag: str, kind: str, groups: dict[str, list[str]], sw: float) -> Symbol:
    a = _attrs(tag, kind)
    nns = max(len(groups['N']), len(groups['S']))
    nwe = max(len(groups['W']), len(groups['E']))
    if kind == 'filter':
        hw, hh = 18.0, 24.0
    elif kind in ('vessel', 'receiver'):
        hw, hh = 30.0, 54.0
    elif kind == 'mixer':
        hw, hh = 36.0, 42.0
    else:
        hw, hh = 36.0, 48.0
    hw = max(hw, PITCH * (nns + 1) / 2.0)
    hh = max(hh, PITCH * (2 * ((nwe + 1) // 2) + 1) / 2.0)
    parts: list = []
    edge_y = None
    if kind in ('vessel', 'receiver'):
        hh = max(hh, snap12(hw * 1.75))
        r = hw
        parts.append(Rect(-hw, -hh, 2 * hw, 2 * hh, p0.ROLE_BOX, a, sw, rx=r))

        def edge_y(x: float, side: str) -> float:
            dy = (hh - r) + math.sqrt(max(r * r - x * x, 0.0))
            return -dy if side == 'N' else dy
    else:
        parts.append(Rect(-hw, -hh, 2 * hw, 2 * hh, p0.ROLE_BOX, a, sw))
    if kind == 'filter':
        parts.append(Poly(((-hw, hh), (hw, -hh)), p0.ROLE_SYMBOL, a, sw))
    if kind == 'mixer':
        parts.append(Poly(((0, -hh), (0, hh * 0.4)), p0.ROLE_SYMBOL, a, sw))
        parts.append(Poly(((-12, hh * 0.4), (12, hh * 0.4)), p0.ROLE_SYMBOL, a, sw))
    return Symbol(kind, (-hw, -hh, hw, hh), parts, _box_ports(groups, hw, hh, edge_y), equipment=True)


def snap12(v: float) -> float:
    return math.ceil(v / 12.0) * 12.0


def split_tag(tag: str) -> tuple[str, str]:
    """'PDT-1101' -> ('PDT', '1101'); a tag without a dash keeps everything in the first part."""
    if '-' in tag:
        head, tail = tag.split('-', 1)
        return head, tail
    return tag, ''


def _bubble(tag: str, kind: str, ports: tuple[str, ...], sw: float, port_sides: dict[str, str] | None) -> Symbol:
    r = BUBBLE_R
    a = _attrs(tag, kind)
    parts: list = [Circle(0, 0, r, p0.ROLE_SYMBOL, a, sw)]
    letters, number = split_tag(tag)
    own = ((p0.ATTR_OWNER, tag),)
    parts.append(Text(0, -2.0, letters, 8.0, p0.ROLE_TAG_PART, own, 'middle'))
    if number:
        parts.append(Text(0, 9.0, number, 8.0, p0.ROLE_TAG_PART, own, 'middle'))
    sides = dict(port_sides or {})
    pts: dict[str, Port] = {}
    for name in ports:
        low = name.lower()
        if low in ('hi', 'lo'):
            x = -12.0 if low == 'hi' else 12.0
            pts[name] = Port(x, math.sqrt(r * r - x * x), 'S')
            continue
        side = sides.get(name)
        if side is None:
            side = 'E' if low in ('signal', 'outlet', 'out') else 'S'
        pts[name] = {'N': Port(0.0, -r, 'N'), 'S': Port(0.0, r, 'S'),
                     'E': Port(r, 0.0, 'E'), 'W': Port(-r, 0.0, 'W')}[side]
    return Symbol(kind, (-r, -r, r, r), parts, pts, bubble=True)
