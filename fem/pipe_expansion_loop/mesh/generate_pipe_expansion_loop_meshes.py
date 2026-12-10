#!/usr/bin/env python3
"""
Meshes consumed from ``examples/pipe_expansion_loop.kenforma``.

Reads the example's inch parameters (``pipe_size(2, 40)``,
``BEND_R``, ``STUB``, ``OUT``, ``CROSS``, ``MID_R``, ``WALL``)
and ``rename_face`` aliases, then writes two coarse conformal
meshes of that in-plane rectangular expansion loop
(inlet stub → 4 × 90° LR elbows → outlet stub):

* Path A — mid-surface QUAD4 shell
  (``pipe_expansion_loop_shell.msh``)
* Path B — annular HEX8 wall
  (``pipe_expansion_loop_solid.msh``)

Same centreline and (s, phi) grid. Sidesets are
the CAD aliases. Gmsh 2.2 ASCII; MOOSE FileMesh already
reads it. Stdlib only — not a mesher product.

    python fem/pipe_expansion_loop/mesh/generate_pipe_expansion_loop_meshes.py
"""

from __future__ import annotations

import math
import re
from pathlib import Path


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
EXAMPLE = REPO / 'examples' / 'pipe_expansion_loop.kenforma'
SHELL_MSH = HERE / 'pipe_expansion_loop_shell.msh'
SOLID_MSH = HERE / 'pipe_expansion_loop_solid.msh'

INCH = 0.0254
N_S = 32
N_PHI = 12
N_RAD = 2

# NPS 2 Sch 40 — the only size this mesh consumes.
NPS2_SCH40_OD_IN = 2.375
NPS2_SCH40_WALL_IN = 0.154

STEEL_PHYS = 1
SHELL_SIDESET_PHYS = {
    'anchor_inlet': 2,
    'anchor_outlet': 3,
}
SOLID_SIDESET_PHYS = {
    'anchor_inlet': 2,
    'anchor_outlet': 3,
    'inner_bore': 4,
    'outer_od': 5,
}

EXPECTED_ALIASES = {
    'Loop.bottom': 'anchor_inlet',
    'Loop.top': 'anchor_outlet',
    'Bore.lateral': 'inner_bore',
    'Loop.lateral': 'outer_od',
}

REQUIRED_PATH_NAMES = (
    'inlet_stub', 'outlet_stub',
    'outbound_leg', 'cross_leg', 'return_leg',
    'elbow_1', 'elbow_2', 'elbow_3', 'elbow_4',
)

_PIPE = re.compile(r'PIPE\s*=\s*pipe_size\(\s*([0-9.]+)\s*,\s*([0-9]+)\s*\)')
_BEND = re.compile(
    r'BEND_R\s*=\s*([0-9.]+)\s*\*\s*PIPE\.nominal\s*\*\s*inch'
)
_STUB = re.compile(r'^STUB\s*=\s*([0-9.]+)\s*\*\s*inch', re.M)
_OUT = re.compile(r'^OUT\s*=\s*([0-9.]+)\s*\*\s*inch', re.M)
_CROSS = re.compile(r'^CROSS\s*=\s*([0-9.]+)\s*\*\s*inch', re.M)
_RENAME = re.compile(
    r"rename_face\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,?\s*\)"
)


def load_example_geometry(path: Path = EXAMPLE) -> dict:
    """SI metres and CAD aliases from the Kenforma example."""
    text = path.read_text(encoding='utf-8')
    pipe = _PIPE.search(text)
    bend = _BEND.search(text)
    stub = _STUB.search(text)
    out = _OUT.search(text)
    cross = _CROSS.search(text)
    if pipe is None:
        raise ValueError(f'{path} has no pipe_size() assignment')
    nps, schedule = float(pipe.group(1)), int(pipe.group(2))
    if (nps, schedule) != (2.0, 40):
        raise ValueError(
            f'{path} is not the NPS 2 Sch 40 loop this mesh consumes '
            f'(got pipe_size({nps:g}, {schedule}))'
        )
    if bend is None:
        raise ValueError(f'{path} has no BEND_R = factor * PIPE.nominal * inch')
    if stub is None or out is None or cross is None:
        raise ValueError(
            f'{path} is not a rectangular loop: need STUB, OUT, CROSS'
        )
    missing = [name for name in REQUIRED_PATH_NAMES if name not in text]
    if missing:
        raise ValueError(
            f'{path} is missing rectangular-loop path names: {missing}'
        )
    if 'SWEEP  = 180.0 * degree' in text:
        raise ValueError(
            f'{path} still teaches a 180° U-bend; this mesh consumes '
            f'the rectangular multi-elbow loop'
        )
    bend_factor = float(bend.group(1))
    if 'MID_R' not in text or '(OD + ID) / 2' not in text:
        raise ValueError(f'{path} is missing MID_R = (OD + ID) / 2')
    if 'WALL' not in text:
        raise ValueError(f'{path} is missing WALL')

    aliases = {
        ident: alias
        for ident, alias in _RENAME.findall(re.sub(r'\s+', ' ', text))
    }
    if aliases != EXPECTED_ALIASES:
        raise ValueError(f'{path} face aliases drifted: {aliases}')

    od = NPS2_SCH40_OD_IN * INCH
    wall = NPS2_SCH40_WALL_IN * INCH
    inner = od - 2.0 * wall
    mid_diam = (od + inner) / 2.0
    bend_r = bend_factor * nps * INCH
    stub_m = float(stub.group(1)) * INCH
    out_m = float(out.group(1)) * INCH
    cross_m = float(cross.group(1)) * INCH
    return {
        'od': od,
        'id': inner,
        'wall': wall,
        'mid_diam': mid_diam,
        'mid_r': mid_diam / 2.0,
        'bend_r': bend_r,
        'stub': stub_m,
        'out': out_m,
        'cross': cross_m,
        'r_inner': inner / 2.0,
        'r_outer': od / 2.0,
        'aliases': aliases,
        'source': path,
        'path': LoopPath(stub_m, out_m, cross_m, bend_r),
    }


class LoopPath:
    """Planar rectangular expansion-loop centreline in SI metres.

    inlet_stub → elbow_1 → outbound_leg → elbow_2 → cross_leg
    → elbow_3 → return_leg → elbow_4 → outlet_stub.
    Both anchors sit on y = 0 and leave in +X.
    """

    def __init__(self, stub: float, out: float, cross: float, bend_r: float):
        self.stub = stub
        self.out = out
        self.cross = cross
        self.r = bend_r
        elbow = 0.5 * math.pi * bend_r
        self.lengths = (
            stub, elbow, out, elbow, cross, elbow, out, elbow, stub,
        )
        starts = []
        acc = 0.0
        for length in self.lengths:
            starts.append(acc)
            acc += length
        self.starts = tuple(starts)
        self.length = acc

    def frame(self, s: float) -> tuple[
        tuple[float, float, float],
        tuple[float, float, float],
        tuple[float, float, float],
    ]:
        """Origin, unit tangent, left normal at arc length ``s``."""
        s = min(max(float(s), 0.0), self.length)
        i = len(self.lengths) - 1
        for idx, start in enumerate(self.starts):
            if s <= start + self.lengths[idx] + 1e-15:
                i = idx
                break
        local = s - self.starts[i]
        length = self.lengths[i]
        u = 0.0 if length == 0.0 else min(max(local / length, 0.0), 1.0)
        ox, oy, tx, ty = self._segment_xy(i, u)
        nx, ny = -ty, tx
        return (ox, oy, 0.0), (tx, ty, 0.0), (nx, ny, 0.0)

    def _segment_xy(self, i: int, u: float) -> tuple[float, float, float, float]:
        r = self.r
        stub, out, cross = self.stub, self.out, self.cross
        if i == 0:
            return (-stub + u * stub, 0.0, 1.0, 0.0)
        if i == 1:
            a = -0.5 * math.pi + u * 0.5 * math.pi
            return (r * math.cos(a), r + r * math.sin(a),
                    -math.sin(a), math.cos(a))
        if i == 2:
            return (r, r + u * out, 0.0, 1.0)
        if i == 3:
            a = math.pi - u * 0.5 * math.pi
            return (2.0 * r + r * math.cos(a), r + out + r * math.sin(a),
                    math.sin(a), -math.cos(a))
        if i == 4:
            return (2.0 * r + u * cross, 2.0 * r + out, 1.0, 0.0)
        if i == 5:
            a = 0.5 * math.pi - u * 0.5 * math.pi
            return (2.0 * r + cross + r * math.cos(a),
                    r + out + r * math.sin(a),
                    math.sin(a), -math.cos(a))
        if i == 6:
            return (3.0 * r + cross, r + out - u * out, 0.0, -1.0)
        if i == 7:
            a = math.pi + u * 0.5 * math.pi
            return (4.0 * r + cross + r * math.cos(a),
                    r + r * math.sin(a),
                    -math.sin(a), math.cos(a))
        return (4.0 * r + cross + u * stub, 0.0, 1.0, 0.0)

    def tube_point(
        self, s: float, phi: float, tube_r: float
    ) -> tuple[float, float, float]:
        origin, _tangent, normal = self.frame(s)
        return (
            origin[0] + tube_r * normal[0] * math.cos(phi),
            origin[1] + tube_r * normal[1] * math.cos(phi),
            origin[2] + tube_r * math.sin(phi),
        )

    def distance(self, x: float, y: float, z: float) -> float:
        """Exact distance from a point to the piecewise XY centreline."""
        r = self.r
        stub, out, cross = self.stub, self.out, self.cross
        return min(
            _dist_point_segment(x, y, z, -stub, 0.0, 0.0, 0.0),
            _dist_point_arc(x, y, z, 0.0, r, r, -0.5 * math.pi, 0.5 * math.pi),
            _dist_point_segment(x, y, z, r, r, r, r + out),
            _dist_point_arc(x, y, z, 2.0 * r, r + out, r, math.pi, -0.5 * math.pi),
            _dist_point_segment(x, y, z, 2.0 * r, 2.0 * r + out,
                                2.0 * r + cross, 2.0 * r + out),
            _dist_point_arc(
                x, y, z, 2.0 * r + cross, r + out, r,
                0.5 * math.pi, -0.5 * math.pi,
            ),
            _dist_point_segment(
                x, y, z, 3.0 * r + cross, r + out, 3.0 * r + cross, r,
            ),
            _dist_point_arc(
                x, y, z, 4.0 * r + cross, r, r, math.pi, 0.5 * math.pi,
            ),
            _dist_point_segment(
                x, y, z, 4.0 * r + cross, 0.0, 4.0 * r + cross + stub, 0.0,
            ),
        )


def _wrap_pi(angle: float) -> float:
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle <= -math.pi:
        angle += 2.0 * math.pi
    return angle


def _dist_point_segment(
    px: float, py: float, pz: float,
    ax: float, ay: float, bx: float, by: float,
) -> float:
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 == 0.0:
        return math.hypot(math.hypot(px - ax, py - ay), pz)
    t = ((px - ax) * dx + (py - ay) * dy) / length2
    t = min(max(t, 0.0), 1.0)
    return math.hypot(math.hypot(px - (ax + t * dx), py - (ay + t * dy)), pz)


def _dist_point_arc(
    px: float, py: float, pz: float,
    cx: float, cy: float, radius: float,
    start: float, sweep: float,
) -> float:
    angle = math.atan2(py - cy, px - cx)
    delta = _wrap_pi(angle - start)
    if sweep >= 0.0:
        clamped = min(max(delta, 0.0), sweep)
    else:
        clamped = max(min(delta, 0.0), sweep)
    a = start + clamped
    return math.hypot(
        math.hypot(px - (cx + radius * math.cos(a)),
                   py - (cy + radius * math.sin(a))),
        pz,
    )


def tube_radius(x: float, y: float, z: float, path: LoopPath) -> float:
    """Distance from a point to the rectangular-loop centreline."""
    return path.distance(x, y, z)


def _tet_signed_volume(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
    d: tuple[float, float, float],
) -> float:
    ax, ay, az = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    bx, by, bz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    cx, cy, cz = d[0] - a[0], d[1] - a[1], d[2] - a[2]
    return (
        ax * (by * cz - bz * cy)
        + ay * (bz * cx - bx * cz)
        + az * (bx * cy - by * cx)
    ) / 6.0


def _hex_signed_volume(pts: list[tuple[float, float, float]]) -> float:
    tets = (
        (0, 1, 3, 4),
        (1, 2, 3, 6),
        (1, 4, 5, 6),
        (3, 4, 6, 7),
        (1, 3, 4, 6),
    )
    return sum(_tet_signed_volume(pts[i], pts[j], pts[k], pts[l]) for i, j, k, l in tets)


def _linspace(a: float, b: float, n: int) -> list[float]:
    if n < 1:
        raise ValueError('need at least one interval')
    return [a + (b - a) * i / n for i in range(n + 1)]


class NodeMesh:
    def __init__(self) -> None:
        self._ids: dict[tuple[float, float, float], int] = {}
        self._xyz: dict[int, tuple[float, float, float]] = {}

    def node(self, x: float, y: float, z: float) -> int:
        key = (round(x, 12), round(y, 12), round(z, 12))
        existing = self._ids.get(key)
        if existing is not None:
            return existing
        nid = len(self._ids) + 1
        self._ids[key] = nid
        self._xyz[nid] = (x, y, z)
        return nid


class ShellMesh(NodeMesh):
    def __init__(self) -> None:
        super().__init__()
        self.quads: list[tuple[int, int, int, int]] = []
        self.sidesets: dict[str, list[tuple[int, int]]] = {
            name: [] for name in SHELL_SIDESET_PHYS
        }

    def add_quad(self, nids: tuple[int, int, int, int]) -> None:
        self.quads.append(nids)

    def add_line(self, name: str, nids: tuple[int, int]) -> None:
        self.sidesets[name].append(nids)


class SolidMesh(NodeMesh):
    def __init__(self) -> None:
        super().__init__()
        self.hexes: list[tuple[int, ...]] = []
        self.sidesets: dict[str, list[tuple[int, int, int, int]]] = {
            name: [] for name in SOLID_SIDESET_PHYS
        }

    def add_hex(self, nids: tuple[int, ...]) -> None:
        pts = [self._xyz[n] for n in nids]
        volume = _hex_signed_volume(pts)
        if volume <= 0.0:
            nids = (nids[0], nids[3], nids[2], nids[1], nids[4], nids[7], nids[6], nids[5])
            pts = [self._xyz[n] for n in nids]
            volume = _hex_signed_volume(pts)
        if volume <= 0.0:
            raise RuntimeError(f'non-positive hex volume {volume} for nodes {nids}')
        self.hexes.append(nids)

    def add_quad(self, name: str, nids: tuple[int, int, int, int]) -> None:
        self.sidesets[name].append(nids)


def _s_phi_grid(path: LoopPath) -> tuple[list[float], list[float]]:
    ss = _linspace(0.0, path.length, N_S)
    phis = _linspace(0.0, 2.0 * math.pi, N_PHI)
    return ss, phis


def build_shell_mesh(path: Path = EXAMPLE) -> ShellMesh:
    geom = load_example_geometry(path)
    mesh = ShellMesh()
    loop = geom['path']
    ss, phis = _s_phi_grid(loop)
    mid_r = geom['mid_r']
    for i in range(N_S):
        for j in range(N_PHI):
            p00 = loop.tube_point(ss[i], phis[j], mid_r)
            p10 = loop.tube_point(ss[i + 1], phis[j], mid_r)
            p11 = loop.tube_point(ss[i + 1], phis[j + 1], mid_r)
            p01 = loop.tube_point(ss[i], phis[j + 1], mid_r)
            n00, n10, n11, n01 = (
                mesh.node(*p00),
                mesh.node(*p10),
                mesh.node(*p11),
                mesh.node(*p01),
            )
            # Winding (s, φ): ADDistributedLoadShell uses n0×(n1,n2) so
            # the normal is +r_tube. Positive pressure is internal.
            mesh.add_quad((n00, n10, n11, n01))
            if i == 0:
                mesh.add_line('anchor_inlet', (n00, n01))
            if i + 1 == N_S:
                mesh.add_line('anchor_outlet', (n10, n11))
    return mesh


def build_solid_mesh(path: Path = EXAMPLE) -> SolidMesh:
    geom = load_example_geometry(path)
    mesh = SolidMesh()
    loop = geom['path']
    ss, phis = _s_phi_grid(loop)
    rs = _linspace(geom['r_inner'], geom['r_outer'], N_RAD)
    for k in range(N_RAD):
        for i in range(N_S):
            for j in range(N_PHI):
                corners = [
                    loop.tube_point(ss[i], phis[j], rs[k]),
                    loop.tube_point(ss[i + 1], phis[j], rs[k]),
                    loop.tube_point(ss[i + 1], phis[j + 1], rs[k]),
                    loop.tube_point(ss[i], phis[j + 1], rs[k]),
                    loop.tube_point(ss[i], phis[j], rs[k + 1]),
                    loop.tube_point(ss[i + 1], phis[j], rs[k + 1]),
                    loop.tube_point(ss[i + 1], phis[j + 1], rs[k + 1]),
                    loop.tube_point(ss[i], phis[j + 1], rs[k + 1]),
                ]
                nids = tuple(mesh.node(*p) for p in corners)
                mesh.add_hex(nids)
                if k == 0:
                    mesh.add_quad(
                        'inner_bore',
                        tuple(mesh.node(*p) for p in corners[:4]),
                    )
                if k + 1 == N_RAD:
                    mesh.add_quad(
                        'outer_od',
                        tuple(mesh.node(*p) for p in corners[4:]),
                    )
                if i == 0:
                    mesh.add_quad(
                        'anchor_inlet',
                        tuple(
                            mesh.node(*p)
                            for p in (corners[0], corners[3], corners[7], corners[4])
                        ),
                    )
                if i + 1 == N_S:
                    mesh.add_quad(
                        'anchor_outlet',
                        tuple(
                            mesh.node(*p)
                            for p in (corners[1], corners[2], corners[6], corners[5])
                        ),
                    )
    return mesh


def _write_nodes(mesh: NodeMesh) -> tuple[list[tuple[int, tuple[float, float, float]]], list[str]]:
    nodes = sorted(mesh._xyz.items())
    lines = ['$Nodes', str(len(nodes))]
    for nid, (x, y, z) in nodes:
        lines.append(f'{nid} {x:.16e} {y:.16e} {z:.16e}')
    lines.append('$EndNodes')
    return nodes, lines


def write_shell_msh(mesh: ShellMesh, path: Path) -> None:
    named = [(name, segs) for name, segs in mesh.sidesets.items() if segs]
    n_elem = len(mesh.quads) + sum(len(s) for _, s in named)
    lines = [
        '$MeshFormat',
        '2.2 0 8',
        '$EndMeshFormat',
        '$PhysicalNames',
        str(1 + len(named)),
        f'2 {STEEL_PHYS} "steel"',
    ]
    for name, _segs in named:
        lines.append(f'1 {SHELL_SIDESET_PHYS[name]} "{name}"')
    lines.append('$EndPhysicalNames')
    _nodes, node_lines = _write_nodes(mesh)
    lines.extend(node_lines)
    lines.extend(['$Elements', str(n_elem)])
    eid = 1
    for quad in mesh.quads:
        conn = ' '.join(str(n) for n in quad)
        lines.append(f'{eid} 3 2 {STEEL_PHYS} {STEEL_PHYS} {conn}')
        eid += 1
    for name, segs in named:
        pid = SHELL_SIDESET_PHYS[name]
        for seg in segs:
            conn = ' '.join(str(n) for n in seg)
            lines.append(f'{eid} 1 2 {pid} {pid} {conn}')
            eid += 1
    lines.append('$EndElements')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def write_solid_msh(mesh: SolidMesh, path: Path) -> None:
    named = [(name, quads) for name, quads in mesh.sidesets.items() if quads]
    n_elem = len(mesh.hexes) + sum(len(q) for _, q in named)
    lines = [
        '$MeshFormat',
        '2.2 0 8',
        '$EndMeshFormat',
        '$PhysicalNames',
        str(1 + len(named)),
        f'3 {STEEL_PHYS} "steel"',
    ]
    for name, _quads in named:
        lines.append(f'2 {SOLID_SIDESET_PHYS[name]} "{name}"')
    lines.append('$EndPhysicalNames')
    _nodes, node_lines = _write_nodes(mesh)
    lines.extend(node_lines)
    lines.extend(['$Elements', str(n_elem)])
    eid = 1
    for hex_nodes in mesh.hexes:
        conn = ' '.join(str(n) for n in hex_nodes)
        lines.append(f'{eid} 5 2 {STEEL_PHYS} {STEEL_PHYS} {conn}')
        eid += 1
    for name, quads in named:
        pid = SOLID_SIDESET_PHYS[name]
        for quad in quads:
            conn = ' '.join(str(n) for n in quad)
            lines.append(f'{eid} 3 2 {pid} {pid} {conn}')
            eid += 1
    lines.append('$EndElements')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def parse_msh(path: Path) -> dict:
    text = path.read_text(encoding='utf-8')
    if not text.startswith('$MeshFormat'):
        raise ValueError(f'{path} is not a Gmsh 2.2 ASCII mesh')
    names: dict[int, str] = {}
    dims: dict[int, int] = {}
    n_nodes = 0
    n_hex = 0
    n_quad = 0
    n_line = 0
    sides: dict[str, int] = {}
    blocks: dict[str, int] = {}
    section = None
    max_dim = 0
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('$') and not line.startswith('$End'):
            section = line[1:]
            continue
        if line.startswith('$End'):
            section = None
            continue
        if section == 'MeshFormat':
            if not line.startswith('2.2'):
                raise ValueError(f'expected Gmsh 2.2, got {line!r}')
        elif section == 'PhysicalNames':
            parts = line.split()
            if len(parts) >= 3 and parts[0] in {'1', '2', '3'}:
                dim = int(parts[0])
                tag = int(parts[1])
                names[tag] = parts[2].strip('"')
                dims[tag] = dim
                max_dim = max(max_dim, dim)
        elif section == 'Nodes':
            if n_nodes == 0 and line.isdigit():
                n_nodes = int(line)
        elif section == 'Elements':
            parts = line.split()
            if len(parts) < 4 or not parts[0].isdigit():
                continue
            etype = int(parts[1])
            ntags = int(parts[2])
            phys = int(parts[3]) if ntags >= 1 else 0
            label = names.get(phys, str(phys))
            if etype == 5:
                n_hex += 1
                blocks[label] = blocks.get(label, 0) + 1
            elif etype == 3:
                n_quad += 1
                if dims.get(phys, 2) == max_dim:
                    blocks[label] = blocks.get(label, 0) + 1
                else:
                    sides[label] = sides.get(label, 0) + 1
            elif etype == 1:
                n_line += 1
                sides[label] = sides.get(label, 0) + 1
    return {
        'n_nodes': n_nodes,
        'n_hex': n_hex,
        'n_quad': n_quad,
        'n_line': n_line,
        'sidesets': sides,
        'blocks': blocks,
        'physical_names': set(names.values()),
    }


def main() -> None:
    shell = build_shell_mesh()
    solid = build_solid_mesh()
    write_shell_msh(shell, SHELL_MSH)
    write_solid_msh(solid, SOLID_MSH)
    shell_stats = parse_msh(SHELL_MSH)
    solid_stats = parse_msh(SOLID_MSH)
    print(
        f'wrote {SHELL_MSH.name} from {EXAMPLE.name}  '
        f'nodes={shell_stats["n_nodes"]}  quad={shell_stats["n_quad"]}  '
        f'sidesets={shell_stats["sidesets"]}'
    )
    print(
        f'wrote {SOLID_MSH.name} from {EXAMPLE.name}  '
        f'nodes={solid_stats["n_nodes"]}  hex={solid_stats["n_hex"]}  '
        f'sidesets={solid_stats["sidesets"]}'
    )


if __name__ == '__main__':
    main()
