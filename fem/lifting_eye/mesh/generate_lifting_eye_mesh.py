#!/usr/bin/env python3
"""
Hex mesh consumed from ``examples/lifting_eye.kenforma``.

Reads the example's millimetre parameters and ``rename_face``
aliases, builds a coarse conformal hex of the *envelope* of
that bolted pad eye — the plate as one block of height
``FLANGE_T + PLATFORM_T`` (``PLATFORM_T`` is 0; there is
no raised pad), the lug as a rectangle of
``LUG_W`` × ``LUG_T`` × ``LUG_H``, plus the 2×2 bolt holes
and the hoist bore — and stamps sidesets with the CAD
aliases (``mount_face``, ``bolt_1``..``bolt_4``,
``hoist_bore``). Crown and root quarter-rounds stay on
the CAD solid; this file is not
a mesher product.
Gmsh 2.2 ASCII; MOOSE FileMesh already reads it. Stdlib only.

    python fem/lifting_eye/mesh/generate_lifting_eye_mesh.py
"""

from __future__ import annotations

import math
import re
from pathlib import Path


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
EXAMPLE = REPO / 'examples' / 'lifting_eye.kenforma'
DEFAULT_MSH = HERE / 'lifting_eye.msh'

N_ARC = 4
N_RAD = 2
N_PAD_Z = 2
N_EYE_Y = 2
N_SIDE = 2
N_TOP = 2
N_BOT = 2

STEEL_PHYS = 1
SIDESET_PHYS = {
    'mount_face': 2,
    'hoist_bore': 3,
    'bolt_1': 4,
    'bolt_2': 5,
    'bolt_3': 6,
    'bolt_4': 7,
}

_MM = re.compile(
    r'^([A-Z][A-Z0-9_]*)\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*\*\s*mm\s*$'
)
_INT = re.compile(r'^([A-Z][A-Z0-9_]*)\s*=\s*([0-9]+)\s*(?:#.*)?$')
_RENAME = re.compile(
    r"rename_face\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,?\s*\)"
)


def load_example_geometry(path: Path = EXAMPLE) -> dict:
    """SI metres and CAD aliases from the Kenforma example."""
    text = path.read_text(encoding='utf-8')
    mm: dict[str, float] = {}
    ints: dict[str, int] = {}
    for raw in text.splitlines():
        line = raw.split('#', 1)[0].strip()
        match = _MM.match(line)
        if match:
            mm[match.group(1)] = float(match.group(2)) * 0.001
            continue
        match = _INT.match(line)
        if match:
            ints[match.group(1)] = int(match.group(2))
    required = (
        'FLANGE_W', 'FLANGE_D', 'FLANGE_T', 'PLATFORM_T',
        'HOLE_DIA', 'HOLE_INSET',
        'LUG_W', 'LUG_H', 'LUG_T', 'BORE_DIA', 'BORE_LIFT',
    )
    missing = [k for k in required if k not in mm]
    if missing:
        raise ValueError(f'{path} missing {missing}')
    if ints.get('N_HOLES') != 2:
        raise ValueError(f'{path} is not the 2×2 bolt pattern this mesh consumes')

    aliases = {
        ident: alias
        for ident, alias in _RENAME.findall(re.sub(r'\s+', ' ', text))
    }
    expected = {
        'Flange.bottom': 'mount_face',
        'Bolt1.wall': 'bolt_1',
        'Bolt2.wall': 'bolt_2',
        'Bolt3.wall': 'bolt_3',
        'Bolt4.wall': 'bolt_4',
        'HoistBore.wall': 'hoist_bore',
    }
    if aliases != expected:
        raise ValueError(f'{path} face aliases drifted: {aliases}')

    flange_w = mm['FLANGE_W']
    flange_d = mm['FLANGE_D']
    pad_t = mm['FLANGE_T'] + mm['PLATFORM_T']
    lug_w = mm['LUG_W']
    lug_h = mm['LUG_H']
    lug_t = mm['LUG_T']
    spacing_x = flange_w - 2.0 * mm['HOLE_INSET']
    spacing_y = flange_d - 2.0 * mm['HOLE_INSET']
    inset = mm['HOLE_INSET']
    bolts = (
        (inset, inset, aliases['Bolt1.wall']),
        (inset + spacing_x, inset, aliases['Bolt2.wall']),
        (inset, inset + spacing_y, aliases['Bolt3.wall']),
        (inset + spacing_x, inset + spacing_y, aliases['Bolt4.wall']),
    )
    return {
        'pad_w': flange_w,
        'pad_d': flange_d,
        'pad_t': pad_t,
        'hole_r': mm['HOLE_DIA'] / 2.0,
        'eye_w': lug_w,
        'eye_h': lug_h,
        'eye_t': lug_t,
        'bore_r': mm['BORE_DIA'] / 2.0,
        'bore_lift': mm['BORE_LIFT'],
        'eye_x0': (flange_w - lug_w) / 2.0,
        'eye_x1': (flange_w + lug_w) / 2.0,
        'eye_y0': (flange_d - lug_t) / 2.0,
        'eye_y1': (flange_d + lug_t) / 2.0,
        'bore_x': flange_w / 2.0,
        'bore_z': pad_t + mm['BORE_LIFT'],
        'bolts': bolts,
        'aliases': aliases,
        'source': path,
    }


def _lerp_angle(a0: float, a1: float, t: float) -> float:
    delta = a1 - a0
    while delta > math.pi:
        delta -= 2.0 * math.pi
    while delta < -math.pi:
        delta += 2.0 * math.pi
    return a0 + t * delta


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


class HexMesh:
    def __init__(self) -> None:
        self._ids: dict[tuple[float, float, float], int] = {}
        self._xyz: dict[int, tuple[float, float, float]] = {}
        self.hexes: list[tuple[int, ...]] = []
        self.sidesets: dict[str, list[tuple[int, int, int, int]]] = {
            name: [] for name in SIDESET_PHYS
        }

    def node(self, x: float, y: float, z: float) -> int:
        key = (round(x, 12), round(y, 12), round(z, 12))
        existing = self._ids.get(key)
        if existing is not None:
            return existing
        nid = len(self._ids) + 1
        self._ids[key] = nid
        self._xyz[nid] = (x, y, z)
        return nid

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


def _add_hex_from_quad(
    mesh: HexMesh,
    quad: list[tuple[float, float, float]],
    loft: tuple[float, float, float],
    *,
    bottom: str | None = None,
    side: str | None = None,
    side_edge: tuple[int, int] | None = None,
) -> None:
    """Loft a 4-node quad along ``loft`` to a hex."""
    top = [(p[0] + loft[0], p[1] + loft[1], p[2] + loft[2]) for p in quad]
    nids = tuple(mesh.node(*p) for p in quad + top)
    mesh.add_hex(nids)
    if bottom:
        mesh.add_quad(bottom, nids[:4])
    if side and side_edge is not None:
        a, b = side_edge
        mesh.add_quad(side, (nids[a], nids[b], nids[b + 4], nids[a + 4]))


def _ogrid_corners(
    center: tuple[float, float],
    radius: float,
    outer0: tuple[float, float],
    outer1: tuple[float, float],
    i: int,
    j: int,
) -> list[tuple[float, float]]:
    cx, cy = center
    theta0 = math.atan2(outer0[1] - cy, outer0[0] - cx)
    theta1 = math.atan2(outer1[1] - cy, outer1[0] - cx)
    pts = []
    for t, s in (
        (i / N_ARC, j / N_RAD),
        (i / N_ARC, (j + 1) / N_RAD),
        ((i + 1) / N_ARC, (j + 1) / N_RAD),
        ((i + 1) / N_ARC, j / N_RAD),
    ):
        ox = (1.0 - t) * outer0[0] + t * outer1[0]
        oy = (1.0 - t) * outer0[1] + t * outer1[1]
        theta = _lerp_angle(theta0, theta1, t)
        ix = cx + radius * math.cos(theta)
        iy = cy + radius * math.sin(theta)
        pts.append(((1.0 - s) * ix + s * ox, (1.0 - s) * iy + s * oy))
    return pts


def _add_ogrid_prism_z(
    mesh: HexMesh,
    cx: float,
    cy: float,
    radius: float,
    half: float,
    z0: float,
    z1: float,
    *,
    inner: str,
    mount: bool,
) -> None:
    zs = _linspace(z0, z1, N_PAD_Z)
    ne, se = (cx + half, cy + half), (cx + half, cy - half)
    sw, nw = (cx - half, cy - half), (cx - half, cy + half)
    for outer0, outer1 in ((nw, ne), (ne, se), (se, sw), (sw, nw)):
        for i in range(N_ARC):
            for j in range(N_RAD):
                xy = _ogrid_corners((cx, cy), radius, outer0, outer1, i, j)
                for k in range(N_PAD_Z):
                    dz = zs[k + 1] - zs[k]
                    quad = [(x, y, zs[k]) for x, y in xy]
                    _add_hex_from_quad(
                        mesh,
                        quad,
                        (0.0, 0.0, dz),
                        bottom='mount_face' if mount and k == 0 else None,
                        side=inner if j == 0 else None,
                        side_edge=(0, 3) if j == 0 else None,
                    )


def _add_ogrid_prism_y(
    mesh: HexMesh,
    cx: float,
    cz: float,
    radius: float,
    half: float,
    y0: float,
    y1: float,
    *,
    inner: str,
) -> None:
    ys = _linspace(y0, y1, N_EYE_Y)
    ne, se = (cx + half, cz + half), (cx + half, cz - half)
    sw, nw = (cx - half, cz - half), (cx - half, cz + half)
    for outer0, outer1 in ((nw, ne), (ne, se), (se, sw), (sw, nw)):
        for i in range(N_ARC):
            for j in range(N_RAD):
                xz = _ogrid_corners((cx, cz), radius, outer0, outer1, i, j)
                for k in range(N_EYE_Y):
                    dy = ys[k + 1] - ys[k]
                    quad = [(x, ys[k], z) for x, z in xz]
                    _add_hex_from_quad(
                        mesh,
                        quad,
                        (0.0, dy, 0.0),
                        side=inner if j == 0 else None,
                        side_edge=(0, 3) if j == 0 else None,
                    )


def _add_structured_xyz(
    mesh: HexMesh,
    xs: list[float],
    ys: list[float],
    zs: list[float],
    *,
    mount: bool = False,
) -> None:
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            for k in range(len(zs) - 1):
                quad = [
                    (xs[i], ys[j], zs[k]),
                    (xs[i + 1], ys[j], zs[k]),
                    (xs[i + 1], ys[j + 1], zs[k]),
                    (xs[i], ys[j + 1], zs[k]),
                ]
                _add_hex_from_quad(
                    mesh,
                    quad,
                    (0.0, 0.0, zs[k + 1] - zs[k]),
                    bottom='mount_face' if mount and k == 0 else None,
                )


def _add_structured_xzy(
    mesh: HexMesh,
    xs: list[float],
    zs: list[float],
    ys: list[float],
) -> None:
    for i in range(len(xs) - 1):
        for j in range(len(zs) - 1):
            for k in range(len(ys) - 1):
                quad = [
                    (xs[i], ys[k], zs[j]),
                    (xs[i + 1], ys[k], zs[j]),
                    (xs[i + 1], ys[k], zs[j + 1]),
                    (xs[i], ys[k], zs[j + 1]),
                ]
                _add_hex_from_quad(
                    mesh,
                    quad,
                    (0.0, ys[k + 1] - ys[k], 0.0),
                )


def _bolt_half(geom: dict) -> float:
    # Inset 10 mm, hole r 4.5 mm → 5.5 mm to the flange edge. 8 mm
    # square stays inside the flange and clear of the neighbouring hole.
    inset = geom['bolts'][0][0]
    return min(inset - 0.001, 0.008)


def _bore_half(geom: dict) -> float:
    # Lug half-width 24 mm, bore r 10 mm. 14 mm square leaves a
    # frame and stays below the lug top / above the stepped-base top.
    half_w = geom['eye_w'] / 2.0
    below = geom['bore_lift']
    above = geom['eye_h'] - geom['bore_lift']
    return min(half_w - 0.002, below - 0.002, above - 0.002, 0.014)


def build_mesh(path: Path = EXAMPLE) -> HexMesh:
    geom = load_example_geometry(path)
    mesh = HexMesh()
    bh = _bolt_half(geom)
    eh = _bore_half(geom)
    zs_pad = _linspace(0.0, geom['pad_t'], N_PAD_Z)
    ys_eye = _linspace(geom['eye_y0'], geom['eye_y1'], N_EYE_Y)

    for cx, cy, name in geom['bolts']:
        _add_ogrid_prism_z(
            mesh, cx, cy, geom['hole_r'], bh,
            0.0, geom['pad_t'], inner=name, mount=True,
        )

    x_cuts = sorted({
        0.0,
        geom['bolts'][0][0] - bh,
        geom['bolts'][0][0] + bh,
        geom['eye_x0'],
        geom['eye_x1'],
        geom['bolts'][1][0] - bh,
        geom['bolts'][1][0] + bh,
        geom['pad_w'],
    })
    y_cuts = sorted({
        0.0,
        geom['bolts'][0][1] - bh,
        geom['bolts'][0][1] + bh,
        geom['eye_y0'],
        geom['eye_y1'],
        geom['bolts'][2][1] - bh,
        geom['bolts'][2][1] + bh,
        geom['pad_d'],
    })
    bolt_cells = {
        (
            round(cx - bh, 12), round(cx + bh, 12),
            round(cy - bh, 12), round(cy + bh, 12),
        )
        for cx, cy, _name in geom['bolts']
    }
    for i in range(len(x_cuts) - 1):
        for j in range(len(y_cuts) - 1):
            key = (
                round(x_cuts[i], 12), round(x_cuts[i + 1], 12),
                round(y_cuts[j], 12), round(y_cuts[j + 1], 12),
            )
            if key in bolt_cells:
                continue
            xs = _linspace(x_cuts[i], x_cuts[i + 1], max(1, N_SIDE))
            ys = _linspace(y_cuts[j], y_cuts[j + 1], max(1, N_SIDE))
            _add_structured_xyz(mesh, xs, ys, zs_pad, mount=True)

    _add_ogrid_prism_y(
        mesh, geom['bore_x'], geom['bore_z'], geom['bore_r'], eh,
        geom['eye_y0'], geom['eye_y1'], inner=geom['aliases']['HoistBore.wall'],
    )
    x_og0, x_og1 = geom['bore_x'] - eh, geom['bore_x'] + eh
    z_og0, z_og1 = geom['bore_z'] - eh, geom['bore_z'] + eh
    xs_mid = _linspace(x_og0, x_og1, N_ARC)
    xs_left = _linspace(geom['eye_x0'], x_og0, N_SIDE)
    xs_right = _linspace(x_og1, geom['eye_x1'], N_SIDE)
    zs_top = _linspace(z_og1, geom['pad_t'] + geom['eye_h'], N_TOP)
    zs_bot = _linspace(geom['pad_t'], z_og0, N_BOT)
    zs_og = _linspace(z_og0, z_og1, N_ARC)
    for xs, zs in (
        (xs_mid, zs_top),
        (xs_mid, zs_bot),
        (xs_left, zs_og),
        (xs_right, zs_og),
        (xs_left, zs_top),
        (xs_right, zs_top),
        (xs_left, zs_bot),
        (xs_right, zs_bot),
    ):
        _add_structured_xzy(mesh, xs, zs, ys_eye)
    return mesh


def write_msh(mesh: HexMesh, path: Path) -> None:
    nodes = sorted(mesh._xyz.items())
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
        lines.append(f'2 {SIDESET_PHYS[name]} "{name}"')
    lines.extend(['$EndPhysicalNames', '$Nodes', str(len(nodes))])
    for nid, (x, y, z) in nodes:
        lines.append(f'{nid} {x:.16e} {y:.16e} {z:.16e}')
    lines.extend(['$EndNodes', '$Elements', str(n_elem)])
    eid = 1
    for hex_nodes in mesh.hexes:
        conn = ' '.join(str(n) for n in hex_nodes)
        lines.append(f'{eid} 5 2 {STEEL_PHYS} {STEEL_PHYS} {conn}')
        eid += 1
    for name, quads in named:
        pid = SIDESET_PHYS[name]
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
    n_nodes = 0
    n_hex = 0
    sides: dict[str, int] = {}
    section = None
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
            if len(parts) >= 3 and parts[0] in {'2', '3'}:
                names[int(parts[1])] = parts[2].strip('"')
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
            if etype == 5:
                n_hex += 1
            elif etype == 3:
                label = names.get(phys, str(phys))
                sides[label] = sides.get(label, 0) + 1
    return {
        'n_nodes': n_nodes,
        'n_hex': n_hex,
        'sidesets': sides,
        'physical_names': set(names.values()),
    }


def main() -> None:
    mesh = build_mesh()
    write_msh(mesh, DEFAULT_MSH)
    stats = parse_msh(DEFAULT_MSH)
    print(
        f'wrote {DEFAULT_MSH} from {EXAMPLE.name}  '
        f'nodes={stats["n_nodes"]}  hex={stats["n_hex"]}  '
        f'sidesets={stats["sidesets"]}'
    )


if __name__ == '__main__':
    main()
