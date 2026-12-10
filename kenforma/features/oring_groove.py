"""
kenforma.features.oring_groove
==============================
Self-registering plugin for ``Part.oring_groove`` (Monolith Burn-Down Wave 9).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.constants import INCH_TO_METER
from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


def oring_groove(
    self,
    plane:      Optional['ReferencePlane'] = None,
    center:     object                       = None,   # default: (0,0) at part axis
    spec:       str                         = 'AS568-214',
    seal_type:  str                         = 'static_axial',
    bore_dia:   Optional[Union[float, object]] = None,
    direction:  Optional[str]               = None,
    name:       Optional[str]               = None,
) -> 'FeatureNode':
    """
    Static face-seal o-ring groove. Cuts a rectangular-section
    circular trough into a flat face per Parker O-Ring Handbook
    gland dimensions.

    The groove is a flat-bottomed rectangle revolved 360° around the
    axis perpendicular to ``plane`` at ``center``. Per Parker's table,
    the groove width is wider than the o-ring CS (allowing the o-ring
    to deform sideways under axial compression) and the groove depth
    is shallower than the CS (creating the squeeze).

    Parameters
    ----------
    plane : ReferencePlane
        The face the groove cuts into. **Required** — there is no
        default. The trough is cut inward from this face, so naming
        the wrong face produces a groove that removes no material. For
        a slab extruded +Z from the XY plane, the face you want is
        ``part.offset_plane(part.XY_plane, offset=THICKNESS)``.
        To enter from the opposite side, pass ``direction='+Z'``
        or ``offset_plane(..., flip=True)``.
        Currently only XY_plane and offset XY planes are supported in
        v1; the groove is revolved around the +Z axis at ``center``.
    center : tuple of (x, y)
        Groove centerline location on the face plane (the o-ring's
        geometric center as projected onto the plane).
    spec : str
        AS568 dash number ('AS568-214', '-214', '214' all work).
    seal_type : str
        'static_axial' (default, face seal) or 'static_radial' (piston/
        rod seal — same dimensional table, different gland geometry).
        For v1 only 'static_axial' renders correctly; 'static_radial'
        is accepted but emits a warning.
    bore_dia : float, optional
        The o-ring's mean bore diameter on the seal face — i.e. the
        diameter of the o-ring's centerline. Defaults to the o-ring's
        ID + CS (its midline diameter), which puts the groove at the
        o-ring's natural rest size. Pass a different value to stretch
        or compress the o-ring radially per Parker's recommendations
        (typically up to ±5% of nominal ID for static seals).
    direction : {'-Z', '+Z', ...}, optional
        Cut travel. Default ``'-Z'`` cuts along the plane's
        negative normal (down from a +Z face). ``'+Z'`` or a
        flipped entry plane cuts the other way.
    name : str, optional
        Feature name. Auto-generated if omitted.

    Returns
    -------
    FeatureNode
        The cut_revolve feature representing the groove. Groove spec
        metadata is attached for STEP export to read.

    Notes
    -----
    v1 limitations:
    - Only static_axial face seals are fully supported. Radial seals
      (piston/rod) require axial extrusion + groove, which is more
      plumbing than v1 covers cleanly.
    - The groove is rendered as a sharp-cornered rectangle; the
      edge_radius from Parker's table is recorded in metadata for
      STEP export but not modelled in the viewport.
    - Only XY_plane / offset XY planes supported in v1. XZ/YZ plane
      grooves require a different revolve axis and are deferred.
    """
    from kenforma.oring import oring_spec as _oring_spec
    from kenforma.oring import oring_groove_spec as _groove_spec
    s = _oring_spec(spec)
    g = _groove_spec(spec, seal_type=seal_type)

    if seal_type == 'static_radial':
        import warnings
        warnings.warn(
            "static_radial seal type is accepted but not fully rendered "
            "in v1; geometry will use the same axial-cut profile. STEP "
            "metadata is correct.",
            stacklevel=2,
        )

    u = self._units
    def _amb(inches: float) -> float:
        return float(Q_(inches, inch).to(u.length).magnitude)

    gland_depth_amb  = _amb(g.gland_depth)
    groove_width_amb = _amb(g.groove_width)
    cs_amb           = _amb(s.cs)
    oring_id_amb     = _amb(s.id)

    if bore_dia is None:
        bore_dia_amb = oring_id_amb + cs_amb
    elif isinstance(bore_dia, (int, float)):
        raise TypeError(
            f"Part.oring_groove(bore_dia=...) requires a length Quantity "
            f"(e.g. 1.0 * inch), got {type(bore_dia).__name__}."
        )
    else:
        bore_dia_amb = float(Q_(self._to_si_length(bore_dia, _method='Part.oring_groove', _arg_name='bore_dia'),
                                 'meter').to(u.length).magnitude)

    bore_r_amb = bore_dia_amb / 2.0
    self._require_entry_plane(
        plane, _method='Part.oring_groove',
        _what='the groove cuts into')
    cut_dir = self._entry_cut_direction(plane, direction)
    feature_name = name or self._auto_name(f'Groove_{s.name}')

    cx, cy = self._extract_center(center, _method="Part.oring_groove")
    if cx != 0.0 or cy != 0.0:
        raise NotImplementedError(
            "v1 only supports o-ring grooves at the part axis (0, 0). "
            "Off-axis face seals require offset cut_revolve which is "
            "not yet implemented."
        )

    face_z_amb = 0.0
    plane_offset_si = getattr(plane, 'offset', 0.0)
    if plane_offset_si:
        face_z_amb = float(Q_(plane_offset_si, 'meter').to(u.length).magnitude)

    r_inner = bore_r_amb - groove_width_amb / 2.0
    r_outer = bore_r_amb + groove_width_amb / 2.0
    z_top   = face_z_amb
    travel  = -1.0 if cut_dir.startswith('-') else 1.0
    z_bot   = face_z_amb + travel * gland_depth_amb

    if r_inner <= 0:
        raise ValueError(
            f"O-ring groove for {s.name} at bore_dia={bore_dia_amb:g} "
            f"would extend through the part axis (inner radius "
            f"{r_inner:g} <= 0). Use a larger bore_dia."
        )

    groove_sk_name = f'{feature_name}_sk'
    @self.sketch(self.XZ_plane, name=groove_sk_name)
    def _groove_sk(sk):
        pts = [
            (r_inner, z_top),
            (r_outer, z_top),
            (r_outer, z_bot),
            (r_inner, z_bot),
        ]
        pts_q = [(Q_(x, u.length), Q_(z, u.length)) for x, z in pts]
        sk.polyline(pts_q, name=f'{feature_name}_rect')
        return sk

    groove = self.cut_revolve(
        _groove_sk,
        axis  = self.axis.Z,
        angle = Q_(360.0, u.angle),
        name  = feature_name,
    )

    groove.params['oring_spec']         = s.name
    groove.params['oring_cs_si']        = float(s.cs * INCH_TO_METER)
    groove.params['oring_id_si']        = float(s.id * INCH_TO_METER)
    groove.params['oring_od_si']        = float(s.od * INCH_TO_METER)
    groove.params['oring_seal_type']    = seal_type
    groove.params['groove_depth_si']    = float(g.gland_depth * INCH_TO_METER)
    groove.params['groove_width_si']    = float(g.groove_width * INCH_TO_METER)
    groove.params['groove_edge_r_si']   = float(g.edge_radius * INCH_TO_METER)
    groove.params['groove_squeeze_pct'] = float(g.squeeze_pct)
    groove.params['groove_bore_dia_si'] = float(Q_(bore_dia_amb, u.length).to('meter').magnitude)
    groove.params['entry_direction']    = cut_dir

    self._rebuild_face_registry()

    return groove


ORING_GROOVE_SPEC = register_feature(FeatureSpec(
    kind='oring_groove',
    part_method='oring_groove',
    part_builder=oring_groove,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
