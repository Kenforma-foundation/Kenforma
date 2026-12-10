"""
kenforma.features.flange
========================
Self-registering plugin for ``Part.flange`` (Monolith Burn-Down Wave 10).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.constants import (
    BOUNDARY_EPS_LARGE_SI,
    BOUNDARY_EPS_SI,
    BOUNDARY_EPS_TINY_SI,
    INCH_TO_METER,
)
from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def flange(
    self,
    nps:            Union[int, float, str],
    pressure_class: int = 150,
    face_type:      str = 'RF',
    bolt_clearance: object = None,   # Default: 0.0625 * inch (1/16" oversize)
    name:           Optional[str] = None,
) -> 'FeatureNode':
    """
    ASME B16.5 slip-on style pipe flange (NPS 1/2 through 24, Class
    150 or 300). Builds the flange disc + cylindrical hub + central
    bore + bolt-circle pattern + raised face (RF) or flat face (FF).

    Geometry is built about the +Z axis at the part origin. The disc
    sits at z=0 (front face is the gasket-contact side), with the hub
    extending in the -Z direction.

    Parameters
    ----------
    nps : int | float | str
        Nominal pipe size. Accepts 4, '4', '4"', 1.5, '1-1/2', '1 1/2'.
    pressure_class : int
        Pressure class. v1 supports 150 and 300.
    face_type : str
        'RF' (raised face, default), 'FF' (flat face), or 'RTJ'
        (ring-type joint per ASME B16.20). For RTJ, the face has a
        machined groove and a circular raised portion of diameter K
        from the B16.20 table — different geometry from RF.
    bolt_clearance : length Quantity, optional
        Extra diameter added to the B16.5 chart bolt hole. Omit for
        the default cut, which is the chart hole plus 1/16 in. That
        default is non-standard and oversize versus B16.5: the chart
        hole already includes bolt clearance (e.g. 0.75 in for 5/8
        bolts on NPS 4 Class 150). Pass ``bolt_clearance=0 * inch``
        to cut the B16.5 chart hole. A bare number raises TypeError.
    name : str, optional
        Feature name prefix. Auto-generated if omitted.

    Returns
    -------
    FeatureNode
        The flange disc revolve feature (the primary body). Bore, bolt
        holes, and raised face (if present) are registered as separate
        sub-features. Flange spec metadata is attached to the disc
        feature for STEP export to consume.

    Notes
    -----
    v1 limitations:
    - Slip-on / blind flange geometry only. Weld-neck (with tapered
      hub) is deferred to v2.
    - Classes 150 and 300 only. Higher classes (400+) deferred.
    - For RTJ, the standard groove side wall slope (23°) is rendered
      as a vertical wall — kenforma's revolve takes a polyline, not
      an angled profile. The pitch diameter, depth, width, and bottom
      radius are all dimensionally correct.
    - Bolt holes are cylindrical through-cuts. Spotface and counterbore
      features (rare on B16.5 flanges) are not modelled. The default
      cut is the B16.5 chart hole plus 1/16 in (``bolt_clearance``
      omitted). That is Kenforma's default, not B16.5 — the chart
      hole already includes bolt clearance. ``bolt_clearance=0 * inch``
      cuts the chart hole.
    """
    from kenforma.flange import flange_spec as _flange_spec
    s = _flange_spec(nps, pressure_class=pressure_class, face_type=face_type)

    u = self._units
    def _amb(inches: float) -> float:
        return float(Q_(inches, inch).to(u.length).magnitude)

    flange_od_amb     = _amb(s.flange_od)
    flange_or_amb     = flange_od_amb / 2.0
    bore_dia_amb      = _amb(s.bore_dia)
    bore_r_amb        = bore_dia_amb / 2.0
    hub_or_amb        = _amb(s.hub_dia) / 2.0
    hub_length_amb    = _amb(s.hub_length)
    disc_thk_amb      = _amb(s.disc_thickness)
    rf_height_amb     = _amb(s.raised_face_height)
    rf_or_amb         = _amb(s.raised_face_dia) / 2.0
    bolt_circle_r_amb = _amb(s.bolt_circle) / 2.0
    if bolt_clearance is None:
        bolt_clearance_in = 0.0625
    elif hasattr(bolt_clearance, 'to'):
        bolt_clearance_in = float(bolt_clearance.to('inch').magnitude)
    else:
        raise TypeError(
            f"Part.flange(bolt_clearance=...) requires a length Quantity "
            f"(e.g. 0.0625 * inch), got {type(bolt_clearance).__name__}."
        )
    bolt_hole_amb     = _amb(s.bolt_hole_dia + bolt_clearance_in)
    bolt_hole_r_amb   = bolt_hole_amb / 2.0

    feature_name = name or self._auto_name(
        f'Flange_NPS{s.nps_label}_C{s.pressure_class}'
    )

    hub_back_z = -(hub_length_amb - disc_thk_amb - rf_height_amb)
    disc_front_z = disc_thk_amb
    rf_top_z = disc_front_z + rf_height_amb

    rtj_s = None
    rtj_raised_or_amb = 0.0
    rtj_top_z = disc_front_z
    rtj_groove_pitch_amb = 0.0
    rtj_groove_width_amb = 0.0
    rtj_groove_depth_amb = 0.0
    if face_type == 'RTJ':
        from kenforma.rtj import rtj_spec as _rtj_spec
        rtj_s = _rtj_spec(nps, pressure_class=pressure_class)
        rtj_raised_or_amb     = _amb(rtj_s.raised_dia_in) / 2.0
        rtj_groove_depth_amb  = _amb(rtj_s.groove_depth_in)
        rtj_groove_width_amb  = _amb(rtj_s.groove_width_in)
        rtj_groove_pitch_amb  = _amb(rtj_s.pitch_dia_in)
        rtj_top_z = disc_front_z + rtj_groove_depth_amb

    body_sk_name = f'{feature_name}_body_sk'

    if face_type == 'RF':
        profile_pts = [
            (0.0,            hub_back_z),
            (hub_or_amb,     hub_back_z),
            (hub_or_amb,     0.0),
            (flange_or_amb,  0.0),
            (flange_or_amb,  disc_front_z),
            (rf_or_amb,      disc_front_z),
            (rf_or_amb,      rf_top_z),
            (0.0,            rf_top_z),
        ]
    elif face_type == 'RTJ':
        profile_pts = [
            (0.0,                hub_back_z),
            (hub_or_amb,         hub_back_z),
            (hub_or_amb,         0.0),
            (flange_or_amb,      0.0),
            (flange_or_amb,      disc_front_z),
            (rtj_raised_or_amb,  disc_front_z),
            (rtj_raised_or_amb,  rtj_top_z),
            (0.0,                rtj_top_z),
        ]
    else:  # FF — no raised face
        profile_pts = [
            (0.0,            hub_back_z),
            (hub_or_amb,     hub_back_z),
            (hub_or_amb,     0.0),
            (flange_or_amb,  0.0),
            (flange_or_amb,  disc_front_z),
            (0.0,            disc_front_z),
        ]

    @self.sketch(self.XZ_plane, name=body_sk_name)
    def _body_sk(sk):
        pts_q = [(Q_(x, u.length), Q_(z, u.length)) for x, z in profile_pts]
        sk.polyline(pts_q, name=f'{feature_name}_profile')
        return sk

    body = self.revolve(
        _body_sk,
        axis  = self.axis.Z,
        angle = Q_(360.0, u.angle),
        name  = feature_name,
    )

    if face_type == 'RTJ':
        assert rtj_s is not None
        inner_r = rtj_groove_pitch_amb / 2.0 - rtj_groove_width_amb / 2.0
        outer_r = rtj_groove_pitch_amb / 2.0 + rtj_groove_width_amb / 2.0
        eps_amb = BOUNDARY_EPS_TINY_SI
        groove_top_z = rtj_top_z + eps_amb
        groove_bot_z = disc_front_z

        groove_sk_name = f'{feature_name}_groove_sk'
        @self.sketch(self.XZ_plane, name=groove_sk_name)
        def _groove_sk(sk):
            pts = [
                (inner_r,  groove_bot_z),
                (outer_r,  groove_bot_z),
                (outer_r,  groove_top_z),
                (inner_r,  groove_top_z),
            ]
            pts_q = [(Q_(x, u.length), Q_(z, u.length)) for x, z in pts]
            sk.polyline(pts_q, name=f'{feature_name}_groove_profile')
            return sk
        self.cut_revolve(
            _groove_sk,
            axis  = self.axis.Z,
            angle = Q_(360.0, u.angle),
            name  = f'{feature_name}_groove',
        )

    face_height_amb = (
        rtj_groove_depth_amb if face_type == 'RTJ' else rf_height_amb
    )
    bore_total_length_amb = (
        hub_length_amb - rf_height_amb + face_height_amb + BOUNDARY_EPS_SI
    )
    bore_sk_name = f'{feature_name}_bore_sk'
    bore_top_z = disc_front_z + face_height_amb
    bore_top_plane = self.offset_plane(self.XY_plane, offset=Q_(bore_top_z, u.length))
    bore_radius = Q_(bore_r_amb, u.length)
    @self.sketch(bore_top_plane, name=bore_sk_name)
    def _bore_sk(sk):
        o = sk.point(Q_(0.0, u.length), Q_(0.0, u.length))
        circ = sk.circle(o, bore_radius,
                         name=f'{feature_name}_bore_circle')
        sk.constrain(sk.fixed_point(o), sk.radius(circ) == bore_radius)
        return sk
    bore = self.cut_extrude(
        _bore_sk,
        depth     = Q_(bore_total_length_amb, u.length),
        direction = '-Z',
        name      = f'{feature_name}_bore',
    )
    bore.params['flange_role'] = 'bore'

    bolt_sk_name = f'{feature_name}_bolt_sk'
    bolt_plane = self.offset_plane(self.XY_plane, offset=Q_(disc_front_z, u.length))
    bolt_radius = Q_(bolt_hole_r_amb, u.length)
    @self.sketch(bolt_plane, name=bolt_sk_name)
    def _bolt_sk(sk):
        o = sk.point(Q_(bolt_circle_r_amb, u.length), Q_(0.0, u.length))
        circ = sk.circle(o, bolt_radius,
                         name=f'{feature_name}_bolt_seed')
        sk.constrain(sk.fixed_point(o), sk.radius(circ) == bolt_radius)
        return sk
    bolt_seed = self.cut_extrude(
        _bolt_sk,
        depth     = Q_(disc_thk_amb, u.length) + Q_(BOUNDARY_EPS_LARGE_SI, 'meter'),
        direction = '-Z',
        name      = f'{feature_name}_bolt_seed',
    )
    bolt_seed.params['flange_role'] = 'bolt_hole'
    self.pattern_circular(
        bolt_seed,
        axis  = self.axis.Z,
        count = s.n_bolts,
        angle = Q_(360, u.angle),
        name  = f'{feature_name}_bolt_pattern',
    )

    body.params['flange_spec']         = f'NPS {s.nps_label}, Class {s.pressure_class}, {s.face_type}'
    body.params['flange_nps']          = s.nps_label
    body.params['flange_class']        = int(s.pressure_class)
    body.params['flange_face_type']    = s.face_type
    body.params['flange_od_si']        = float(s.flange_od * INCH_TO_METER)
    body.params['flange_thickness_si'] = float(s.thickness * INCH_TO_METER)
    body.params['flange_bore_si']      = float(s.bore_dia * INCH_TO_METER)
    body.params['flange_bolt_circle_si'] = float(s.bolt_circle * INCH_TO_METER)
    body.params['flange_n_bolts']      = int(s.n_bolts)
    body.params['flange_bolt_hole_si'] = float(s.bolt_hole_dia * INCH_TO_METER)
    body.params['flange_rf_dia_si']    = float(s.raised_face_dia * INCH_TO_METER)
    body.params['flange_rf_height_si'] = float(s.raised_face_height * INCH_TO_METER)

    if face_type == 'RTJ' and rtj_s is not None:
        body.params['flange_rtj_ring']         = rtj_s.ring_number
        body.params['flange_rtj_pitch_si']     = float(rtj_s.pitch_dia_mm  / 1000.0)
        body.params['flange_rtj_groove_E_si']  = float(rtj_s.groove_depth_mm / 1000.0)
        body.params['flange_rtj_groove_F_si']  = float(rtj_s.groove_width_mm / 1000.0)
        body.params['flange_rtj_groove_R_si']  = float(rtj_s.bottom_radius_mm / 1000.0)
        body.params['flange_rtj_raised_K_si'] = float(rtj_s.raised_dia_mm / 1000.0)

    self._rebuild_face_registry()

    return body


FLANGE_SPEC = register_feature(FeatureSpec(
    kind='flange',
    part_method='flange',
    part_builder=flange,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
