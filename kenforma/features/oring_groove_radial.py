"""
kenforma.features.oring_groove_radial
=====================================
Self-registering plugin for ``Part.oring_groove_radial`` (Monolith Burn-Down Wave 9).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.constants import INCH_TO_METER
from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def oring_groove_radial(
    self,
    spec:        str                          = 'AS568-214',
    seal_dia:    Union[float, object]         = None,
    z_center:    Union[float, object]         = None,
    gland_type:  str                          = 'male',
    name:        Optional[str]                = None,
) -> 'FeatureNode':
    """
    Static radial-seal o-ring groove. Cuts a rectangular-section
    circumferential groove into a cylindrical surface (shaft OD or
    bore ID) per Parker O-Ring Handbook radial-static gland dimensions.

    For a male gland (groove cut into shaft OD): the seal diameter is
    the shaft's OD where the seal contacts the mating bore. The
    groove root sits at ``seal_dia/2 - gland_depth``, i.e. inset
    from the shaft surface by the Parker handbook gland depth.

    For a female gland (groove cut into bore ID): the seal diameter is
    the bore's ID where the seal contacts the mating shaft. The
    groove outer wall sits at ``seal_dia/2 + gland_depth``.

    Parameters
    ----------
    spec : str
        AS568 dash number ('AS568-214', '-214', '214' all work).
    seal_dia : float
        For male glands: the shaft's outer diameter at the seal location
        (the surface the o-ring's outer face seals against in the bore).
        For female glands: the bore's inner diameter at the seal location
        (the surface the o-ring's inner face seals against on the shaft).
        Required.
    z_center : float
        Axial position of the groove's centerline, in ambient units.
        The groove's axial extent is ``z_center ± groove_width/2``.
        Required.
    gland_type : str
        'male' (default, groove on a shaft OD) or 'female' (groove on
        a bore ID).
    name : str, optional
        Feature name. Auto-generated if omitted.

    Returns
    -------
    FeatureNode
        The cut_revolve feature representing the groove.

    Notes
    -----
    v1 limitations:
    - The groove is revolved around the +Z axis. The shaft/bore must
      therefore be axially aligned with Z and centered at the part
      origin (X=Y=0). Off-axis radial seals are not yet supported.
    - The groove is rendered as a sharp-cornered rectangle. Edge
      radius is recorded in metadata for STEP export.
    - The seal_dia is interpreted as DIAMETER (not radius). Common
      AS568 ID + CS midpoints are useful first guesses for off-the-
      shelf parts; for engineered fits, pick seal_dia per the Parker
      handbook stretch/compression recommendations (typically
      ±5% of the o-ring's natural ID for static seals).
    """
    from kenforma.oring import oring_spec as _oring_spec
    from kenforma.oring import oring_groove_spec as _groove_spec
    s = _oring_spec(spec)
    g = _groove_spec(spec, seal_type='static_radial')

    if gland_type not in ('male', 'female'):
        raise ValueError(
            f"gland_type must be 'male' or 'female', got '{gland_type}'."
        )
    if seal_dia is None:
        raise ValueError("oring_groove_radial requires seal_dia=")
    if z_center is None:
        raise ValueError("oring_groove_radial requires z_center=")

    u = self._units
    def _amb(inches: float) -> float:
        return float(Q_(inches, inch).to(u.length).magnitude)

    gland_depth_amb  = _amb(g.gland_depth)
    groove_width_amb = _amb(g.groove_width)

    if isinstance(seal_dia, (int, float)):
        raise TypeError(
            f"Part.oring_groove_radial(seal_dia=...) requires a length "
            f"Quantity (e.g. 1.0 * inch), got {type(seal_dia).__name__}."
        )
    seal_dia_amb = float(Q_(self._to_si_length(seal_dia, _method='Part.oring_groove_radial', _arg_name='seal_dia'),
                             'meter').to(u.length).magnitude)
    if isinstance(z_center, (int, float)):
        raise TypeError(
            f"Part.oring_groove_radial(z_center=...) requires a length "
            f"Quantity (e.g. 1.0 * inch), got {type(z_center).__name__}."
        )
    z_center_amb = float(Q_(self._to_si_length(z_center, _method='Part.oring_groove_radial', _arg_name='z_center'),
                             'meter').to(u.length).magnitude)

    seal_r_amb = seal_dia_amb / 2.0

    if gland_type == 'male':
        r_outer = seal_r_amb
        r_inner = seal_r_amb - gland_depth_amb
        if r_inner <= 0:
            raise ValueError(
                f"Male gland for {s.name} on shaft_dia={seal_dia_amb:g} "
                f"would extend through the shaft axis (root radius "
                f"{r_inner:g} <= 0). Use a larger seal_dia."
            )
    else:   # female
        r_inner = seal_r_amb
        r_outer = seal_r_amb + gland_depth_amb

    z_top = z_center_amb + groove_width_amb / 2.0
    z_bot = z_center_amb - groove_width_amb / 2.0

    feature_name = name or self._auto_name(f'RadGroove_{s.name}')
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
    groove.params['oring_seal_type']    = f'static_radial_{gland_type}'
    groove.params['groove_depth_si']    = float(g.gland_depth * INCH_TO_METER)
    groove.params['groove_width_si']    = float(g.groove_width * INCH_TO_METER)
    groove.params['groove_edge_r_si']   = float(g.edge_radius * INCH_TO_METER)
    groove.params['groove_squeeze_pct'] = float(g.squeeze_pct)
    groove.params['groove_seal_dia_si'] = float(Q_(seal_dia_amb, u.length).to('meter').magnitude)
    groove.params['groove_z_center_si'] = float(Q_(z_center_amb, u.length).to('meter').magnitude)
    groove.params['groove_gland_type']  = gland_type

    self._rebuild_face_registry()

    return groove


ORING_GROOVE_RADIAL_SPEC = register_feature(FeatureSpec(
    kind='oring_groove_radial',
    part_method='oring_groove_radial',
    part_builder=oring_groove_radial,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
