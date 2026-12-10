"""Located instances: one TShape, a ``TopLoc_Location`` per copy.

``BRepBuilderAPI_Transform(..., copy=False)`` shares the seed B-rep and
stores the placement as a location. STEP assembly export uses that to
share one prototype per unique part. Drawing HLR locates each
evaluated compound the same way, but still evaluates each instance, so
those copies do not share a TShape across instances.

``copy=True`` deep-copies the B-rep. Boolean inputs stay on that path
until a shared TShape is proven safe under BOPAlgo.

#2668: ``_face_geom_surface`` once applied the location twice (θ read
as 2θ); it now applies it once. This module does not fix a new 2θ
bug. :mod:`kenforma.drawing.binding.occ_attrs` keys the composed
location by a 3×4 fingerprint, not ``HashCode()`` without an upper
bound, so a located copy is its own cache station.

``IsSame`` is TShape plus Location. ``IsPartner`` is TShape only.
"""

from __future__ import annotations

from typing import Optional

#: Decimal places on the 3×4 fingerprint. 1e-9 mm is tighter than the
#: fuse inclusion slack and still stable across pythonocc 7 / 8.
LOCATION_FINGERPRINT_DIGITS = 9


def fingerprint_matrix(rows, *, ndigits: int = LOCATION_FINGERPRINT_DIGITS):
    """Hashable 3×4 of floats, each rounded to ``ndigits``.

    The input is any 3×4 of numbers (a ``gp_Trsf`` dump, a test
    fixture). Two placements that differ by less than half a quantum
    share a key; two that differ by more do not.
    """
    return tuple(
        tuple(round(float(value), ndigits) for value in row)
        for row in rows
    )


def location_matrix(loc):
    """The composed 3×4 of a ``TopLoc_Location`` or ``gp_Trsf``.

    ``TopLoc_Location.HashCode()`` without an upper bound is a weak
    key: pythonocc 7 and 8 disagree on the default, and two distinct
    placements can collide. The matrix is the placement itself.
    ``Value(row, col)`` is 1-indexed, rows 1..3, columns 1..4.
    """
    trsf = loc
    getter = getattr(loc, 'Transformation', None)
    if callable(getter):
        trsf = getter()
    value = getattr(trsf, 'Value', None)
    if not callable(value):
        raise TypeError(
            f'location_matrix expected TopLoc_Location or gp_Trsf, '
            f'got {type(loc).__name__}'
        )
    return tuple(
        tuple(float(value(row, col)) for col in range(1, 5))
        for row in range(1, 4)
    )


def location_fingerprint(loc, *, ndigits: int = LOCATION_FINGERPRINT_DIGITS):
    """Hashable 3×4 of the composed placement, rounded."""
    return fingerprint_matrix(location_matrix(loc), ndigits=ndigits)


def gp_trsf_from_matrix(matrix):
    """A ``gp_Trsf`` from a 4×4 whose translation is already in mm."""
    from OCC.Core.gp import gp_Trsf

    trsf = gp_Trsf()
    trsf.SetValues(
        float(matrix[0][0]), float(matrix[0][1]), float(matrix[0][2]),
        float(matrix[0][3]),
        float(matrix[1][0]), float(matrix[1][1]), float(matrix[1][2]),
        float(matrix[1][3]),
        float(matrix[2][0]), float(matrix[2][1]), float(matrix[2][2]),
        float(matrix[2][3]),
    )
    return trsf


def gp_trsf_from_si_matrix(matrix):
    """A ``gp_Trsf`` from a 4×4 whose translation is SI metres.

    FeatureEvaluator solids are millimetres; ``PartInstance.transform``
    and ``Part._pose`` are metres. Only the translation column is
    scaled.
    """
    return gp_trsf_from_matrix((
        (matrix[0][0], matrix[0][1], matrix[0][2],
         float(matrix[0][3]) * 1000.0),
        (matrix[1][0], matrix[1][1], matrix[1][2],
         float(matrix[1][3]) * 1000.0),
        (matrix[2][0], matrix[2][1], matrix[2][2],
         float(matrix[2][3]) * 1000.0),
    ))


class LocatedTransform:
    """One ``BRepBuilderAPI_Transform``, with the ``gp_Trsf`` kept.

    ``Modified`` is empty on a location-only (``copy=False``) move:
    the TShape did not change. :meth:`counterpart_face` then falls
    back to ``face.Moved``. Face names stay bound in the part-local
    frame and are mapped here; do not re-index the moved compound.
    """

    def __init__(self, shape, trsf, *, copy: bool = False):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

        self.trsf = trsf
        self.copy = copy
        self.op = BRepBuilderAPI_Transform(shape, trsf, copy)
        if not self.op.IsDone():
            raise RuntimeError('located transform failed')
        self.shape = self.op.Shape()

    def counterpart_face(self, occ_face):
        return counterpart_face(self.op, occ_face, self.trsf)


def locate(shape, trsf, *, copy: bool = False) -> LocatedTransform:
    """Apply ``trsf``. ``copy=False`` shares the TShape (display/export)."""
    return LocatedTransform(shape, trsf, copy=copy)


def locate_shape(shape, trsf, *, copy: bool = False):
    """The moved shape. Boolean inputs must pass ``copy=True``."""
    return locate(shape, trsf, copy=copy).shape


def counterpart_face(xform, occ_face, trsf=None):
    """The transformed counterpart of ``occ_face``, or ``None``.

    Tries ``Modified``, then ``ModifiedShape``, then ``face.Moved``.
    None rather than a guess: an unbound face costs a symbolic
    anchor, and a wrong one costs a dimension pointing at another
    part.
    """
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    op = getattr(xform, 'op', xform)
    try:
        modified = op.Modified(occ_face)
        if modified.Size() > 0:
            return topods.Face(modified.First())
    except Exception:
        pass
    try:
        shaped = op.ModifiedShape(occ_face)
        if shaped is not None and not shaped.IsNull():
            return topods.Face(shaped)
    except Exception:
        pass
    if trsf is None:
        trsf = getattr(xform, 'trsf', None)
    if trsf is None:
        for name in ('Trsf', 'Transformation'):
            getter = getattr(op, name, None)
            if not callable(getter):
                continue
            try:
                trsf = getter()
                break
            except Exception:
                trsf = None
    if trsf is None:
        return None
    try:
        moved = occ_face.Moved(TopLoc_Location(trsf))
        return topods.Face(moved)
    except Exception:
        return None


def shapes_share_tshape(left, right) -> Optional[bool]:
    """True when both wrappers point at the same TShape.

    ``None`` when the pointer cannot be read (stand-in OCC, a null
    shape). Tests use this to pin instancing; production readers
    should not.
    """
    try:
        return int(left.TShape().this) == int(right.TShape().this)
    except Exception:
        return None
