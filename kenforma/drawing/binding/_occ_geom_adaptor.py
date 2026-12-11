"""Extracted OCC surface attribute helpers (_occ_geom_adaptor)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _apply_plane_face_orientation(occ_face, predicted):
    """Flip an offset-plane normal when the face is REVERSED."""
    if predicted is None or predicted.get('kind') != 'plane':
        return predicted
    from OCC.Core.TopAbs import TopAbs_REVERSED
    try:
        reversed_face = occ_face.Orientation() == TopAbs_REVERSED
    except Exception:
        reversed_face = False
    if not reversed_face:
        return predicted
    normal = predicted.get('normal')
    if normal is None:
        return predicted
    out = dict(predicted)
    out['normal'] = tuple(-float(c) for c in normal)
    return out


def _face_geom_surface(occ_face):
    """``BRep_Tool.Surface`` of a face, location applied once, or ``None``.

    #2668: ``_face_geom_surface`` once applied the location twice
    (θ read as 2θ); it now applies it once.

    One-argument ``BRep_Tool.Surface(face)`` already returns a copy
    with the face location applied (see ``_OCC_FACE_ATTRS_CACHE``
    and ``_surface_and_location``).
    A pattern copy carries that placement as a location and nothing
    else. Transforming the copy by ``face.Location()`` again reads
    the instance at twice its angle.
    """
    from OCC.Core.BRep import BRep_Tool

    try:
        geom = BRep_Tool.Surface(occ_face)
    except Exception:
        return None
    if not _oa._handle_alive(geom):
        return None
    return geom


def _adaptor_stored_surface(surf):
    """Underlying ``Geom_Surface`` from a ``BRepAdaptor_Surface``."""
    getter = getattr(surf, 'Surface', None)
    if not callable(getter):
        return None
    try:
        geom = getter()
    except Exception:
        return None
    return geom if _oa._handle_alive(geom) else None


def _adaptor_offset_distance(surf):
    """Signed offset (mm) from a ``BRepAdaptor_Surface``, or ``None``."""
    for name in ('OffsetValue', 'Offset'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            value = getter()
        except Exception:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _adaptor_offset_basis(surf):
    """Basis surface from a ``BRepAdaptor_Surface``, or ``None``.

    Only ``BasisSurface`` — ``Surface`` on the adaptor is the
    stored leftover (often a rectangular trim of the offset)
    and is handled separately.
    """
    getter = getattr(surf, 'BasisSurface', None)
    if not callable(getter):
        return None
    try:
        return getter()
    except Exception:
        return None


def _geom_from_maybe_adaptor(obj):
    """``Geom_Surface`` from an adaptor wrap, or ``obj`` itself."""
    if obj is None:
        return None
    getter = getattr(obj, 'Surface', None)
    if callable(getter):
        try:
            geom = getter()
        except Exception:
            geom = None
        if _oa._handle_alive(geom):
            return geom
    return obj


def _peel_trimmed_surface(geom, *, _depth: int = 0):
    """``RectangularTrimmedSurface.BasisSurface`` until not a trim.

    ``Geom_OffsetSurface`` also has ``BasisSurface`` — do not
    peel that here. Depth-capped. Missing wraps return ``geom``.
    """
    if geom is None or _depth > 6:
        return geom
    trimmed = _oa._downcast_rectangular_trimmed(geom)
    if trimmed is None:
        return geom
    getter = getattr(trimmed, 'BasisSurface', None)
    if not callable(getter):
        return geom
    try:
        inner = getter()
    except Exception:
        return geom
    if not _oa._handle_alive(inner):
        return geom
    return _oa._peel_trimmed_surface(inner, _depth=_depth + 1)


def _geom_dynamic_name(geom) -> str:
    """``Standard_Type.Name`` of a geom handle, or ``''``."""
    if geom is None:
        return ''
    try:
        dyn = geom.DynamicType()
    except Exception:
        return ''
    if dyn is None:
        return ''
    try:
        name = dyn.Name()
    except Exception:
        return ''
    return str(name) if name is not None else ''


def _handle_alive(obj) -> bool:
    """False for ``None`` / a null OCC handle."""
    if obj is None:
        return False
    try:
        if obj.IsNull():
            return False
    except Exception:
        pass
    return True


def _downcast_named(geom, class_name: str, type_token: str):
    """DownCast ``geom`` to ``OCC.Core.Geom.<class_name>``, or ``None``.

    Check ``DynamicType`` before DownCast — pythonocc can crash
    on a mismatched handle (issue #1366). ``hasattr`` is the
    fallback when DynamicType is missing.
    """
    if not _oa._handle_alive(geom):
        return None
    name = _oa._geom_dynamic_name(geom)
    looks_like = bool(name) and type_token in name
    if name and not looks_like:
        return None
    try:
        from OCC.Core import Geom as _Geom
        cls = getattr(_Geom, class_name, None)
        down = getattr(cls, 'DownCast', None) if cls is not None else None
        if callable(down):
            handle = down(geom)
            if _oa._handle_alive(handle):
                return handle
    except Exception:
        pass
    if looks_like:
        return geom
    return None


def _downcast_offset_surface(geom):
    """``Geom_OffsetSurface`` handle, or ``None``."""
    handle = _oa._downcast_named(geom, 'Geom_OffsetSurface', 'OffsetSurface')
    if handle is not None:
        return handle
    # DynamicType missing: Offset + BasisSurface is the leftover.
    if (callable(getattr(geom, 'Offset', None))
            and callable(getattr(geom, 'BasisSurface', None))
            and not callable(getattr(geom, 'UTrim', None))):
        return geom
    return None


def _downcast_rectangular_trimmed(geom):
    """``Geom_RectangularTrimmedSurface`` handle, or ``None``.

    Wave 140: ``MakeFace`` leftovers expose ``BasisSurface`` +
    ``Bounds``. Prefer a DownCast when DynamicType names the
    trim; when the name is an opaque handle, still peel — a
    ``Geom_OffsetSurface`` is excluded by ``Offset``.
    """
    handle = _oa._downcast_named(
        geom, 'Geom_RectangularTrimmedSurface', 'RectangularTrimmed')
    if handle is not None:
        return handle
    if (callable(getattr(geom, 'BasisSurface', None))
            and callable(getattr(geom, 'Bounds', None))
            and not callable(getattr(geom, 'Offset', None))):
        name = _oa._geom_dynamic_name(geom)
        if name and 'Offset' in name:
            return None
        if name and (
                'BSpline' in name or 'Bezier' in name
                or 'Revolution' in name or 'Extrusion' in name):
            return None
        return geom
    return None


def _offset_equivalent_surface(offset_h):
    """Canonic equivalent of an OffsetSurface, or ``None``.

    ``Geom_OffsetSurface.Surface()`` returns the plane / cylinder
    / cone / sphere / torus with the offset already applied when the
    basis is canonic. Do not apply the offset again.
    """
    getter = getattr(offset_h, 'Surface', None)
    if not callable(getter):
        return None
    try:
        equiv = getter()
    except Exception:
        return None
    if not _oa._handle_alive(equiv):
        return None
    # Refuse a self-return that would recurse.
    try:
        if equiv.IsEqual(offset_h):
            return None
    except Exception:
        pass
    name = _oa._geom_dynamic_name(equiv)
    if name and 'OffsetSurface' in name:
        return None
    return equiv


def _offset_distance(geom):
    """Signed offset from a ``Geom_OffsetSurface``, or ``None``."""
    getter = getattr(geom, 'Offset', None)
    if not callable(getter):
        return None
    try:
        return float(getter())
    except Exception:
        return None


def _offset_basis_surface(geom):
    """Basis surface of a ``Geom_OffsetSurface``, or ``None``."""
    getter = getattr(geom, 'BasisSurface', None)
    if not callable(getter):
        return None
    try:
        basis = getter()
    except Exception:
        return None
    return basis if _oa._handle_alive(basis) else None
