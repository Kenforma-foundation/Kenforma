"""Tests for kenforma.thread spec database and Part.thread_hole / thread_bolt."""

import doctest
import math
import warnings

import pytest

from kenforma.thread import (
    _ISO_TABLE,
    _ISO_TAP_DRILL_MM,
    thread_hand,
    thread_spec,
    ThreadSpec,
)
from kenforma.units import UnitSystem, execute_kenforma_source, mm, inch
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry


# ── Spec parsing and dimensions ───────────────────────────────────────────────

class TestThreadSpecParsing:

    def test_metric_coarse(self):
        s = thread_spec('M8')
        assert s.standard == 'ISO'
        assert s.profile == 'V60'
        assert s.major_mm == pytest.approx(8.0, abs=1e-9)
        assert s.pitch_mm == pytest.approx(1.25, abs=1e-9)   # M8 coarse
        assert s.tpi is None

    def test_metric_explicit_pitch(self):
        s = thread_spec('M8x1.0')
        assert s.pitch_mm == pytest.approx(1.0, abs=1e-9)    # M8 fine

    def test_metric_with_x_capital(self):
        s = thread_spec('M10X1.25')
        assert s.major_mm == pytest.approx(10.0, abs=1e-9)
        assert s.pitch_mm == pytest.approx(1.25, abs=1e-9)

    def test_metric_with_spaces(self):
        s = thread_spec('M 12 x 1.5')
        assert s.major_mm == pytest.approx(12.0, abs=1e-9)
        assert s.pitch_mm == pytest.approx(1.5, abs=1e-9)

    def test_un_fractional_coarse(self):
        s = thread_spec('1/4-20')
        assert s.standard == 'UN'
        assert s.tpi == 20
        assert s.major_dia == pytest.approx(0.25, abs=1e-6)
        assert s.pitch == pytest.approx(0.05, abs=1e-6)

    def test_un_fractional_fine(self):
        s = thread_spec('1/4-28')
        assert s.tpi == 28
        assert s.pitch == pytest.approx(1/28, abs=1e-6)

    def test_un_with_class_designation(self):
        s = thread_spec('3/8-16 UNC-2A')
        assert s.tpi == 16
        assert s.major_dia == pytest.approx(0.375, abs=1e-6)

    def test_un_number_size(self):
        s = thread_spec('#10-24')
        assert s.tpi == 24
        assert s.major_dia == pytest.approx(0.190, abs=1e-6)

    def test_un_compound_fraction(self):
        s = thread_spec('1-1/2-12')
        assert s.major_dia == pytest.approx(1.5, abs=1e-6)
        assert s.tpi == 12

    def test_bsp(self):
        s = thread_spec('G1/2')
        assert s.standard == 'BSP'
        assert s.profile == 'V55'
        assert s.major_dia == pytest.approx(0.825, abs=1e-3)
        assert s.tpi == 14

    def test_unknown_size_raises(self):
        with pytest.raises(ValueError, match='not in ISO 261'):
            thread_spec('M999')

    def test_garbage_raises(self):
        with pytest.raises(ValueError, match='Cannot parse'):
            thread_spec('definitely not a thread spec')

    def test_bad_pitch_raises(self):
        with pytest.raises(ValueError, match='not standard'):
            thread_spec('M8x0.99')   # 0.99mm is not a standard M8 pitch

    def test_bad_tpi_raises(self):
        with pytest.raises(ValueError, match='not standard'):
            thread_spec('1/4-99')


class TestThreadSpecDimensions:
    """Verify computed values against published reference data."""

    def test_un_minor_dia_quarter_20(self):
        # ASME B1.1 minor dia for 1/4-20 UNC ≈ 0.1959 in (max basic)
        s = thread_spec('1/4-20')
        # Our formula uses sharp 5/8 root; tolerance band is ~±0.005 in
        assert s.minor_dia == pytest.approx(0.1959, abs=0.01)

    def test_un_tap_drill_quarter_20(self):
        # Standard tap drill is #7 = 0.201 in for 75% engagement
        s = thread_spec('1/4-20')
        assert s.tap_drill == pytest.approx(0.201, abs=0.005)

    def test_un_tap_drill_quarter_28(self):
        # 1/4-28 UNF tap drill is #3 = 0.213 in
        s = thread_spec('1/4-28')
        assert s.tap_drill == pytest.approx(0.213, abs=0.005)

    def test_un_pitch_inverse_tpi(self):
        s = thread_spec('1/2-13')
        assert s.pitch == pytest.approx(1.0/13, abs=1e-9)

    def test_iso_minor_m8(self):
        # Published M8 minor dia (basic) ≈ 6.647 mm
        s = thread_spec('M8x1.25')
        assert s.minor_mm == pytest.approx(6.647, abs=0.01)

    def test_engagement_changes_tap_drill(self):
        s75 = thread_spec('M8x1.25', engagement=75)
        s50 = thread_spec('M8x1.25', engagement=50)
        # Lower engagement → larger drill, less material removed
        assert s50.tap_drill_mm > s75.tap_drill_mm

    def test_canonical_naming(self):
        # Coarse M8 should canonicalize to 'M8' (no x suffix)
        assert thread_spec('M8').name == 'M8'
        # Fine should include the pitch
        assert thread_spec('M8x1.0').name == 'M8x1'

    def test_bsp_minor(self):
        # BSP G1/2 has 14 TPI, pitch ~1.814 mm; minor ~ 19.0 mm
        s = thread_spec('G1/2')
        # Pitch = 1/14 inch = 1.814 mm
        assert s.pitch_mm == pytest.approx(1.814, abs=0.01)


# ── Part.thread_hole and thread_bolt ──────────────────────────────────────────

def _make_part(units_str='mm'):
    units = UnitSystem(units_str, 'degree')
    return Part(name='t', units=units, material=Material.steel(),
                registry=ColorRegistry())


class TestThreadHole:

    def test_basic_blind_hole_builds(self):
        p = _make_part()
        # Need a body to cut from
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm),
                         (40*mm, 40*mm), (0*mm, 40*mm)], name='outline')
            return sk
        p.extrude(base, depth=20.0*mm, name='Block')

        bore = p.thread_hole(
            plane  = p.XY_plane,
            center = (20.0*mm, 20.0*mm),
            spec   = 'M8x1.25',
            depth  = 15.0*mm,
            blind  = True,
            chamfer= False,
        )
        assert bore.kind == 'cut_extrude'
        assert bore.params['thread_spec'] == 'M8'
        assert bore.params['thread_hand'] == 'right'
        assert bore.params['thread_blind'] is True
        assert bore.params['thread_through'] is False

    def test_through_hole_no_blind_relief(self):
        p = _make_part()
        bore = p.thread_hole(
            plane   = p.XY_plane,
            center  = (0.0*mm, 0.0*mm),
            spec    = 'M6',
            depth   = 10.0*mm,
            through = True,
            chamfer = False,
        )
        assert bore.params['thread_through'] is True
        assert bore.params['thread_blind'] is False
        # through=True used to add a fixed 0.5 inch (#1496). The
        # modelled cut is the named depth plus 1 mm, not 12.7 mm.
        from kenforma.constants import THROUGH_CLEARANCE_SI
        assert bore.params['depth_si'] == pytest.approx(
            0.010 + THROUGH_CLEARANCE_SI)
        assert bore.params['thread_depth_si'] == pytest.approx(0.010)

    def test_metadata_in_si_units(self):
        # Tags should be SI metres regardless of file unit system
        p_mm = _make_part('mm')
        b_mm = p_mm.thread_hole(plane=p_mm.XY_plane, center=(0*mm, 0*mm),
                                spec='M8x1.25', depth=15.0*mm, chamfer=False)
        p_in = _make_part('inch')
        # 0.5906 in = 15 mm
        b_in = p_in.thread_hole(plane=p_in.XY_plane, center=(0*inch, 0*inch),
                                spec='M8x1.25', depth=0.5906*inch, chamfer=False)
        assert b_mm.params['thread_major_si'] == pytest.approx(0.008, abs=1e-6)
        assert b_in.params['thread_major_si'] == pytest.approx(0.008, abs=1e-6)
        assert b_mm.params['thread_pitch_si'] == pytest.approx(0.00125, abs=1e-7)

    def test_requires_depth(self):
        p = _make_part()
        with pytest.raises(ValueError, match='requires depth'):
            p.thread_hole(plane=p.XY_plane, spec='M8', center=(0, 0))

    def test_unparseable_spec(self):
        p = _make_part()
        with pytest.raises(ValueError, match='Cannot parse'):
            p.thread_hole(plane=p.XY_plane, spec='nonsense',
                          center=(0, 0), depth=5.0)


class TestThreadBolt:

    def test_basic_hex_bolt_builds(self):
        p = _make_part()
        node = p.thread_bolt(spec='M8x1.25', length=30.0*mm, thread_length=20.0*mm,
                             head='hex')
        assert node.params['fastener_role'] == 'shaft'
        assert node.params['thread_spec'] == 'M8'
        assert node.params['thread_hand'] == 'right'
        assert node.params['has_runout'] is True
        # Check we have head + shaft (2 revolves + 2 sketches = 4 features)
        feats = [f for f in p._features if f.kind == 'revolve']
        assert len(feats) == 2

    def test_stud_no_head(self):
        p = _make_part()
        p.thread_bolt(spec='M8x1.25', length=20.0*mm, head='none')
        feats = [f for f in p._features if 'head' in f.name]
        assert feats == []

    def test_socket_cap(self):
        p = _make_part()
        p.thread_bolt(spec='1/4-20', length=1.0*mm, head='socket_cap')
        head_feats = [f for f in p._features if 'head' in f.name and f.kind == 'revolve']
        assert len(head_feats) == 1
        assert head_feats[0].params['head_style'] == 'socket_cap'

    def test_thread_length_default(self):
        # Default thread length per ASME B18.2.1: 2D + 6mm = 22mm for M8
        p = _make_part()
        node = p.thread_bolt(spec='M8x1.25', length=50.0*mm, head='hex')
        # Stored as si meters
        assert node.params['thread_length_si'] == pytest.approx(0.022, abs=1e-3)

    def test_thread_length_caps_at_total(self):
        # Asking for a thread_length longer than length should error
        p = _make_part()
        with pytest.raises(ValueError, match='cannot exceed'):
            p.thread_bolt(spec='M8x1.25', length=20.0*mm, thread_length=30.0*mm)

    def test_unknown_head_raises(self):
        p = _make_part()
        with pytest.raises(ValueError, match='Unknown head style'):
            p.thread_bolt(spec='M8x1.25', length=30.0*mm, head='triangular')

    def test_bolt_bbox_reasonable(self):
        # M8x30 hex bolt should have bbox ~14mm × 14mm × 35mm (head adds ~5.6mm)
        p = _make_part()
        p.thread_bolt(spec='M8x1.25', length=30.0*mm, head='hex')
        lo, hi = p.bbox_si()
        z_extent = (hi[2] - lo[2]) * 1000   # to mm
        x_extent = (hi[0] - lo[0]) * 1000
        # Z: 30mm shaft + 5.6mm head height = ~35.6mm
        assert 30 <= z_extent <= 40
        # X: 0.866 * 8 * 2 = 13.86mm
        assert 12 <= x_extent <= 16


# ── Thread hand (Wave 192) ────────────────────────────────────────────────────

class TestThreadHandResolver:
    """``thread_hand`` is authoring truth. Default right; refuse invalid."""

    def test_default_is_right(self):
        assert thread_hand() == 'right'
        assert thread_hand(hand=None, left_handed=None) == 'right'

    def test_hand_left_and_right(self):
        assert thread_hand(hand='left') == 'left'
        assert thread_hand(hand='right') == 'right'
        assert thread_hand(hand='LEFT') == 'left'

    def test_left_handed_flag(self):
        assert thread_hand(left_handed=True) == 'left'
        assert thread_hand(left_handed=False) == 'right'

    def test_agreeing_forms(self):
        assert thread_hand(hand='left', left_handed=True) == 'left'
        assert thread_hand(hand='right', left_handed=False) == 'right'

    def test_unknown_hand_refused(self):
        with pytest.raises(ValueError, match="Unknown thread hand"):
            thread_hand(hand='clockwise')

    def test_non_string_hand_refused(self):
        with pytest.raises(ValueError, match="Unknown thread hand"):
            thread_hand(hand=1)

    def test_disagreeing_forms_refused(self):
        with pytest.raises(ValueError, match='disagree'):
            thread_hand(hand='left', left_handed=False)

    def test_left_handed_must_be_bool(self):
        with pytest.raises(ValueError, match='left_handed must be True or False'):
            thread_hand(left_handed='yes')


class TestThreadHoleHand:
    """``thread_hole`` stamps ``thread_hand`` beside ``thread_spec``."""

    def test_left_stamps_thread_hand(self):
        p = _make_part()
        bore = p.thread_hole(
            plane=p.XY_plane, center=(0 * mm, 0 * mm),
            spec='M8', depth=10.0 * mm, chamfer=False, hand='left',
        )
        assert bore.params['thread_spec'] == 'M8'
        assert bore.params['thread_hand'] == 'left'

    def test_left_handed_flag_stamps_left(self):
        p = _make_part()
        bore = p.thread_hole(
            plane=p.XY_plane, center=(0 * mm, 0 * mm),
            spec='M8', depth=10.0 * mm, chamfer=False, left_handed=True,
        )
        assert bore.params['thread_hand'] == 'left'

    def test_invalid_hand_refused(self):
        p = _make_part()
        with pytest.raises(ValueError, match="Unknown thread hand"):
            p.thread_hole(
                plane=p.XY_plane, spec='M8', center=(0 * mm, 0 * mm),
                depth=10.0 * mm, hand='lh',
            )

    def test_left_does_not_change_the_bore(self):
        """LH is a stamp. The tap-drill cylinder is the same solid."""
        rh = _make_part()
        lh = _make_part()
        rh.thread_hole(
            plane=rh.XY_plane, center=(0 * mm, 0 * mm),
            spec='M8', depth=12.0 * mm, chamfer=False, hand='right',
        )
        lh.thread_hole(
            plane=lh.XY_plane, center=(0 * mm, 0 * mm),
            spec='M8', depth=12.0 * mm, chamfer=False, hand='left',
        )
        rh_bore = [f for f in rh._features if f.kind == 'cut_extrude'][0]
        lh_bore = [f for f in lh._features if f.kind == 'cut_extrude'][0]
        assert rh_bore.params['thread_major_si'] == lh_bore.params['thread_major_si']
        assert rh_bore.params['thread_minor_si'] == lh_bore.params['thread_minor_si']
        assert rh_bore.params['thread_pitch_si'] == lh_bore.params['thread_pitch_si']
        assert rh_bore.params['thread_depth_si'] == lh_bore.params['thread_depth_si']
        assert rh.bbox_si() == lh.bbox_si()


class TestThreadBoltHand:

    def test_left_stamps_thread_hand(self):
        p = _make_part()
        node = p.thread_bolt(
            spec='M8', length=30.0 * mm, hand='left',
        )
        assert node.params['thread_spec'] == 'M8'
        assert node.params['thread_hand'] == 'left'

    def test_invalid_hand_refused(self):
        p = _make_part()
        with pytest.raises(ValueError, match="Unknown thread hand"):
            p.thread_bolt(spec='M8', length=30.0 * mm, hand='acme')


_HOLE_RT = '''\
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(name='t', units=units, material=Material.steel(),
            registry=ColorRegistry())

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm),
                 (40*mm, 40*mm), (0*mm, 40*mm)], name='outline')
    return sk
part.extrude(base, depth=20.0*mm, name='Block')
top = part.offset_plane(part.XY_plane, offset=20.0*mm)
'''


class TestKenformaThreadHandRoundTrip:
    """``.kenforma`` source is the file. Re-run it; the stamp stays."""

    def test_default_source_stamps_right(self):
        source = _HOLE_RT + (
            "part.thread_hole(plane=top, center=(20*mm, 20*mm), "
            "spec='M8', depth=12*mm, through=True, name='Tap')\n"
        )
        first = execute_kenforma_source(source)['part']
        again = execute_kenforma_source(source)['part']
        for part in (first, again):
            bore = part._feature_index['Tap']
            assert bore.params['thread_spec'] == 'M8'
            assert bore.params['thread_hand'] == 'right'

    def test_left_source_round_trips(self):
        source = _HOLE_RT + (
            "part.thread_hole(plane=top, center=(20*mm, 20*mm), "
            "spec='M8', depth=12*mm, through=True, hand='left', name='Tap')\n"
        )
        first = execute_kenforma_source(source)['part']
        again = execute_kenforma_source(source)['part']
        assert first._feature_index['Tap'].params['thread_hand'] == 'left'
        assert again._feature_index['Tap'].params['thread_hand'] == 'left'
        assert first._feature_index['Tap'].params['thread_spec'] == 'M8'

    def test_left_handed_flag_in_source(self):
        source = _HOLE_RT + (
            "part.thread_hole(plane=top, center=(20*mm, 20*mm), "
            "spec='M8', depth=12*mm, through=True, left_handed=True, "
            "name='Tap')\n"
        )
        part = execute_kenforma_source(source)['part']
        assert part._feature_index['Tap'].params['thread_hand'] == 'left'

    def test_invalid_hand_in_source_refused(self):
        source = _HOLE_RT + (
            "part.thread_hole(plane=top, center=(20*mm, 20*mm), "
            "spec='M8', depth=12*mm, through=True, hand='both', name='Tap')\n"
        )
        with pytest.raises(ValueError, match="Unknown thread hand"):
            execute_kenforma_source(source)

    def test_bolt_source_round_trips(self):
        source = '''\
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(name='b', units=units, material=Material.steel(),
            registry=ColorRegistry())
part.thread_bolt(spec='M8', length=30*mm, hand='left', name='Bolt')
'''
        first = execute_kenforma_source(source)['part']
        again = execute_kenforma_source(source)['part']
        assert first._feature_index['Bolt_shaft'].params['thread_hand'] == 'left'
        assert again._feature_index['Bolt_shaft'].params['thread_hand'] == 'left'


# Independent shop-drill literals typed from the ISO charts (not
# imported from kenforma.thread). Coarse: every first-choice size
# M1..M52. Fine: the listed pitches plus the rest of the 87-row set
# checked via coverage / D-P sanity.

_ISO_COARSE_SHOP_MM = (
    (1, 0.75), (1.2, 0.95), (1.6, 1.25), (2, 1.6), (2.5, 2.05),
    (3, 2.5), (4, 3.3), (5, 4.2), (6, 5.0), (8, 6.8), (10, 8.5),
    (12, 10.2), (14, 12), (16, 14), (18, 15.5), (20, 17.5), (22, 19.5),
    (24, 21), (27, 24), (30, 26.5), (33, 29.5), (36, 32), (39, 35),
    (42, 37.5), (45, 40.5), (48, 43), (52, 47),
)

_ISO_FINE_SHOP_MM = (
    ('M6x0.75', 5.2),
    ('M8x1', 7.0),
    ('M8x0.75', 7.2),
    ('M10x1.25', 8.8),
    ('M10x1', 9.0),
    ('M12x1.5', 10.5),
    ('M12x1.25', 10.8),
    ('M16x1.5', 14.5),
    ('M20x1.5', 18.5),
    ('M36x3', 33),
    ('M52x4', 48),
)


class TestIsoShopTapDrills:
    """ISO metric tap drills at default 75% are stocked shop sizes."""

    @pytest.mark.parametrize('major_mm, drill_mm', _ISO_COARSE_SHOP_MM)
    def test_coarse_shop_drill(self, major_mm, drill_mm):
        got = thread_spec(f'M{major_mm:g}').tap_drill_mm
        assert got == pytest.approx(drill_mm, abs=1e-9)

    @pytest.mark.parametrize('name, drill_mm', _ISO_FINE_SHOP_MM)
    def test_fine_shop_drill(self, name, drill_mm):
        got = thread_spec(name).tap_drill_mm
        assert got == pytest.approx(drill_mm, abs=1e-9)

    def test_table_covers_every_iso_combo(self):
        expected = {
            (d, p) for d, (c, f) in _ISO_TABLE.items() for p in [c, *f]
        }
        assert set(_ISO_TAP_DRILL_MM) == expected
        assert len(_ISO_TAP_DRILL_MM) == 87

    def test_every_row_within_005_mm_of_d_minus_p(self):
        for d, (c, f) in _ISO_TABLE.items():
            for p in [c, *f]:
                name = f'M{d:g}' if p == c else f'M{d:g}x{p:g}'
                drill = thread_spec(name).tap_drill_mm
                assert abs(drill - (d - p)) <= 0.05 + 1e-9

    def test_int_75_engagement_equals_default(self):
        default = thread_spec('M8x1.25')
        as_int = thread_spec('M8x1.25', engagement=75)
        assert as_int.tap_drill_mm == pytest.approx(default.tap_drill_mm, abs=1e-9)
        assert as_int.tap_drill_mm == pytest.approx(6.8, abs=1e-9)

    def test_non_default_engagement_uses_handbook_formula(self):
        got = thread_spec('M8x1.25', engagement=50).tap_drill_mm
        assert got == pytest.approx(7.188125, abs=1e-9)

    def test_un_and_bsp_tap_drills_unchanged(self):
        assert thread_spec('1/4-20').tap_drill == pytest.approx(0.2012875, abs=1e-9)
        assert thread_spec('G1/2').tap_drill == pytest.approx(0.756375, abs=1e-9)

    def test_thread_spec_docstring_m8_example(self):
        assert thread_spec('M8x1.25').tap_drill_mm == pytest.approx(6.8, abs=1e-9)
        from kenforma import thread as thread_mod
        failures, _ = doctest.testmod(thread_mod, optionflags=doctest.ELLIPSIS)
        assert failures == 0

    @pytest.mark.parametrize('diameter_mm, spec', (
        (6.8, 'M8x1.25'),
        (5.0, 'M6x1'),
        (8.5, 'M10x1.5'),
    ))
    def test_shop_bore_cosmetic_thread_does_not_warn(self, diameter_mm, spec):
        part = _bore_plate(diameter_mm)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            part.cosmetic_thread('Bore.wall', spec=spec)
        misfit = [w for w in caught if issubclass(w.category, UserWarning)]
        assert misfit == []


def _bore_plate(diameter_mm):
    """Plate with a through-cut named Bore at ``diameter_mm``."""
    part = Part(
        name='t',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def plate_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='plate',
        )
        return sk

    part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
    radius = (diameter_mm / 2.0) * mm

    @part.sketch(part.offset_plane(part.XY_plane, offset=8.0 * mm))
    def bore_sk(sk):
        o = sk.point(10.0 * mm, 10.0 * mm)
        c = sk.circle(o, radius, name='bore')
        sk.constrain(sk.fixed_point(o), sk.radius(c) == radius)
        return sk

    part.cut_extrude(bore_sk, depth=10.0 * mm, name='Bore')
    return part
