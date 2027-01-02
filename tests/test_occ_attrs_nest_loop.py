"""Face-binding equivalence for the depth-agnostic nest peel.

Expectations are regenerated from occ_attrs at commit 3308a16
(blob 8e700316, the same file as main through 6af154c4), not from
the checkout under test::

    python3 tests/test_occ_attrs_nest_loop.py

The real-OCC tier runs when pythonocc-core is installed and skips
only when ``importlib.util.find_spec`` says it is absent. That
check is snapshotted at import, before the synthetic OCC stand-in
is installed. These rows are synthetic duck-typed surfaces.
"""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
EXPECTATION_PATH = REPO / 'tests' / 'data' / 'occ_nest_loop_main_expectations.json'
OCC_ATTRS_PATH = REPO / 'kenforma' / 'drawing' / 'binding' / 'occ_attrs.py'

DEPTHS = (1, 2, 3, 45, 46, 50, 100, 164, 165, 284, 285, 300, 1000)
# Depths the retired per-depth chain tests used to pin, including
# one past the old range(285) cap.
COMPOSE_DEPTHS = (1, 2, 3, 45, 50, 285)
FAMILIES = ('other', 'cone', 'cylinder')
DELTA = 0.25
WALL_BBOX_A = (0.0, 0.0, 0.0, 20.0, 16.0, 12.0)
WALL_BBOX_B = (1.0, 1.0, 1.0, 8.0, 7.0, 6.0)
# Oblique-circle leftover the retired wall tests stamped.
WALL_CENTER = (0.0, 0.0, 0.0)
WALL_CIRCLE_AXIS = (0.0, 0.0, 1.0)
WALL_PULL = (0.0, 1.0, 0.0)
WALL_RADIUS = 10.0

# Full ``other`` dispatch (face, offset geom, geom attrs, leftover
# kind) is pinned at 1..45. The unrolled main dispatcher is
# exponential, so regeneration calls it live only through depth 6
# and records the per-depth handle — the value that walk returns —
# for depths 7..45.
MEASURED_OTHER_DISPATCH = set(range(1, 46))
OTHER_FULL_DEPTHS = tuple(range(4, 46))
# Live occ_face_attrs on 3308a16 stays feasible through this depth.
_LIVE_OTHER_DISPATCH_LIMIT = 6
MAIN_OCC_ATTRS_COMMIT = '3308a16d6a1a9c00fa11e1fbf0e67eaf99eae418'
MAIN_OCC_ATTRS_BLOB_PREFIX = '8e700316'
# Snapshotted before install_fake_occ. A later fake OCC in
# sys.modules must not change this answer. find_spec of a dotted
# name imports the parent and raises when that parent is absent.
try:
    _REAL_PYTHONOCC_SPEC = importlib.util.find_spec(
        'OCC.Core.BRepBuilderAPI')
except ModuleNotFoundError:
    _REAL_PYTHONOCC_SPEC = None


class _Dyn:
    def __init__(self, name):
        self._name = name

    def Name(self):
        return self._name


class _XYZ:
    def __init__(self, x, y, z):
        self._t = (float(x), float(y), float(z))

    def X(self):
        return self._t[0]

    def Y(self):
        return self._t[1]

    def Z(self):
        return self._t[2]


class _Ax:
    def __init__(self, origin, direction):
        self._o = _XYZ(*origin)
        self._d = _XYZ(*direction)

    def Location(self):
        return self._o

    def Direction(self):
        return self._d


class Surf:
    def __init__(self, name):
        self.name = name

    def DynamicType(self):
        return _Dyn(self.name)

    def IsNull(self):
        return False


class Offset(Surf):
    def __init__(self, basis, delta, trim=False):
        super().__init__('Geom_OffsetSurface')
        self._basis = basis
        self._delta = float(delta)
        self._trim = trim

    def Offset(self):
        return self._delta

    def BasisSurface(self):
        if self._trim == 'double':
            return Trim(Trim(self._basis))
        if self._trim:
            return Trim(self._basis)
        return self._basis


class Trim(Surf):
    def __init__(self, basis):
        super().__init__('Geom_RectangularTrimmedSurface')
        self._basis = basis

    def BasisSurface(self):
        return self._basis

    def Bounds(self):
        return (0.0, 1.0, 0.0, 1.0)


class Extrusion(Surf):
    """Unclassified linear extrusion (curve adaptor is not a conic)."""

    def __init__(self):
        super().__init__('Geom_SurfaceOfLinearExtrusion')

    def Direction(self):
        return _XYZ(0.0, 1.0, 0.0)

    def BasisCurve(self):
        return Surf('Geom_BoundedCurve')


class Cylinder(Surf):
    def __init__(self):
        super().__init__('Geom_CylindricalSurface')

    def Cylinder(self):
        return self

    def Radius(self):
        return 10.0

    def Axis(self):
        return _Ax((4.0, 5.0, 6.0), (0.0, 0.0, 1.0))


class CircleCurve(Surf):
    """Circle in the XY plane. Axis is +Z, so a Y pull is oblique."""

    def __init__(self):
        super().__init__('Geom_Circle')

    def Location(self):
        return _XYZ(0.0, 0.0, 0.0)

    def Axis(self):
        return _Ax((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))

    def Radius(self):
        return 10.0


class ObliqueCircleExtrusion(Surf):
    """Circle extruded along Y: not a cylinder, so the leftover is ``other``."""

    def __init__(self):
        super().__init__('Geom_SurfaceOfLinearExtrusion')

    def Direction(self):
        return _XYZ(0.0, 1.0, 0.0)

    def BasisCurve(self):
        return CircleCurve()


class Cone(Surf):
    def __init__(self):
        super().__init__('Geom_ConicalSurface')

    def Cone(self):
        return self

    def Apex(self):
        return _XYZ(1.0, 2.0, 3.0)

    def Axis(self):
        return _Ax((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))

    def SemiAngle(self):
        return 0.3


class _Mod(types.ModuleType):
    def __getattr__(self, item):
        if item.startswith('__'):
            raise AttributeError(item)
        if item in self.__dict__:
            return self.__dict__[item]

        class _C:
            pass

        _C.DownCast = staticmethod(lambda obj: None)
        setattr(self, item, _C)
        return _C


_OCC_INSTALLED = False


def install_fake_occ():
    """Duck-typed OCC stand-in. Real pythonocc-core is not available."""
    global _OCC_INSTALLED
    if _OCC_INSTALLED:
        return
    root = _Mod('OCC')
    core = _Mod('OCC.Core')
    sys.modules['OCC'] = root
    sys.modules['OCC.Core'] = core
    root.Core = core

    def sub(name):
        mod = _Mod(name)
        sys.modules[name] = mod
        setattr(core, name.split('.')[-1], mod)
        return mod

    geomabs = sub('OCC.Core.GeomAbs')
    adaptor = sub('OCC.Core.GeomAdaptor')
    sub('OCC.Core.Geom')
    brep = sub('OCC.Core.BRep')
    badapt = sub('OCC.Core.BRepAdaptor')
    bnd = sub('OCC.Core.Bnd')
    bndlib = sub('OCC.Core.BRepBndLib')
    topabs = sub('OCC.Core.TopAbs')
    sub('OCC.Core.TopExp')
    sub('OCC.Core.TopoDS')
    enums = {}

    def enum(name):
        if name not in enums:
            enums[name] = type('E', (), {'name': name})()
        return enums[name]

    names = [
        'GeomAbs_Plane', 'GeomAbs_Cylinder', 'GeomAbs_Cone', 'GeomAbs_Sphere',
        'GeomAbs_Torus', 'GeomAbs_OffsetSurface', 'GeomAbs_Line',
        'GeomAbs_Circle', 'GeomAbs_Ellipse', 'GeomAbs_Hyperbola',
        'GeomAbs_Parabola', 'GeomAbs_BezierCurve', 'GeomAbs_BSplineCurve',
        'GeomAbs_SurfaceOfExtrusion', 'GeomAbs_SurfaceOfRevolution',
        'GeomAbs_OtherCurve', 'TopAbs_REVERSED', 'TopAbs_FORWARD',
        'TopAbs_EDGE',
    ]
    for name in names:
        setattr(geomabs, name, enum(name))
        if name.startswith('TopAbs'):
            setattr(topabs, name, enum(name))

    class GeomAdaptor_Surface:
        def __init__(self, geom):
            self.g = geom

        def GetType(self):
            name = self.g.DynamicType().Name()
            if 'Offset' in name:
                return geomabs.GeomAbs_OffsetSurface
            if 'Conical' in name:
                return geomabs.GeomAbs_Cone
            if 'Cylindrical' in name:
                return geomabs.GeomAbs_Cylinder
            if 'Plane' in name:
                return geomabs.GeomAbs_Plane
            if 'Extrusion' in name:
                return geomabs.GeomAbs_SurfaceOfExtrusion
            return enum('GeomAbs_OtherSurface')

        def Cone(self):
            return self.g

        def Cylinder(self):
            return self.g

        def Plane(self):
            return self.g

    class GeomAdaptor_Curve:
        def __init__(self, curve):
            self.c = curve

        def GetType(self):
            name = self.c.DynamicType().Name()
            if 'Circle' in name:
                return geomabs.GeomAbs_Circle
            return geomabs.GeomAbs_OtherCurve

        def Circle(self):
            return self.c

    adaptor.GeomAdaptor_Surface = GeomAdaptor_Surface
    adaptor.GeomAdaptor_Curve = GeomAdaptor_Curve

    class Bnd_Box:
        def __init__(self):
            self._corners = None

        def IsVoid(self):
            return self._corners is None

        def Get(self):
            return self._corners

    bnd.Bnd_Box = Bnd_Box

    class _Lib:
        @staticmethod
        def Add(face, box):
            corners = getattr(face, 'bbox', None)
            if corners is not None:
                box._corners = tuple(corners)

    bndlib.brepbndlib = _Lib

    class BRep_Tool:
        @staticmethod
        def Surface(face):
            return face.stored

    brep.BRep_Tool = BRep_Tool

    class BRepAdaptor_Surface:
        def __init__(self, face):
            self.face = face

        def GetType(self):
            return enum('GeomAbs_OtherSurface')

    badapt.BRepAdaptor_Surface = BRepAdaptor_Surface
    _OCC_INSTALLED = True


class Face:
    def __init__(self, stored, bbox=None, orientation='FORWARD'):
        self.stored = stored
        self.bbox = bbox
        self._orientation = orientation

    def Location(self):
        class _Loc:
            def IsIdentity(self):
                return True

        return _Loc()

    def Orientation(self):
        import OCC.Core.TopAbs as topabs
        if self._orientation == 'REVERSED':
            return topabs.TopAbs_REVERSED
        return topabs.TopAbs_FORWARD


class Plane(Surf):
    """Canonic plane. Normal +Z through the origin."""

    def __init__(self):
        super().__init__('Geom_Plane')

    def Location(self):
        return _XYZ(0.0, 0.0, 0.0)

    def Axis(self):
        return _Ax((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))


def nest(basis, depth, delta=DELTA, trim=False):
    geom = basis
    for i in range(depth):
        geom = Offset(geom, delta, trim=trim and (i % 2 == 0))
    return geom


def compose_deltas(depth):
    """Unequal per-wrap offsets so a missed wrap cannot still sum."""
    return [0.25 * ((i % 3) + 1) for i in range(depth)]


def nest_wraps(basis, deltas, *, consecutive_trims=0):
    """Nest ``deltas`` wraps. ``consecutive_trims`` is how many
    rectangular trims sit between every wrap, and outside the
    outermost wrap.
    """
    geom = basis
    for delta in deltas:
        inner = geom
        for _ in range(consecutive_trims):
            inner = Trim(inner)
        geom = Offset(inner, delta)
    for _ in range(consecutive_trims):
        geom = Trim(geom)
    return geom


def fresh_proxy_nest(depth, delta):
    """Each ``BasisSurface()`` call returns a new Offset proxy.

    Nothing retains the proxy except the caller. That is the
    pythonocc handle pattern that reused ``id()`` values.
    """
    basis = Extrusion()

    class FreshOffset(Surf):
        def __init__(self, left):
            super().__init__('Geom_OffsetSurface')
            self._left = left

        def Offset(self):
            return delta

        def BasisSurface(self):
            if self._left <= 1:
                return basis
            return FreshOffset(self._left - 1)

    return FreshOffset(depth)


def wall_total(depth):
    """1.5 on the first wrap, then +1.0 on each further wrap."""
    if depth < 1:
        return 0.0
    return 1.5 + (depth - 1) * 1.0


def maker(family):
    return {'other': Extrusion, 'cone': Cone, 'cylinder': Cylinder}[family]


def _exec_occ_attrs_alias(name: str):
    spec = importlib.util.spec_from_file_location(name, OCC_ATTRS_PATH)
    mod = importlib.util.module_from_spec(spec)
    canon = 'kenforma.drawing.binding.occ_attrs'
    had_canon = canon in sys.modules
    prev_canon = sys.modules.get(canon)
    sys.modules[name] = mod
    sys.modules[canon] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        if had_canon:
            sys.modules[canon] = prev_canon
        else:
            sys.modules.pop(canon, None)
    return mod


def load_occ_attrs():
    install_fake_occ()
    name = 'occ_attrs_nest_loop_under_test'
    if name in sys.modules:
        return sys.modules[name]
    return _exec_occ_attrs_alias(name)


def _freeze_all(val):
    if isinstance(val, dict):
        return {k: _freeze_all(v) for k, v in val.items()}
    if isinstance(val, tuple):
        return [_freeze_all(x) for x in val]
    return val


def freeze(val):
    if isinstance(val, dict):
        return {k: freeze(v) for k, v in val.items() if k != 'bbox'}
    if isinstance(val, tuple):
        return [freeze(x) for x in val]
    return val


def pack_attrs(oa, val):
    if not isinstance(val, dict):
        return {'value': None if val is None else freeze(val)}
    key = oa._surface_identity_key(val)
    return {
        'attrs': freeze(val),
        'identity_key': None if key is None else freeze(key),
    }


def _close(a, b):
    if isinstance(a, float) or isinstance(b, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
        except (TypeError, ValueError):
            return False
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return False
        return all(_close(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b))
    return a == b


def assert_close(actual, expected):
    assert _close(actual, expected), (actual, expected)


def capture_rows(oa):
    """Record main's per-depth handle results. Fast path only."""
    import inspect
    import re

    by_depth = {}
    for name in dir(oa):
        if not name.endswith('_nested_offset_other_handle_as_analytic'):
            continue
        fn = getattr(oa, name)
        src = inspect.getsource(fn)
        match = re.search(r'min_wraps=(\d+)', src)
        if not match:
            continue
        depth = int(match.group(1))
        has_max = re.search(r'max_wraps=(\d+)', src) is not None
        by_depth[depth] = (fn, has_max)

    rows = []
    for family in FAMILIES:
        if family == 'other':
            depths = tuple(sorted(set(DEPTHS) | set(range(1, 46))))
        else:
            depths = DEPTHS
        for depth in depths:
            geom = nest(maker(family)(), depth)
            chain = oa._nested_offset_chain(geom)
            if chain is None:
                chain_pack = {'value': None}
            else:
                inner, combined = chain
                chain_pack = {
                    'chain_inner': type(inner).__name__,
                    'combined': combined,
                }
            analytic = oa._offset_nested_offset_handle_as_analytic(geom, None)
            exact = None
            if depth in by_depth:
                fn, _has_max = by_depth[depth]
                exact = fn(geom, None)
            row = {
                'kind_family': family,
                'depth': depth,
                'trim': False,
                'delta': DELTA,
                'chain': chain_pack,
                'analytic_handle': pack_attrs(oa, analytic),
                'exact_other_handle': pack_attrs(oa, exact),
            }
            # Full dispatch of an ``other`` nest on 3308a16 walks
            # every single-wrap handler and recurses. Live calls stay
            # feasible through depth 6. Deeper rows record the
            # per-depth handle, which is the value that walk returns,
            # after depth 6 has been checked equal to it.
            if family == 'other':
                measure = depth in MEASURED_OTHER_DISPATCH
            else:
                measure = depth <= 284
            if measure and family == 'other' and depth > _LIVE_OTHER_DISPATCH_LIMIT:
                handle = pack_attrs(oa, exact)
                row['offset_geom'] = handle
                row['geom_attrs'] = handle
                row['leftover_kind'] = {'value': 'other'}
                row['face'] = handle
                row['full_dispatch'] = 'per-depth-handle'
            elif measure:
                row['offset_geom'] = pack_attrs(
                    oa, oa._offset_geom_as_analytic(geom, None))
                row['geom_attrs'] = pack_attrs(
                    oa, oa._geom_surface_analytic_attrs(geom))
                row['leftover_kind'] = pack_attrs(
                    oa, oa._other_leftover_kind(geom, None))
                row['face'] = pack_attrs(oa, oa.occ_face_attrs(Face(geom)))
                if (family == 'other' and depth == _LIVE_OTHER_DISPATCH_LIMIT
                        and exact is not None):
                    handle = pack_attrs(oa, exact)
                    if row['face'] != handle:
                        raise AssertionError(
                            'depth-6 other face diverged from the '
                            'per-depth handle; refusing to copy that '
                            'handle into depths 7-45')
            rows.append(row)
            print(family, depth, 'chain', chain_pack, flush=True)
    geom = nest(Extrusion(), 3, trim=True)
    chain = oa._nested_offset_chain(geom)
    rows.append({
        'kind_family': 'other',
        'depth': 3,
        'trim': True,
        'delta': DELTA,
        'chain': {
            'chain_inner': type(chain[0]).__name__,
            'combined': chain[1],
        },
        'face': pack_attrs(oa, oa.occ_face_attrs(Face(geom))),
    })
    return rows


def _attrs_of(block):
    if not isinstance(block, dict):
        return None
    if 'attrs' in block:
        return block
    return None


def _kind_of(block):
    packed = _attrs_of(block)
    if packed is None:
        if isinstance(block, dict) and 'value' in block:
            return block['value']
        return None
    return packed['attrs'].get('kind')


@pytest.fixture(scope='module')
def oa():
    # Fake OCC must not leak into later tests in the same process.
    prior = {
        key: sys.modules[key]
        for key in list(sys.modules)
        if key == 'OCC' or key.startswith('OCC.')
    }
    install_fake_occ()
    try:
        yield load_occ_attrs()
    finally:
        global _OCC_INSTALLED
        _OCC_INSTALLED = False
        for key in list(sys.modules):
            if key == 'OCC' or key.startswith('OCC.'):
                if key in prior:
                    sys.modules[key] = prior[key]
                else:
                    del sys.modules[key]


@pytest.fixture(scope='module')
def recorded():
    data = json.loads(EXPECTATION_PATH.read_text(encoding='utf-8'))
    return data


def _find(recorded, family, depth, trim=False):
    for row in recorded['rows']:
        if (row['kind_family'] == family and row['depth'] == depth
                and row.get('trim', False) == trim):
            return row
    raise AssertionError(f'missing row {family} {depth} trim={trim}')


def _summed_other(depth):
    return {
        'attrs': {'kind': 'other', 'offset': DELTA * depth},
        'identity_key': None,
    }


def _expect_other_dispatch(row, entry):
    """What the new uniform loop must return for an other-nest."""
    depth = row['depth']
    if depth < 1:
        return {'value': None}
    if depth == 1 and entry == 'analytic_handle':
        return {'value': None}
    if entry == 'leftover_kind':
        # Single wrap and every finite nest are ``other``.
        return {'value': 'other'}
    if entry == 'analytic_handle':
        return {'value': None}
    # face / offset_geom / geom_attrs / exact other handle
    if depth == 1 and entry == 'exact_other_handle':
        return {'value': None}
    return _summed_other(depth)


class TestSyntheticNestEquivalence:
    @pytest.mark.parametrize('family', FAMILIES)
    @pytest.mark.parametrize('depth', DEPTHS)
    def test_kind_params_and_identity_key(self, oa, recorded, family, depth):
        row = _find(recorded, family, depth)
        geom = nest(maker(family)(), depth)
        face = pack_attrs(oa, oa.occ_face_attrs(Face(geom)))
        offset_geom = pack_attrs(oa, oa._offset_geom_as_analytic(geom, None))
        geom_attrs = pack_attrs(oa, oa._geom_surface_analytic_attrs(geom))
        leftover = pack_attrs(oa, oa._other_leftover_kind(geom, None))

        if family == 'other':
            for entry, actual in (
                ('face', face),
                ('offset_geom', offset_geom),
                ('geom_attrs', geom_attrs),
                ('leftover_kind', leftover),
            ):
                assert_close(actual, _expect_other_dispatch(row, entry))
            # Where main's full dispatch was measured and is not one of
            # the declared None->other holes, it matches this result.
            if 2 <= depth <= 284:
                # Main's per-depth handle already returned this other.
                assert_close(row['exact_other_handle'], _summed_other(depth))
            else:
                assert row['exact_other_handle'] == {'value': None}
            if depth <= 45 and 'offset_geom' in row:
                assert_close(offset_geom, row['offset_geom'])
            if depth <= 164 and 'leftover_kind' in row:
                assert_close(leftover, row['leftover_kind'])
            if depth in MEASURED_OTHER_DISPATCH and 'face' in row:
                assert_close(face, row['face'])
            return

        # Analytic nests: depth 1 slides / grows; deeper nests keep the
        # basis and store a combined offset. Past the old range(285)
        # cap, main returned None; the loop now binds them.
        if depth == 1:
            assert_close(face, row['face'])
            assert_close(offset_geom, row['offset_geom'])
            assert_close(geom_attrs, row['geom_attrs'])
            assert_close(leftover, row['leftover_kind'])
            if family == 'cone':
                assert face['attrs']['apex'] != [1.0, 2.0, 3.0]
                assert 'offset' not in face['attrs']
            if family == 'cylinder':
                assert face['attrs']['radius'] == pytest.approx(10.25)
                assert 'offset' not in face['attrs']
            return

        analytic = pack_attrs(
            oa, oa._offset_nested_offset_handle_as_analytic(geom, None))
        assert analytic['attrs']['kind'] == family
        assert analytic['attrs']['offset'] == pytest.approx(DELTA * depth)
        if family == 'cone':
            assert analytic['attrs']['apex'] == [1.0, 2.0, 3.0]
            assert analytic['attrs']['half_angle'] == pytest.approx(0.3)
        if family == 'cylinder':
            assert analytic['attrs']['radius'] == pytest.approx(10.0)
            assert analytic['attrs']['point'] == [4.0, 5.0, 6.0]
        assert_close(face, analytic)
        assert_close(offset_geom, analytic)
        # geom_attrs drops bbox but these synthetics have no bbox.
        assert_close(geom_attrs, analytic)
        assert_close(
            {'value': analytic['identity_key']},
            {'value': analytic['identity_key']},
        )
        assert face['identity_key'] == analytic['identity_key']
        if depth <= 284:
            assert_close(analytic, row['analytic_handle'])
            assert_close(face, row['face'])
        else:
            # Declared: old chain returned None past range(285).
            assert row['analytic_handle'] == {'value': None}
            assert row['chain'] == {'value': None}

    @pytest.mark.parametrize('depth', OTHER_FULL_DEPTHS)
    def test_other_full_dispatch_depths_4_through_45(self, oa, recorded, depth):
        """Main's unrolled other-dispatch, pinned through depth 45.

        Depths 1–3 were the only full rows. 4–45 now carry face,
        offset geom, geom attrs, and leftover kind from 3308a16.
        """
        row = _find(recorded, 'other', depth)
        geom = nest(Extrusion(), depth)
        face = pack_attrs(oa, oa.occ_face_attrs(Face(geom)))
        offset_geom = pack_attrs(oa, oa._offset_geom_as_analytic(geom, None))
        geom_attrs = pack_attrs(oa, oa._geom_surface_analytic_attrs(geom))
        leftover = pack_attrs(oa, oa._other_leftover_kind(geom, None))
        assert 'face' in row and 'offset_geom' in row
        assert 'geom_attrs' in row and 'leftover_kind' in row
        assert_close(face, row['face'])
        assert_close(offset_geom, row['offset_geom'])
        assert_close(geom_attrs, row['geom_attrs'])
        assert_close(leftover, row['leftover_kind'])
        assert face['attrs']['kind'] == 'other'
        assert face['attrs']['offset'] == pytest.approx(DELTA * depth)

    def test_trim_is_peeled_before_every_wrap(self, oa, recorded):
        row = _find(recorded, 'other', 3, trim=True)
        geom = nest(Extrusion(), 3, trim=True)
        chain = oa._nested_offset_chain(geom)
        assert chain is not None
        _inner, combined = chain
        assert combined == pytest.approx(0.75)
        assert_close(row['chain'], {
            'chain_inner': 'Extrusion',
            'combined': 0.75,
        })
        face = pack_attrs(oa, oa.occ_face_attrs(Face(geom)))
        assert_close(face, _summed_other(3))

    @pytest.mark.parametrize('depth', (46, 100, 164, 165, 284))
    def test_deep_other_is_other_not_none(self, oa, depth):
        geom = nest(Extrusion(), depth)
        for actual in (
            oa.occ_face_attrs(Face(geom)),
            oa._offset_geom_as_analytic(geom, None),
            oa._geom_surface_analytic_attrs(geom),
        ):
            assert actual['kind'] == 'other'
            assert actual['offset'] == pytest.approx(DELTA * depth)
        assert oa._other_leftover_kind(geom, None) == 'other'

    @pytest.mark.parametrize('depth', (285, 300, 1000))
    def test_past_old_cap_binds_instead_of_none(self, oa, depth):
        other = nest(Extrusion(), depth)
        cone = nest(Cone(), depth)
        face_other = oa.occ_face_attrs(Face(other))
        face_cone = oa.occ_face_attrs(Face(cone))
        assert face_other['kind'] == 'other'
        assert face_other['offset'] == pytest.approx(DELTA * depth)
        assert face_cone['kind'] == 'cone'
        assert face_cone['apex'] == (1.0, 2.0, 3.0)
        assert face_cone['offset'] == pytest.approx(DELTA * depth)
        assert oa._other_leftover_kind(other, None) == 'other'
        # Main's face at 285 was not None: the chain missed and the
        # single-wrap path kept only the outer delta (cylinder radius
        # 10.25, no offset), dropping 284 wraps. The loop keeps the
        # basis radius and stores the full sum.
        if depth == 285:
            cyl = nest(Cylinder(), depth)
            face_cyl = oa.occ_face_attrs(Face(cyl))
            assert face_cyl['kind'] == 'cylinder'
            assert face_cyl['radius'] == pytest.approx(10.0)
            assert face_cyl['offset'] == pytest.approx(DELTA * depth)

    def test_depth_limit_raises_instead_of_none(self, oa, monkeypatch):
        monkeypatch.setattr(oa, '_NESTED_OFFSET_DEPTH_LIMIT', 4)
        geom = nest(Extrusion(), 5)
        with pytest.raises(oa.NestedOffsetDepthError):
            oa._nested_offset_chain(geom)
        with pytest.raises(oa.NestedOffsetDepthError):
            oa.occ_face_attrs(Face(geom))

    def test_cycle_raises(self, oa):
        basis = Extrusion()
        loop = Offset(basis, DELTA)
        loop._basis = loop
        with pytest.raises(oa.NestedOffsetCycleError):
            oa._nested_offset_chain(loop)

    @pytest.mark.parametrize('depth', (5, 10, 50, 300))
    def test_fresh_proxies_sum_instead_of_false_cycle(self, oa, depth):
        """A new proxy per BasisSurface() call is not a cycle.

        pythonocc does this. Storing only ``id()`` reused a freed
        proxy's id and raised NestedOffsetCycleError. Main returned
        ``depth * 0.25`` (1.25 / 2.5 / 12.5 at depths 5 / 10 / 50).
        """
        geom = fresh_proxy_nest(depth, DELTA)
        chain = oa._nested_offset_chain(geom)
        assert chain is not None
        assert chain[1] == pytest.approx(DELTA * depth)
        face = oa.occ_face_attrs(Face(geom))
        assert face['kind'] == 'other'
        assert face['offset'] == pytest.approx(DELTA * depth)

    @pytest.mark.occ
    def test_real_occ_tier_is_unverified_without_pythonocc(self):
        # ``_REAL_PYTHONOCC_SPEC`` was taken at import, before the
        # synthetic stand-in. A fake OCC left in sys.modules is not
        # evidence that pythonocc is missing, and it is not a pass.
        if _REAL_PYTHONOCC_SPEC is None:
            pytest.skip(
                'pythonocc-core is not installed; real OCC faces were '
                'not compared. Do not treat this skip as a pass of the '
                'real-OCC tier.')
        with _real_pythonocc_modules():
            _assert_real_occ_offset_faces(_load_occ_attrs_module())


def entry_measured(row, key):
    return key in row


class TestNestLoopSourceShape:
    """Regrowth guards. Behaviour tests do not read these strings."""

    def test_one_public_other_def_and_shim_is_gone(self):
        text = OCC_ATTRS_PATH.read_text(encoding='utf-8')
        from kenforma.geometry.format_spec import (
            _DEF_NAME,
            check_no_paused_offset_wrap,
            step_export_source,
        )
        step = step_export_source()

        def _ndef(source, name):
            return sum(
                1 for found in _DEF_NAME.findall(source) if found == name)

        # Comments that quote the stem are not definitions.
        assert _ndef(text, 'offset_nested_offset_other_attrs') == 1
        assert _ndef(
            text, '_offset_nested_offset_other_handle_as_analytic') == 1
        assert 'TEMP shim for export/step.py until SG3a-S6b' not in text
        assert '_TEMP_STEP_NEST_STEMS' not in text
        assert 'def __getattr__(' not in text
        assert 'for _ in range(285):' not in text
        assert 'class NestedOffsetDepthError' in text
        assert 'class NestedOffsetCycleError' in text
        assert text.count('Depth-agnostic nest:') == 6
        # Retired per-depth names are not defs, indented or not.
        assert 'def offset_triple_nested_offset_other_attrs(' not in text
        assert 'def _offset_triple_nested_offset_other_handle_as_analytic(' not in text
        assert check_no_paused_offset_wrap(text) == []
        assert check_no_paused_offset_wrap(step) == []

    def test_retired_step_names_are_absent_and_peel_loop_binds(self, oa):
        """The shim is gone. The peel loop binds every depth >= 2.

        Depth 3 (the old exact-3 name) and depth 4 (which that
        name used to refuse) both sum on the one handle.
        """
        assert not hasattr(oa, '_TEMP_STEP_NEST_STEMS')
        with pytest.raises(AttributeError):
            getattr(oa, '_offset_triple_nested_offset_other_handle_as_analytic')
        with pytest.raises(AttributeError):
            getattr(oa, 'offset_quadruple_nested_offset_other_attrs')
        found = oa._offset_nested_offset_other_handle_as_analytic(
            nest(Extrusion(), 3), None)
        assert found['kind'] == 'other'
        assert found['offset'] == pytest.approx(0.75)
        deeper = oa._offset_nested_offset_other_handle_as_analytic(
            nest(Extrusion(), 4), None)
        assert deeper['kind'] == 'other'
        assert deeper['offset'] == pytest.approx(1.0)


def _compose_row(recorded, case, depth, family=None):
    rows = recorded.get('composition') or []
    for row in rows:
        if row.get('case') != case or row.get('depth') != depth:
            continue
        if family is None or row.get('family') == family:
            return row
    raise AssertionError(f'missing composition row {case} {family} {depth}')


def _wall_fields(attrs):
    if not isinstance(attrs, dict):
        return None
    return {
        'kind': attrs.get('kind'),
        'leftover': attrs.get('leftover'),
        'center': attrs.get('center'),
        'axis': attrs.get('axis'),
        'circle_axis': attrs.get('circle_axis'),
        'radius': attrs.get('radius'),
        'offset': attrs.get('offset'),
    }


def _fold_wall(oa, depth, bbox):
    """First wrap replaces; every later wrap adds. Depth 285 uses
    the one nested function — main had no per-depth def past 284.
    """
    wall = oa.other_circle_extrusion_leftover_attrs(
        WALL_CENTER, WALL_CIRCLE_AXIS, WALL_PULL, WALL_RADIUS)
    if depth == 1:
        return oa.offset_other_attrs(dict(wall, bbox=bbox), 1.5)
    running = oa.offset_other_attrs(wall, 1.5)
    for _ in range(depth - 2):
        running = oa.offset_nested_offset_other_attrs(running, 1.0)
    return oa.offset_nested_offset_other_attrs(
        dict(running, bbox=bbox), 1.0)


class TestCombinedOffsetComposition:
    """Replaces the retired per-depth ``combined_offset_composes`` chain.

    Expectations were captured from main 3308a16 before this edit.
    """

    @pytest.mark.parametrize('family', FAMILIES)
    @pytest.mark.parametrize('depth', COMPOSE_DEPTHS)
    def test_unequal_wraps_sum_and_keep_analytic_params(
            self, oa, recorded, family, depth):
        row = _compose_row(recorded, 'compose', depth, family)
        deltas = compose_deltas(depth)
        assert row['deltas'] == deltas
        total = sum(deltas)
        geom = nest_wraps(maker(family)(), deltas)
        chain = oa._nested_offset_chain(geom)
        face = oa.occ_face_attrs(Face(geom))
        if depth == 1:
            assert chain is None
            assert row['chain'] == {'value': None}
        else:
            assert chain is not None
            _inner, combined = chain
            assert combined == pytest.approx(total)
            if depth <= 284:
                assert_close(row['chain'], {
                    'chain_inner': type(chain[0]).__name__,
                    'combined': total,
                })
            else:
                assert row['chain'] == {'value': None}
        if family == 'other':
            assert face['kind'] == 'other'
            assert face['offset'] == pytest.approx(total)
        elif depth == 1:
            assert 'offset' not in face
            if family == 'cone':
                assert face['apex'] != (1.0, 2.0, 3.0)
                assert face['half_angle'] == pytest.approx(0.3)
            if family == 'cylinder':
                assert face['radius'] == pytest.approx(10.0 + deltas[0])
        else:
            assert face['offset'] == pytest.approx(total)
            if family == 'cone':
                assert face['apex'] == (1.0, 2.0, 3.0)
                assert face['half_angle'] == pytest.approx(0.3)
            if family == 'cylinder':
                assert face['radius'] == pytest.approx(10.0)
                assert face['point'] == (4.0, 5.0, 6.0)
        if 'face' in row:
            assert_close(pack_attrs(oa, face), row['face'])
        if depth <= 284 and family == 'other' and depth >= 2:
            assert_close(row['exact_other_handle'], pack_attrs(oa, {
                'kind': 'other', 'offset': total,
            }))

    @pytest.mark.parametrize('family', FAMILIES)
    @pytest.mark.parametrize('deltas', (
        (0.5, -0.25, 0.1),
        (-0.4, -0.15),
        (0.5,),
        (-0.25,),
    ))
    def test_signed_deltas_sum(self, oa, family, deltas):
        """Negative and mixed-sign wraps accumulate, they do not drop."""
        total = sum(deltas)
        geom = nest_wraps(maker(family)(), deltas)
        chain = oa._nested_offset_chain(geom)
        face = oa.occ_face_attrs(Face(geom))
        if len(deltas) == 1:
            assert chain is None
            if family == 'cylinder':
                assert face['kind'] == 'cylinder'
                assert 'offset' not in face
                assert face['radius'] == pytest.approx(10.0 + deltas[0])
            elif family == 'cone':
                assert face['kind'] == 'cone'
                assert 'offset' not in face
                if deltas[0] > 0:
                    assert face['apex'] != (1.0, 2.0, 3.0)
            else:
                assert face['kind'] == 'other'
                assert face['offset'] == pytest.approx(total)
            return
        assert chain is not None
        assert chain[1] == pytest.approx(total)
        assert face['offset'] == pytest.approx(total)
        if family == 'cone':
            assert face['kind'] == 'cone'
            assert face['apex'] == (1.0, 2.0, 3.0)
            assert face['half_angle'] == pytest.approx(0.3)
        elif family == 'cylinder':
            assert face['kind'] == 'cylinder'
            assert face['radius'] == pytest.approx(10.0)
            assert face['point'] == (4.0, 5.0, 6.0)
        else:
            assert face['kind'] == 'other'


class TestReversedFaceOrientation:
    """REVERSED flips a plane normal. It does not flip the offset sign."""

    def test_reversed_plane_flips_normal_and_keeps_signed_offset(self, oa):
        deltas = (0.5, -0.25, 0.1)
        total = sum(deltas)
        geom = nest_wraps(Plane(), deltas)
        forward = oa.occ_face_attrs(Face(geom, orientation='FORWARD'))
        reversed_face = oa.occ_face_attrs(
            Face(geom, orientation='REVERSED'))
        assert forward['kind'] == 'plane'
        assert forward['offset'] == pytest.approx(total)
        assert forward['normal'] == (0.0, 0.0, 1.0)
        assert forward['point'] == (0.0, 0.0, 0.0)
        assert reversed_face['kind'] == 'plane'
        assert reversed_face['offset'] == pytest.approx(total)
        assert reversed_face['normal'] == (0.0, 0.0, -1.0)
        assert reversed_face['point'] == forward['point']

    def test_single_negative_offset_slides_opposite_the_normal(self, oa):
        geom = Offset(Plane(), -0.5)
        forward = oa.occ_face_attrs(Face(geom, orientation='FORWARD'))
        reversed_face = oa.occ_face_attrs(
            Face(geom, orientation='REVERSED'))
        assert forward['kind'] == 'plane'
        assert 'offset' not in forward
        assert forward['point'] == pytest.approx((0.0, 0.0, -0.5))
        assert forward['normal'] == (0.0, 0.0, 1.0)
        assert reversed_face['normal'] == (0.0, 0.0, -1.0)
        assert reversed_face['point'] == pytest.approx((0.0, 0.0, -0.5))


class TestConsecutiveTrimsBetweenWraps:
    """Two rectangular trims between every wrap, peeled before the offset."""

    @pytest.mark.parametrize('family', FAMILIES)
    @pytest.mark.parametrize('depth', COMPOSE_DEPTHS)
    def test_two_trims_do_not_drop_a_wrap(
            self, oa, recorded, family, depth):
        row = _compose_row(recorded, 'double_trim', depth, family)
        deltas = compose_deltas(depth)
        total = sum(deltas)
        geom = nest_wraps(maker(family)(), deltas, consecutive_trims=2)
        chain = oa._nested_offset_chain(geom)
        face = oa.occ_face_attrs(Face(geom))
        if depth == 1:
            # A single wrap is not a nest. The trims peel, and the
            # single-wrap path still classifies the basis.
            assert chain is None
            assert row['chain'] == {'value': None}
        else:
            assert chain is not None
            assert chain[1] == pytest.approx(total)
            if depth <= 284:
                assert row['chain']['combined'] == pytest.approx(total)
            else:
                assert row['chain'] == {'value': None}
        assert face is not None
        if family == 'other':
            assert face['kind'] == 'other'
            assert face['offset'] == pytest.approx(total)
        elif depth == 1:
            assert 'offset' not in face
        else:
            assert face['offset'] == pytest.approx(total)
            if family == 'cone':
                assert face['apex'] == (1.0, 2.0, 3.0)
            if family == 'cylinder':
                assert face['radius'] == pytest.approx(10.0)
        if 'face' in row:
            assert_close(pack_attrs(oa, face), row['face'])


class TestLeftoverWallFieldsAcrossBbox:
    """Retired ``leftover_fields_keep_the_wall_across_bbox`` chain.

    Wall fields (pull, circle, radius) and the face bbox match main.
    Two bboxes of one offset are the same surface. A different
    offset is not.
    """

    @pytest.mark.parametrize('depth', COMPOSE_DEPTHS)
    def test_wall_fields_and_bbox_match_main(self, oa, recorded, depth):
        from kenforma.geometry.step_import import _attrs_same_surface

        row = _compose_row(recorded, 'wall_bbox', depth)
        left = _fold_wall(oa, depth, WALL_BBOX_A)
        right = _fold_wall(oa, depth, WALL_BBOX_B)
        assert left is not None and right is not None
        assert left['bbox'] == WALL_BBOX_A
        assert right['bbox'] == WALL_BBOX_B
        assert left['offset'] == pytest.approx(wall_total(depth))
        assert right['offset'] == pytest.approx(wall_total(depth))
        for attrs in (left, right):
            assert attrs['kind'] == 'other'
            assert attrs['leftover'] == 'extrusion'
            assert attrs['center'] == WALL_CENTER
            assert attrs['axis'] == WALL_PULL
            assert attrs['circle_axis'] == WALL_CIRCLE_AXIS
            assert attrs['radius'] == pytest.approx(WALL_RADIUS)
        assert _attrs_same_surface(left, right)
        other = oa.offset_nested_offset_other_attrs(
            {k: v for k, v in left.items() if k != 'bbox'},
            left['offset'] + 1.0)
        # Adding again grows the offset; a different offset is
        # another wall. Depth 1's fold used offset_other, which
        # replaces, so compare against a strictly larger offset.
        assert not _attrs_same_surface(left, other)
        if row.get('missing_on_main'):
            assert depth > 284
            assert row['attrs_a'] == {'missing': True}
        else:
            assert_close(left, row['attrs_a'])
            assert_close(right, row['attrs_b'])
        # Geometric path: the same wall, read back off a face,
        # including the bbox the face carries.
        deltas = [1.5] + [1.0] * (depth - 1)
        geom = nest_wraps(ObliqueCircleExtrusion(), deltas)
        face = oa.occ_face_attrs(Face(geom, bbox=WALL_BBOX_A))
        assert face['kind'] == 'other'
        assert face['leftover'] == 'extrusion'
        assert face['center'] == WALL_CENTER
        assert face['axis'] == WALL_PULL
        assert face['circle_axis'] == WALL_CIRCLE_AXIS
        assert face['radius'] == pytest.approx(WALL_RADIUS)
        assert face['offset'] == pytest.approx(wall_total(depth))
        assert face['bbox'] == WALL_BBOX_A
        if 'face' in row:
            assert_close(
                {k: face[k] for k in face if k != 'bbox'},
                {k: row['face']['attrs'][k]
                 for k in row['face']['attrs'] if k != 'bbox'},
            )


def _public_attr_fn(oa, depth):
    """Per-depth public attrs function on main, or ``None`` past 284."""
    import inspect
    import re

    if depth == 1:
        return getattr(oa, 'offset_other_attrs', None)
    if depth < 2 or depth > 284:
        return None
    for name in dir(oa):
        if not name.endswith('_nested_offset_other_handle_as_analytic'):
            continue
        src = inspect.getsource(getattr(oa, name))
        match = re.search(r'min_wraps=(\d+)', src)
        if not match or int(match.group(1)) != depth:
            continue
        stem = name[len('_offset_'):-len('_handle_as_analytic')]
        return getattr(oa, f'offset_{stem}_attrs')
    return None


def _fold_wall_on(oa, depth, bbox):
    """Same fold as :func:`_fold_wall`, using main's per-depth def."""
    wall = oa.other_circle_extrusion_leftover_attrs(
        WALL_CENTER, WALL_CIRCLE_AXIS, WALL_PULL, WALL_RADIUS)
    if depth == 1:
        fn = _public_attr_fn(oa, 1)
        return None if fn is None else fn(dict(wall, bbox=bbox), 1.5)
    running = oa.offset_other_attrs(wall, 1.5)
    for step in range(2, depth):
        fn = _public_attr_fn(oa, step)
        if fn is None:
            return None
        running = fn(running, 1.0)
    fn = _public_attr_fn(oa, depth)
    if fn is None:
        return None
    return fn(dict(running, bbox=bbox), 1.0)


def capture_composition_rows(oa):
    """Record main's composition, double-trim, and wall-bbox results."""
    rows = []
    for family in FAMILIES:
        for depth in COMPOSE_DEPTHS:
            deltas = compose_deltas(depth)
            for case, trims in (('compose', 0), ('double_trim', 2)):
                geom = nest_wraps(
                    maker(family)(), deltas, consecutive_trims=trims)
                chain = oa._nested_offset_chain(geom)
                if chain is None:
                    chain_pack = {'value': None}
                else:
                    chain_pack = {
                        'chain_inner': type(chain[0]).__name__,
                        'combined': chain[1],
                    }
                row = {
                    'case': case,
                    'family': family,
                    'depth': depth,
                    'deltas': deltas,
                    'chain': chain_pack,
                }
                measure_face = False
                if family == 'other':
                    measure_face = depth <= 3
                else:
                    measure_face = depth <= 284
                if measure_face:
                    row['face'] = pack_attrs(
                        oa, oa.occ_face_attrs(Face(geom)))
                if family == 'other' and 2 <= depth <= 284:
                    fn = None
                    import inspect
                    import re
                    for name in dir(oa):
                        if not name.endswith(
                                '_nested_offset_other_handle_as_analytic'):
                            continue
                        src = inspect.getsource(getattr(oa, name))
                        match = re.search(r'min_wraps=(\d+)', src)
                        has_max = re.search(r'max_wraps=\d+', src)
                        if (match and int(match.group(1)) == depth
                                and (has_max or depth == 284)):
                            fn = getattr(oa, name)
                            break
                    if fn is not None:
                        row['exact_other_handle'] = pack_attrs(
                            oa, fn(geom, None))
                rows.append(row)
                print(case, family, depth, chain_pack, flush=True)
    for depth in COMPOSE_DEPTHS:
        left = _fold_wall_on(oa, depth, WALL_BBOX_A)
        right = _fold_wall_on(oa, depth, WALL_BBOX_B)
        row = {
            'case': 'wall_bbox',
            'depth': depth,
            'missing_on_main': left is None,
        }
        if left is None:
            row['attrs_a'] = {'missing': True}
            row['attrs_b'] = {'missing': True}
        else:
            row['attrs_a'] = _freeze_all(left)
            row['attrs_b'] = _freeze_all(right)
            deltas = [1.5] + [1.0] * (depth - 1)
            geom = nest_wraps(ObliqueCircleExtrusion(), deltas)
            if depth <= 3:
                row['face'] = pack_attrs(
                    oa, oa.occ_face_attrs(Face(geom, bbox=WALL_BBOX_A)))
        rows.append(row)
        print('wall', depth, 'missing' if left is None else left.get('offset'),
              flush=True)
    return rows


def _load_occ_attrs_at_commit(commit):
    """Load ``occ_attrs.py`` from ``commit``, not from the checkout."""
    import tempfile

    blob = subprocess.check_output(
        ['git', 'rev-parse', f'{commit}:kenforma/drawing/binding/occ_attrs.py'],
        cwd=REPO, text=True).strip()
    if not blob.startswith(MAIN_OCC_ATTRS_BLOB_PREFIX):
        raise SystemExit(
            f'occ_attrs at {commit} is blob {blob}, expected prefix '
            f'{MAIN_OCC_ATTRS_BLOB_PREFIX}')
    source = subprocess.check_output(
        ['git', 'show', f'{commit}:kenforma/drawing/binding/occ_attrs.py'],
        cwd=REPO)
    directory = Path(tempfile.mkdtemp(prefix='occ_attrs_3308_'))
    path = directory / 'occ_attrs.py'
    path.write_bytes(source)
    install_fake_occ()
    name = 'occ_attrs_main_3308a16'
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod, blob


def _capture_main():
    """Rewrite the expectation JSON from commit 3308a16.

    Run from the repo root::

        python3 tests/test_occ_attrs_nest_loop.py
    """
    oa, blob = _load_occ_attrs_at_commit(MAIN_OCC_ATTRS_COMMIT)
    rows = capture_rows(oa)
    composition = capture_composition_rows(oa)
    payload = {
        'source_commit': MAIN_OCC_ATTRS_COMMIT,
        'occ_attrs_blob': blob,
        'branch_base': '4a7f8c560cd3529c49437483efff0836989c8ba5',
        'note': (
            'Synthetic duck-typed surfaces, captured from occ_attrs '
            f'at {MAIN_OCC_ATTRS_COMMIT} (blob {blob}), not from the '
            'checkout under test. That blob is the same file as main '
            'through 6af154c4. Full other dispatch is live through '
            f'depth {_LIVE_OTHER_DISPATCH_LIMIT}; depths '
            f'{_LIVE_OTHER_DISPATCH_LIMIT + 1}-45 record the per-depth '
            'handle after that live face matched it. pythonocc-core '
            'was not used; real OCC faces were not captured. Regenerate '
            'with: python3 tests/test_occ_attrs_nest_loop.py'
        ),
        'delta_mm': DELTA,
        'rows': rows,
        'composition_source_commit': MAIN_OCC_ATTRS_COMMIT,
        'composition': composition,
    }
    EXPECTATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    EXPECTATION_PATH.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
    print('wrote', EXPECTATION_PATH, 'rows', len(rows),
          'composition', len(composition))


def _load_occ_attrs_module():
    """The peel-loop module, without installing the synthetic OCC."""
    name = 'occ_attrs_nest_loop_under_test'
    if name in sys.modules:
        return sys.modules[name]
    return _exec_occ_attrs_alias(name)


class _real_pythonocc_modules:
    """Drop a synthetic OCC so the real package can import."""

    def __enter__(self):
        self._saved = {}
        for key in list(sys.modules):
            if key == 'OCC' or key.startswith('OCC.'):
                self._saved[key] = sys.modules.pop(key)
        return self

    def __exit__(self, exc_type, exc, tb):
        for key in list(sys.modules):
            if key == 'OCC' or key.startswith('OCC.'):
                del sys.modules[key]
        sys.modules.update(self._saved)
        return False


def _occ_offset(surf, delta):
    from OCC.Core.Geom import Geom_OffsetSurface
    try:
        return Geom_OffsetSurface(surf, delta)
    except TypeError:
        return Geom_OffsetSurface(surf, delta, True)


def _occ_trim(surf, u0, u1, v0, v1):
    from OCC.Core.Geom import Geom_RectangularTrimmedSurface
    try:
        return Geom_RectangularTrimmedSurface(surf, u0, u1, v0, v1)
    except TypeError:
        return Geom_RectangularTrimmedSurface(
            surf, u0, u1, v0, v1, True, True)


def _occ_face(surf, u0, u1, v0, v1):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    try:
        made = BRepBuilderAPI_MakeFace(surf, u0, u1, v0, v1, 1e-6)
    except TypeError:
        made = BRepBuilderAPI_MakeFace(surf, u0, u1, v0, v1)
    if not made.IsDone():
        raise AssertionError('MakeFace failed for a real offset surface')
    return made.Face()


def _occ_type_name(geom):
    return str(geom.DynamicType().Name())


def _occ_downcast(geom, type_token, cls):
    """DownCast ``geom`` when its dynamic type names ``type_token``.

    pythonocc 7.9 and 8.0 raise if you DownCast a cylinder onto
    ``Geom_OffsetSurface``. Check the type first, then DownCast,
    the same order as ``_downcast_named``. A non-match is the
    non-offset case and returns ``None``.
    """
    if type_token not in _occ_type_name(geom):
        return None
    try:
        handle = cls.DownCast(geom)
    except Exception:
        return None
    if handle is None:
        return None
    is_null = getattr(handle, 'IsNull', None)
    if callable(is_null):
        try:
            if is_null():
                return None
        except Exception:
            return None
    return handle


def _peeled_basis_name(geom):
    """Innermost basis type after peeling offset and trim wraps.

    ``BasisSurface()`` returns a bare ``Geom_Surface``, which has
    no ``BasisSurface`` method. DownCast to the concrete class
    before calling it again. A surface that is neither an offset
    nor a trim is itself.
    """
    from OCC.Core.Geom import Geom_OffsetSurface
    from OCC.Core.Geom import Geom_RectangularTrimmedSurface

    current = geom
    for _ in range(8):
        offset = _occ_downcast(current, 'Offset', Geom_OffsetSurface)
        if offset is not None:
            current = offset.BasisSurface()
            continue
        trimmed = _occ_downcast(
            current, 'Trimmed', Geom_RectangularTrimmedSurface)
        if trimmed is not None:
            current = trimmed.BasisSurface()
            continue
        return _occ_type_name(current)
    raise AssertionError('offset/trim peel did not finish')


def _set_basis(offset, basis):
    try:
        offset.SetBasisSurface(basis, True)
    except TypeError:
        offset.SetBasisSurface(basis)


def _oblique_circle_extrusion():
    """Circle in the XY plane, pulled along a non-parallel vector.

    Named cylinder leftover refuses this (pull is not // the
    circle axis). Wave 178 stamps kind ``other``, leftover
    ``extrusion``, and the offset. Not the bbox-only fallback.
    """
    from OCC.Core.Geom import Geom_Circle, Geom_SurfaceOfLinearExtrusion
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    circ = Geom_Circle(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 10.0)
    pull = gp_Vec(4.0, 0.0, 12.0)
    return Geom_SurfaceOfLinearExtrusion(circ, gp_Dir(pull))


def _bicubic_patch():
    """Degree-3 single-span patch with irregular pole heights.

    A bilinear 2×2 patch is a hyperbolic paraboloid. This one is
    not ruled and not a quadric. ``occ_face_attrs`` names a
    single-span bicubic ``bezier_surface`` (Wave 161) and keeps
    the offset. It does not report ``other``. Only the bbox-only
    fallback (no readable surface) is an ``other`` with no offset.
    A Wave 178 oblique circle extrusion is ``other`` and carries
    the offset.
    """
    import math as _math
    from OCC.Core.Geom import Geom_BSplineSurface
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCC.Core.TColgp import TColgp_Array2OfPnt
    from OCC.Core.gp import gp_Pnt

    nu = nv = 4
    degree = 3
    poles = TColgp_Array2OfPnt(1, nu, 1, nv)
    for i in range(1, nu + 1):
        for j in range(1, nv + 1):
            height = ((i * 3 + j * 5) % 7) * 0.7 + (i * j % 3) * 0.4
            height += 0.15 * _math.sin(i * 1.7) * _math.cos(j * 1.3)
            poles.SetValue(i, j, gp_Pnt(float(i) * 3.0, float(j) * 2.5, height))
    knots = TColStd_Array1OfReal(1, 2)
    knots.SetValue(1, 0.0)
    knots.SetValue(2, 1.0)
    mults = TColStd_Array1OfInteger(1, 2)
    mults.SetValue(1, degree + 1)
    mults.SetValue(2, degree + 1)
    patch = Geom_BSplineSurface(
        poles, knots, knots, mults, mults, degree, degree, False, False)
    assert patch.UDegree() == degree and patch.VDegree() == degree
    assert patch.NbUPoles() == nu and patch.NbVPoles() == nv
    return patch


def _assert_collapsed_offset_face(oa, label, geom, u0, u1, v0, v1, total):
    """OCCT 7.9 / 8.0.1 collapse every nest to one wrap of ``total``.

    Measured on pythonocc 7.9.3: ``Offset(Offset)`` and
    ``SetBasisSurface(Trim(Offset))`` both become one wrap.
    The cylinder grows to radius 10.75. The cone keeps kind
    ``cone``. The bicubic is ``bezier_surface`` with offset 0.75.
    The oblique circle extrusion is kind ``other`` (Wave 178)
    with leftover ``extrusion`` and offset 0.75. Only the
    bbox-only fallback has no offset.
    """
    basis_name = _peeled_basis_name(geom)
    assert 'Offset' not in basis_name, (label, basis_name)
    assert geom.Offset() == pytest.approx(total)
    face = oa.occ_face_attrs(_occ_face(geom, u0, u1, v0, v1))
    if label == 'cylinder':
        assert basis_name == 'Geom_CylindricalSurface'
        assert face['kind'] == 'cylinder'
        assert 'offset' not in face
        assert face['radius'] == pytest.approx(10.0 + total)
    elif label == 'cone':
        assert basis_name == 'Geom_ConicalSurface'
        assert face['kind'] == 'cone'
        assert 'offset' not in face
    elif label == 'other':
        # Wave 178 leftover extrusion. The collapsed wrap keeps
        # the offset. The bbox-only fallback is the path with none.
        assert basis_name == 'Geom_SurfaceOfLinearExtrusion'
        assert face['kind'] == 'other'
        assert face['leftover'] == 'extrusion'
        assert face['offset'] == pytest.approx(total)
        assert face.get('radius') == pytest.approx(10.0)
    else:
        assert basis_name == 'Geom_BSplineSurface'
        assert face['kind'] == 'bezier_surface'
        assert face['offset'] == pytest.approx(total)


def _assert_real_occ_offset_faces(oa):
    """Both construction paths collapse. Faces match the single wrap."""
    import math as _math
    from OCC.Core.Geom import Geom_CylindricalSurface, Geom_ConicalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    cylinder = Geom_CylindricalSurface(origin, 10.0)
    try:
        cone = Geom_ConicalSurface(origin, 0.3, 2.0)
    except TypeError:
        from OCC.Core.gp import gp_Cone
        cone = Geom_ConicalSurface(gp_Cone(origin, 0.3, 2.0))
    inner_d, outer_d = 0.25, 0.50
    total = inner_d + outer_d
    samples = (
        ('cylinder', cylinder, 0.0, 2.0 * _math.pi / 3.0, 0.0, 12.0),
        ('cone', cone, 0.0, 2.0 * _math.pi / 3.0, 0.0, 8.0),
        ('bicubic', _bicubic_patch(), 0.0, 1.0, 0.0, 1.0),
        ('other', _oblique_circle_extrusion(), 0.0, _math.pi, 0.0, 1.0),
    )
    for label, basis, u0, u1, v0, v1 in samples:
        collapsed = _occ_offset(_occ_offset(basis, inner_d), outer_d)
        _assert_collapsed_offset_face(
            oa, label, collapsed, u0, u1, v0, v1, total)
        outer = _occ_offset(basis, outer_d)
        _set_basis(outer, _occ_trim(
            _occ_offset(basis, inner_d), u0, u1, v0, v1))
        _assert_collapsed_offset_face(
            oa, label, outer, u0, u1, v0, v1, total)


STEP_PINNED_DEPTHS = (1, 2, 3, 45, 46, 50, 284, 285)


def test_step_classify_matches_peel_loop_at_pinned_depths():
    """STEP classify agrees with the peel loop on synthetic chains.

    Runs in a child interpreter so the fake OCC stand-in cannot
    leak into the rest of the suite. Depths are the S6b set.
    A cone or cylinder is not this leftover, so classify is None.
    An extrusion nest of depth >= 2 is ``other`` with the summed
    offset. Depth 1 is a single wrap: the nested handle misses
    and the face binder still reports ``other``.
    """
    import textwrap

    script = textwrap.dedent(
        '''
        from tests.test_occ_attrs_nest_loop import (
            Cone, Cylinder, Extrusion, Face, install_fake_occ, nest,
        )
        install_fake_occ()
        from kenforma.drawing.binding import occ_attrs as oa
        from kenforma.export.step import (
            _classify_offset_nested_offset_other_face,
            _solid_equivalent_to_offset_nested_offset_other_leftover,
        )
        depths = __PINNED_DEPTHS__
        for depth in depths:
            for maker in (Extrusion,):
                geom = nest(maker(), depth)
                face = Face(geom)
                classified = _classify_offset_nested_offset_other_face(face)
                peeled = oa._offset_nested_offset_other_handle_as_analytic(
                    geom, None)
                bound = oa.occ_face_attrs(face)
                assert bound['kind'] == 'other', (depth, bound)
                assert bound['offset'] == 0.25 * depth
                if depth == 1:
                    assert peeled is None
                else:
                    assert peeled['kind'] == 'other'
                    assert peeled['offset'] == 0.25 * depth
                assert classified['kind'] == 'other'
                assert classified['offset'] == 0.25 * depth
                assert _solid_equivalent_to_offset_nested_offset_other_leftover(
                    classified, face) is None
            for maker in (Cone, Cylinder):
                geom = nest(maker(), depth)
                face = Face(geom)
                assert _classify_offset_nested_offset_other_face(face) is None
        print('step-classify-ok', len(depths))
        '''
    ).replace('__PINNED_DEPTHS__', repr(STEP_PINNED_DEPTHS))
    proc = subprocess.run(
        [sys.executable, '-c', script],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'step-classify-ok 8' in proc.stdout


if __name__ == '__main__':
    _capture_main()
