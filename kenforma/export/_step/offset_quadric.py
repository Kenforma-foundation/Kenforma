"""Offset leftover canonicalization for quadrics, nests, and booleans."""

from __future__ import annotations

from kenforma.export._step.offset_common import _stored_is_unsafe_offset_or_bspline


def _classify_offset_nested_offset_face(face):
    """Nested-Offset leftover attrs of a face, or ``None``.

    Five-analytic leftovers stay on their Wave 146–150 paths
    when the wrap is a *single* Offset. Ellipse leftovers stay
    on the #962 / #967 paths. Hyperbola leftovers stay on the
    #974 / #978 paths. Parabola leftovers stay on the #987 /
    #993 paths. Bezier leftovers stay on the #999 / #1005 /
    #1022 paths. Curve-bspline leftovers stay on the #1011 /
    #1016 paths. A canal leftover stays on the Wave 163 path.
    A pipe leftover stays on the Wave 164 path. A loft
    leftover stays on the Wave 165 path. A dish
    BSplineSurface stays on the Wave 162 path. A leftover
    whose basis is a nested Offset at offset 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs`` so
    ``Housing.offset_N`` binds. Never UpdateFace a nested
    Offset leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_nested_offset_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_nested_offset_handle_as_analytic(stored)
    if found is not None and found.get('kind') in (
            'plane', 'cylinder', 'cone', 'sphere', 'torus'):
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9 and _stored_is_unsafe_offset_or_bspline(stored):
            return found
    if not _stored_is_unsafe_offset_or_bspline(stored):
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') not in (
            'plane', 'cylinder', 'cone', 'sphere', 'torus'):
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_nested_offset_faces(solid):
    """Refuse to invent a grown-radius swap for Offset∘Offset.

    Wave 166: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown radii — the offset
    of an offset analytic is not a grown analytic. Do
    **not** rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when that swap
    replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. A single Offset wrap stays on Wave
    140–150. Five-analytic leftovers stay first-class.
    Curve leftovers stay on their Wave 151–160 paths.
    Bezier / BSpline patches stay on #1022 / #1028. A
    loft leftover stays on #1047. Never UpdateFace a
    nested Offset leftover. Returns the solid unchanged
    when there is no honest fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_nested_offset_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_nested_offset_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_nested_offset_leftover(classified, solid):
    """No honest grown-radius equivalent — never Offset rims, never UpdateFace.

    Offset∘Offset of an analytic is not a grown analytic.
    Do **not** invent grown radii. A leftover whose offset
    is 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported ``Housing.offset_N``
    via the innermost analytic + leftover offset.
    Five-analytic leftovers, ellipse leftovers, hyperbola
    leftovers, parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    and the Wave 165 loft leftover return ``None`` so
    those paths stay first-class. Opposite slab planes
    stay distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') not in (
            'plane', 'cylinder', 'cone', 'sphere', 'torus'):
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_nested_offset_solid(classified):
    """Refuse a grown-radius rebuild of Offset∘Offset.

    Same class as #1047 loft / #1040 pipe / #1035 canal:
    this builder only sees leftover analytic fields +
    offset. Do **not** rebuild an offset-0 leftover —
    Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``.
    Never ``UpdateFace`` an Offset∘Offset leftover onto
    a cylinder: do not invent grown radii. There is no
    honest grown-radius solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') not in (
            'plane', 'cylinder', 'cone', 'sphere', 'torus'):
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_hyperboloid_face(face):
    """Hyperboloid leftover attrs of a face, or ``None``.

    Cylinder / cone line-revolutions stay on their Wave
    145 / 148 / 150 paths. A revolved-hyperbola leftover
    stays on the #978 path. An extruded-hyperbola leftover
    stays on the #974 path. A nested Offset leftover stays
    on the Wave 166 path. A leftover whose basis is a
    hyperboloid at offset 0 is **not** rebuilt — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.revolution_N`` binds. Never UpdateFace a
    hyperboloid leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_hyperboloid_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_hyperboloid_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'hyperboloid':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'hyperboloid':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_hyperboloid_faces(solid):
    """Refuse to invent a grown-throat swap for Offset(hyperboloid).

    Wave 167: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing a grown throat — the
    offset of a hyperboloid is not a grown hyperboloid.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. A cylinder / cone leftover stays
    first-class. A revolved-hyperbola leftover stays on
    #978. Never UpdateFace a hyperboloid leftover.
    Returns the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_hyperboloid_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_hyperboloid_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_hyperboloid_leftover(classified, solid):
    """No honest grown-throat equivalent — never Offset rims, never UpdateFace.

    Offset of a hyperboloid is not a grown hyperboloid.
    Do **not** invent a grown throat. A leftover whose
    offset is 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported
    ``Housing.offset_N`` / ``Housing.revolution_N`` via
    the basis hyperboloid + leftover offset.
    Five-analytic leftovers, ellipse leftovers, hyperbola
    leftovers, parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    the Wave 165 loft leftover, and the Wave 166 nested
    Offset leftover return ``None`` so those paths stay
    first-class. Opposite slab planes stay distinct.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperboloid':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_hyperboloid_solid(classified):
    """Refuse a grown-throat rebuild of Offset(hyperboloid).

    Same class as #1053 nested Offset / #1047 loft /
    #1040 pipe / #1035 canal: this builder only sees
    leftover hyperboloid fields + offset. Do **not**
    rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset(hyperboloid) leftover onto
    a cylinder: do not invent a grown throat. There is
    no honest grown-throat solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperboloid':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_paraboloid_face(face):
    """Paraboloid leftover attrs of a face, or ``None``.

    An off-axis parabola stays on the #993 path. A
    line-revolution leftover stays on Wave 145 / 148 /
    150 / 167. A nested Offset leftover stays on the
    Wave 166 path. A leftover whose basis is a
    paraboloid at offset 0 is **not** rebuilt — Wave
    158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs`` so ``Housing.offset_N``
    / ``Housing.revolution_N`` binds. Never UpdateFace
    a paraboloid leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_paraboloid_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_paraboloid_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'paraboloid':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'paraboloid':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_paraboloid_faces(solid):
    """Refuse to invent a grown-focal swap for Offset(paraboloid).

    Wave 168: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing a grown focal — the
    offset of a paraboloid is not a grown paraboloid.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. An off-axis parabola leftover
    stays on #993. Never UpdateFace a paraboloid leftover.
    Returns the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_paraboloid_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_paraboloid_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_paraboloid_leftover(classified, solid):
    """No honest grown-focal equivalent — never Offset rims, never UpdateFace.

    Offset of a paraboloid is not a grown paraboloid.
    Do **not** invent a grown focal. A leftover whose
    offset is 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported
    ``Housing.offset_N`` / ``Housing.revolution_N`` via
    the basis paraboloid + leftover offset.
    Five-analytic leftovers, ellipse leftovers, hyperbola
    leftovers, parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    the Wave 165 loft leftover, the Wave 166 nested
    Offset leftover, and the Wave 167 hyperboloid leftover
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'paraboloid':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_paraboloid_solid(classified):
    """Refuse a grown-focal rebuild of Offset(paraboloid).

    Same class as #1059 hyperboloid / #1053 nested Offset
    / #1047 loft / #1040 pipe / #1035 canal: this builder
    only sees leftover paraboloid fields + offset. Do
    **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset(paraboloid) leftover onto
    a cylinder: do not invent a grown focal. There is
    no honest grown-focal solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'paraboloid':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_ellipsoid_face(face):
    """Ellipsoid leftover attrs of a face, or ``None``.

    An off-axis ellipse stays on the #967 path. A
    line-revolution leftover stays on Wave 145 / 148 /
    150 / 167. A paraboloid leftover stays on Wave
    168. A nested Offset leftover stays on the
    Wave 166 path. A leftover whose basis is an
    ellipsoid at offset 0 is **not** rebuilt — Wave
    158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs`` so ``Housing.offset_N``
    / ``Housing.revolution_N`` binds. Never UpdateFace
    an ellipsoid leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_ellipsoid_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_ellipsoid_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'ellipsoid':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'ellipsoid':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_ellipsoid_faces(solid):
    """Refuse to invent a grown-axis swap for Offset(ellipsoid).

    Wave 169: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown major / minor —
    the offset of an ellipsoid is not a grown ellipsoid.
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Honesty stays in
    ``occ_face_attrs``. An off-axis ellipse leftover
    stays on #967. Never UpdateFace an ellipsoid leftover.
    Returns the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_ellipsoid_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_ellipsoid_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_ellipsoid_leftover(classified, solid):
    """No honest grown-axis equivalent — never Offset rims, never UpdateFace.

    Offset of an ellipsoid is not a grown ellipsoid.
    Do **not** invent grown major / minor. A leftover whose
    offset is 0 is **not** rebuilt — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported
    ``Housing.offset_N`` / ``Housing.revolution_N`` via
    the basis ellipsoid + leftover offset.
    Five-analytic leftovers, ellipse leftovers, hyperbola
    leftovers, parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    the Wave 165 loft leftover, the Wave 166 nested
    Offset leftover, the Wave 167 hyperboloid leftover,
    and the Wave 168 paraboloid leftover
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'ellipsoid':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_ellipsoid_solid(classified):
    """Refuse a grown-axis rebuild of Offset(ellipsoid).

    Same class as #1065 paraboloid / #1059 hyperboloid /
    #1053 nested Offset / #1047 loft / #1040 pipe /
    #1035 canal: this builder only sees leftover
    ellipsoid fields + offset. Do **not** rebuild an
    offset-0 leftover — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0``. Never ``UpdateFace`` an
    Offset(ellipsoid) leftover onto a sphere: do not
    invent grown major / minor. There is no honest
    grown-axis solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'ellipsoid':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_hyperbolic_paraboloid_face(face):
    """Hyperbolic-paraboloid leftover attrs of a face, or ``None``.

    A degree-2 dish stays on the #1022 path. A planar
    patch stays on the #947 path. A ruled extrusion
    stays on the #999 path. A nested Offset leftover
    stays on the Wave 166 path. A leftover whose basis
    is a hyperbolic paraboloid at offset 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs`` so
    ``Housing.offset_N`` / ``Housing.bezier_N`` binds.
    Never UpdateFace a hyperbolic-paraboloid leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_hyperbolic_paraboloid_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_hyperbolic_paraboloid_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'hyperbolic_paraboloid':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'hyperbolic_paraboloid':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_hyperbolic_paraboloid_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(hyperbolic paraboloid).

    Wave 170: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles — the
    offset of a hyperbolic paraboloid is not a grown
    hyperbolic paraboloid. Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    degree-2 dish leftover stays on #1022. Never
    UpdateFace a hyperbolic-paraboloid leftover.
    Returns the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_hyperbolic_paraboloid_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_hyperbolic_paraboloid_leftover(
        classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a hyperbolic paraboloid is not a grown
    hyperbolic paraboloid. Do **not** invent grown poles.
    A leftover whose offset is 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when a fresh solid from STEP poles replaced one
    authored plane. Identity still matches the imported
    ``Housing.offset_N`` via the basis leftover + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, parabola leftovers, the Wave
    157–160 curve leftovers, the Wave 161 / 162 patch
    leftovers, the Wave 163 canal leftover, the Wave 164
    pipe leftover, the Wave 165 loft leftover, the Wave
    166 nested Offset leftover, the Wave 167 hyperboloid
    leftover, the Wave 168 paraboloid leftover, and the
    Wave 169 ellipsoid leftover return ``None`` so those
    paths stay first-class. Opposite slab planes stay
    distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperbolic_paraboloid':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_hyperbolic_paraboloid_solid(classified):
    """Refuse a grown-pole rebuild of Offset(hyperbolic paraboloid).

    Same class as #1071 ellipsoid / #1065 paraboloid /
    #1059 hyperboloid / #1053 nested Offset / #1047 loft
    / #1040 pipe / #1035 canal: this builder only sees
    leftover hyperbolic-paraboloid fields + offset. Do
    **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset leftover onto a dish: do
    not invent grown poles. There is no honest grown-pole
    solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperbolic_paraboloid':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_elliptic_paraboloid_face(face):
    """Elliptic-paraboloid leftover attrs of a face, or ``None``.

    A bilinear saddle stays on the #1077 path. A
    revolution paraboloid stays on the #1065 path. A
    generic degree-2 dish stays on the #1022 path. A
    planar patch stays on the #947 path. A ruled
    extrusion stays on the #999 path. A nested Offset
    leftover stays on the Wave 166 path. A leftover
    whose basis is an elliptic paraboloid at offset 0
    is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when that swap replaced
    authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace an
    elliptic-paraboloid leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_elliptic_paraboloid_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_elliptic_paraboloid_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'elliptic_paraboloid':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'elliptic_paraboloid':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_elliptic_paraboloid_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(elliptic paraboloid).

    Wave 171: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles — the
    offset of an elliptic paraboloid is not a grown
    elliptic paraboloid. Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    bilinear saddle leftover stays on #1077. A
    revolution paraboloid leftover stays on #1065. A
    generic degree-2 dish leftover stays on #1022.
    Never UpdateFace an elliptic-paraboloid leftover.
    Returns the solid unchanged when there is no honest
    fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_elliptic_paraboloid_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_elliptic_paraboloid_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_elliptic_paraboloid_leftover(
        classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of an elliptic paraboloid is not a grown
    elliptic paraboloid. Do **not** invent grown poles.
    A leftover whose offset is 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when a fresh solid from STEP poles replaced one
    authored plane. Identity still matches the imported
    ``Housing.offset_N`` via the basis leftover + leftover
    offset. Five-analytic leftovers, ellipse leftovers,
    hyperbola leftovers, parabola leftovers, the Wave
    157–160 curve leftovers, the Wave 161 / 162 patch
    leftovers, the Wave 163 canal leftover, the Wave 164
    pipe leftover, the Wave 165 loft leftover, the Wave
    166 nested Offset leftover, the Wave 167 hyperboloid
    leftover, the Wave 168 paraboloid leftover, the Wave
    169 ellipsoid leftover, and the Wave 170 hyperbolic-
    paraboloid leftover return ``None`` so those paths
    stay first-class. Opposite slab planes stay
    distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'elliptic_paraboloid':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_elliptic_paraboloid_solid(classified):
    """Refuse a grown-pole rebuild of Offset(elliptic paraboloid).

    Same class as #1077 saddle / #1071 ellipsoid / #1065
    paraboloid / #1059 hyperboloid / #1053 nested Offset
    / #1047 loft / #1040 pipe / #1035 canal: this builder
    only sees leftover elliptic-paraboloid fields +
    offset. Do **not** rebuild an offset-0 leftover —
    Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. Never ``UpdateFace`` an Offset
    leftover onto a dish: do not invent grown poles.
    There is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'elliptic_paraboloid':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_elliptic_cone_face(face):
    """Elliptic-cone leftover attrs of a face, or ``None``.

    A circular cone stays on the #944 / #913 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A generic dish stays on the #1022 path. A
    leftover whose basis is an elliptic cone at offset
    0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when that swap replaced
    authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace an
    elliptic-cone leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_elliptic_cone_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_elliptic_cone_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'elliptic_cone':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'elliptic_cone':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_elliptic_cone_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(elliptic cone).

    Wave 172: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles / semi-axes
    — the offset of an elliptic cone is not a grown
    elliptic cone. Do **not** rebuild an offset-0 leftover
    — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    circular cone leftover stays on #944. Never
    UpdateFace an elliptic-cone leftover. Returns the
    solid unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_elliptic_cone_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_elliptic_cone_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_elliptic_cone_leftover(classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of an elliptic cone is not a grown elliptic
    cone. Do **not** invent grown poles / semi-axes. A
    leftover whose offset is 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis leftover + leftover offset. Five-analytic
    leftovers, the Wave 157–171 leftovers, and a
    circular cone leftover return ``None`` so those
    paths stay first-class. Opposite slab planes stay
    distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'elliptic_cone':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_elliptic_cone_solid(classified):
    """Refuse a grown-pole rebuild of Offset(elliptic cone).

    Same class as #1083 elliptic paraboloid / #1077
    saddle / #944 circular cone: this builder only
    sees leftover elliptic-cone fields + offset. Do
    **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``.
    Never ``UpdateFace`` an Offset leftover onto a
    circular cone: do not invent grown poles. There
    is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'elliptic_cone':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_elliptic_cylinder_face(face):
    """Elliptic-cylinder leftover attrs of a face, or ``None``.

    A circular cylinder stays on the #956 path. A
    concurrent-ruling elliptic cone stays on the
    #1089 path. A degree-2 elliptic paraboloid stays
    on the #1083 path. A bilinear saddle stays on
    the #1077 path. A generic dish stays on the
    #1022 path. A planar patch stays on the #947
    path. A SurfaceOfLinearExtrusion bezier stays
    on the #999 path. A nested Offset leftover stays
    on the Wave 166 path. A leftover whose basis is
    an elliptic cylinder at offset 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced
    authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace an
    elliptic-cylinder leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_elliptic_cylinder_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_elliptic_cylinder_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'elliptic_cylinder':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'elliptic_cylinder':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_elliptic_cylinder_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(elliptic cylinder).

    Wave 173: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles — the
    offset of an elliptic cylinder is not a grown
    elliptic cylinder. Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    circular cylinder leftover stays on #956. A
    concurrent-ruling elliptic cone leftover stays on
    #1089. A degree-2 elliptic paraboloid leftover
    stays on #1083. A generic dish leftover stays on
    #1022. Never UpdateFace an elliptic-cylinder
    leftover. Returns the solid unchanged when there
    is no honest fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_elliptic_cylinder_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    # Offset-0 leftover stays as-authored. Wave 158 laptop
    # ``b0a1ff41`` lost Housing.plane_0 when a full-solid
    # swap replaced authored meridians / planes.
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_elliptic_cylinder_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_elliptic_cylinder_leftover(
        classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of an elliptic cylinder is not a grown
    elliptic cylinder. Do **not** invent grown poles /
    semi-axes. A leftover whose offset is 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis leftover + leftover offset. Five-analytic
    leftovers, ellipse leftovers, hyperbola leftovers,
    parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    the Wave 165 loft leftover, the Wave 166 nested
    Offset leftover, the Wave 167 hyperboloid leftover,
    the Wave 168 paraboloid leftover, the Wave 169
    ellipsoid leftover, the Wave 170 hyperbolic-
    paraboloid leftover, the Wave 171 elliptic-
    paraboloid leftover, and the Wave 172 elliptic-cone
    leftover return ``None`` so those paths stay
    first-class. Opposite slab planes stay distinct.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'elliptic_cylinder':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_elliptic_cylinder_solid(classified):
    """Refuse a grown-pole rebuild of Offset(elliptic cylinder).

    Same class as #1089 cone / #1083 dish / #1077 saddle
    / #1071 ellipsoid / #1065 paraboloid / #1059
    hyperboloid / #1053 nested Offset / #1047 loft /
    #1040 pipe / #1035 canal: this builder only sees
    leftover elliptic-cylinder fields + offset. Do
    **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset leftover onto a wall: do
    not invent grown poles. There is no honest
    grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'elliptic_cylinder':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_hyperbolic_cylinder_face(face):
    """Hyperbolic-cylinder leftover attrs of a face, or ``None``.

    A circular cylinder stays on the #956 path. A
    flattened elliptic cylinder stays on the #1094
    path. A concurrent-ruling elliptic cone stays
    on the #1089 path. A degree-2 elliptic
    paraboloid stays on the #1083 path. A bilinear
    saddle stays on the #1077 path. A generic dish
    stays on the #1022 path. A planar patch stays
    on the #947 path. A SurfaceOfLinearExtrusion
    bezier stays on the #999 path. An
    extruded-hyperbola leftover stays on the #974
    path. A nested Offset leftover stays on the
    Wave 166 path. A leftover whose basis is a
    hyperbolic cylinder at offset 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced
    authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace a
    hyperbolic-cylinder leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_hyperbolic_cylinder_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_hyperbolic_cylinder_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'hyperbolic_cylinder':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'hyperbolic_cylinder':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_hyperbolic_cylinder_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(hyperbolic cylinder).

    Wave 174: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles — the
    offset of a hyperbolic cylinder is not a grown
    hyperbolic cylinder. Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    circular cylinder leftover stays on #956. A
    flattened elliptic cylinder leftover stays on
    #1094. A concurrent-ruling elliptic cone leftover
    stays on #1089. A degree-2 elliptic paraboloid
    leftover stays on #1083. A generic dish leftover
    stays on #1022. Never UpdateFace a
    hyperbolic-cylinder leftover. Returns the solid
    unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_hyperbolic_cylinder_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_hyperbolic_cylinder_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_hyperbolic_cylinder_leftover(
        classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a hyperbolic cylinder is not a grown
    hyperbolic cylinder. Do **not** invent grown poles /
    semi-axes. A leftover whose offset is 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis leftover + leftover offset. Five-analytic
    leftovers, ellipse leftovers, hyperbola leftovers,
    parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    the Wave 165 loft leftover, the Wave 166 nested
    Offset leftover, the Wave 167 hyperboloid leftover,
    the Wave 168 paraboloid leftover, the Wave 169
    ellipsoid leftover, the Wave 170 hyperbolic-
    paraboloid leftover, the Wave 171 elliptic-
    paraboloid leftover, the Wave 172 elliptic-cone
    leftover, and the Wave 173 elliptic-cylinder
    leftover return ``None`` so those paths stay
    first-class. Opposite slab planes stay distinct.
    Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperbolic_cylinder':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_hyperbolic_cylinder_solid(classified):
    """Refuse a grown-pole rebuild of Offset(hyperbolic cylinder).

    Same class as #1094 cylinder / #1089 cone / #1083
    dish / #1077 saddle / #1071 ellipsoid / #1065
    paraboloid / #1059 hyperboloid / #1053 nested
    Offset / #1047 loft / #1040 pipe / #1035 canal:
    this builder only sees leftover hyperbolic-cylinder
    fields + offset. Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. Never ``UpdateFace`` an Offset
    leftover onto a wall: do not invent grown poles.
    There is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperbolic_cylinder':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_parabolic_cylinder_face(face):
    """Parabolic-cylinder leftover attrs of a face, or ``None``.

    A circular cylinder stays on the #956 path. A
    flattened elliptic cylinder stays on the #1094
    path. An opened hyperbolic cylinder stays on
    the #1100 path. A concurrent-ruling elliptic
    cone stays on the #1089 path. A degree-2
    elliptic paraboloid stays on the #1083 path.
    A bilinear saddle stays on the #1077 path. A
    generic dish stays on the #1022 path. A planar
    patch stays on the #947 path. A
    SurfaceOfLinearExtrusion bezier stays on the
    #999 path. An extruded-parabola leftover stays
    on the #987 path. A nested Offset leftover
    stays on the Wave 166 path. A leftover whose
    basis is a parabolic cylinder at offset 0 is
    **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when that swap
    replaced authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace a
    parabolic-cylinder leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_parabolic_cylinder_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_parabolic_cylinder_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'parabolic_cylinder':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        # Offset-0 leftover stays as-authored.
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'parabolic_cylinder':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_parabolic_cylinder_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(parabolic cylinder).

    Wave 175: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles — the
    offset of a parabolic cylinder is not a grown
    parabolic cylinder. Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    circular cylinder leftover stays on #956. A
    flattened elliptic cylinder leftover stays on
    #1094. An opened hyperbolic cylinder leftover
    stays on #1100. A concurrent-ruling elliptic cone
    leftover stays on #1089. A degree-2 elliptic
    paraboloid leftover stays on #1083. A generic
    dish leftover stays on #1022. Never UpdateFace a
    parabolic-cylinder leftover. Returns the solid
    unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_parabolic_cylinder_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_parabolic_cylinder_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_parabolic_cylinder_leftover(
        classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a parabolic cylinder is not a grown
    parabolic cylinder. Do **not** invent grown poles /
    semi-axes. A leftover whose offset is 0 is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis leftover + leftover offset. Five-analytic
    leftovers, ellipse leftovers, hyperbola leftovers,
    parabola leftovers, the Wave 157–160 curve
    leftovers, the Wave 161 / 162 patch leftovers, the
    Wave 163 canal leftover, the Wave 164 pipe leftover,
    the Wave 165 loft leftover, the Wave 166 nested
    Offset leftover, the Wave 167 hyperboloid leftover,
    the Wave 168 paraboloid leftover, the Wave 169
    ellipsoid leftover, the Wave 170 hyperbolic-
    paraboloid leftover, the Wave 171 elliptic-
    paraboloid leftover, the Wave 172 elliptic-cone
    leftover, the Wave 173 elliptic-cylinder leftover,
    and the Wave 174 hyperbolic-cylinder leftover
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct. Never
    UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'parabolic_cylinder':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_parabolic_cylinder_solid(classified):
    """Refuse a grown-pole rebuild of Offset(parabolic cylinder).

    Same class as #1100 cylinder / #1094 cylinder /
    #1089 cone / #1083 dish / #1077 saddle / #1071
    ellipsoid / #1065 paraboloid / #1059 hyperboloid
    / #1053 nested Offset / #1047 loft / #1040 pipe
    / #1035 canal: this builder only sees leftover
    parabolic-cylinder fields + offset. Do **not**
    rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset leftover onto a wall:
    do not invent grown poles. There is no honest
    grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'parabolic_cylinder':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_hyperbolic_cone_face(face):
    """Hyperbolic-cone leftover attrs of a face, or ``None``.

    A circular cone stays on the #944 / #913 path. A
    flattened elliptic cone stays on the #1089 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A generic dish stays on the #1022 path. A
    leftover whose basis is a hyperbolic cone at offset
    0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when that swap replaced
    authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace a
    hyperbolic-cone leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_hyperbolic_cone_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_hyperbolic_cone_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'hyperbolic_cone':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'hyperbolic_cone':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_hyperbolic_cone_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(hyperbolic cone).

    Wave 176: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles / semi-axes
    — the offset of a hyperbolic cone is not a grown
    hyperbolic cone. Do **not** rebuild an offset-0 leftover
    — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    circular cone leftover stays on #944. A flattened
    elliptic cone leftover stays on #1089. Never
    UpdateFace a hyperbolic-cone leftover. Returns the
    solid unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_hyperbolic_cone_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_hyperbolic_cone_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_hyperbolic_cone_leftover(classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a hyperbolic cone is not a grown hyperbolic
    cone. Do **not** invent grown poles / semi-axes. A
    leftover whose offset is 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis leftover + leftover offset. Five-analytic
    leftovers, the Wave 157–175 leftovers, and a
    circular cone leftover return ``None`` so those
    paths stay first-class. Opposite slab planes stay
    distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperbolic_cone':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_hyperbolic_cone_solid(classified):
    """Refuse a grown-pole rebuild of Offset(hyperbolic cone).

    Same class as #1107 parabolic cylinder / #1100
    cylinder / #1094 cylinder / #1089 cone / #1083
    dish / #1077 saddle / #944 circular cone: this
    builder only sees leftover hyperbolic-cone fields
    + offset. Do **not** rebuild an offset-0 leftover
    — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. Never ``UpdateFace`` an Offset
    leftover onto a circular cone: do not invent grown
    poles. There is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'hyperbolic_cone':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_parabolic_cone_face(face):
    """Parabolic-cone leftover attrs of a face, or ``None``.

    A circular cone stays on the #944 / #913 path. A
    flattened elliptic cone stays on the #1089 path. An
    opened hyperbolic cone stays on the #1113 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A generic dish stays on the #1022 path. A
    leftover whose basis is a parabolic cone at offset
    0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when that swap replaced
    authored meridians. Honesty stays in
    ``occ_face_attrs`` so ``Housing.offset_N`` /
    ``Housing.bezier_N`` binds. Never UpdateFace a
    parabolic-cone leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_parabolic_cone_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_parabolic_cone_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'parabolic_cone':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'parabolic_cone':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_parabolic_cone_faces(solid):
    """Refuse to invent a grown-pole swap for Offset(parabolic cone).

    Wave 177: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing grown poles / semi-axes
    — the offset of a parabolic cone is not a grown
    parabolic cone. Do **not** rebuild an offset-0 leftover
    — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    circular cone leftover stays on #944. A flattened
    elliptic cone leftover stays on #1089. An opened
    hyperbolic cone leftover stays on #1113. Never
    UpdateFace a parabolic-cone leftover. Returns the
    solid unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_parabolic_cone_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_parabolic_cone_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_parabolic_cone_leftover(classified, solid):
    """No honest grown-pole equivalent — never Offset rims, never UpdateFace.

    Offset of a parabolic cone is not a grown parabolic
    cone. Do **not** invent grown poles / semi-axes. A
    leftover whose offset is 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via the
    basis leftover + leftover offset. Five-analytic
    leftovers, the Wave 157–176 leftovers, and a
    circular cone leftover return ``None`` so those
    paths stay first-class. Opposite slab planes stay
    distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'parabolic_cone':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_parabolic_cone_solid(classified):
    """Refuse a grown-pole rebuild of Offset(parabolic cone).

    Same class as #1113 hyperbolic cone / #1107
    cylinder / #1100 cylinder / #1094 cylinder /
    #1089 cone / #1083 dish / #1077 saddle / #944
    circular cone: this builder only sees leftover
    parabolic-cone fields + offset. Do **not**
    rebuild an offset-0 leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` an Offset leftover onto a
    circular cone: do not invent grown poles. There
    is no honest grown-pole solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'parabolic_cone':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_other_face(face):
    """Other leftover Offset attrs of a face, or ``None``.

    A named leftover stays on its path. A leftover whose
    basis is ``other`` at offset 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs`` so ``Housing.offset_N``
    binds. Never UpdateFace an other leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_other_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_other_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'other':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'other':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_other_faces(solid):
    """Refuse to invent an analytic swap for Offset(other).

    Wave 178: ``MakeFillet.Add`` on Offset rims is the same
    class as Wave 146 laptop ``9a813254``. Never feed that
    rim to MakeFillet by inventing an analytic kind —
    bbox-only. Do **not** rebuild an offset-0 leftover —
    Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. Named
    leftovers stay first-class. Never UpdateFace an other
    leftover. Returns the solid unchanged when there is
    no honest fillet-safe equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_other_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_other_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_other_leftover(classified, solid):
    """No honest analytic equivalent — never Offset rims, never UpdateFace.

    Offset of an other leftover is not a grown analytic.
    Do **not** invent a kind. A leftover whose offset is
    0 is **not** rebuilt — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0`` when a fresh solid from STEP
    poles replaced one authored plane. Identity still
    matches the imported ``Housing.offset_N`` via bbox +
    leftover offset. Named leftovers return ``None`` so
    those paths stay first-class. Opposite slab planes
    stay distinct. Never UpdateFace a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'other':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_other_solid(classified):
    """Refuse an analytic rebuild of Offset(other).

    Same class as #1119 parabolic cone / #1113
    hyperbolic cone: this builder only sees leftover
    other fields + offset. Do **not** rebuild an
    offset-0 leftover — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0``. Never ``UpdateFace`` an
    Offset leftover onto a named analytic: do not
    invent a kind. There is no honest grown solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'other':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_offset_nested_offset_other_face(face):
    """Nested Offset-of-other leftover attrs of a face, or ``None``.

    Any depth >= 2 uses the peel loop
    (``_offset_nested_offset_other_handle_as_analytic``).
    A named leftover stays on its path. A single Offset
    of other is still ``other``: the nested handle misses
    (it wants two or more wraps) and the Wave 178 face
    binder returns that leftover with its offset.
    Offset∘Offset of a five-analytic stays on Wave 166.
    A leftover whose
    basis is ``other`` at offset 0 is **not** rebuilt —
    Wave 158 laptop ``b0a1ff41`` lost ``Housing.plane_0``
    when that swap replaced authored meridians. Honesty
    stays in ``occ_face_attrs`` so ``Housing.offset_N``
    binds. Never UpdateFace a nested Offset-of-other
    leftover.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _face_geom_surface,
        _offset_nested_offset_other_handle_as_analytic,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _offset_nested_offset_other_handle_as_analytic(stored)
    if found is not None and found.get('kind') == 'other':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > 1e-9:
            return found
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'other':
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return attrs


def _canonicalize_offset_nested_offset_other_faces(solid):
    """Refuse to invent an analytic swap for a nested Offset(other).

    Any depth >= 2. ``MakeFillet.Add`` on Offset rims is the
    same class as Wave 146 laptop ``9a813254``. Never feed
    that rim to MakeFillet by inventing an analytic kind —
    bbox-only. Do **not** rebuild an offset-0 leftover —
    Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs``. A
    single Offset of other is classified ``other`` by
    Wave 178 and is not rebuilt here. Named
    leftovers stay first-class. Never UpdateFace a
    nested Offset-of-other leftover. Returns the solid
    unchanged when there is no honest fillet-safe
    equivalent.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = _classify_offset_nested_offset_other_face(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return solid
    if abs(delta) <= 1e-9:
        return solid
    replacement = _solid_equivalent_to_offset_nested_offset_other_leftover(
        classified, solid)
    if replacement is not None:
        return replacement
    return solid


def _solid_equivalent_to_offset_nested_offset_other_leftover(classified, solid):
    """No honest analytic equivalent — never Offset rims, never UpdateFace.

    A nested Offset of an other leftover (any depth >= 2)
    is not a grown analytic. Do **not** invent a kind.
    A leftover whose offset is 0 is **not** rebuilt —
    Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0`` when a fresh
    solid from STEP poles replaced one authored plane.
    Identity still matches the imported ``Housing.offset_N``
    via leftover fields + leftover offset. Named leftovers
    return ``None`` so those paths stay first-class.
    Opposite slab planes stay distinct. Never UpdateFace
    a leftover.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'other':
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= 1e-9:
        return None
    return None


def _make_offset_nested_offset_other_solid(classified):
    """Refuse an analytic rebuild of a nested Offset(other).

    Any depth >= 2. Same class as #1125 Offset-other /
    #1053 nested analytic Offset: this builder only sees leftover
    other fields + offset. Do **not** rebuild an
    offset-0 leftover — Wave 158 laptop ``b0a1ff41``
    lost ``Housing.plane_0``. Never ``UpdateFace`` an
    Offset leftover onto a named analytic: do not
    invent a kind. There is no honest grown solid.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'other':
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(offset) <= 1e-9:
        return None
    return None


def _classify_boolean_leftover_face(face, operation):
    """Boolean leftover attrs of a face, or ``None``.

    Wave 209: a leftover whose basis is ``other`` after
    Union / Difference / Intersection is **not** rebuilt
    — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Honesty stays in ``occ_face_attrs`` so
    ``Housing.extrusion_N`` binds. An Offset wrap stays
    on Wave 178–357. Never UpdateFace a boolean leftover.
    DualBrep / CADFS parked. Not a redo of #1363.
    """
    if face is None:
        return None
    from kenforma.drawing.binding.occ_attrs import (
        _boolean_leftover_handle_as_analytic,
        _face_geom_surface,
        boolean_leftover_attrs,
        occ_face_attrs,
    )

    stored = _face_geom_surface(face)
    found = _boolean_leftover_handle_as_analytic(
        stored, operation=operation)
    if found is not None and found.get('kind') == 'other':
        if found.get('operation') == operation:
            return found
        return None
    if stored is None:
        return None
    try:
        attrs = occ_face_attrs(face)
    except Exception:
        return None
    if attrs is None or attrs.get('kind') != 'other':
        return None
    leftover = attrs.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    try:
        delta = float(attrs.get('offset') or 0.0)
    except (TypeError, ValueError):
        delta = 0.0
    if abs(delta) > 1e-9:
        return None
    already = str(attrs.get('operation') or '').strip().lower()
    if already and already != operation:
        return None
    return boolean_leftover_attrs(attrs, operation)


def _classify_boolean_union_face(face):
    """Union leftover attrs of a face, or ``None``."""
    return _classify_boolean_leftover_face(face, 'union')


def _classify_boolean_difference_face(face):
    """Difference leftover attrs of a face, or ``None``."""
    return _classify_boolean_leftover_face(face, 'difference')


def _classify_boolean_intersection_face(face):
    """Intersection leftover attrs of a face, or ``None``.

    Common of an interior tool is plane-only
    (``Housing.plane_0`` … ``plane_5`` — Wave 158 trap).
    Identity needs a leftover extrusion / revolution
    remnant after Intersection, not a rebuilt analytic.
    """
    return _classify_boolean_leftover_face(face, 'intersection')


def _canonicalize_boolean_leftover_faces(solid, operation, classify):
    """Refuse to invent an analytic swap for a boolean leftover.

    Wave 209: ``MakeFillet.Add`` on leftover rims is the
    same class as Wave 146 laptop ``9a813254``. Never feed
    that rim to MakeFillet by inventing an analytic kind.
    Do **not** rebuild an authored leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. Honesty
    stays in ``occ_face_attrs``. Offset-of-other stays on
    Wave 178–357. Named leftovers stay first-class. Never
    UpdateFace a boolean leftover. Returns the solid
    unchanged when there is no honest fillet-safe
    equivalent. DualBrep / CADFS parked.
    """
    if solid is None:
        return None
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return solid
    classified = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        found = classify(face)
        if found is not None:
            classified = found
            break
    if classified is None:
        return solid
    replacement = _solid_equivalent_to_boolean_leftover(
        classified, solid, operation)
    if replacement is not None:
        return replacement
    return solid


def _canonicalize_boolean_union_faces(solid):
    """Refuse to invent an analytic swap for a Union leftover."""
    return _canonicalize_boolean_leftover_faces(
        solid, 'union', _classify_boolean_union_face)


def _canonicalize_boolean_difference_faces(solid):
    """Refuse to invent an analytic swap for a Difference leftover."""
    return _canonicalize_boolean_leftover_faces(
        solid, 'difference', _classify_boolean_difference_face)


def _canonicalize_boolean_intersection_faces(solid):
    """Refuse to invent an analytic swap for an Intersection leftover."""
    return _canonicalize_boolean_leftover_faces(
        solid, 'intersection', _classify_boolean_intersection_face)


def _solid_equivalent_to_boolean_leftover(classified, solid, operation):
    """No honest analytic equivalent — never leftover rims, never UpdateFace.

    A leftover wall after Union / Difference /
    Intersection is not a grown analytic. Do **not**
    invent a kind. An authored leftover is **not**
    rebuilt — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. Identity still matches the
    imported ``Housing.extrusion_N`` via leftover
    fields + operation. Named leftovers return
    ``None`` so those paths stay first-class. Opposite
    slab planes stay distinct. Never UpdateFace a
    leftover. DualBrep / CADFS parked.
    """
    if solid is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'other':
        return None
    leftover = classified.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    already = str(classified.get('operation') or '').strip().lower()
    if already and already != operation:
        return None
    try:
        delta = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        delta = 0.0
    if abs(delta) > 1e-9:
        return None
    return None


def _solid_equivalent_to_boolean_union_leftover(classified, solid):
    """No honest analytic equivalent for a Union leftover."""
    return _solid_equivalent_to_boolean_leftover(classified, solid, 'union')


def _solid_equivalent_to_boolean_difference_leftover(classified, solid):
    """No honest analytic equivalent for a Difference leftover."""
    return _solid_equivalent_to_boolean_leftover(
        classified, solid, 'difference')


def _solid_equivalent_to_boolean_intersection_leftover(classified, solid):
    """No honest analytic equivalent for an Intersection leftover."""
    return _solid_equivalent_to_boolean_leftover(
        classified, solid, 'intersection')


def _make_boolean_leftover_solid(classified):
    """Refuse an analytic rebuild of a boolean leftover.

    Same class as #1125 Offset-other: this builder only
    sees leftover other fields + operation. Do **not**
    rebuild an authored leftover — Wave 158 laptop
    ``b0a1ff41`` lost ``Housing.plane_0``. Never
    ``UpdateFace`` a leftover onto a named analytic: do
    not invent a kind. There is no honest grown solid.
    DualBrep / CADFS parked. Not a redo of #1363.
    """
    if classified is None or not isinstance(classified, dict):
        return None
    if classified.get('kind') != 'other':
        return None
    leftover = classified.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    op = str(classified.get('operation') or '').strip().lower()
    if op not in ('union', 'difference', 'intersection'):
        return None
    try:
        offset = float(classified.get('offset') or 0.0)
    except (TypeError, ValueError):
        offset = 0.0
    if abs(offset) > 1e-9:
        return None
    return None


def _make_boolean_union_solid(classified):
    """Refuse an analytic rebuild of a Union leftover."""
    return _make_boolean_leftover_solid(classified)


def _make_boolean_difference_solid(classified):
    """Refuse an analytic rebuild of a Difference leftover."""
    return _make_boolean_leftover_solid(classified)


def _make_boolean_intersection_solid(classified):
    """Refuse an analytic rebuild of an Intersection leftover."""
    return _make_boolean_leftover_solid(classified)
