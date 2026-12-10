"""3D routing graph for pipe routing (pipe-routing M3, stage 1).

A :class:`RoutingGraph` holds the components a P&ID connects (fixed
equipment and movable items such as valve manifolds) and the lines that
join their ports. It is the input to :func:`kenforma.routing.placement.
place_components` and, later, the 3D router.

Plain Python and numpy only. ``networkx`` is needed only by
:meth:`RoutingGraph.to_networkx` (the ``kenforma[routing]`` extra).

All lengths are millimetres. A component is an axis-aligned box of
``size`` centred on its local origin. Its pose is a world ``position``
plus a ``yaw_deg`` about +Z that must be a multiple of 90, so a placed
box stays axis-aligned.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any, Mapping

from kenforma.pid.errors import MissingExtraError, PidError

ROUTING_CLASSES = ('rigid', 'hose')
_NORMAL_TOL = 1e-9
ROUTING_NETWORKX_HINT = (
    "kenforma.routing requires networkx for RoutingGraph.to_networkx. "
    "Install with: pip install 'kenforma[routing]'"
)


def _vec3(value: Any, what: str) -> tuple[float, float, float]:
    try:
        x, y, z = (float(v) for v in value)
    except (TypeError, ValueError):
        raise PidError(f'{what} must be three numbers (x, y, z) in mm.') from None
    if not all(math.isfinite(v) for v in (x, y, z)):
        raise PidError(f'{what} must be finite numbers.')
    return (x, y, z)


def _yaw(value: Any, what: str) -> int:
    yaw = float(value)
    turns = yaw / 90.0
    if not math.isfinite(yaw) or abs(turns - round(turns)) > 1e-9:
        raise PidError(f'{what} yaw must be a multiple of 90 degrees, not {value!r}.')
    return int(round(turns)) % 4 * 90


def rotate_z(vec: tuple[float, float, float], yaw_deg: int) -> tuple[float, float, float]:
    """``vec`` turned ``yaw_deg`` (a multiple of 90) about +Z, exactly."""
    x, y, z = vec
    quarter = (_yaw(yaw_deg, 'rotate_z') // 90) % 4
    if quarter == 0:
        return (x, y, z)
    if quarter == 1:
        return (-y, x, z)
    if quarter == 2:
        return (-x, -y, z)
    return (y, -x, z)


@dataclass(frozen=True)
class Port:
    """A connection point in the component's local frame."""

    name: str
    position: tuple[float, float, float]
    normal: tuple[float, float, float]
    spec: str = ''


@dataclass(frozen=True)
class Component:
    """A fixed or movable item: a ``size`` box centred on its origin."""

    id: str
    size: tuple[float, float, float]
    ports: tuple[Port, ...] = ()
    fixed: bool = False
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw_deg: int = 0
    margin: float = 0.0

    def port(self, name: str) -> Port:
        for port in self.ports:
            if port.name == name:
                return port
        raise PidError(f"Component '{self.id}' has no port '{name}'.")

    def half_extents(self, yaw_deg: int | None = None) -> tuple[float, float, float]:
        """Half sizes along world X, Y, Z at ``yaw_deg``, margin included."""
        yaw = _yaw(self.yaw_deg if yaw_deg is None else yaw_deg, f"Component '{self.id}'")
        sx, sy, sz = self.size
        if (yaw // 90) % 2:
            sx, sy = sy, sx
        m = self.margin
        return (sx / 2 + m, sy / 2 + m, sz / 2 + m)


@dataclass(frozen=True)
class Line:
    """A pipe or hose from ``src`` (component, port) to ``dst``."""

    id: str
    src: tuple[str, str]
    dst: tuple[str, str]
    pipe_spec: str = ''
    routing_class: str = 'rigid'
    dp_weight: float = 1.0


@dataclass(frozen=True)
class RoutingGraph:
    """Components and the lines between their ports, checked on build."""

    components: Mapping[str, Component] = field(default_factory=dict)
    lines: tuple[Line, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, 'components', dict(self.components))
        object.__setattr__(self, 'lines', tuple(self.lines))
        _check(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> 'RoutingGraph':
        """Build from the JSON shape ``{'components': [...], 'lines': [...]}``."""
        comps: dict[str, Component] = {}
        for raw in data.get('components', ()):
            cid = str(raw.get('id', ''))
            if not cid:
                raise PidError('Every component needs an id.')
            if cid in comps:
                raise PidError(f"Component id '{cid}' is used twice.")
            ports = []
            for p in raw.get('ports', ()):
                ports.append(Port(
                    name=str(p.get('name', '')),
                    position=_vec3(p.get('position', (0, 0, 0)), f"Port '{cid}.{p.get('name', '')}' position"),
                    normal=_vec3(p.get('normal'), f"Port '{cid}.{p.get('name', '')}' normal"),
                    spec=str(p.get('spec', '')),
                ))
            comps[cid] = Component(
                id=cid,
                size=_vec3(raw.get('size'), f"Component '{cid}' size"),
                ports=tuple(ports),
                fixed=bool(raw.get('fixed', False)),
                position=_vec3(raw.get('position', (0, 0, 0)), f"Component '{cid}' position"),
                yaw_deg=_yaw(raw.get('yaw_deg', 0), f"Component '{cid}'"),
                margin=float(raw.get('margin', 0.0)),
            )
        lines = []
        for raw in data.get('lines', ()):
            lines.append(Line(
                id=str(raw.get('id', '')),
                src=_endpoint(raw.get('src'), raw.get('id', '')),
                dst=_endpoint(raw.get('dst'), raw.get('id', '')),
                pipe_spec=str(raw.get('pipe_spec', '')),
                routing_class=str(raw.get('routing_class', 'rigid')),
                dp_weight=float(raw.get('dp_weight', 1.0)),
            ))
        return cls(components=comps, lines=tuple(lines))

    def movable(self) -> list[Component]:
        """Movable components in id order."""
        return [self.components[k] for k in sorted(self.components) if not self.components[k].fixed]

    def port_world(self, component_id: str, port_name: str, *,
                   position=None, yaw_deg=None):
        """World ``(point, normal)`` of a port, at the component's pose or the one given."""
        comp = self.components[component_id]
        port = comp.port(port_name)
        yaw = _yaw(comp.yaw_deg if yaw_deg is None else yaw_deg, f"Component '{component_id}'")
        origin = comp.position if position is None else tuple(float(v) for v in position)
        local = rotate_z(port.position, yaw)
        point = tuple(o + v for o, v in zip(origin, local))
        return point, rotate_z(port.normal, yaw)

    def with_poses(self, poses: Mapping[str, tuple[float, float, float, int]]) -> 'RoutingGraph':
        """A copy with ``{id: (x, y, z, yaw_deg)}`` applied to those components."""
        comps = dict(self.components)
        for cid, (x, y, z, yaw) in poses.items():
            comps[cid] = replace(comps[cid], position=(float(x), float(y), float(z)),
                                 yaw_deg=_yaw(yaw, f"Component '{cid}'"))
        return RoutingGraph(components=comps, lines=self.lines)

    def to_networkx(self):
        """``networkx.MultiDiGraph``: a node per component, an edge per line keyed by line id."""
        try:
            import networkx as nx
        except ImportError as exc:
            raise MissingExtraError(ROUTING_NETWORKX_HINT) from exc
        g = nx.MultiDiGraph()
        for cid in sorted(self.components):
            c = self.components[cid]
            g.add_node(cid, fixed=c.fixed, size=c.size, position=c.position,
                       yaw_deg=c.yaw_deg, margin=c.margin,
                       ports={p.name: p for p in c.ports})
        for line in self.lines:
            g.add_edge(line.src[0], line.dst[0], key=line.id, line=line,
                       src_port=line.src[1], dst_port=line.dst[1])
        return g


def _endpoint(value: Any, line_id: Any) -> tuple[str, str]:
    msg = f"Line '{line_id}' ends must be 'component.port' or [component, port]."
    if isinstance(value, str):
        if value.count('.') != 1:
            raise PidError(msg)
        comp, port = value.split('.')
        if not comp or not port:
            raise PidError(msg)
        return (comp, port)
    try:
        comp, port = value
    except (TypeError, ValueError):
        raise PidError(msg) from None
    comp, port = str(comp), str(port)
    if not comp or not port:
        raise PidError(msg)
    return (comp, port)


def _check(graph: RoutingGraph) -> None:
    for cid, comp in graph.components.items():
        if cid != comp.id:
            raise PidError(f"Component key '{cid}' does not match its id '{comp.id}'.")
        if any(s <= 0 for s in comp.size):
            raise PidError(f"Component '{cid}' size must be positive in X, Y and Z.")
        if comp.margin < 0 or not math.isfinite(comp.margin):
            raise PidError(f"Component '{cid}' margin must be zero or more.")
        _yaw(comp.yaw_deg, f"Component '{cid}'")
        names = set()
        for port in comp.ports:
            if not port.name:
                raise PidError(f"Every port on '{cid}' needs a name.")
            if port.name in names:
                raise PidError(f"Port name '{cid}.{port.name}' is used twice.")
            names.add(port.name)
            n = math.sqrt(sum(v * v for v in port.normal))
            if abs(n - 1.0) > 1e-6:
                raise PidError(f"Port '{cid}.{port.name}' normal must be a unit vector.")
    seen_lines: set[str] = set()
    used: dict[tuple[str, str], str] = {}
    for line in graph.lines:
        if not line.id:
            raise PidError('Every line needs an id.')
        if line.id in seen_lines:
            raise PidError(f"Line id '{line.id}' is used twice.")
        seen_lines.add(line.id)
        if line.routing_class not in ROUTING_CLASSES:
            raise PidError(
                f"Line '{line.id}' routing_class must be 'rigid' or 'hose', not '{line.routing_class}'."
            )
        if not (line.dp_weight >= 0 and math.isfinite(line.dp_weight)):
            raise PidError(f"Line '{line.id}' dp_weight must be zero or more.")
        if line.src[0] == line.dst[0]:
            raise PidError(f"Line '{line.id}' joins component '{line.src[0]}' to itself.")
        for comp_id, port_name in (line.src, line.dst):
            if comp_id not in graph.components:
                raise PidError(f"Line '{line.id}' names unknown component '{comp_id}'.")
            graph.components[comp_id].port(port_name)
            key = (comp_id, port_name)
            if key in used:
                raise PidError(
                    f"Port '{comp_id}.{port_name}' is already used by line '{used[key]}'."
                )
            used[key] = line.id
