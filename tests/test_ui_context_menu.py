"""
What a right-click offers — cloud tier, no Qt.

``kenforma.ui.context_menu`` decides the menu from what the cursor is
over. U2 step 3: step 1 split the gesture so a right *click* opens a
menu at all, and that menu has shown the same entries wherever you
clicked ever since. The design note's whole point is that SolidWorks
and NX do not do that.

Five targets, and the one that matters most is still the instance hit
--------------------------------------------------------
A click that hits an instance but names no face is **not** empty space.
The old menu could not tell the difference because it never asked; the
entries that do not need a face still apply, and a user who right-clicks
a part expects to be able to open it.

Two decisions here are choices rather than mechanics, and each gets a
test so a later reader can see they were made on purpose:

* **This drops what does not apply; the ring greys it out.** The ring
  says why in its own code — directions are what is being learned, and
  entries that move teach nothing. A menu is read top to bottom and has
  no geometry to learn, so a permanently dead row is one the eye skips
  every time.
* **Mate mode is the exception**, and keeps its row with a reason,
  because an assembly is one F5 away — it goes live in the same session.
"""

from __future__ import annotations

from kenforma.ui.context_menu import (
    EMPTY, EDGE_IN_ASSEMBLY, EDGE_IN_PART, FACE_IN_ASSEMBLY, FACE_IN_PART,
    IDLE_SKETCH, INSTANCE, KEY_SKETCH_VISIBILITY,
    KEY_COPY_ID, KEY_DRAG_FEATURE, KEY_DRAG_MATE, KEY_INSERT_ID, KEY_MATE_MODE,
    KEY_NAMED_FACES, KEY_OPEN, KEY_RENAME_FACE, KEY_SECTION_FACE,
    KEY_CHAMFER, KEY_COLOR, KEY_DATUM, KEY_DIMENSION, KEY_DRAFT, KEY_FILLET,
    KEY_AA, KEY_AAR, KEY_AFL, KEY_AL, KEY_AO, KEY_APM, KEY_ARO, KEY_ARS, KEY_AVG, KEY_BAS, KEY_BSL, KEY_BTW, KEY_BTWE, KEY_CB, KEY_CF, KEY_CFC, KEY_CFH, KEY_CHF, KEY_CHN, KEY_CR, KEY_CRL, KEY_CS, KEY_DC, KEY_DIA, KEY_DLF, KEY_DLN, KEY_DMMC, KEY_DP, KEY_DRV, KEY_DSZ, KEY_DTT, KEY_ENV, KEY_EQSP, KEY_FAV, KEY_FBA, KEY_FDV, KEY_FIT, KEY_FRF, KEY_FS, KEY_FTL, KEY_FTP, KEY_FUB, KEY_FUD, KEY_FUDO, KEY_HCS, KEY_HOME, KEY_IND, KEY_LE, KEY_LIM, KEY_LNF, KEY_LSP, KEY_MDT, KEY_MMC, KEY_MSZ, KEY_OAH, KEY_ODN, KEY_OFS, KEY_ORI, KEY_ORS, KEY_RAD, KEY_RML, KEY_SOS, KEY_STH, KEY_TLD, KEY_NAME_FACE, KEY_NTS, KEY_NX, KEY_PM, KEY_PRJ, KEY_REF, KEY_SF, KEY_SLO, KEY_THR, KEY_TP, KEY_TPL, KEY_TRL, KEY_TYP, KEY_UB, KEY_UDP, KEY_UDO,
    KEY_PRESENT,
    KEY_SL, KEY_SPH, KEY_SQ, KEY_ST,
    KEY_DELETE_FACE, KEY_OFFSET_FACE, KEY_PLACE_HOLE, KEY_SHELL,
    KEY_SKETCH_ON_FACE, KEY_THICKEN, KEY_TOLERANCE,
    KEY_MOVE_TRIAD, KEY_PROPERTIES,
    KEY_EXIT_ISOLATE, KEY_HIDE, KEY_ISOLATE,
    KEY_SKETCH_ON_PLANE, KEY_TOGGLE_TRANSPARENCY, TOOLBAR_MAX,
    MenuGroup, MenuState, Target, classify, entries_for, toolbar_entries,
)


class Pick:
    """A ``PickResult``, as much of one as ``classify`` reads."""

    def __init__(self, instance_name=None, face=None, instance_index=-1,
                 edge=None):
        self.instance_name = instance_name
        self.face = face
        self.instance_index = instance_index
        self.edge = edge


def leaves(entries):
    """RadialItems in menu order, walking one submenu level."""
    out = []
    for item in entries:
        nested = getattr(item, 'entries', None)
        if getattr(item, 'title', None) is not None and nested is not None:
            out.extend(nested)
        else:
            out.append(item)
    return out


def keys(entries):
    return [e.key for e in leaves(entries)]


def entry(entries, key):
    return next(e for e in leaves(entries) if e.key == key)


def groups_of(entries):
    return [item for item in entries if isinstance(item, MenuGroup)]


# The part-face key set on main @ 8c44b4c2, before nesting. Completeness
# compares against this frozen list, not against today's entries_for.
_PRE_NEST_PART_FACE_KEYS = frozenset((
    'copy_id', 'insert_id', 'rename_face', 'section_face', 'sketch_on_face',
    'place_hole', 'fillet_edge', 'chamfer_edge', 'draft_face', 'shell_face',
    'thicken_face', 'offset_face', 'delete_face',
    'mark_datum', 'declare_tolerance', 'declare_dimension', 'paint_face',
    'place_pmi', 'name_face', 'mark_not_to_scale', 'mark_single_limit',
    'mark_nx', 'mark_statistical', 'mark_arc_length', 'mark_spherical',
    'mark_controlled_radius', 'mark_square', 'mark_deep', 'mark_counterbore',
    'mark_countersink', 'mark_spotface', 'mark_taper', 'mark_slope',
    'mark_chamfer', 'mark_thru', 'mark_typical', 'mark_equally_spaced',
    'mark_continuous_feature', 'mark_between', 'mark_all_around',
    'mark_all_over', 'mark_leader_elbow', 'mark_double_circle',
    'mark_continuous_feature_hexagon', 'mark_between_extremities',
    'mark_datum_target', 'mark_composite_fcf', 'mark_movable_datum_target',
    'mark_envelope', 'mark_free_state', 'mark_projected', 'mark_independency',
    'mark_tangent_plane', 'mark_unequally_disposed', 'mark_translation',
    'mark_fcf_translation', 'mark_fcf_unequally_disposed',
    'mark_fcf_unequally_disposed_offset', 'mark_fcf_tangent_plane',
    'mark_fcf_derived', 'mark_fcf_unit_basis', 'mark_fcf_average',
    'mark_fcf_reference', 'mark_fcf_basic', 'mark_reference', 'mark_basic',
    'mark_derived', 'mark_unit_basis', 'mark_average', 'mark_mmc',
    'mark_diametral', 'mark_datum_mmc', 'mark_arrows_outside', 'mark_limit',
    'mark_unequally_disposed_offset', 'mark_plus_minus',
    'mark_asymmetric_plus_minus', 'mark_diametral_size', 'mark_mmc_lmc_size',
    'mark_statistical_hexagon', 'mark_origin_circle', 'mark_chain_form',
    'mark_baseline_form', 'mark_ordinate_form', 'mark_through_line_diameter',
    'mark_hole_callout', 'mark_angular_arc', 'mark_radial',
    'mark_diametral_form', 'mark_linear_form', 'mark_offset_span',
    'mark_dimension_line', 'mark_arrowed_span', 'mark_rim_leader',
    'mark_circular_leader', 'mark_linear_span', 'mark_origin_arrowhead',
    'mark_adjacent_feature_line', 'mark_shared_origin_stack',
    'mark_opposite_rim_span', 'move_triad', 'properties', 'fit', 'home',
    'mate_mode', 'named_faces',
))


# ── classify ──────────────────────────────────────────────────────────

class TestClassify:

    def test_a_face_in_an_assembly(self):
        t = classify(Pick('arm', 'Boss.top', 0), in_assembly=True)
        assert t.kind == FACE_IN_ASSEMBLY
        assert t.identifier == 'Boss.top'
        assert t.instance_name == 'arm'

    def test_the_same_pick_in_a_part_run(self):
        """One body, no instance table — nothing here is about
        instances, so the entries differ even though the pick does not."""
        t = classify(Pick('arm', 'Boss.top', 0), in_assembly=False)
        assert t.kind == FACE_IN_PART

    def test_an_instance_with_no_named_face(self):
        """The click did land on something. This is the distinction the
        old menu could not make."""
        t = classify(Pick('arm', None, 0), in_assembly=True)
        assert t.kind == INSTANCE
        assert t.instance_name == 'arm'

    def test_an_index_with_no_name_is_still_a_hit(self):
        t = classify(Pick(None, None, 3), in_assembly=True)
        assert t.kind == INSTANCE

    def test_a_negative_index_is_the_widgets_nothing_here(self):
        t = classify(Pick(None, None, -1), in_assembly=True)
        assert t.kind == EMPTY

    def test_no_pick_at_all(self):
        assert classify(None, in_assembly=True).kind == EMPTY

    def test_a_faceless_hit_in_a_part_run_is_empty(self):
        """There is no instance to act on in a part run, so an instance
        menu there would offer Open and Transparent for nothing."""
        assert classify(Pick(None, None, 0), in_assembly=False).kind == EMPTY

    def test_it_reads_an_identifier_as_well_as_a_face(self):
        """``FacePick`` spells it ``identifier`` and ``PickResult``
        spells it ``face``; both reach this."""
        class FacePick:
            instance_name = 'arm'
            identifier = 'Boss.top'
        assert classify(FacePick(), in_assembly=True).kind == FACE_IN_ASSEMBLY

    def test_an_edge_wins_over_its_face(self):
        """The click was on the curve. A face-interior click leaves
        ``edge`` unset and stays a face target."""
        t = classify(Pick('arm', 'Boss.top', 0, edge='Boss.top.edge_2'),
                     in_assembly=True)
        assert t.kind == EDGE_IN_ASSEMBLY
        assert t.identifier == 'Boss.top.edge_2'
        assert t.instance_name == 'arm'

    def test_the_same_edge_in_a_part_run(self):
        t = classify(Pick(None, 'Plate.top', 0, edge='Plate.top.edge_0'),
                     in_assembly=False)
        assert t.kind == EDGE_IN_PART
        assert t.identifier == 'Plate.top.edge_0'

    def test_it_reads_an_edge_pick_payload(self):
        """``gpu.edge_pick.EdgePick`` splits identifier / face / index
        and has no ``face`` field. classify must not treat that
        identifier as a face name."""
        class EdgePick:
            identifier = 'Handle.side_0.edge_2'
            face_identifier = 'Handle.side_0'
            index = 2
            instance_name = 'mug'
        t = classify(EdgePick(), in_assembly=True)
        assert t.kind == EDGE_IN_ASSEMBLY
        assert t.identifier == 'Handle.side_0.edge_2'


# ── the four menus ────────────────────────────────────────────────────

class TestAFaceInAPartRun:

    def setup_method(self):
        self.target = Target(FACE_IN_PART, None, 'Plate.top')
        self.entries = entries_for(self.target, MenuState(has_part=True))

    def test_copy_and_insert_lead(self):
        """The answer to the question a click asks. They lead Appearance
        so the top level stays Sketch / Features / View / Appearance /
        Notes / Properties."""
        appearance = next(
            item for item in self.entries
            if getattr(item, 'title', None) == 'Appearance')
        assert keys(appearance.entries)[:2] == [KEY_COPY_ID, KEY_INSERT_ID]

    def test_it_offers_the_face_commands(self):
        assert KEY_RENAME_FACE in keys(self.entries)
        assert KEY_SECTION_FACE in keys(self.entries)
        assert KEY_SKETCH_ON_FACE in keys(self.entries)
        assert KEY_PLACE_HOLE in keys(self.entries)

    def test_it_offers_whole_face_rounding(self):
        """#802 wrote the named-edge rows. A face still means every
        edge of that face — the leftover K1 form."""
        assert KEY_FILLET in keys(self.entries)
        assert KEY_CHAMFER in keys(self.entries)
        assert entry(self.entries, KEY_FILLET).label == 'Fillet this face…'
        assert entry(self.entries, KEY_CHAMFER).label == 'Chamfer this face…'

    def test_it_offers_named_face_draft_and_shell(self):
        """#814 wrote whole-face rounding. Draft / shell are the
        leftover named-face place rows — Edit already names the
        faces / openings it leaves put."""
        assert KEY_DRAFT in keys(self.entries)
        assert KEY_SHELL in keys(self.entries)
        assert KEY_THICKEN in keys(self.entries)
        assert KEY_OFFSET_FACE in keys(self.entries)
        assert KEY_DELETE_FACE in keys(self.entries)
        assert entry(self.entries, KEY_DRAFT).label == 'Draft this face…'
        assert entry(self.entries, KEY_SHELL).label == 'Shell this face…'
        assert entry(self.entries, KEY_THICKEN).label == 'Thicken this face…'
        assert entry(self.entries, KEY_OFFSET_FACE).label == 'Offset this face…'
        assert entry(self.entries, KEY_DELETE_FACE).label == 'Delete this face…'

    def test_it_offers_mark_as_datum(self):
        """#822 wrote draft / shell. Datum is the leftover named-face
        PMI row — the kernel already records as_datum."""
        assert KEY_DATUM in keys(self.entries)
        assert entry(self.entries, KEY_DATUM).label == 'Mark as datum…'
        assert 'Plate.top' in entry(self.entries, KEY_DATUM).tooltip

    def test_it_offers_declare_tolerance(self):
        """#833 wrote as_datum. Tolerance is the leftover named-face
        PMI row — the kernel already records NamedFace.tolerance."""
        assert KEY_TOLERANCE in keys(self.entries)
        assert entry(self.entries, KEY_TOLERANCE).label == (
            'Declare tolerance…')
        assert 'Plate.top' in entry(self.entries, KEY_TOLERANCE).tooltip

    def test_it_offers_declare_dimension(self):
        """#839 wrote .tolerance. Dimension is the leftover named-face
        PMI row — the kernel already records NamedFace.dimension."""
        assert KEY_DIMENSION in keys(self.entries)
        assert entry(self.entries, KEY_DIMENSION).label == (
            'Declare dimension…')
        assert 'Plate.top' in entry(self.entries, KEY_DIMENSION).tooltip

    def test_it_offers_paint_this_face(self):
        """#845 wrote .dimension. Paint is the leftover named-face
        appearance row — the kernel already records NamedFace.set_color."""
        assert KEY_COLOR in keys(self.entries)
        assert entry(self.entries, KEY_COLOR).label == 'Paint this face…'
        assert 'Plate.top' in entry(self.entries, KEY_COLOR).tooltip

    def test_it_offers_place_pmi_here(self):
        """#851 wrote .set_color. Present is the leftover named-face
        PMI layout row — the kernel already records NamedFace.present_at."""
        assert KEY_PRESENT in keys(self.entries)
        assert entry(self.entries, KEY_PRESENT).label == 'Place PMI here…'
        assert 'Plate.top' in entry(self.entries, KEY_PRESENT).tooltip

    def test_it_offers_name_this_face(self):
        """#857 wrote .present_at. Name is the leftover named-face
        alias row — the kernel already records Part.rename_face."""
        assert KEY_NAME_FACE in keys(self.entries)
        assert entry(self.entries, KEY_NAME_FACE).label == (
            'Name this face in the file…')
        assert 'Plate.top' in entry(self.entries, KEY_NAME_FACE).tooltip

    def test_it_offers_mark_as_not_to_scale(self):
        """#863 wrote rename_face. Not-to-scale is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., not_to_scale=True)."""
        assert KEY_NTS in keys(self.entries)
        assert entry(self.entries, KEY_NTS).label == (
            'Mark as not to scale…')
        assert 'Plate.top' in entry(self.entries, KEY_NTS).tooltip

    def test_it_offers_mark_as_max_min(self):
        """#870 wrote not_to_scale. Single-limit is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., maximum=True) / minimum=True."""
        assert KEY_SL in keys(self.entries)
        assert entry(self.entries, KEY_SL).label == (
            'Mark as MAX / MIN…')
        assert 'Plate.top' in entry(self.entries, KEY_SL).tooltip

    def test_it_offers_mark_as_nx(self):
        """#875 wrote MAX / MIN. Repetitive nX is the leftover
        named-face PMI count — the kernel already records
        NamedFace.dimension(..., places=N)."""
        assert KEY_NX in keys(self.entries)
        assert entry(self.entries, KEY_NX).label == 'Mark as nX…'
        assert 'Plate.top' in entry(self.entries, KEY_NX).tooltip

    def test_it_offers_mark_as_st(self):
        """#880 wrote places. Statistical ST is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., statistical=True)."""
        assert KEY_ST in keys(self.entries)
        assert entry(self.entries, KEY_ST).label == 'Mark as ST…'
        assert 'Plate.top' in entry(self.entries, KEY_ST).tooltip

    def test_it_offers_mark_as_arc_length(self):
        """#887 wrote statistical. Arc length is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., arc_length=True)."""
        assert KEY_AL in keys(self.entries)
        assert entry(self.entries, KEY_AL).label == 'Mark as arc length…'
        assert 'Plate.top' in entry(self.entries, KEY_AL).tooltip

    def test_it_offers_mark_as_spherical(self):
        """#892 wrote arc_length. Spherical is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., spherical=True)."""
        assert KEY_SPH in keys(self.entries)
        assert entry(self.entries, KEY_SPH).label == 'Mark as spherical…'
        assert 'Plate.top' in entry(self.entries, KEY_SPH).tooltip

    def test_it_offers_mark_as_cr(self):
        """#898 wrote spherical. CR is the leftover named-face
        PMI flag — the kernel already records
        NamedFace.dimension(..., controlled_radius=True)."""
        assert KEY_CR in keys(self.entries)
        assert entry(self.entries, KEY_CR).label == 'Mark as CR…'
        assert 'Plate.top' in entry(self.entries, KEY_CR).tooltip

    def test_it_offers_mark_as_square(self):
        """#905 wrote CR. Square is the leftover named-face
        PMI flag — the kernel already records
        NamedFace.dimension(..., square=True)."""
        assert KEY_SQ in keys(self.entries)
        assert entry(self.entries, KEY_SQ).label == 'Mark as square…'
        assert 'Plate.top' in entry(self.entries, KEY_SQ).tooltip

    def test_it_offers_mark_as_deep(self):
        """#909 wrote square. Deep is the leftover named-face
        PMI flag — the kernel already records
        NamedFace.dimension(..., depth=True)."""
        assert KEY_DP in keys(self.entries)
        assert entry(self.entries, KEY_DP).label == 'Mark as deep…'
        assert 'Plate.top' in entry(self.entries, KEY_DP).tooltip

    def test_it_offers_mark_as_counterbore(self):
        """#914 wrote deep. Counterbore is the leftover named-face
        PMI flag — the kernel already records
        NamedFace.dimension(..., counterbore=True)."""
        assert KEY_CB in keys(self.entries)
        assert entry(self.entries, KEY_CB).label == 'Mark as counterbore…'
        assert 'Plate.top' in entry(self.entries, KEY_CB).tooltip

    def test_it_offers_mark_as_countersink(self):
        """#921 wrote counterbore. Countersink is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., countersink=True)."""
        assert KEY_CS in keys(self.entries)
        assert entry(self.entries, KEY_CS).label == 'Mark as countersink…'
        assert 'Plate.top' in entry(self.entries, KEY_CS).tooltip

    def test_it_offers_mark_as_spotface(self):
        """#928 wrote countersink. Spotface is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., spotface=True)."""
        assert KEY_SF in keys(self.entries)
        assert entry(self.entries, KEY_SF).label == 'Mark as spotface…'
        assert 'Plate.top' in entry(self.entries, KEY_SF).tooltip

    def test_it_offers_mark_as_taper(self):
        """#934 wrote spotface. Taper is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., taper=True)."""
        assert KEY_TP in keys(self.entries)
        assert entry(self.entries, KEY_TP).label == 'Mark as taper…'
        assert 'Plate.top' in entry(self.entries, KEY_TP).tooltip

    def test_it_offers_mark_as_slope(self):
        """#941 wrote taper. Slope is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., slope=True)."""
        assert KEY_SLO in keys(self.entries)
        assert entry(self.entries, KEY_SLO).label == 'Mark as slope…'
        assert 'Plate.top' in entry(self.entries, KEY_SLO).tooltip

    def test_it_offers_mark_as_chamfer(self):
        """#948 wrote slope. Chamfer is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., chamfer=True)."""
        assert KEY_CHF in keys(self.entries)
        assert entry(self.entries, KEY_CHF).label == 'Mark as chamfer…'
        assert 'Plate.top' in entry(self.entries, KEY_CHF).tooltip

    def test_it_offers_mark_as_thru(self):
        """#952 wrote chamfer. Thru is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., thru=True)."""
        assert KEY_THR in keys(self.entries)
        assert entry(self.entries, KEY_THR).label == 'Mark as thru…'
        assert 'Plate.top' in entry(self.entries, KEY_THR).tooltip

    def test_it_offers_mark_as_typical(self):
        """#960 wrote thru. TYP is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., typical=True)."""
        assert KEY_TYP in keys(self.entries)
        assert entry(self.entries, KEY_TYP).label == 'Mark as TYP…'
        assert 'Plate.top' in entry(self.entries, KEY_TYP).tooltip

    def test_it_offers_mark_as_equally_spaced(self):
        """#965 wrote TYP. EQ SP is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., equally_spaced=True)."""
        assert KEY_EQSP in keys(self.entries)
        assert entry(self.entries, KEY_EQSP).label == 'Mark as EQ SP…'
        assert 'Plate.top' in entry(self.entries, KEY_EQSP).tooltip

    def test_it_offers_mark_as_continuous_feature(self):
        """#971 wrote EQ SP. CF is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., continuous_feature=True)."""
        assert KEY_CF in keys(self.entries)
        assert entry(self.entries, KEY_CF).label == 'Mark as CF…'
        assert 'Plate.top' in entry(self.entries, KEY_CF).tooltip

    def test_it_offers_mark_as_between(self):
        """#977 wrote CF. Between is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., between=True)."""
        assert KEY_BTW in keys(self.entries)
        assert entry(self.entries, KEY_BTW).label == 'Mark as between…'
        assert 'Plate.top' in entry(self.entries, KEY_BTW).tooltip

    def test_it_offers_mark_as_all_around(self):
        """#983 wrote between. All around is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., all_around=True)."""
        assert KEY_AA in keys(self.entries)
        assert entry(self.entries, KEY_AA).label == 'Mark as all around…'
        assert 'Plate.top' in entry(self.entries, KEY_AA).tooltip

    def test_it_offers_mark_as_all_over(self):
        """#989 wrote all around. All over is the leftover
        named-face PMI flag — the kernel already records
        NamedFace.dimension(..., all_over=True)."""
        assert KEY_AO in keys(self.entries)
        assert entry(self.entries, KEY_AO).label == 'Mark as all over…'
        assert 'Plate.top' in entry(self.entries, KEY_AO).tooltip

    def test_it_offers_mark_as_leader_elbow(self):
        """#996 wrote all over. Leader-elbow is the leftover
        #998 furniture — the kernel already records
        NamedFace.dimension(..., all_around=True) and
        drawings paint the circle on the leader land."""
        assert KEY_LE in keys(self.entries)
        assert entry(self.entries, KEY_LE).label == 'Mark as leader-elbow…'
        assert 'Plate.top' in entry(self.entries, KEY_LE).tooltip

    def test_it_offers_mark_as_double_circle(self):
        """#1003 wrote leader-elbow. Double-circle is the leftover
        #1001 furniture — the kernel already records
        NamedFace.dimension(..., all_over=True) and
        drawings paint the pair on the leader land."""
        assert KEY_DC in keys(self.entries)
        assert entry(self.entries, KEY_DC).label == 'Mark as double-circle…'
        assert 'Plate.top' in entry(self.entries, KEY_DC).tooltip

    def test_it_offers_mark_as_cf_hexagon(self):
        """#1007 wrote double-circle. CF hexagon is the leftover
        #1009 furniture — the kernel already records
        NamedFace.dimension(..., continuous_feature=True) and
        drawings paint the hexagon around CF."""
        assert KEY_CFH in keys(self.entries)
        assert entry(self.entries, KEY_CFH).label == 'Mark as CF hexagon…'
        assert 'Plate.top' in entry(self.entries, KEY_CFH).tooltip

    def test_it_offers_mark_as_between_ab(self):
        """#1013 wrote CF hexagon. Between A/B is the leftover
        #1017 furniture — the kernel already records
        NamedFace.dimension(..., between_from=, between_to=) and
        drawings paint ↔ A/B after the between symbol."""
        assert KEY_BTWE in keys(self.entries)
        assert entry(self.entries, KEY_BTWE).label == 'Mark as between A/B…'
        assert 'Plate.top' in entry(self.entries, KEY_BTWE).tooltip

    def test_it_offers_mark_as_datum_target(self):
        """#1020 wrote between A/B. Datum target is the leftover
        #1023 furniture — the kernel already records
        NamedFace.datum_target(index, area=) and
        drawings paint the §4.24 divided circle."""
        assert KEY_DTT in keys(self.entries)
        assert entry(self.entries, KEY_DTT).label == 'Mark as datum target…'
        assert 'Plate.top' in entry(self.entries, KEY_DTT).tooltip

    def test_it_offers_mark_as_composite_fcf(self):
        """#1026 wrote datum target. Composite FCF is the leftover
        #1029 furniture — the kernel already records
        NamedFace.tolerance(..., composite=, composite_datums=)
        and drawings paint the stacked feature-control frame."""
        assert KEY_CFC in keys(self.entries)
        assert entry(self.entries, KEY_CFC).label == 'Mark as composite FCF…'
        assert 'Plate.top' in entry(self.entries, KEY_CFC).tooltip

    def test_it_offers_mark_as_movable_datum_target(self):
        """#1026 wrote the fixed circle. Movable datum target
        is the leftover #1034 furniture — the kernel already
        records NamedFace.datum_target(..., movable=True) and
        drawings paint the §4.24 triangle on the leader."""
        assert KEY_MDT in keys(self.entries)
        assert entry(self.entries, KEY_MDT).label == (
            'Mark as movable datum target…')
        assert 'Plate.top' in entry(self.entries, KEY_MDT).tooltip
        assert 'movable=True' in entry(self.entries, KEY_MDT).tooltip

    def test_it_offers_mark_as_envelope(self):
        """#1036 wrote the movable triangle. Envelope is the leftover
        #1038 furniture — the kernel already records
        NamedFace.dimension(..., envelope=True) and
        drawings paint Ⓔ after a feature of size."""
        assert KEY_ENV in keys(self.entries)
        assert entry(self.entries, KEY_ENV).label == 'Mark as envelope…'
        assert 'Plate.top' in entry(self.entries, KEY_ENV).tooltip
        assert 'envelope=True' in entry(self.entries, KEY_ENV).tooltip

    def test_it_offers_mark_as_free_state(self):
        """#1044 wrote the envelope Ⓔ. Free state is the leftover
        #1046 furniture — the kernel already records
        NamedFace.dimension(..., free_state=True) and
        drawings paint Ⓕ after a size or angle."""
        assert KEY_FS in keys(self.entries)
        assert entry(self.entries, KEY_FS).label == 'Mark as free state…'
        assert 'Plate.top' in entry(self.entries, KEY_FS).tooltip
        assert 'free_state=True' in entry(self.entries, KEY_FS).tooltip

    def test_it_offers_mark_as_projected(self):
        """#1049 wrote the free-state Ⓕ. Projected is the leftover
        #1052 furniture — the kernel already records
        NamedFace.dimension(..., projected=True) and
        drawings paint Ⓟ after a size or angle."""
        assert KEY_PRJ in keys(self.entries)
        assert entry(self.entries, KEY_PRJ).label == 'Mark as projected…'
        assert 'Plate.top' in entry(self.entries, KEY_PRJ).tooltip
        assert 'projected=True' in entry(self.entries, KEY_PRJ).tooltip

    def test_it_offers_mark_as_independency(self):
        """#1055 wrote the projected Ⓟ. Independency is the leftover
        #1057 furniture — the kernel already records
        NamedFace.dimension(..., independency=True) and
        drawings paint Ⓘ after a feature of size."""
        assert KEY_IND in keys(self.entries)
        assert entry(self.entries, KEY_IND).label == 'Mark as independency…'
        assert 'Plate.top' in entry(self.entries, KEY_IND).tooltip
        assert 'independency=True' in entry(self.entries, KEY_IND).tooltip

    def test_it_offers_mark_as_tangent_plane(self):
        """#1061 wrote the independency Ⓘ. Tangent plane is the leftover
        #1062 furniture — the kernel already records
        NamedFace.dimension(..., tangent_plane=True) and
        drawings paint Ⓣ after a size or angle."""
        assert KEY_TPL in keys(self.entries)
        assert entry(self.entries, KEY_TPL).label == 'Mark as tangent plane…'
        assert 'Plate.top' in entry(self.entries, KEY_TPL).tooltip
        assert 'tangent_plane=True' in entry(self.entries, KEY_TPL).tooltip

    def test_it_offers_mark_as_unequally_disposed(self):
        """#1069 wrote the tangent-plane Ⓣ. Unequally disposed is
        the leftover Wave 170 furniture — drawings paint Ⓤ
        after a size or angle when NamedFace.dimension(...,
        unequally_disposed=True) is set."""
        assert KEY_UDP in keys(self.entries)
        assert entry(self.entries, KEY_UDP).label == (
            'Mark as unequally disposed…')
        assert 'Plate.top' in entry(self.entries, KEY_UDP).tooltip
        assert 'unequally_disposed=True' in entry(self.entries, KEY_UDP).tooltip

    def test_it_offers_mark_as_translation(self):
        """#1074 wrote the unequally-disposed Ⓤ. Planner locked
        Wave 171 as the Y14.5 translation modifier — this row
        writes translation=True on the last size or angle."""
        assert KEY_TRL in keys(self.entries)
        assert entry(self.entries, KEY_TRL).label == 'Mark as translation…'
        assert 'Plate.top' in entry(self.entries, KEY_TRL).tooltip
        assert 'translation=True' in entry(self.entries, KEY_TRL).tooltip

    def test_it_offers_mark_as_fcf_translation(self):
        """#1081 wrote translation=True on a size or angle.
        FCF / tolerance translation is the leftover Planner
        lock — this row writes translation=True on the last
        NamedFace.tolerance. The FCF-cell triangle stays on
        Drawings Wave 172."""
        assert KEY_FTL in keys(self.entries)
        assert entry(self.entries, KEY_FTL).label == (
            'Mark as FCF translation…')
        assert 'Plate.top' in entry(self.entries, KEY_FTL).tooltip
        assert 'translation=True' in entry(self.entries, KEY_FTL).tooltip

    def test_it_offers_mark_as_fcf_unequally_disposed(self):
        """#1074 wrote unequally_disposed=True on a size or
        angle. FCF / tolerance unequally disposed is the
        leftover Planner lock — this row writes
        unequally_disposed=True on the last
        NamedFace.tolerance. D7 FCF-cell Ⓤ already
        ships (#1156). Not a redo of #1074, #1154, or
        #1085."""
        assert KEY_FUD in keys(self.entries)
        assert entry(self.entries, KEY_FUD).label == (
            'Mark as FCF unequally disposed…')
        assert 'Plate.top' in entry(self.entries, KEY_FUD).tooltip
        assert 'unequally_disposed=True' in entry(
            self.entries, KEY_FUD).tooltip

    def test_it_offers_mark_as_fcf_unequally_disposed_offset(self):
        """#1154 wrote unequally_disposed_offset= on a size
        or angle. #1160 wrote the FCF bool. D7 FCF-cell
        amount already ships (#1161). This row writes
        unequally_disposed_offset= on the last
        NamedFace.tolerance. Not a redo of #1154,
        #1160, or #1161."""
        assert KEY_FUDO in keys(self.entries)
        assert entry(self.entries, KEY_FUDO).label == (
            'Mark as FCF unequally disposed offset…')
        assert 'Plate.top' in entry(self.entries, KEY_FUDO).tooltip
        assert 'unequally_disposed_offset=' in entry(
            self.entries, KEY_FUDO).tooltip

    def test_it_offers_mark_as_fcf_tangent_plane(self):
        """#1069 wrote tangent_plane=True on a size or
        angle. #1166 wrote FCF unequally disposed
        offset. FCF / tolerance tangent plane is the
        leftover Planner lock — this row writes
        tangent_plane=True on the last
        NamedFace.tolerance. Drawings D7 FCF
        tangent-plane furniture is the sibling seat.
        Not a redo of #1069 or #1166."""
        assert KEY_FTP in keys(self.entries)
        assert entry(self.entries, KEY_FTP).label == (
            'Mark as FCF tangent plane…')
        assert 'Plate.top' in entry(self.entries, KEY_FTP).tooltip
        assert 'tangent_plane=True' in entry(
            self.entries, KEY_FTP).tooltip
        assert 'FCF / tolerance' in entry(
            self.entries, KEY_FTP).tooltip

    def test_it_offers_mark_as_fcf_derived(self):
        """#1104 wrote derived=True on a size or
        location. #1173 wrote FCF tangent plane.
        FCF / tolerance derived is the
        leftover Planner lock — this row writes
        derived=True on the last
        NamedFace.tolerance. Drawings D7 FCF
        derived furniture is the sibling seat.
        Not a redo of #1104 or #1173."""
        assert KEY_FDV in keys(self.entries)
        assert entry(self.entries, KEY_FDV).label == (
            'Mark as FCF derived…')
        assert 'Plate.top' in entry(self.entries, KEY_FDV).tooltip
        assert 'derived=True' in entry(
            self.entries, KEY_FDV).tooltip
        assert 'FCF / tolerance' in entry(
            self.entries, KEY_FDV).tooltip

    def test_it_offers_mark_as_fcf_unit_basis(self):
        """#1110 wrote unit_basis=True on a size or
        location. #1179 wrote FCF derived.
        FCF / tolerance unit-basis is the
        leftover Planner lock — this row writes
        unit_basis=True on the last
        NamedFace.tolerance. Drawings D7 FCF
        unit-basis furniture is the sibling seat.
        Not a redo of #1110 or #1179."""
        assert KEY_FUB in keys(self.entries)
        assert entry(self.entries, KEY_FUB).label == (
            'Mark as FCF unit-basis…')
        assert 'Plate.top' in entry(self.entries, KEY_FUB).tooltip
        assert 'unit_basis=True' in entry(
            self.entries, KEY_FUB).tooltip
        assert 'FCF / tolerance' in entry(
            self.entries, KEY_FUB).tooltip

    def test_it_offers_mark_as_fcf_average(self):
        """#1116 wrote average=True on a size or
        location. #1184 wrote FCF unit-basis.
        FCF / tolerance average is the
        leftover Planner lock — this row writes
        average=True on the last
        NamedFace.tolerance. Drawings D7 FCF
        average furniture is the sibling seat.
        Not a redo of #1116 or #1184."""
        assert KEY_FAV in keys(self.entries)
        assert entry(self.entries, KEY_FAV).label == (
            'Mark as FCF average…')
        assert 'Plate.top' in entry(self.entries, KEY_FAV).tooltip
        assert 'average=True' in entry(
            self.entries, KEY_FAV).tooltip
        assert 'FCF / tolerance' in entry(
            self.entries, KEY_FAV).tooltip

    def test_it_offers_mark_as_fcf_reference(self):
        """#1091 wrote reference=True on a size or
        location. #1192 wrote FCF average.
        FCF / tolerance reference is the
        leftover Planner lock — this row writes
        reference=True on the last
        NamedFace.tolerance. Drawings D7 FCF
        reference furniture is the sibling seat.
        Not a redo of #1091 or #1192."""
        assert KEY_FRF in keys(self.entries)
        assert entry(self.entries, KEY_FRF).label == (
            'Mark as FCF reference…')
        assert 'Plate.top' in entry(self.entries, KEY_FRF).tooltip
        assert 'reference=True' in entry(
            self.entries, KEY_FRF).tooltip
        assert 'FCF / tolerance' in entry(
            self.entries, KEY_FRF).tooltip

    def test_it_offers_mark_as_fcf_basic(self):
        """#1097 wrote basic=True on a size or
        location. #1198 wrote FCF reference.
        FCF / tolerance basic is the
        leftover Planner lock — this row writes
        basic=True on the last
        NamedFace.tolerance. Drawings D7 FCF
        basic furniture is the sibling seat.
        Not a redo of #1097 or #1198."""
        assert KEY_FBA in keys(self.entries)
        assert entry(self.entries, KEY_FBA).label == (
            'Mark as FCF basic…')
        assert 'Plate.top' in entry(self.entries, KEY_FBA).tooltip
        assert 'basic=True' in entry(
            self.entries, KEY_FBA).tooltip
        assert 'FCF / tolerance' in entry(
            self.entries, KEY_FBA).tooltip

    def test_it_offers_mark_as_reference(self):
        """#1085 wrote translation=True on a tolerance.
        Reference is the leftover Planner lock — this row
        writes reference=True on the last size or location
        dimension. D7 sheet parentheses stay on Drawings
        Wave 173."""
        assert KEY_REF in keys(self.entries)
        assert entry(self.entries, KEY_REF).label == 'Mark as reference…'
        assert 'Plate.top' in entry(self.entries, KEY_REF).tooltip
        assert 'reference=True' in entry(self.entries, KEY_REF).tooltip

    def test_it_offers_mark_as_basic(self):
        """#1091 wrote reference=True on a size or location.
        Basic is the leftover Planner lock — this row
        writes basic=True on the last size or location
        dimension. The Drawings TED box glyph stays on
        Drawings Wave 174."""
        assert KEY_BAS in keys(self.entries)
        assert entry(self.entries, KEY_BAS).label == 'Mark as basic…'
        assert 'Plate.top' in entry(self.entries, KEY_BAS).tooltip
        assert 'basic=True' in entry(self.entries, KEY_BAS).tooltip

    def test_it_offers_mark_as_derived(self):
        """#1097 wrote basic=True on a size or location.
        Derived is the leftover Planner lock — this row
        writes derived=True on the last size or location
        dimension. The Drawings derived-feature furniture
        stays on Drawings Wave 175."""
        assert KEY_DRV in keys(self.entries)
        assert entry(self.entries, KEY_DRV).label == 'Mark as derived…'
        assert 'Plate.top' in entry(self.entries, KEY_DRV).tooltip
        assert 'derived=True' in entry(self.entries, KEY_DRV).tooltip

    def test_it_offers_mark_as_unit_basis(self):
        """#1104 wrote derived=True on a size or location.
        Unit-basis is the leftover Planner lock — this row
        writes unit_basis=True on the last size or location
        dimension. The Drawings unit-basis furniture
        stays on Drawings Wave 176."""
        assert KEY_UB in keys(self.entries)
        assert entry(self.entries, KEY_UB).label == 'Mark as unit-basis…'
        assert 'Plate.top' in entry(self.entries, KEY_UB).tooltip
        assert 'unit_basis=True' in entry(self.entries, KEY_UB).tooltip

    def test_it_offers_mark_as_average(self):
        """#1110 wrote unit_basis=True on a size or location.
        Average is the leftover Planner lock — this row
        writes average=True on the last size or location
        dimension. The Drawings average furniture
        stays on Drawings Wave 177."""
        assert KEY_AVG in keys(self.entries)
        assert entry(self.entries, KEY_AVG).label == 'Mark as average…'
        assert 'Plate.top' in entry(self.entries, KEY_AVG).tooltip
        assert 'average=True' in entry(self.entries, KEY_AVG).tooltip

    def test_it_offers_mark_as_mmc(self):
        """#1116 wrote average=True on a size or location.
        MMC / LMC is the leftover Planner lock — this row
        writes Modifier.MMC / Modifier.LMC on the last FCF
        zone. The Drawings Ⓜ / Ⓛ furniture stays on
        Drawings."""
        assert KEY_MMC in keys(self.entries)
        assert entry(self.entries, KEY_MMC).label == 'Mark as MMC / LMC…'
        assert 'Plate.top' in entry(self.entries, KEY_MMC).tooltip
        assert 'Modifier.MMC' in entry(self.entries, KEY_MMC).tooltip

    def test_it_offers_mark_as_diametral(self):
        """#1122 wrote Modifier.MMC / Modifier.LMC on an FCF
        zone. Diametral is the leftover Planner lock — this
        row writes diametral=True on the last FCF zone. The
        Drawings ⌀ furniture stays on Drawings."""
        assert KEY_DIA in keys(self.entries)
        assert entry(self.entries, KEY_DIA).label == 'Mark as diametral…'
        assert 'Plate.top' in entry(self.entries, KEY_DIA).tooltip
        assert 'diametral=True' in entry(self.entries, KEY_DIA).tooltip

    def test_it_offers_mark_as_datum_mmc(self):
        """#1128 wrote diametral=True on an FCF zone.
        Datum MMC / LMC is the leftover Planner lock —
        this row writes DatumReference.modifier MMC /
        LMC on the last FCF datum, independent of
        zone MMC #1122. The Drawings Ⓜ / Ⓛ furniture
        stays on Drawings."""
        assert KEY_DMMC in keys(self.entries)
        assert entry(self.entries, KEY_DMMC).label == (
            'Mark as datum MMC / LMC…')
        assert 'Plate.top' in entry(self.entries, KEY_DMMC).tooltip
        assert 'DatumReference.modifier' in entry(
            self.entries, KEY_DMMC).tooltip

    def test_it_offers_mark_as_arrows_outside(self):
        """#1133 wrote DatumReference.modifier MMC / LMC
        on an FCF datum. Arrows outside is the leftover
        Planner lock — this row writes
        arrows_outside=True on the last
        DeclaredDimension. The Drawings narrow-span
        furniture stays on Drawings."""
        assert KEY_ARO in keys(self.entries)
        assert entry(self.entries, KEY_ARO).label == (
            'Mark as arrows outside…')
        assert 'Plate.top' in entry(self.entries, KEY_ARO).tooltip
        assert 'arrows_outside=True' in entry(
            self.entries, KEY_ARO).tooltip

    def test_it_offers_mark_as_limit(self):
        """#1142 wrote arrows_outside=True on a
        DeclaredDimension. Limit is the leftover
        Planner lock — this row writes limit=True
        on the last DeclaredDimension. D7 overlay
        #858 already paints the high-low dash.
        Not MAX/MIN #875. Not a redo of #1142."""
        assert KEY_LIM in keys(self.entries)
        assert entry(self.entries, KEY_LIM).label == 'Mark as limit…'
        assert 'Plate.top' in entry(self.entries, KEY_LIM).tooltip
        assert 'limit=True' in entry(self.entries, KEY_LIM).tooltip

    def test_it_offers_mark_as_unequally_disposed_offset(self):
        """#1074 wrote unequally_disposed=True (glyph-only
        Ⓤ). D7 #1082 already letters the amount after
        Ⓤ. This row writes unequally_disposed_offset=
        on the last DeclaredDimension. Not a redo of
        #1074 bool-only. Not a redo of #1148 Mark as
        limit."""
        assert KEY_UDO in keys(self.entries)
        assert entry(self.entries, KEY_UDO).label == (
            'Mark as unequally disposed offset…')
        assert 'Plate.top' in entry(self.entries, KEY_UDO).tooltip
        assert 'unequally_disposed_offset=' in entry(
            self.entries, KEY_UDO).tooltip

    def test_it_offers_mark_as_plus_minus(self):
        """#745 wrote PlusMinus on DeclaredDimension
        and the sheet inherit; #751 consumes that
        band from OCC. This row writes plus_minus=
        on the last DeclaredDimension. Not a redo
        of #1217 hand toggle or #1203 FCF basic."""
        assert KEY_PM in keys(self.entries)
        assert entry(self.entries, KEY_PM).label == 'Mark as plus-minus…'
        assert 'Plate.top' in entry(self.entries, KEY_PM).tooltip
        assert 'plus_minus=' in entry(self.entries, KEY_PM).tooltip

    def test_it_offers_mark_as_asymmetric_plus_minus(self):
        """#1225 wrote the bilateral plus_minus=
        stamp. This row writes plus= / minus= on
        the last DeclaredDimension. Not a redo of
        #1225 plus-minus, #1217 hand toggle, or
        #1203 FCF basic."""
        assert KEY_APM in keys(self.entries)
        assert entry(self.entries, KEY_APM).label == (
            'Mark as asymmetric plus/minus…')
        assert 'Plate.top' in entry(self.entries, KEY_APM).tooltip
        assert 'plus=' in entry(self.entries, KEY_APM).tooltip
        assert 'minus=' in entry(self.entries, KEY_APM).tooltip

    def test_it_offers_mark_as_diametral_size(self):
        """#1128 wrote diametral=True on the last
        FCF zone. #1239 wrote the asymmetric
        plus= / minus= stamp. This row writes
        diametral=True on the last
        DeclaredDimension. Not a redo of #1128
        FCF diametral or #1239 asymmetric
        plus/minus."""
        assert KEY_DSZ in keys(self.entries)
        assert entry(self.entries, KEY_DSZ).label == (
            'Mark as diametral size…')
        assert 'Plate.top' in entry(self.entries, KEY_DSZ).tooltip
        assert 'diametral=True' in entry(self.entries, KEY_DSZ).tooltip

    def test_it_offers_mark_as_mmc_lmc_size(self):
        """#1122 wrote modifier=Modifier.MMC on the last
        FCF zone. #1252 wrote diametral=True on the
        last DeclaredDimension. This row writes
        mmc=True / lmc=True on the last
        DeclaredDimension. Not a redo of #1122
        FCF MMC / LMC, #1252 diametral size,
        #1239 asymmetric plus/minus, or #1225
        plus-minus."""
        assert KEY_MSZ in keys(self.entries)
        assert entry(self.entries, KEY_MSZ).label == (
            'Mark as MMC / LMC size…')
        assert 'Plate.top' in entry(self.entries, KEY_MSZ).tooltip
        assert 'mmc=True' in entry(self.entries, KEY_MSZ).tooltip
        assert 'lmc=True' in entry(self.entries, KEY_MSZ).tooltip

    def test_it_offers_mark_as_st_hexagon(self):
        """#887 wrote statistical=True for the ST
        letters. #1013 wrote the CF hexagon
        furniture leftover. After #1274 MMC /
        LMC size, this row authors the
        hexagonal enclosure around ST on the
        last DeclaredDimension. Not a redo of
        #887 Mark as ST, #1013 CF hexagon,
        #1274 MMC / LMC size, #1252 diametral
        size, #1122 FCF MMC / LMC, or #1128
        FCF diametral."""
        assert KEY_STH in keys(self.entries)
        assert entry(self.entries, KEY_STH).label == (
            'Mark as ST hexagon…')
        assert 'Plate.top' in entry(self.entries, KEY_STH).tooltip
        assert 'statistical=True' in entry(self.entries, KEY_STH).tooltip

    def test_it_offers_mark_as_origin_circle(self):
        """After #1285 ST hexagon, every letter flag
        already has Mark-as chrome. This row
        rewrites the last LINEAR to ORIGIN so
        the Y14.5 §1.8.12 origin circle paints.
        Not a redo of #1285 ST hexagon, #1274
        MMC / LMC size, #887 Mark as ST, or
        #1013 CF hexagon."""
        assert KEY_ORI in keys(self.entries)
        assert entry(self.entries, KEY_ORI).label == (
            'Mark as origin circle…')
        assert 'Plate.top' in entry(self.entries, KEY_ORI).tooltip
        assert 'DimensionKind.ORIGIN' in entry(self.entries, KEY_ORI).tooltip

    def test_it_offers_mark_as_chain_form(self):
        """After #1289 origin circle, every letter flag
        already has Mark-as chrome and ORIGIN is
        shipped. This row rewrites the last LINEAR
        to CHAIN so the Y14.5 §1.8.14 chain form
        paints. Not a redo of #1289 origin circle,
        #1285 ST hexagon, #846 origin overlay, or
        #834 chain overlay."""
        assert KEY_CHN in keys(self.entries)
        assert entry(self.entries, KEY_CHN).label == (
            'Mark as chain form…')
        assert 'Plate.top' in entry(self.entries, KEY_CHN).tooltip
        assert 'DimensionKind.CHAIN' in entry(self.entries, KEY_CHN).tooltip

    def test_it_offers_mark_as_baseline_form(self):
        """After #1295 chain form, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN are shipped. This row rewrites
        the last LINEAR to BASELINE so the
        Y14.5 §1.8.15 baseline form paints.
        Not a redo of #1295 chain form,
        #1289 origin circle, #834 chain
        overlay, or #830 baseline overlay."""
        assert KEY_BSL in keys(self.entries)
        assert entry(self.entries, KEY_BSL).label == (
            'Mark as baseline form…')
        assert 'Plate.top' in entry(self.entries, KEY_BSL).tooltip
        assert 'DimensionKind.BASELINE' in entry(self.entries, KEY_BSL).tooltip

    def test_it_offers_mark_as_ordinate_form(self):
        """After #1300 baseline form, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN / BASELINE are shipped. This row
        rewrites the last LINEAR to ORDINATE
        so the Y14.5 §1.8.16 ordinate form
        paints. Not a redo of #1300 baseline
        form, #1295 chain form, #1289 origin
        circle, or #821 ordinate overlay."""
        assert KEY_ODN in keys(self.entries)
        assert entry(self.entries, KEY_ODN).label == (
            'Mark as ordinate form…')
        assert 'Plate.top' in entry(self.entries, KEY_ODN).tooltip
        assert 'DimensionKind.ORDINATE' in entry(self.entries, KEY_ODN).tooltip

    def test_it_offers_mark_as_through_line_diameter(self):
        """After #1309 ordinate form, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN / BASELINE / ORDINATE are shipped.
        This row rewrites the last DIAMETRAL to
        DIAMETER so the Y14.5 §1.8.2 through-line
        paints. Not a redo of #1309 ordinate
        form, #1300 baseline form, #1295 chain
        form, #1289 origin circle, #1252
        diametral size, #1128 FCF diametral, or
        #815 through-line overlay."""
        assert KEY_TLD in keys(self.entries)
        assert entry(self.entries, KEY_TLD).label == (
            'Mark as through-line diameter…')
        assert 'Plate.top' in entry(self.entries, KEY_TLD).tooltip
        assert 'DimensionKind.DIAMETER' in entry(self.entries, KEY_TLD).tooltip

    def test_it_offers_mark_as_hole_callout(self):
        """After #1319 through-line diameter, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN / BASELINE / ORDINATE / DIAMETER
        are shipped. This row rewrites the last
        DIAMETRAL to HOLE so the Y14.5
        hole-callout stack paints. Not a redo
        of #1319 through-line diameter, #1309
        ordinate form, #1300 baseline form,
        #1295 chain form, #1289 origin circle,
        #1252 diametral size, #1128 FCF
        diametral, Place hole, or #808
        hole-callout overlay."""
        assert KEY_HCS in keys(self.entries)
        assert entry(self.entries, KEY_HCS).label == (
            'Mark as hole callout…')
        assert 'Plate.top' in entry(self.entries, KEY_HCS).tooltip
        assert 'DimensionKind.HOLE' in entry(self.entries, KEY_HCS).tooltip

    def test_it_offers_mark_as_angular_arc(self):
        """After #1325 hole callout, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN / BASELINE / ORDINATE / DIAMETER /
        HOLE are shipped. This row rewrites the last
        LINEAR to ANGULAR so the Y14.5 §1.8.1
        angular arc paints. Not a redo of #1325
        hole callout, #1319 through-line
        diameter, #1309 ordinate form, #1300
        baseline form, #1295 chain form, #1289
        origin circle, or #806 angular-arc
        overlay."""
        assert KEY_AAR in keys(self.entries)
        assert entry(self.entries, KEY_AAR).label == (
            'Mark as angular arc…')
        assert 'Plate.top' in entry(self.entries, KEY_AAR).tooltip
        assert 'DimensionKind.ANGULAR' in entry(self.entries, KEY_AAR).tooltip

    def test_it_offers_mark_as_radial(self):
        """After #1331 angular arc, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN / BASELINE / ORDINATE / DIAMETER /
        HOLE / ANGULAR are shipped. This row
        rewrites the last DIAMETRAL to RADIAL
        so the Y14.5 §1.8.2 circular leader
        letters R. Not a redo of #1331 angular
        arc, #1325 hole callout, #1319
        through-line diameter, #1309 ordinate
        form, #1300 baseline form, #1295 chain
        form, #1289 origin circle, #1252
        diametral size, #1128 FCF diametral, or
        #799 circular-leader overlay."""
        assert KEY_RAD in keys(self.entries)
        assert entry(self.entries, KEY_RAD).label == (
            'Mark as radial…')
        assert 'Plate.top' in entry(self.entries, KEY_RAD).tooltip
        assert 'DimensionKind.RADIAL' in entry(self.entries, KEY_RAD).tooltip

    def test_it_offers_mark_as_diametral_form(self):
        """After #1339 radial, every letter flag
        already has Mark-as chrome and ORIGIN /
        CHAIN / BASELINE / ORDINATE / DIAMETER /
        HOLE / ANGULAR / RADIAL are shipped. This
        row rewrites the last RADIAL to
        DIAMETRAL so the Y14.5 §1.8.2 circular
        leader letters the diameter prefix. Not
        a redo of #1339 radial, #1331 angular
        arc, #1325 hole callout, #1319
        through-line diameter, #1309 ordinate
        form, #1300 baseline form, #1295 chain
        form, #1289 origin circle, #1252
        diametral size, #1128 FCF diametral, or
        #799 circular-leader overlay."""
        assert KEY_DLF in keys(self.entries)
        assert entry(self.entries, KEY_DLF).label == (
            'Mark as diametral form…')
        assert 'Plate.top' in entry(self.entries, KEY_DLF).tooltip
        assert 'DimensionKind.DIAMETRAL' in entry(self.entries, KEY_DLF).tooltip

    def test_it_offers_mark_as_linear_form(self):
        """After #1348 diametral form, every letter
        flag already has Mark-as chrome and ORIGIN
        / CHAIN / BASELINE / ORDINATE / DIAMETER /
        HOLE / ANGULAR / RADIAL / DIAMETRAL are
        shipped. This row rewrites the last ORIGIN
        to LINEAR so the Y14.5 offset span paints.
        Not a redo of #1348 diametral form, #1339
        radial, #1331 angular arc, #1325 hole
        callout, #1319 through-line diameter,
        #1309 ordinate form, #1300 baseline form,
        #1295 chain form, #1289 origin circle,
        #1252 diametral size, #1128 FCF diametral,
        #846 origin overlay, or #776 offset-span
        overlay."""
        assert KEY_LNF in keys(self.entries)
        assert entry(self.entries, KEY_LNF).label == (
            'Mark as linear form…')
        assert 'Plate.top' in entry(self.entries, KEY_LNF).tooltip
        assert 'DimensionKind.LINEAR' in entry(self.entries, KEY_LNF).tooltip

    def test_it_offers_mark_as_offset_span(self):
        """After #1353 linear form, every
        DimensionKind already has a Mark-as
        kind rewrite and the same-overlay
        pairs are closed. This row rewrites
        the last CHAIN to LINEAR so the
        Y14.5 offset span paints from a
        chain. Not a redo of #1353 linear
        form, #1348 diametral form, #1339
        radial, #1331 angular arc, #1325
        hole callout, #1319 through-line
        diameter, #1295 chain form, or
        #776 offset-span overlay."""
        assert KEY_OFS in keys(self.entries)
        assert entry(self.entries, KEY_OFS).label == (
            'Mark as offset span…')
        assert 'Plate.top' in entry(self.entries, KEY_OFS).tooltip
        assert 'DimensionKind.LINEAR' in entry(self.entries, KEY_OFS).tooltip

    def test_it_offers_mark_as_dimension_line(self):
        """After #1364 offset span, every
        DimensionKind already has a Mark-as
        kind rewrite and the same-overlay
        pairs plus chain form's reverse
        are closed. This row rewrites
        the last BASELINE to LINEAR so the
        Y14.5 dimension line paints from a
        baseline. Not a redo of #1364
        offset span, #1353 linear form,
        #1348 diametral form, #1339
        radial, #1331 angular arc, #1325
        hole callout, #1319 through-line
        diameter, #1300 baseline form, or
        #776 offset-span overlay."""
        assert KEY_DLN in keys(self.entries)
        assert entry(self.entries, KEY_DLN).label == (
            'Mark as dimension line…')
        assert 'Plate.top' in entry(self.entries, KEY_DLN).tooltip
        assert 'DimensionKind.LINEAR' in entry(self.entries, KEY_DLN).tooltip

    def test_it_offers_mark_as_arrowed_span(self):
        """After #1372 dimension line, every
        DimensionKind already has a Mark-as
        kind rewrite and the same-overlay
        pairs plus chain form's reverse
        plus baseline form's reverse are
        closed. This row rewrites the last
        ORDINATE to LINEAR so the Y14.5
        arrowed span paints from an
        ordinate. Not a redo of #1372
        dimension line, #1364 offset span,
        #1353 linear form, #1348 diametral
        form, #1339 radial, #1331 angular
        arc, #1325 hole callout, #1319
        through-line diameter, #1309
        ordinate form, or #776 offset-span
        overlay."""
        assert KEY_ARS in keys(self.entries)
        assert entry(self.entries, KEY_ARS).label == (
            'Mark as arrowed span…')
        assert 'Plate.top' in entry(self.entries, KEY_ARS).tooltip
        assert 'DimensionKind.LINEAR' in entry(self.entries, KEY_ARS).tooltip

    def test_it_offers_mark_as_rim_leader(self):
        """After #1379 arrowed span, every
        DimensionKind already has a Mark-as
        kind rewrite and the same-overlay
        pairs plus chain / baseline /
        ordinate form reverses are closed.
        This row rewrites the last DIAMETER
        to DIAMETRAL so the Y14.5 rim
        leader paints from a through-line.
        Not a redo of #1379 arrowed span,
        #1372 dimension line, #1364 offset
        span, #1353 linear form, #1348
        diametral form, #1339 radial,
        #1331 angular arc, #1325 hole
        callout, #1319 through-line
        diameter, or #799 circular-leader
        overlay."""
        assert KEY_RML in keys(self.entries)
        assert entry(self.entries, KEY_RML).label == (
            'Mark as rim leader…')
        assert 'Plate.top' in entry(self.entries, KEY_RML).tooltip
        assert 'DimensionKind.DIAMETRAL' in entry(self.entries, KEY_RML).tooltip

    def test_it_offers_mark_as_circular_leader(self):
        """After #1384 rim leader, every
        DimensionKind already has a Mark-as
        kind rewrite and the same-overlay
        pairs plus chain / baseline /
        ordinate / through-line form
        reverses are closed. This row
        rewrites the last HOLE to
        DIAMETRAL so the Y14.5 circular
        leader paints from a hole callout.
        Not a redo of #1384 rim leader,
        #1379 arrowed span, #1372
        dimension line, #1364 offset
        span, #1353 linear form, #1348
        diametral form, #1339 radial,
        #1331 angular arc, #1325 hole
        callout, #1319 through-line
        diameter, or #799 circular-leader
        overlay."""
        assert KEY_CRL in keys(self.entries)
        assert entry(self.entries, KEY_CRL).label == (
            'Mark as circular leader…')
        assert 'Plate.top' in entry(self.entries, KEY_CRL).tooltip
        assert 'DimensionKind.DIAMETRAL' in entry(self.entries, KEY_CRL).tooltip

    def test_it_offers_mark_as_linear_span(self):
        """After #1392 circular leader, every
        DimensionKind already has a Mark-as
        kind rewrite and the same-overlay
        pairs plus chain / baseline /
        ordinate / through-line / hole
        callout form reverses are closed.
        This row rewrites the last ANGULAR
        to LINEAR so the Y14.5 linear
        span paints from an angular arc.
        Not a redo of #1392 circular
        leader, #1384 rim leader, #1379
        arrowed span, #1372 dimension
        line, #1364 offset span, #1353
        linear form, #1348 diametral
        form, #1339 radial, #1331
        angular arc, #1325 hole
        callout, #1319 through-line
        diameter, or #776 offset-span
        overlay."""
        assert KEY_LSP in keys(self.entries)
        assert entry(self.entries, KEY_LSP).label == (
            'Mark as linear span…')
        assert 'Plate.top' in entry(self.entries, KEY_LSP).tooltip
        assert 'DimensionKind.LINEAR' in entry(self.entries, KEY_LSP).tooltip

    def test_it_offers_mark_as_origin_arrowhead(self):
        """After #1402 linear span, every
        specialized → generic reverse is
        closed. This row rewrites the last
        CHAIN to ORIGIN so the Y14.5 origin
        arrowhead paints from a chain.
        Not a redo of #1402 linear span,
        #1392 circular leader, #1384 rim
        leader, #1364 offset span, #1353
        linear form, #1295 chain form,
        #1289 origin circle, or #846
        origin overlay."""
        assert KEY_OAH in keys(self.entries)
        assert entry(self.entries, KEY_OAH).label == (
            'Mark as origin arrowhead…')
        assert 'Plate.top' in entry(self.entries, KEY_OAH).tooltip
        assert 'DimensionKind.ORIGIN' in entry(self.entries, KEY_OAH).tooltip

    def test_it_offers_mark_as_adjacent_feature_line(self):
        """After #1407 origin arrowhead, chain
        form's unused reverse is closed.
        This row rewrites the last BASELINE
        to CHAIN so the Y14.5 adjacent-
        feature line paints from a baseline.
        Not a redo of #1407 origin
        arrowhead, #1402 linear span, #1392
        circular leader, #1384 rim leader,
        #1372 dimension line, #1364 offset
        span, #1295 chain form, #1300
        baseline form, or #834 chain
        overlay."""
        assert KEY_AFL in keys(self.entries)
        assert entry(self.entries, KEY_AFL).label == (
            'Mark as adjacent-feature line…')
        assert 'Plate.top' in entry(self.entries, KEY_AFL).tooltip
        assert 'DimensionKind.CHAIN' in entry(self.entries, KEY_AFL).tooltip

    def test_it_offers_mark_as_shared_origin_stack(self):
        """After #1414 adjacent-feature line, baseline
        form's unused reverse is closed.
        This row rewrites the last ORDINATE
        to BASELINE so the Y14.5 shared-
        origin stack paints from an ordinate.
        Not a redo of #1414 adjacent-
        feature line, #1407 origin
        arrowhead, #1402 linear span, #1392
        circular leader, #1384 rim leader,
        #1379 arrowed span, #1372 dimension
        line, #1309 ordinate form, #1300
        baseline form, or #830 baseline
        overlay."""
        assert KEY_SOS in keys(self.entries)
        assert entry(self.entries, KEY_SOS).label == (
            'Mark as shared-origin stack…')
        assert 'Plate.top' in entry(self.entries, KEY_SOS).tooltip
        assert 'DimensionKind.BASELINE' in entry(self.entries, KEY_SOS).tooltip

    def test_mark_as_opposite_rim_span_is_offered(self):
        """After #1423 shared-origin stack, through-line
        diameter has no previous circular specialized
        kind. This row rewrites the last HOLE to
        DIAMETER so the Y14.5 opposite-rim span paints
        from a hole callout. Not a redo of #1423
        shared-origin stack, #1414 adjacent-feature
        line, #1407 origin arrowhead, #1392 circular
        leader, #1384 rim leader, #1325 hole callout,
        #1319 through-line diameter, or #815
        through-line overlay."""
        assert KEY_ORS in keys(self.entries)
        assert entry(self.entries, KEY_ORS).label == (
            'Mark as opposite-rim span…')
        assert 'Plate.top' in entry(self.entries, KEY_ORS).tooltip
        assert 'DimensionKind.DIAMETER' in entry(self.entries, KEY_ORS).tooltip

    def test_fillet_names_the_face_in_the_tooltip(self):
        assert 'Plate.top' in entry(self.entries, KEY_FILLET).tooltip

    def test_draft_names_the_face_in_the_tooltip(self):
        assert 'Plate.top' in entry(self.entries, KEY_DRAFT).tooltip

    def test_no_part_run_drops_rounding(self):
        """Same drop as Place hole: it cannot become live without a run."""
        got = keys(entries_for(self.target, MenuState(has_part=False)))
        assert KEY_FILLET not in got
        assert KEY_CHAMFER not in got
        assert KEY_DRAFT not in got
        assert KEY_SHELL not in got
        assert KEY_THICKEN not in got
        assert KEY_OFFSET_FACE not in got
        assert KEY_DELETE_FACE not in got
        assert KEY_DATUM not in got
        assert KEY_TOLERANCE not in got
        assert KEY_DIMENSION not in got
        assert KEY_COLOR not in got
        assert KEY_PRESENT not in got
        assert KEY_NAME_FACE not in got
        assert KEY_NTS not in got
        assert KEY_SL not in got
        assert KEY_NX not in got
        assert KEY_ST not in got
        assert KEY_AL not in got
        assert KEY_SPH not in got
        assert KEY_CR not in got
        assert KEY_SQ not in got
        assert KEY_DP not in got
        assert KEY_CB not in got
        assert KEY_CS not in got
        assert KEY_SF not in got
        assert KEY_TP not in got
        assert KEY_SLO not in got
        assert KEY_CHF not in got
        assert KEY_THR not in got
        assert KEY_TYP not in got
        assert KEY_EQSP not in got
        assert KEY_CF not in got
        assert KEY_BTW not in got
        assert KEY_AA not in got
        assert KEY_AO not in got
        assert KEY_LE not in got
        assert KEY_DC not in got
        assert KEY_CFH not in got
        assert KEY_BTWE not in got
        assert KEY_DTT not in got
        assert KEY_CFC not in got
        assert KEY_MDT not in got
        assert KEY_ENV not in got
        assert KEY_FS not in got
        assert KEY_PRJ not in got
        assert KEY_IND not in got
        assert KEY_TPL not in got
        assert KEY_UDP not in got
        assert KEY_TRL not in got
        assert KEY_FTL not in got
        assert KEY_FUD not in got
        assert KEY_FUDO not in got
        assert KEY_FTP not in got
        assert KEY_FDV not in got
        assert KEY_FUB not in got
        assert KEY_FAV not in got
        assert KEY_FRF not in got
        assert KEY_FBA not in got
        assert KEY_REF not in got
        assert KEY_BAS not in got
        assert KEY_DRV not in got
        assert KEY_UB not in got
        assert KEY_AVG not in got
        assert KEY_MMC not in got
        assert KEY_DIA not in got
        assert KEY_DMMC not in got
        assert KEY_ARO not in got
        assert KEY_LIM not in got
        assert KEY_UDO not in got
        assert KEY_PM not in got
        assert KEY_APM not in got
        assert KEY_DSZ not in got
        assert KEY_MSZ not in got
        assert KEY_STH not in got
        assert KEY_ORI not in got
        assert KEY_CHN not in got
        assert KEY_BSL not in got
        assert KEY_ODN not in got
        assert KEY_TLD not in got
        assert KEY_HCS not in got
        assert KEY_AAR not in got
        assert KEY_RAD not in got
        assert KEY_DLF not in got
        assert KEY_LNF not in got
        assert KEY_OFS not in got
        assert KEY_DLN not in got
        assert KEY_ARS not in got
        assert KEY_RML not in got
        assert KEY_CRL not in got
        assert KEY_LSP not in got
        assert KEY_OAH not in got
        assert KEY_AFL not in got
        assert KEY_SOS not in got
        assert KEY_ORS not in got

    def test_it_offers_nothing_about_instances(self):
        """A part run has one body and no instance table."""
        assert KEY_OPEN not in keys(self.entries)
        assert KEY_TOGGLE_TRANSPARENCY not in keys(self.entries)
        assert KEY_HIDE not in keys(self.entries)
        assert KEY_ISOLATE not in keys(self.entries)
        assert KEY_EXIT_ISOLATE not in keys(self.entries)

    def test_the_view_wide_entries_come_last(self):
        """Properties is last on the top level. Mate stays in Features."""
        from kenforma.ui.face_menu import PART_FACE_TOP_LEVEL, top_level_labels
        assert top_level_labels(self.entries) == list(PART_FACE_TOP_LEVEL)
        features = next(
            item for item in self.entries
            if getattr(item, 'title', None) == 'Features')
        assert keys(features.entries)[-1] == KEY_MATE_MODE
        assert KEY_NAMED_FACES in keys(self.entries)


class TestAFaceInAnAssembly:

    def setup_method(self):
        self.target = Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top')
        self.entries = entries_for(self.target, MenuState(in_assembly=True))

    def test_it_has_the_face_commands_too(self):
        assert keys(self.entries)[:2] == [KEY_COPY_ID, KEY_INSERT_ID]
        assert KEY_SECTION_FACE in keys(self.entries)

    def test_it_does_not_offer_to_sketch_on_the_face(self):
        """A sketch is a fact about a part. An assembly run has no
        ``@part.sketch`` to sit one on — Open the part first."""
        assert KEY_SKETCH_ON_FACE not in keys(self.entries)
        assert KEY_PLACE_HOLE not in keys(self.entries)
        assert KEY_FILLET not in keys(self.entries)
        assert KEY_CHAMFER not in keys(self.entries)
        assert KEY_DRAFT not in keys(self.entries)
        assert KEY_SHELL not in keys(self.entries)
        assert KEY_THICKEN not in keys(self.entries)
        assert KEY_OFFSET_FACE not in keys(self.entries)
        assert KEY_DELETE_FACE not in keys(self.entries)
        assert KEY_DATUM not in keys(self.entries)
        assert KEY_TOLERANCE not in keys(self.entries)
        assert KEY_DIMENSION not in keys(self.entries)
        assert KEY_COLOR not in keys(self.entries)
        assert KEY_PRESENT not in keys(self.entries)
        assert KEY_NAME_FACE not in keys(self.entries)
        assert KEY_NTS not in keys(self.entries)
        assert KEY_SL not in keys(self.entries)
        assert KEY_NX not in keys(self.entries)
        assert KEY_ST not in keys(self.entries)
        assert KEY_AL not in keys(self.entries)
        assert KEY_SPH not in keys(self.entries)
        assert KEY_CR not in keys(self.entries)
        assert KEY_SQ not in keys(self.entries)
        assert KEY_DP not in keys(self.entries)
        assert KEY_CB not in keys(self.entries)
        assert KEY_CS not in keys(self.entries)
        assert KEY_SF not in keys(self.entries)
        assert KEY_TP not in keys(self.entries)
        assert KEY_SLO not in keys(self.entries)
        assert KEY_CHF not in keys(self.entries)
        assert KEY_THR not in keys(self.entries)
        assert KEY_TYP not in keys(self.entries)
        assert KEY_EQSP not in keys(self.entries)
        assert KEY_CF not in keys(self.entries)
        assert KEY_BTW not in keys(self.entries)
        assert KEY_AA not in keys(self.entries)
        assert KEY_AO not in keys(self.entries)
        assert KEY_LE not in keys(self.entries)
        assert KEY_DC not in keys(self.entries)
        assert KEY_CFH not in keys(self.entries)
        assert KEY_BTWE not in keys(self.entries)
        assert KEY_DTT not in keys(self.entries)
        assert KEY_CFC not in keys(self.entries)
        assert KEY_MDT not in keys(self.entries)
        assert KEY_ENV not in keys(self.entries)
        assert KEY_FS not in keys(self.entries)
        assert KEY_PRJ not in keys(self.entries)
        assert KEY_IND not in keys(self.entries)
        assert KEY_TPL not in keys(self.entries)
        assert KEY_UDP not in keys(self.entries)
        assert KEY_TRL not in keys(self.entries)
        assert KEY_FTL not in keys(self.entries)
        assert KEY_FUD not in keys(self.entries)
        assert KEY_FUDO not in keys(self.entries)
        assert KEY_FTP not in keys(self.entries)
        assert KEY_FDV not in keys(self.entries)
        assert KEY_FUB not in keys(self.entries)
        assert KEY_FAV not in keys(self.entries)
        assert KEY_FRF not in keys(self.entries)
        assert KEY_FBA not in keys(self.entries)
        assert KEY_REF not in keys(self.entries)
        assert KEY_BAS not in keys(self.entries)
        assert KEY_DRV not in keys(self.entries)
        assert KEY_UB not in keys(self.entries)
        assert KEY_AVG not in keys(self.entries)
        assert KEY_MMC not in keys(self.entries)
        assert KEY_DIA not in keys(self.entries)
        assert KEY_DMMC not in keys(self.entries)
        assert KEY_ARO not in keys(self.entries)
        assert KEY_LIM not in keys(self.entries)
        assert KEY_UDO not in keys(self.entries)
        assert KEY_PM not in keys(self.entries)
        assert KEY_APM not in keys(self.entries)
        assert KEY_DSZ not in keys(self.entries)
        assert KEY_MSZ not in keys(self.entries)
        assert KEY_STH not in keys(self.entries)
        assert KEY_ORI not in keys(self.entries)
        assert KEY_CHN not in keys(self.entries)
        assert KEY_BSL not in keys(self.entries)
        assert KEY_ODN not in keys(self.entries)
        assert KEY_TLD not in keys(self.entries)
        assert KEY_HCS not in keys(self.entries)
        assert KEY_AAR not in keys(self.entries)
        assert KEY_RAD not in keys(self.entries)
        assert KEY_DLF not in keys(self.entries)
        assert KEY_LNF not in keys(self.entries)
        assert KEY_OFS not in keys(self.entries)
        assert KEY_DLN not in keys(self.entries)
        assert KEY_ARS not in keys(self.entries)
        assert KEY_RML not in keys(self.entries)
        assert KEY_CRL not in keys(self.entries)
        assert KEY_LSP not in keys(self.entries)
        assert KEY_OAH not in keys(self.entries)
        assert KEY_AFL not in keys(self.entries)
        assert KEY_SOS not in keys(self.entries)
        assert KEY_ORS not in keys(self.entries)

    def test_and_the_part_the_face_is_on(self):
        assert KEY_OPEN in keys(self.entries)
        assert KEY_TOGGLE_TRANSPARENCY in keys(self.entries)
        assert KEY_HIDE in keys(self.entries)
        assert KEY_ISOLATE in keys(self.entries)
        assert KEY_EXIT_ISOLATE not in keys(self.entries)

    def test_mate_mode_is_live(self):
        assert entry(self.entries, KEY_MATE_MODE).enabled


class TestAnEdgeInAPartRun:

    def setup_method(self):
        self.target = Target(EDGE_IN_PART, None, 'Plate.top.edge_0')
        self.entries = entries_for(self.target, MenuState(has_part=True))

    def test_copy_and_insert_lead(self):
        assert keys(self.entries)[:2] == [KEY_COPY_ID, KEY_INSERT_ID]
        assert entry(self.entries, KEY_COPY_ID).label == 'Copy edge id'

    def test_it_does_not_offer_face_only_rows(self):
        """Section, sketch, hole, rename, draft, shell, datum,
        tolerance, dimension and paint are facts about a face."""
        for key in (KEY_RENAME_FACE, KEY_SECTION_FACE, KEY_SKETCH_ON_FACE,
                    KEY_PLACE_HOLE, KEY_DRAFT, KEY_SHELL, KEY_THICKEN,
                    KEY_OFFSET_FACE, KEY_DELETE_FACE, KEY_DATUM,
                    KEY_TOLERANCE, KEY_DIMENSION, KEY_COLOR, KEY_PRESENT,
                    KEY_NAME_FACE, KEY_NTS, KEY_NX, KEY_SL, KEY_ST, KEY_AL,
                    KEY_SPH, KEY_CR, KEY_SQ, KEY_DP, KEY_CB, KEY_CS, KEY_SF,
                    KEY_TP, KEY_SLO, KEY_CHF, KEY_THR, KEY_TYP, KEY_EQSP,
                    KEY_CF, KEY_BTW, KEY_AA, KEY_AO, KEY_LE, KEY_DC, KEY_CFH,
                    KEY_BTWE, KEY_DTT, KEY_CFC, KEY_MDT, KEY_ENV, KEY_FS,
                    KEY_PRJ, KEY_IND, KEY_TPL, KEY_UDP, KEY_TRL, KEY_FTL,
                    KEY_FUD, KEY_FUDO, KEY_FTP, KEY_FDV, KEY_FUB, KEY_FAV, KEY_FRF, KEY_FBA, KEY_REF, KEY_BAS, KEY_DRV, KEY_UB, KEY_AVG, KEY_MMC,
                    KEY_DIA, KEY_DMMC, KEY_ARO, KEY_LIM, KEY_UDO, KEY_PM,
                    KEY_APM, KEY_DSZ, KEY_MSZ, KEY_STH, KEY_ORI, KEY_CHN,
                    KEY_BSL, KEY_ODN, KEY_TLD, KEY_HCS, KEY_AAR, KEY_RAD,
                    KEY_DLF, KEY_LNF, KEY_OFS, KEY_DLN, KEY_ARS, KEY_RML,
                    KEY_CRL, KEY_LSP, KEY_OAH, KEY_AFL, KEY_SOS, KEY_ORS):
            assert key not in keys(self.entries)

    def test_it_offers_nothing_about_instances(self):
        assert KEY_OPEN not in keys(self.entries)
        assert KEY_TOGGLE_TRANSPARENCY not in keys(self.entries)
        assert KEY_HIDE not in keys(self.entries)
        assert KEY_ISOLATE not in keys(self.entries)

    def test_fillet_and_chamfer_follow_copy(self):
        """#628 named the edge; this slice writes the rounding call."""
        assert keys(self.entries)[2:4] == [KEY_FILLET, KEY_CHAMFER]
        assert entry(self.entries, KEY_FILLET).label == 'Fillet this edge…'
        assert entry(self.entries, KEY_CHAMFER).label == 'Chamfer this edge…'

    def test_fillet_names_the_edge_in_the_tooltip(self):
        assert 'Plate.top.edge_0' in entry(self.entries, KEY_FILLET).tooltip

    def test_no_part_run_drops_rounding(self):
        """Same drop as Place hole: it cannot become live without a run."""
        got = keys(entries_for(self.target, MenuState(has_part=False)))
        assert KEY_FILLET not in got
        assert KEY_CHAMFER not in got


class TestAnEdgeInAnAssembly:

    def setup_method(self):
        self.target = Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_1')
        self.entries = entries_for(self.target, MenuState(in_assembly=True))

    def test_copy_and_insert_lead(self):
        assert keys(self.entries)[:2] == [KEY_COPY_ID, KEY_INSERT_ID]

    def test_and_the_part_the_edge_is_on(self):
        assert KEY_OPEN in keys(self.entries)
        assert KEY_TOGGLE_TRANSPARENCY in keys(self.entries)
        assert KEY_HIDE in keys(self.entries)
        assert KEY_ISOLATE in keys(self.entries)

    def test_it_does_not_offer_face_only_rows(self):
        for key in (KEY_RENAME_FACE, KEY_SECTION_FACE, KEY_SKETCH_ON_FACE,
                    KEY_PLACE_HOLE, KEY_DRAFT, KEY_SHELL, KEY_THICKEN,
                    KEY_OFFSET_FACE, KEY_DELETE_FACE, KEY_DATUM,
                    KEY_TOLERANCE, KEY_DIMENSION, KEY_COLOR, KEY_PRESENT,
                    KEY_NAME_FACE, KEY_NTS, KEY_NX, KEY_SL, KEY_ST, KEY_AL,
                    KEY_SPH, KEY_CR, KEY_SQ, KEY_DP, KEY_CB, KEY_CS, KEY_SF,
                    KEY_TP, KEY_SLO, KEY_CHF, KEY_THR, KEY_TYP, KEY_EQSP,
                    KEY_CF, KEY_BTW, KEY_AA, KEY_AO, KEY_LE, KEY_DC, KEY_CFH,
                    KEY_BTWE, KEY_DTT, KEY_CFC, KEY_MDT, KEY_ENV, KEY_FS,
                    KEY_PRJ, KEY_IND, KEY_TPL, KEY_UDP, KEY_TRL, KEY_FTL,
                    KEY_FUD, KEY_FUDO, KEY_FTP, KEY_FDV, KEY_FUB, KEY_FAV, KEY_FRF, KEY_FBA, KEY_REF, KEY_BAS, KEY_DRV, KEY_UB, KEY_AVG, KEY_MMC,
                    KEY_DIA, KEY_DMMC, KEY_ARO, KEY_LIM, KEY_UDO, KEY_PM,
                    KEY_APM, KEY_DSZ, KEY_MSZ, KEY_STH, KEY_ORI, KEY_CHN,
                    KEY_BSL, KEY_ODN, KEY_TLD, KEY_HCS, KEY_AAR, KEY_RAD,
                    KEY_DLF, KEY_LNF, KEY_OFS, KEY_DLN, KEY_ARS, KEY_RML,
                    KEY_CRL, KEY_LSP, KEY_OAH, KEY_AFL, KEY_SOS, KEY_ORS):
            assert key not in keys(self.entries)

    def test_it_does_not_offer_fillet_on_an_assembly(self):
        """A fillet is a fact about a part — Open the part first."""
        assert KEY_FILLET not in keys(self.entries)
        assert KEY_CHAMFER not in keys(self.entries)


class TestAnInstance:

    def setup_method(self):
        self.target = Target(INSTANCE, 'arm', None)
        self.entries = entries_for(self.target, MenuState(in_assembly=True))

    def test_it_offers_the_instance_commands(self):
        assert KEY_OPEN in keys(self.entries)
        assert KEY_TOGGLE_TRANSPARENCY in keys(self.entries)
        assert KEY_HIDE in keys(self.entries)
        assert KEY_ISOLATE in keys(self.entries)
        assert entry(self.entries, KEY_HIDE).label == 'Hide'
        assert entry(self.entries, KEY_ISOLATE).label == 'Isolate'

    def test_hide_becomes_show_when_the_instance_is_hidden(self):
        got = entries_for(
            self.target,
            MenuState(in_assembly=True, instance_hidden=True))
        assert entry(got, KEY_HIDE).label == 'Show'
        assert KEY_ISOLATE in keys(got)

    def test_isolate_becomes_exit_isolate_while_isolating(self):
        got = entries_for(
            self.target, MenuState(in_assembly=True, isolating=True))
        assert KEY_EXIT_ISOLATE in keys(got)
        assert KEY_ISOLATE not in keys(got)
        assert entry(got, KEY_EXIT_ISOLATE).label == 'Exit Isolate'

    def test_and_no_face_commands(self):
        """Nothing named a face, so Copy id would have nothing to copy."""
        for key in (KEY_COPY_ID, KEY_INSERT_ID, KEY_RENAME_FACE,
                    KEY_SECTION_FACE, KEY_SKETCH_ON_FACE, KEY_PLACE_HOLE,
                    KEY_DRAFT, KEY_SHELL, KEY_THICKEN, KEY_OFFSET_FACE,
                    KEY_DELETE_FACE, KEY_COLOR, KEY_PRESENT,
                    KEY_NAME_FACE, KEY_NTS, KEY_NX, KEY_SL, KEY_ST, KEY_AL,
                    KEY_SPH, KEY_CR, KEY_SQ, KEY_DP, KEY_CB, KEY_CS, KEY_SF,
                    KEY_TP, KEY_SLO, KEY_CHF, KEY_THR, KEY_TYP, KEY_EQSP,
                    KEY_CF, KEY_BTW, KEY_AA, KEY_AO, KEY_LE, KEY_DC, KEY_CFH,
                    KEY_BTWE, KEY_DTT, KEY_CFC, KEY_MDT, KEY_ENV, KEY_FS,
                    KEY_PRJ, KEY_IND, KEY_TPL, KEY_UDP, KEY_TRL, KEY_FTL,
                    KEY_FUD, KEY_FUDO, KEY_FTP, KEY_FDV, KEY_FUB, KEY_FAV, KEY_FRF, KEY_FBA, KEY_REF, KEY_BAS, KEY_DRV, KEY_UB, KEY_AVG, KEY_MMC,
                    KEY_DIA, KEY_DMMC, KEY_ARO, KEY_LIM, KEY_UDO, KEY_PM,
                    KEY_APM, KEY_DSZ, KEY_MSZ, KEY_STH, KEY_ORI, KEY_CHN,
                    KEY_BSL, KEY_ODN, KEY_TLD, KEY_HCS, KEY_AAR, KEY_RAD,
                    KEY_DLF, KEY_LNF, KEY_OFS, KEY_DLN, KEY_ARS, KEY_RML,
                    KEY_CRL, KEY_LSP, KEY_OAH, KEY_AFL, KEY_SOS, KEY_ORS):
            assert key not in keys(self.entries)


class TestIdleSketch:

    def test_right_click_offers_hide_when_shown(self):
        rows = entries_for(
            Target(IDLE_SKETCH, None, 'profile'), MenuState())
        assert [row.key for row in rows] == [KEY_SKETCH_VISIBILITY]
        assert rows[0].label == 'Hide'
        assert rows[0].checkable is True
        assert rows[0].checked is False

    def test_right_click_offers_show_when_hidden(self):
        rows = entries_for(
            Target(IDLE_SKETCH, None, 'profile'),
            MenuState(idle_sketch_hidden=True))
        assert [row.key for row in rows] == [KEY_SKETCH_VISIBILITY]
        assert rows[0].label == 'Hide'
        assert rows[0].checkable is True
        assert rows[0].checked is True

    def test_toolbar_does_not_repeat_hide(self):
        """#3416: Hide is the menu row, not also a toolbar button."""
        target = Target(IDLE_SKETCH, None, 'profile')
        assert toolbar_entries(target, MenuState()) == []


class TestEmptySpace:

    def test_it_is_never_an_empty_menu(self):
        """A menu that came up with nothing in it reads as broken."""
        assert entries_for(Target(EMPTY), MenuState()) != []

    def test_it_carries_the_view_wide_entries(self):
        got = keys(entries_for(Target(EMPTY), MenuState()))
        assert KEY_MATE_MODE in got
        assert KEY_NAMED_FACES in got

    def test_and_nothing_about_a_thing(self):
        got = keys(entries_for(Target(EMPTY), MenuState(in_assembly=True)))
        assert KEY_COPY_ID not in got
        assert KEY_OPEN not in got
        assert KEY_HIDE not in got
        assert KEY_ISOLATE not in got

    def test_empty_space_offers_exit_isolate_while_isolating(self):
        got = keys(entries_for(
            Target(EMPTY), MenuState(in_assembly=True, isolating=True)))
        assert KEY_EXIT_ISOLATE in got
        assert KEY_OPEN not in got

    def test_the_mode_toggles_live_here_in_a_part_run(self):
        """They are about the view rather than about a face, and empty
        space is where a user looks for them."""
        state = MenuState(has_part=True, draggable_parameter='depth')
        got = keys(entries_for(Target(EMPTY), state))
        assert KEY_DRAG_FEATURE in got
        assert KEY_SKETCH_ON_PLANE in got
        assert KEY_DRAG_MATE not in got

    def test_sketch_on_plane_tooltip_is_the_pick_prompt(self):
        item = entry(
            entries_for(Target(EMPTY), MenuState(has_part=True)),
            KEY_SKETCH_ON_PLANE)
        assert item.tooltip == 'Pick a plane or a flat face; Esc cancels'

    def test_but_not_in_an_assembly(self):
        """An assembly run has no feature tree, so the gesture could
        never become live without a different run entirely — which is
        the case for dropping rather than greying."""
        state = MenuState(in_assembly=True, has_part=True,
                          draggable_parameter='depth')
        got = keys(entries_for(Target(EMPTY), state))
        assert KEY_DRAG_FEATURE not in got
        assert KEY_SKETCH_ON_PLANE not in got
        assert KEY_DRAG_MATE in got

    def test_drag_mate_needs_a_distance_mate(self):
        """Greyed with a reason until a distance mate is the target —
        the same shape as Drag depth, on the assembly side."""
        item = entry(entries_for(Target(EMPTY), MenuState(in_assembly=True)),
                     KEY_DRAG_MATE)
        assert not item.enabled
        assert 'distance mate' in item.tooltip
        live = entry(entries_for(
            Target(EMPTY),
            MenuState(in_assembly=True, draggable_mate='stack_gap')),
            KEY_DRAG_MATE)
        assert live.enabled
        assert live.label == 'Drag stack_gap'

    def test_and_not_on_a_target(self):
        """Right-clicking a face should not offer to drag a feature: the
        menu is about the face, and the mode toggles are one click away
        on empty space."""
        state = MenuState(has_part=True, draggable_parameter='depth')
        got = keys(entries_for(Target(FACE_IN_PART, None, 'Plate.top'), state))
        assert KEY_DRAG_FEATURE not in got
        assert KEY_SKETCH_ON_PLANE not in got
        assert KEY_SKETCH_ON_FACE in got
        assert KEY_PLACE_HOLE in got

    def test_drag_mate_is_empty_space_not_a_face(self):
        """Right-clicking a face should not offer to drag a mate: the
        menu is about the face, and the mode toggle is one click away
        on empty space — same as Drag depth."""
        state = MenuState(in_assembly=True, draggable_mate='stack_gap')
        got = keys(entries_for(
            Target(FACE_IN_ASSEMBLY, 'plate', 'Plate.top'), state))
        assert KEY_DRAG_MATE not in got


# ── the two rules about dropping versus greying ───────────────────────

class TestDroppedVersusGreyed:

    def test_mate_mode_keeps_its_row_with_a_reason(self):
        """The exception, and the reason is that an assembly is one F5
        away — it goes live in the same session."""
        item = entry(entries_for(Target(EMPTY), MenuState()), KEY_MATE_MODE)
        assert item.enabled is False
        assert 'F5' in item.tooltip

    def test_a_cylinder_greys_the_section_entry_with_its_reason(self):
        """Not dropped: the command is real and applies to this target,
        it is this *face* that cannot be cut along. Saying so teaches
        something; a missing row does not."""
        state = MenuState(has_part=True, face_is_sectionable=False)
        item = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                 state), KEY_SECTION_FACE)
        assert item.enabled is False
        assert 'axis' in item.tooltip

    def test_a_cylinder_greys_the_sketch_entry_with_its_reason(self):
        state = MenuState(has_part=True, face_is_sketchable=False)
        item = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                 state), KEY_SKETCH_ON_FACE)
        assert item.enabled is False
        assert 'axis' in item.tooltip

    def test_a_cylinder_greys_place_hole_with_its_reason(self):
        state = MenuState(has_part=True, face_is_sketchable=False)
        item = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                 state), KEY_PLACE_HOLE)
        assert item.enabled is False
        assert 'axis' in item.tooltip

    def test_a_cylinder_still_offers_whole_face_rounding(self):
        """A hole needs a plane. A whole-face fillet needs the face's
        edges, and a cylinder has those — greying it would hide a
        working command the kernel already builds."""
        state = MenuState(has_part=True, face_is_sketchable=False)
        fillet = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                   state), KEY_FILLET)
        chamfer = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                    state), KEY_CHAMFER)
        assert fillet.enabled
        assert chamfer.enabled
        assert fillet.label == 'Fillet this face…'
        draft = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                  state), KEY_DRAFT)
        shell = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                  state), KEY_SHELL)
        assert draft.enabled
        assert shell.enabled
        assert draft.label == 'Draft this face…'
        datum = entry(entries_for(Target(FACE_IN_PART, None, 'Shaft.side'),
                                  state), KEY_DATUM)
        assert datum.enabled
        assert datum.label == 'Mark as datum…'
        tolerance = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_TOLERANCE)
        assert tolerance.enabled
        assert tolerance.label == 'Declare tolerance…'
        dimension = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DIMENSION)
        assert dimension.enabled
        assert dimension.label == 'Declare dimension…'
        paint = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_COLOR)
        assert paint.enabled
        assert paint.label == 'Paint this face…'
        present = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_PRESENT)
        assert present.enabled
        assert present.label == 'Place PMI here…'
        name = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_NAME_FACE)
        assert name.enabled
        assert name.label == 'Name this face in the file…'
        nts = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_NTS)
        assert nts.enabled
        assert nts.label == 'Mark as not to scale…'
        sl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_SL)
        assert sl.enabled
        assert sl.label == 'Mark as MAX / MIN…'
        nx = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_NX)
        assert nx.enabled
        assert nx.label == 'Mark as nX…'
        st = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ST)
        assert st.enabled
        assert st.label == 'Mark as ST…'
        al = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_AL)
        assert al.enabled
        assert al.label == 'Mark as arc length…'
        sph = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_SPH)
        assert sph.enabled
        assert sph.label == 'Mark as spherical…'
        cr = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CR)
        assert cr.enabled
        assert cr.label == 'Mark as CR…'
        sq = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_SQ)
        assert sq.enabled
        assert sq.label == 'Mark as square…'
        dp = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DP)
        assert dp.enabled
        assert dp.label == 'Mark as deep…'
        cb = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CB)
        assert cb.enabled
        assert cb.label == 'Mark as counterbore…'
        cs = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CS)
        assert cs.enabled
        assert cs.label == 'Mark as countersink…'
        sf = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_SF)
        assert sf.enabled
        assert sf.label == 'Mark as spotface…'
        tp = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_TP)
        assert tp.enabled
        assert tp.label == 'Mark as taper…'
        slo = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_SLO)
        assert slo.enabled
        assert slo.label == 'Mark as slope…'
        chf = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CHF)
        assert chf.enabled
        assert chf.label == 'Mark as chamfer…'
        thr = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_THR)
        assert thr.enabled
        assert thr.label == 'Mark as thru…'
        typ = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_TYP)
        assert typ.enabled
        assert typ.label == 'Mark as TYP…'
        eqsp = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_EQSP)
        assert eqsp.enabled
        assert eqsp.label == 'Mark as EQ SP…'
        cf = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CF)
        assert cf.enabled
        assert cf.label == 'Mark as CF…'
        btw = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_BTW)
        assert btw.enabled
        assert btw.label == 'Mark as between…'
        aa = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_AA)
        assert aa.enabled
        assert aa.label == 'Mark as all around…'
        ao = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_AO)
        assert ao.enabled
        assert ao.label == 'Mark as all over…'
        le = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_LE)
        assert le.enabled
        assert le.label == 'Mark as leader-elbow…'
        dc = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DC)
        assert dc.enabled
        assert dc.label == 'Mark as double-circle…'
        cfh = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CFH)
        assert cfh.enabled
        assert cfh.label == 'Mark as CF hexagon…'
        btwe = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_BTWE)
        assert btwe.enabled
        assert btwe.label == 'Mark as between A/B…'
        dtt = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DTT)
        assert dtt.enabled
        assert dtt.label == 'Mark as datum target…'
        cfc = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CFC)
        assert cfc.enabled
        assert cfc.label == 'Mark as composite FCF…'
        mdt = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_MDT)
        assert mdt.enabled
        assert mdt.label == 'Mark as movable datum target…'
        env = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ENV)
        assert env.enabled
        assert env.label == 'Mark as envelope…'
        fs = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FS)
        assert fs.enabled
        assert fs.label == 'Mark as free state…'
        prj = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_PRJ)
        assert prj.enabled
        assert prj.label == 'Mark as projected…'
        ind = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_IND)
        assert ind.enabled
        assert ind.label == 'Mark as independency…'
        tpl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_TPL)
        assert tpl.enabled
        assert tpl.label == 'Mark as tangent plane…'
        udp = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_UDP)
        assert udp.enabled
        assert udp.label == 'Mark as unequally disposed…'
        trl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_TRL)
        assert trl.enabled
        assert trl.label == 'Mark as translation…'
        ftl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FTL)
        assert ftl.enabled
        assert ftl.label == 'Mark as FCF translation…'
        fud = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FUD)
        assert fud.enabled
        assert fud.label == 'Mark as FCF unequally disposed…'
        fudo = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FUDO)
        assert fudo.enabled
        assert fudo.label == 'Mark as FCF unequally disposed offset…'
        ftp = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FTP)
        assert ftp.enabled
        assert ftp.label == 'Mark as FCF tangent plane…'
        fdv = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FDV)
        assert fdv.enabled
        assert fdv.label == 'Mark as FCF derived…'
        fub = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FUB)
        assert fub.enabled
        assert fub.label == 'Mark as FCF unit-basis…'
        fav = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FAV)
        assert fav.enabled
        assert fav.label == 'Mark as FCF average…'
        frf = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FRF)
        assert frf.enabled
        assert frf.label == 'Mark as FCF reference…'
        fba = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_FBA)
        assert fba.enabled
        assert fba.label == 'Mark as FCF basic…'
        ref = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_REF)
        assert ref.enabled
        assert ref.label == 'Mark as reference…'
        bas = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_BAS)
        assert bas.enabled
        assert bas.label == 'Mark as basic…'
        drv = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DRV)
        assert drv.enabled
        assert drv.label == 'Mark as derived…'
        ub = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_UB)
        assert ub.enabled
        assert ub.label == 'Mark as unit-basis…'
        avg = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_AVG)
        assert avg.enabled
        assert avg.label == 'Mark as average…'
        mmc = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_MMC)
        assert mmc.enabled
        assert mmc.label == 'Mark as MMC / LMC…'
        dia = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DIA)
        assert dia.enabled
        assert dia.label == 'Mark as diametral…'
        dmmc = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DMMC)
        assert dmmc.enabled
        assert dmmc.label == 'Mark as datum MMC / LMC…'
        aro = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ARO)
        assert aro.enabled
        assert aro.label == 'Mark as arrows outside…'
        lim = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_LIM)
        assert lim.enabled
        assert lim.label == 'Mark as limit…'
        udo = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_UDO)
        assert udo.enabled
        assert udo.label == 'Mark as unequally disposed offset…'
        pm = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_PM)
        assert pm.enabled
        assert pm.label == 'Mark as plus-minus…'
        apm = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_APM)
        assert apm.enabled
        assert apm.label == 'Mark as asymmetric plus/minus…'
        dsz = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DSZ)
        assert dsz.enabled
        assert dsz.label == 'Mark as diametral size…'
        msz = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_MSZ)
        assert msz.enabled
        assert msz.label == 'Mark as MMC / LMC size…'
        sth = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_STH)
        assert sth.enabled
        assert sth.label == 'Mark as ST hexagon…'
        ori = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ORI)
        assert ori.enabled
        assert ori.label == 'Mark as origin circle…'
        chn = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CHN)
        assert chn.enabled
        assert chn.label == 'Mark as chain form…'
        bsl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_BSL)
        assert bsl.enabled
        assert bsl.label == 'Mark as baseline form…'
        odn = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ODN)
        assert odn.enabled
        assert odn.label == 'Mark as ordinate form…'
        tld = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_TLD)
        assert tld.enabled
        assert tld.label == 'Mark as through-line diameter…'
        hcs = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_HCS)
        assert hcs.enabled
        assert hcs.label == 'Mark as hole callout…'
        aar = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_AAR)
        assert aar.enabled
        assert aar.label == 'Mark as angular arc…'
        rad = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_RAD)
        assert rad.enabled
        assert rad.label == 'Mark as radial…'
        dlf = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DLF)
        assert dlf.enabled
        assert dlf.label == 'Mark as diametral form…'
        lnf = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_LNF)
        assert lnf.enabled
        assert lnf.label == 'Mark as linear form…'
        ofs = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_OFS)
        assert ofs.enabled
        assert ofs.label == 'Mark as offset span…'
        dln = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_DLN)
        assert dln.enabled
        assert dln.label == 'Mark as dimension line…'
        ars = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ARS)
        assert ars.enabled
        assert ars.label == 'Mark as arrowed span…'
        rml = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_RML)
        assert rml.enabled
        assert rml.label == 'Mark as rim leader…'
        crl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_CRL)
        assert crl.enabled
        assert crl.label == 'Mark as circular leader…'
        lsp = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_LSP)
        assert lsp.enabled
        assert lsp.label == 'Mark as linear span…'
        oah = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_OAH)
        assert oah.enabled
        assert oah.label == 'Mark as origin arrowhead…'
        afl = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_AFL)
        assert afl.enabled
        assert afl.label == 'Mark as adjacent-feature line…'
        sos = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_SOS)
        assert sos.enabled
        assert sos.label == 'Mark as shared-origin stack…'
        ors = entry(entries_for(
            Target(FACE_IN_PART, None, 'Shaft.side'), state), KEY_ORS)
        assert ors.enabled
        assert ors.label == 'Mark as opposite-rim span…'

    def test_sectionable_is_the_default(self):
        """Unknown means offer it: the section reports its own reason,
        and greying out on a failed guess hides a working command."""
        item = entry(entries_for(Target(FACE_IN_PART, None, 'Plate.top'),
                                 MenuState()), KEY_SECTION_FACE)
        assert item.enabled


class TestEveryEntryCanBeDispatched:

    def test_every_entry_carries_a_key(self):
        """Dispatch is by key, never by label — the rule the ring, the
        assembly menu and the mate palette already follow."""
        for target in (Target(FACE_IN_PART, None, 'Plate.top'),
                       Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'),
                       Target(EDGE_IN_PART, None, 'Plate.top.edge_0'),
                       Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_1'),
                       Target(INSTANCE, 'arm'),
                       Target(EMPTY),
                       Target(IDLE_SKETCH, None, 'profile')):
            for item in leaves(entries_for(target, MenuState(has_part=True))):
                assert item.key
                assert item.label

    def test_no_target_produces_a_duplicate_key(self):
        """A menu with the same command twice is a bug the eye catches
        and a test should catch first."""
        for target in (Target(FACE_IN_PART, None, 'Plate.top'),
                       Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'),
                       Target(EDGE_IN_PART, None, 'Plate.top.edge_0'),
                       Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_1'),
                       Target(INSTANCE, 'arm'),
                       Target(EMPTY),
                       Target(IDLE_SKETCH, None, 'profile')):
            got = keys(entries_for(target, MenuState(in_assembly=True,
                                                     has_part=True)))
            assert len(got) == len(set(got))


# ── the context toolbar ───────────────────────────────────────────────

class TestTheContextToolbar:
    """The short row of buttons above the menu. SolidWorks and NX both
    have one; the note's table has a "toolbar" column for it."""

    def test_it_is_the_head_of_the_same_list(self):
        """Not a second table. A separate one would be another place to
        add a command to, and the failure is silent — a toolbar offering
        what the menu below it does not."""
        target = Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top')
        state = MenuState(in_assembly=True)
        bar = toolbar_entries(target, state)
        menu = [e for e in entries_for(target, state) if e.enabled]
        assert [e.key for e in bar] == [e.key for e in menu][:len(bar)]

    def test_it_is_capped(self):
        target = Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top')
        bar = toolbar_entries(target, MenuState(in_assembly=True))
        assert 0 < len(bar) <= TOOLBAR_MAX

    def test_copy_and_insert_are_in_it_for_a_face(self):
        """The two a user reaches for without reading."""
        bar = toolbar_entries(Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'),
                              MenuState(in_assembly=True))
        assert [e.key for e in bar][:2] == [KEY_COPY_ID, KEY_INSERT_ID]

    def test_fillet_is_in_it_for_an_edge(self):
        """Copy / Insert / Fillet / Chamfer are the ones you reach for."""
        bar = toolbar_entries(
            Target(EDGE_IN_PART, None, 'Plate.top.edge_0'),
            MenuState(has_part=True))
        assert [e.key for e in bar][:4] == [
            KEY_COPY_ID, KEY_INSERT_ID, KEY_FILLET, KEY_CHAMFER]

    def test_disabled_entries_are_dropped_from_it(self):
        """A greyed row still says what exists and why — its label and
        reason are right there. A greyed button is a square with no
        explanation, and it would push a usable command out of a
        five-slot row to say nothing."""
        bar = toolbar_entries(Target(EMPTY), MenuState())
        assert KEY_MATE_MODE not in [e.key for e in bar]

    def test_even_though_the_menu_keeps_them(self):
        got = keys(entries_for(Target(EMPTY), MenuState()))
        assert KEY_MATE_MODE in got

    def test_a_cylinders_section_entry_is_not_in_the_toolbar(self):
        state = MenuState(has_part=True, face_is_sectionable=False)
        target = Target(FACE_IN_PART, None, 'Shaft.side')
        assert KEY_SECTION_FACE not in [e.key for e in
                                        toolbar_entries(target, state)]

    def test_every_toolbar_entry_can_be_dispatched(self):
        for target in (Target(FACE_IN_PART, None, 'Plate.top'),
                       Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'),
                       Target(EDGE_IN_PART, None, 'Plate.top.edge_0'),
                       Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_1'),
                       Target(INSTANCE, 'arm'),
                       Target(EMPTY)):
            for item in toolbar_entries(target, MenuState(in_assembly=True,
                                                          has_part=True)):
                assert item.key and item.label


# ── the Fit row ───────────────────────────────────────────────────────

class TestFit:
    """The fourth of the note's omitted rows, buildable once the GPU
    seat shipped ``fit_scene()`` (#397)."""

    def test_it_is_offered_on_empty_space(self):
        """Where the note's table puts it: Fit is about the view, not
        about a thing under the cursor."""
        assert KEY_FIT in keys(entries_for(Target(EMPTY),
                                           MenuState(can_fit=True)))

    def test_it_leads_the_view_wide_entries(self):
        """The one a user reaches for most on empty space — a camera
        lost by orbiting is the reason they right-clicked."""
        assert keys(entries_for(Target(EMPTY), MenuState(can_fit=True)))[0] \
            == KEY_FIT

    def test_a_widget_without_fit_scene_gets_a_dark_row(self):
        """Not a missing one. The command is real and this build simply
        has no viewport, which is worth saying — and the row keeps its
        place for when one appears."""
        item = entry(entries_for(Target(EMPTY), MenuState(can_fit=False)),
                     KEY_FIT)
        assert not item.enabled
        assert 'F5' in item.tooltip

    def test_the_default_is_dark(self):
        """``can_fit`` defaults False: the window asks the widget with
        ``hasattr``, and a state built without asking must not claim a
        method that may not be there."""
        assert not entry(entries_for(Target(EMPTY), MenuState()),
                         KEY_FIT).enabled

    def test_a_dark_fit_is_not_in_the_toolbar(self):
        assert KEY_FIT not in [e.key for e in
                               toolbar_entries(Target(EMPTY), MenuState())]

    def test_but_a_live_one_is(self):
        assert KEY_FIT in [e.key for e in
                           toolbar_entries(Target(EMPTY),
                                           MenuState(can_fit=True))]


class TestHome:
    """Bet #4: Home sits next to Fit on empty space — the recovery pair."""

    def test_it_is_offered_on_empty_space(self):
        assert KEY_HOME in keys(entries_for(
            Target(EMPTY), MenuState(can_home=True)))

    def test_it_follows_fit(self):
        """Fit stays first (U2 muscle memory); Home is the restore."""
        assert keys(entries_for(
            Target(EMPTY),
            MenuState(can_fit=True, can_home=True)))[:2] == [KEY_FIT, KEY_HOME]

    def test_a_widget_without_home_gets_a_dark_row(self):
        item = entry(entries_for(Target(EMPTY), MenuState(can_home=False)),
                     KEY_HOME)
        assert not item.enabled
        assert 'F5' in item.tooltip

    def test_a_live_one_is_in_the_toolbar(self):
        assert KEY_HOME in [e.key for e in
                            toolbar_entries(Target(EMPTY),
                                            MenuState(can_home=True))]


class TestPartFaceNesting:
    """#3152. Short top level, four groups, 106 keys."""

    def setup_method(self):
        self.target = Target(FACE_IN_PART, None, 'Plate.top')
        self.entries = entries_for(self.target, MenuState(has_part=True))
        self.grouped = groups_of(self.entries)

    def test_first_level_rows_and_group_order(self):
        from kenforma.ui.face_menu import PART_FACE_TOP_LEVEL, top_level_labels
        assert top_level_labels(self.entries) == list(PART_FACE_TOP_LEVEL)
        assert len(self.entries) == 6
        rows = [e for e in self.entries if not isinstance(e, MenuGroup)]
        assert [e.key for e in rows] == [KEY_SKETCH_ON_FACE, KEY_PROPERTIES]
        assert [g.title for g in self.grouped] == [
            'Features', 'View', 'Appearance', 'Notes',
        ]

    def test_feature_members(self):
        features = next(g for g in self.grouped if g.title == 'Features')
        assert keys(features.entries) == [
            KEY_PLACE_HOLE, KEY_FILLET, KEY_CHAMFER, KEY_DRAFT, KEY_SHELL,
            KEY_THICKEN, KEY_OFFSET_FACE, KEY_DELETE_FACE,
            KEY_MOVE_TRIAD, KEY_MATE_MODE,
        ]
        assert features.entries[-1].separator_before

    def test_appearance_members(self):
        appearance = next(g for g in self.grouped if g.title == 'Appearance')
        assert keys(appearance.entries) == [
            KEY_COPY_ID, KEY_INSERT_ID, KEY_COLOR, KEY_RENAME_FACE,
            KEY_NAME_FACE,
        ]
        assert appearance.entries[2].separator_before

    def test_view_members(self):
        view = next(g for g in self.grouped if g.title == 'View')
        assert keys(view.entries) == [
            KEY_SECTION_FACE, KEY_FIT, KEY_HOME, KEY_NAMED_FACES,
        ]

    def test_notes_keep_the_four_sorted_blocks(self):
        notes = next(g for g in self.grouped if g.title == 'Notes')
        items = notes.entries
        assert keys(items)[:2] == [KEY_DIMENSION, KEY_PRESENT]
        blocks = []
        current = []
        for item in items:
            if current and getattr(item, 'separator_before', False):
                blocks.append(current)
                current = []
            current.append(item)
        if current:
            blocks.append(current)
        assert len(blocks) == 6
        size_marks = [e.label for e in blocks[1]]
        hole_marks = [e.label for e in blocks[2]]
        style_marks = [e.label for e in blocks[3]]
        assert keys(blocks[4]) == [KEY_DATUM, KEY_TOLERANCE]
        tol_marks = [e.label for e in blocks[5]]
        assert size_marks == [
            'Mark as arrows outside…',
            'Mark as asymmetric plus/minus…',
            'Mark as basic…',
            'Mark as between…',
            'Mark as between A/B…',
            'Mark as CF…',
            'Mark as CF hexagon…',
            'Mark as EQ SP…',
            'Mark as limit…',
            'Mark as MAX / MIN…',
            'Mark as MMC / LMC size…',
            'Mark as not to scale…',
            'Mark as nX…',
            'Mark as plus-minus…',
            'Mark as reference…',
            'Mark as ST…',
            'Mark as ST hexagon…',
            'Mark as TYP…',
        ]
        assert hole_marks == [
            'Mark as angular arc…',
            'Mark as arc length…',
            'Mark as chamfer…',
            'Mark as counterbore…',
            'Mark as countersink…',
            'Mark as CR…',
            'Mark as deep…',
            'Mark as diametral…',
            'Mark as diametral form…',
            'Mark as diametral size…',
            'Mark as hole callout…',
            'Mark as radial…',
            'Mark as slope…',
            'Mark as spherical…',
            'Mark as spotface…',
            'Mark as square…',
            'Mark as taper…',
            'Mark as through-line diameter…',
            'Mark as thru…',
        ]
        assert style_marks == [
            'Mark as adjacent-feature line…',
            'Mark as arrowed span…',
            'Mark as baseline form…',
            'Mark as chain form…',
            'Mark as circular leader…',
            'Mark as dimension line…',
            'Mark as linear form…',
            'Mark as linear span…',
            'Mark as offset span…',
            'Mark as opposite-rim span…',
            'Mark as ordinate form…',
            'Mark as origin arrowhead…',
            'Mark as origin circle…',
            'Mark as rim leader…',
            'Mark as shared-origin stack…',
        ]
        assert tol_marks == [
            'Mark as all around…',
            'Mark as all over…',
            'Mark as average…',
            'Mark as composite FCF…',
            'Mark as datum MMC / LMC…',
            'Mark as datum target…',
            'Mark as derived…',
            'Mark as double-circle…',
            'Mark as envelope…',
            'Mark as FCF average…',
            'Mark as FCF basic…',
            'Mark as FCF derived…',
            'Mark as FCF reference…',
            'Mark as FCF tangent plane…',
            'Mark as FCF translation…',
            'Mark as FCF unequally disposed…',
            'Mark as FCF unequally disposed offset…',
            'Mark as FCF unit-basis…',
            'Mark as free state…',
            'Mark as independency…',
            'Mark as leader-elbow…',
            'Mark as MMC / LMC…',
            'Mark as movable datum target…',
            'Mark as projected…',
            'Mark as tangent plane…',
            'Mark as translation…',
            'Mark as unequally disposed…',
            'Mark as unequally disposed offset…',
            'Mark as unit-basis…',
        ]
        for labels in (size_marks, hole_marks, style_marks, tol_marks):
            assert labels == sorted(
                labels, key=lambda s: s.rstrip('…').casefold())

    def test_mate_stays_reachable_and_explains_why(self):
        features = next(g for g in self.grouped if g.title == 'Features')
        assert features.enabled is True
        mate = entry(features.entries, KEY_MATE_MODE)
        assert mate.enabled is False
        assert 'F5' in mate.tooltip

    def test_the_106_keys_match_the_pre_nest_set(self):
        got = keys(self.entries)
        assert len(got) == len(set(got)) == 106
        assert set(got) == _PRE_NEST_PART_FACE_KEYS

    def test_each_key_appears_in_exactly_one_home(self):
        homes = []
        for item in self.entries:
            if isinstance(item, MenuGroup):
                homes.extend(keys(item.entries))
            else:
                homes.append(item.key)
        assert len(homes) == len(set(homes)) == 106

    def test_assembly_targets_stay_flat(self):
        for target in (
                Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'),
                Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_0'),
                Target(INSTANCE, 'arm')):
            rows = entries_for(target, MenuState(in_assembly=True))
            assert groups_of(rows) == []
            assert all(getattr(e, 'key', None) for e in rows)

    def test_sketch_canvas_stays_flat(self):
        rows = entries_for(
            Target(EMPTY), MenuState(has_part=True, sketch_active=True))
        assert groups_of(rows) == []

    def test_a_submenu_leaf_still_dispatches_by_key(self):
        """The object inside Features is the same RadialItem dispatch reads."""
        features = next(g for g in self.grouped if g.title == 'Features')
        fillet = entry(features.entries, KEY_FILLET)
        assert fillet.key == KEY_FILLET
        assert fillet.label == 'Fillet this face…'

    def test_toolbar_keeps_the_old_face_head(self):
        bar = toolbar_entries(self.target, MenuState(has_part=True))
        assert [e.key for e in bar] == [
            KEY_COPY_ID, KEY_INSERT_ID, KEY_RENAME_FACE, KEY_SECTION_FACE,
            KEY_SKETCH_ON_FACE,
        ]
        assert all(not isinstance(e, MenuGroup) for e in bar)
