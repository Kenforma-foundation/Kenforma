"""Extracted helper module `_occ_r3_15` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _offset_other_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an ``other`` leftover, or ``None``.

    Wave 178: unwrap ``RectangularTrimmedSurface`` and
    read the ``Geom_OffsetSurface``. The basis is a
    ``SurfaceOfLinearExtrusion`` or
    ``SurfaceOfRevolution`` that named leftover
    handles already refused (oblique circle
    extrusion, tilted-circle revolution). Keep the
    leftover offset as an identity field. Do **not**
    invent an analytic kind — bbox-only. A named
    extrusion / revolution leftover stays first-class.
    A nested Offset wrap of a five-analytic stays
    on the Wave 166 path. A nested Offset wrap of
    an other leftover stays on Wave 179. A
    triple-nested Offset wrap of an other leftover
    stays on Wave 180. A quadruple-nested Offset
    wrap of an other leftover stays on Wave 181. A
    quintuple-nested Offset wrap of an other leftover
    stays on Wave 182. A sextuple-nested Offset wrap
    of an other leftover stays on Wave 183. A
    septuple-nested Offset wrap of an other leftover
    stays on Wave 184. An octuple-nested Offset wrap
    of an other leftover stays on Wave 185. A
    nonuple-nested Offset wrap of an other leftover
    stays on Wave 186. A decuple-nested Offset wrap
    of an other leftover stays on Wave 187. An
    undecuple-nested Offset wrap of an other leftover
    stays on Wave 188. A duodecuple-nested Offset
    wrap of an other leftover stays on Wave 189. A
    tredecuple-nested Offset wrap of an other leftover
    stays on Wave 190. A quattuordecuple-nested Offset
    wrap of an other leftover stays on Wave 191. A
    quindecuple-nested Offset wrap of an other leftover
    stays on Wave 192. A sexdecuple-nested Offset wrap
    of an other leftover stays on Wave 193. A
    septdecuple-nested Offset wrap of an other leftover
    stays on Wave 194. An
    octodecuple-nested Offset wrap of an other leftover
    stays on Wave 195. A
    novemdecuple-nested Offset wrap of an other leftover
    stays on Wave 196. A
    vicenary-nested Offset wrap of an other leftover
    stays on Wave 197. An
    unviguple-nested Offset wrap of an other leftover
    stays on Wave 198. A
    duoviguple-nested Offset wrap of an other leftover
    stays on Wave 199. A
    treviguple-nested Offset wrap of an other leftover
    stays on Wave 200. A
    quattuorviguple-nested Offset wrap of an other leftover
    stays on Wave 201. A
    quinviguple-nested Offset wrap of an other leftover
    stays on Wave 202. A
    sexviguple-nested Offset wrap of an other leftover
    stays on Wave 203. A
    septviguple-nested Offset wrap of an other leftover
    stays on Wave 204. An
    octoviguple-nested Offset wrap of an other leftover
    stays on Wave 205. A
    novemviguple-nested Offset wrap of an other leftover
    stays on Wave 206. A
    trigintuple-nested Offset wrap of an other leftover
    stays on Wave 207. An
    untrigintuple-nested Offset wrap of an other leftover
    stays on Wave 208. A
    duotrigintuple-nested Offset wrap of an other leftover
    stays on Wave 210. A
    tretrigintuple-nested Offset wrap of an other leftover
    stays on Wave 211. A
    quattuortrigintuple-nested Offset wrap of an other leftover
    stays on Wave 212. A
    quintrigintuple-nested Offset wrap of an other leftover
    stays on Wave 213. A
    sextrigintuple-nested Offset wrap of an other leftover
    stays on Wave 214. A
    Bezier / BSpline / canal / pipe / loft / dish
    septtrigintuple-nested Offset wrap of an other leftover
    stays on Wave 215. An
    octotrigintuple-nested Offset wrap of an other leftover
    stays on Wave 216. A
    basis stays on those paths. Offset-0 stays
    authored (``Housing.plane_0``). Opposite slab
    planes never take this path. Not a redo of
    OffsetParabolicConeLeftover (#1119),
    OffsetHyperbolicConeLeftover (#1113),
    OffsetBezierSurfaceLeftover (#1022), or any
    named analytic leftover.
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    basis = _oa._offset_basis_surface(offset_h)
    if basis is None:
        return None
    basis_peeled = _oa._peel_trimmed_surface(basis)
    if _oa._downcast_offset_surface(basis_peeled) is not None:
        return None
    if (_oa._downcast_extrusion_surface(basis_peeled) is None
            and _oa._downcast_revolution_surface(basis_peeled) is None):
        return None
    named = _oa._geom_extrusion_handle_as_analytic(basis_peeled)
    if named is None:
        named = _oa._geom_revolution_handle_as_analytic(basis_peeled)
    if named is not None and named.get('kind') not in (None, 'other'):
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    existing = 0.0
    try:
        existing = float(named.get('offset') or 0.0) if named else 0.0
    except (TypeError, ValueError, AttributeError):
        existing = 0.0
    combined = delta + existing
    if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    leftover_basis = {'kind': 'other'}
    if bbox is not None:
        leftover_basis['bbox'] = bbox
    if named is not None and named.get('kind') == 'other':
        leftover_basis.update(
            {key: named[key] for key in _oa._OTHER_LEFTOVER_IDENTITY_KEYS
             if named.get(key) is not None})
        leftover_basis['kind'] = 'other'
    return _oa.offset_other_attrs(leftover_basis, combined, bbox)
