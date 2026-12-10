"""Pipe-routing M3: RoutingGraph checks and place_components (pure Python, scipy)."""

from __future__ import annotations

import math
import sys

import pytest

from kenforma.pid.errors import PidError
from kenforma.routing.placement import Box, place_components, pose_transform, weighted_wirelength
from kenforma.routing.pid import RoutingGraph, rotate_z

ENV = Box((-200.0, -200.0, -200.0), (1200.0, 200.0, 200.0))


def pump_valve_tank(valve_ports=None, valve_size=(50, 50, 50), hose=False, margin=0.0):
    """Pump port at x=50, tank port at x=950; one movable 50 mm valve between."""
    ports = valve_ports or [
        {'name': 'in', 'position': (-25, 0, 0), 'normal': (-1, 0, 0)},
        {'name': 'out', 'position': (25, 0, 0), 'normal': (1, 0, 0)},
    ]
    cls = 'hose' if hose else 'rigid'
    return RoutingGraph.from_dict({
        'components': [
            {'id': 'pump', 'fixed': True, 'size': (100, 100, 100), 'position': (0, 0, 0),
             'ports': [{'name': 'out', 'position': (50, 0, 0), 'normal': (1, 0, 0)}]},
            {'id': 'tank', 'fixed': True, 'size': (100, 100, 100), 'position': (1000, 0, 0),
             'ports': [{'name': 'in', 'position': (-50, 0, 0), 'normal': (-1, 0, 0)}]},
            {'id': 'valve', 'size': valve_size, 'position': (500, 150, 150), 'ports': ports,
             'margin': margin},
        ],
        'lines': [
            {'id': 'L1', 'src': 'pump.out', 'dst': 'valve.in', 'routing_class': cls},
            {'id': 'L2', 'src': 'valve.out', 'dst': 'tank.in', 'routing_class': cls},
        ],
    })


def test_valve_lands_on_the_pump_tank_line():
    res = place_components(pump_valve_tank(), ENV)
    assert res.success
    assert res.overlaps == () and res.outside == ()
    # 950 - 50 between the two fixed ports, minus the 50 mm valve body.
    assert res.wirelength == pytest.approx(850.0, abs=0.5)
    x, y, z, yaw = res.poses['valve']
    assert (y, z) == pytest.approx((0.0, 0.0), abs=0.5)
    assert yaw == 0
    assert 100.0 - 1e-6 <= x <= 900.0 + 1e-6


def test_yaw_turns_side_ports_onto_the_line():
    ports = [
        {'name': 'in', 'position': (0, 25, 0), 'normal': (0, 1, 0)},
        {'name': 'out', 'position': (0, -25, 0), 'normal': (0, -1, 0)},
    ]
    res = place_components(pump_valve_tank(valve_ports=ports), ENV)
    assert res.success
    assert res.poses['valve'][3] == 90
    assert res.wirelength == pytest.approx(850.0, abs=0.5)
    point, normal = res.graph.port_world('valve', 'in')
    assert normal == (-1.0, 0.0, 0.0)


def test_hose_lines_count_straight_length():
    g = pump_valve_tank(hose=True)
    placed = g.with_poses({'valve': (500.0, 30.0, 40.0, 0)})
    # L1: (50,0,0) -> (475,30,40); L2: (525,30,40) -> (950,0,0)
    expected = 2 * math.sqrt(425.0 ** 2 + 30.0 ** 2 + 40.0 ** 2)
    assert weighted_wirelength(placed) == pytest.approx(expected)
    rigid = pump_valve_tank().with_poses({'valve': (500.0, 30.0, 40.0, 0)})
    assert weighted_wirelength(rigid) == pytest.approx(2 * (425.0 + 30.0 + 40.0))


def test_two_valves_pulled_together_do_not_overlap():
    g = RoutingGraph.from_dict({
        'components': [
            {'id': 'manifold', 'fixed': True, 'size': (40, 40, 40), 'position': (0, 0, 0),
             'ports': [{'name': 'a', 'position': (20, 0, 5), 'normal': (1, 0, 0)},
                       {'name': 'b', 'position': (20, 0, -5), 'normal': (1, 0, 0)}]},
            {'id': 'va', 'size': (100, 100, 100), 'position': (500, 0, 150),
             'ports': [{'name': 'p', 'position': (-50, 0, 0), 'normal': (-1, 0, 0)}]},
            {'id': 'vb', 'size': (100, 100, 100), 'position': (500, 0, -150),
             'ports': [{'name': 'p', 'position': (-50, 0, 0), 'normal': (-1, 0, 0)}]},
        ],
        'lines': [
            {'id': 'A', 'src': 'manifold.a', 'dst': 'va.p'},
            {'id': 'B', 'src': 'manifold.b', 'dst': 'vb.p'},
        ],
    })
    env = Box((-500.0, -500.0, -500.0), (500.0, 500.0, 500.0))
    res = place_components(g, env, seed=3)
    assert res.success, res.overlaps
    (ax, ay, az, _), (bx, by, bz, _) = res.poses['va'], res.poses['vb']
    gap = max(abs(ax - bx), abs(ay - by), abs(az - bz))
    assert gap >= 100.0 - 1e-6
    # Neither valve may sit inside the manifold either.
    for cid in ('va', 'vb'):
        x, y, z, _ = res.poses[cid]
        assert max(abs(x), abs(y), abs(z)) >= 70.0 - 1e-6


def test_margin_keeps_extra_space():
    g = pump_valve_tank(margin=30.0)
    res = place_components(g, ENV)
    assert res.success
    x = res.poses['valve'][0]
    # pump box ends at x=50, tank box starts at x=950; valve half 25 + margin 30.
    assert 50.0 + 55.0 - 1e-6 <= x <= 950.0 - 55.0 + 1e-6
    # Geometric gap from the valve body to each fixed box is at least the margin.
    # A half_extents that dropped margin still lands near x=665, inside [105, 895].
    gap_pump = (x - 25.0) - 50.0
    gap_tank = 950.0 - (x + 25.0)
    assert gap_pump >= 30.0 - 1e-6
    assert gap_tank >= 30.0 - 1e-6
    # x=90 is 15 mm clear of the pump without margin, and overlaps with margin 30.
    from kenforma.routing.placement import _violations
    over, _ = _violations(g.with_poses({'valve': (90.0, 0.0, 0.0, 0)}), ENV, (), 0.0)
    assert over == [('valve', 'pump', 15.0)]
    bare = pump_valve_tank(margin=0.0).with_poses({'valve': (90.0, 0.0, 0.0, 0)})
    assert _violations(bare, ENV, (), 0.0) == ([], [])


def test_keep_out_box_stays_empty():
    keep = Box((60.0, -150.0, -150.0), (940.0, 150.0, 150.0))
    res = place_components(pump_valve_tank(), ENV, keep_out=[keep])
    assert res.success, res.overlaps
    x, y, z, _ = res.poses['valve']
    lo = (x - 25, y - 25, z - 25)
    hi = (x + 25, y + 25, z + 25)
    assert any(hi[i] <= keep.lo[i] + 1e-6 or lo[i] >= keep.hi[i] - 1e-6 for i in range(3))
    # The detour costs length: more than the 850 mm straight run.
    assert res.wirelength > 850.0 + 1.0


def test_envelope_holds_a_component_pulled_outside():
    env = Box((-200.0, -200.0, -200.0), (400.0, 200.0, 200.0))
    res = place_components(pump_valve_tank(), env)
    assert res.success, res.outside
    x = res.poses['valve'][0]
    assert 100.0 - 1e-6 <= x and x + 25.0 <= 400.0 + 1e-6
    # The valve started at x=500, past the envelope; inside it the straight run still fits.
    assert res.wirelength == pytest.approx(850.0, abs=0.5)


def test_impossible_layout_reports_failure_not_success():
    env = Box((-20.0, -20.0, -20.0), (20.0, 20.0, 20.0))
    res = place_components(pump_valve_tank(), env, maxiter=20)
    assert not res.success
    assert res.outside and res.outside[0][0] == 'valve'


def test_same_seed_same_answer():
    a = place_components(pump_valve_tank(), ENV, seed=7)
    b = place_components(pump_valve_tank(), ENV, seed=7)
    assert a.poses == b.poses


def test_transforms_match_poses():
    res = place_components(pump_valve_tank(), ENV)
    x, y, z, yaw = res.poses['valve']
    assert res.transforms['valve'] == pose_transform((x, y, z), yaw)
    assert res.transforms['pump'] == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0],
                                      [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    assert pose_transform((1, 2, 3), 90) == [[0.0, -1.0, 0.0, 1.0], [1.0, 0.0, 0.0, 2.0],
                                             [0.0, 0.0, 1.0, 3.0], [0.0, 0.0, 0.0, 1.0]]


def test_no_movable_components_is_a_plain_check():
    g = RoutingGraph.from_dict({'components': [
        {'id': 'a', 'fixed': True, 'size': (10, 10, 10)},
        {'id': 'b', 'fixed': True, 'size': (10, 10, 10), 'position': (5, 0, 0)},
    ]})
    res = place_components(g, ENV)
    assert res.poses == {} and res.success


def test_port_world_rotates_point_and_normal():
    g = pump_valve_tank()
    point, normal = g.port_world('valve', 'out', position=(10, 20, 30), yaw_deg=90)
    assert point == (10.0, 45.0, 30.0)
    assert normal == (0.0, 1.0, 0.0)
    _, n270 = g.port_world('valve', 'out', yaw_deg=270)
    assert n270 == (0.0, -1.0, 0.0)


def _base():
    return {
        'components': [
            {'id': 'a', 'size': (10, 10, 10),
             'ports': [{'name': 'p', 'position': (5, 0, 0), 'normal': (1, 0, 0)}]},
            {'id': 'b', 'size': (10, 10, 10),
             'ports': [{'name': 'p', 'position': (-5, 0, 0), 'normal': (-1, 0, 0)},
                       {'name': 'q', 'position': (0, 5, 0), 'normal': (0, 1, 0)}]},
        ],
        'lines': [{'id': 'L', 'src': 'a.p', 'dst': 'b.p'}],
    }


def _edit(fn):
    d = _base()
    fn(d)
    return d


@pytest.mark.parametrize('data, message', [
    (_edit(lambda d: d['components'].append({'id': 'a', 'size': (1, 1, 1)})),
     "Component id 'a' is used twice."),
    (_edit(lambda d: d['components'][0].update(size=(10, 0, 10))),
     "Component 'a' size must be positive in X, Y and Z."),
    (_edit(lambda d: d['components'][0].update(yaw_deg=45)),
     "Component 'a' yaw must be a multiple of 90 degrees, not 45."),
    (_edit(lambda d: d['components'][0]['ports'][0].update(normal=(1, 1, 0))),
     "Port 'a.p' normal must be a unit vector."),
    (_edit(lambda d: d['lines'][0].update(dst='c.p')),
     "Line 'L' names unknown component 'c'."),
    (_edit(lambda d: d['lines'][0].update(dst='b.zz')),
     "Component 'b' has no port 'zz'."),
    (_edit(lambda d: d['lines'].append({'id': 'L2', 'src': 'a.p', 'dst': 'b.q'})),
     "Port 'a.p' is already used by line 'L'."),
    (_edit(lambda d: d['lines'].append({'id': 'L', 'src': 'b.q', 'dst': 'a.p'})),
     "Line id 'L' is used twice."),
    (_edit(lambda d: d['lines'][0].update(dst='a.p')),
     "Line 'L' joins component 'a' to itself."),
    (_edit(lambda d: d['lines'][0].update(routing_class='tube')),
     "Line 'L' routing_class must be 'rigid' or 'hose', not 'tube'."),
    (_edit(lambda d: d['lines'][0].update(dp_weight=-1)),
     "Line 'L' dp_weight must be zero or more."),
    (_edit(lambda d: d['components'][0].update(margin=-2)),
     "Component 'a' margin must be zero or more."),
    (_edit(lambda d: d['components'][0]['ports'].append(
        {'name': 'p', 'position': (0, 5, 0), 'normal': (0, 1, 0)})),
     "Port name 'a.p' is used twice."),
])
def test_graph_refusals(data, message):
    with pytest.raises(PidError) as exc:
        RoutingGraph.from_dict(data)
    assert str(exc.value) == message


def test_box_refuses_inverted_bounds():
    with pytest.raises(PidError, match='lo < hi'):
        Box((0, 0, 0), (1, -1, 1))


def test_endpoint_accepts_pairs_and_yaw_normalises():
    d = _base()
    d['lines'][0]['src'] = ['a', 'p']
    d['components'][1]['yaw_deg'] = -90
    g = RoutingGraph.from_dict(d)
    assert g.lines[0].src == ('a', 'p')
    assert g.components['b'].yaw_deg == 270


@pytest.mark.parametrize('end', ['ab', 'a.', '.b', 'a.b.c'])
def test_endpoint_refuses_malformed_strings(end):
    d = _base()
    d['lines'][0]['dst'] = end
    with pytest.raises(PidError) as exc:
        RoutingGraph.from_dict(d)
    assert str(exc.value) == (
        "Line 'L' ends must be 'component.port' or [component, port]."
    )


def test_non_quarter_yaw_refuses_and_negative_normalises():
    g = pump_valve_tank()
    valve = g.components['valve']
    for yaw in (45, 91):
        msg_comp = f"Component 'valve' yaw must be a multiple of 90 degrees, not {yaw}."
        with pytest.raises(PidError) as exc:
            g.port_world('valve', 'out', yaw_deg=yaw)
        assert str(exc.value) == msg_comp
        with pytest.raises(PidError) as exc:
            valve.half_extents(yaw)
        assert str(exc.value) == msg_comp
        with pytest.raises(PidError) as exc:
            rotate_z((1.0, 0.0, 0.0), yaw)
        assert str(exc.value) == f"rotate_z yaw must be a multiple of 90 degrees, not {yaw}."
        with pytest.raises(PidError) as exc:
            pose_transform((0.0, 0.0, 0.0), yaw)
        assert str(exc.value) == (
            f"pose_transform yaw must be a multiple of 90 degrees, not {yaw}."
        )
    point, normal = g.port_world('valve', 'out', position=(10, 20, 30), yaw_deg=-270)
    point90, normal90 = g.port_world('valve', 'out', position=(10, 20, 30), yaw_deg=90)
    assert (point, normal) == (point90, normal90)
    assert valve.half_extents(-270) == valve.half_extents(90)
    assert rotate_z((1.0, 0.0, 0.0), -270) == rotate_z((1.0, 0.0, 0.0), 90) == (0.0, 1.0, 0.0)
    assert pose_transform((1, 2, 3), -270) == pose_transform((1, 2, 3), 90)


def test_importing_the_routing_modules_loads_no_networkx_or_scipy():
    import subprocess
    import sys
    code = (
        'import sys, kenforma.routing.pid, kenforma.routing.placement; '
        "print(sorted(m for m in ('networkx', 'scipy', 'yaml') if m in sys.modules))"
    )
    out = subprocess.run([sys.executable, '-c', code], capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == '[]'


def test_to_networkx_keys_edges_by_line_id():
    pytest.importorskip('networkx')
    g = pump_valve_tank().to_networkx()
    assert sorted(g.nodes) == ['pump', 'tank', 'valve']
    assert sorted(k for _, _, k in g.edges(keys=True)) == ['L1', 'L2']
    assert g.nodes['pump']['fixed'] is True


def test_quarter_yaw_swaps_box_x_and_y():
    g = RoutingGraph.from_dict({'components': [
        {'id': 'long', 'size': (100, 20, 30), 'margin': 5},
        {'id': 'wall', 'fixed': True, 'size': (10, 400, 400), 'position': (-60, 0, 0)},
    ]})
    c = g.components['long']
    assert c.half_extents(0) == (55.0, 15.0, 20.0)
    assert c.half_extents(90) == (15.0, 55.0, 20.0)
    # Turned, the box spans x -45..-15 and clears the wall (x -65..-55);
    # unturned it spans x -85..25 and runs through the 10 mm wall.
    from kenforma.routing.placement import _violations
    env = Box((-500.0, -500.0, -500.0), (500.0, 500.0, 500.0))
    assert _violations(g.with_poses({'long': (-30.0, 0.0, 0.0, 90)}), env, (), 0.0) == ([], [])
    over, _ = _violations(g.with_poses({'long': (-30.0, 0.0, 0.0, 0)}), env, (), 0.0)
    assert over == [('long', 'wall', 10.0)]


def test_to_networkx_without_networkx_names_the_routing_extra(monkeypatch):
    from kenforma.pid.errors import MissingExtraError
    monkeypatch.setitem(sys.modules, 'networkx', None)
    with pytest.raises(MissingExtraError, match=r"kenforma\[routing\]"):
        pump_valve_tank().to_networkx()


def test_setup_routing_extra_is_networkx_only():
    import ast
    import pathlib
    tree = ast.parse(pathlib.Path(__file__).resolve().parents[1].joinpath('setup.py').read_text(encoding='utf-8'))
    extras = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
                getattr(t, 'id', None) == 'extras_require' for t in node.targets):
            extras = ast.literal_eval(node.value)
        if isinstance(node, ast.keyword) and node.arg == 'extras_require':
            extras = ast.literal_eval(node.value)
    assert extras is not None
    assert extras['routing'] == ['networkx>=3.0']
    assert any(d.startswith('networkx') for d in extras['routing'])
    assert all('yaml' not in d.lower() for d in extras['routing'])
