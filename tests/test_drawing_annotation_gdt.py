"""
tests/test_drawing_annotation_gdt.py
====================================
Tests for the Y14.5-2018 GD&T entity model — Phase D5.2.

Pure Python throughout. The model is data with validation and one text
form; nothing here needs OCC, a part, or a backend.

The rules asserted below were confirmed by Andrew against his copy of
Y14.5-2018 on 2026-09-06 (design doc §10). Where a test pins a rule
rather than an implementation detail, the docstring says which rule,
so that changing the assertion means arguing with the standard rather
than with the code.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.annotation.gdt import (
    CHARACTERISTIC_GLYPHS,
    DIAMETRAL_ZONE_CHARACTERISTICS,
    FCF_MODIFIER_GAP_MM,
    FORM_CHARACTERISTICS,
    MAX_DATUM_REFERENCES,
    RESERVED_DATUM_LETTERS,
    Characteristic,
    CompositeFrame,
    DatumReference,
    FeatureControlFrame,
    Modifier,
    ToleranceZone,
    _run_piece_width,
    datum_glyph_boxes,
    validate_datum_letter,
)


def _position(**kw) -> FeatureControlFrame:
    """A valid position frame, overridable field by field."""
    kw.setdefault('characteristic', Characteristic.POSITION)
    kw.setdefault('zone', ToleranceZone(0.1))
    return FeatureControlFrame(**kw)


# ── Characteristics ───────────────────────────────────────────────────────────

class TestCharacteristic:

    def test_there_are_fourteen(self):
        """Y14.5 defines 14 geometric characteristics."""
        assert len(Characteristic) == 14

    def test_ascii_mnemonics_are_unique(self):
        # The mnemonic is the ASCII text form's first cell; a collision
        # would make two different frames read identically.
        values = [c.value for c in Characteristic]
        assert len(set(values)) == len(values)

    def test_every_characteristic_has_a_glyph(self):
        assert set(CHARACTERISTIC_GLYPHS) == set(Characteristic)

    def test_glyphs_are_unique(self):
        glyphs = list(CHARACTERISTIC_GLYPHS.values())
        assert len(set(glyphs)) == len(glyphs)

    def test_form_group_is_the_four_that_take_no_datums(self):
        assert FORM_CHARACTERISTICS == {
            Characteristic.STRAIGHTNESS, Characteristic.FLATNESS,
            Characteristic.CIRCULARITY, Characteristic.CYLINDRICITY,
        }


# ── Modifier ──────────────────────────────────────────────────────────────────

class TestModifier:

    def test_rfs_is_not_drawn(self):
        """Y14.5 expresses regardless-of-feature-size by omission."""
        assert Modifier.RFS.is_drawn is False
        assert Modifier.RFS.glyph == ''
        assert Modifier.RFS.ascii == ''

    def test_mmc_and_lmc_are_drawn(self):
        assert Modifier.MMC.is_drawn and Modifier.LMC.is_drawn
        assert Modifier.MMC.glyph == 'Ⓜ'
        assert Modifier.LMC.glyph == 'Ⓛ'
        assert Modifier.MMC.ascii == '(M)'
        assert Modifier.LMC.ascii == '(L)'


# ── Datum letters ─────────────────────────────────────────────────────────────

class TestDatumLetter:

    @pytest.mark.parametrize('letter', ['A', 'B', 'Z', 'a', ' c '])
    def test_accepts_and_normalises(self, letter):
        result = validate_datum_letter(letter)
        assert result == letter.strip().upper()

    @pytest.mark.parametrize('letter', sorted(RESERVED_DATUM_LETTERS))
    def test_rejects_reserved(self, letter):
        """I, O and Q are unavailable — they read as 1 and 0."""
        with pytest.raises(ValueError, match='reserved'):
            validate_datum_letter(letter)

    @pytest.mark.parametrize('letter', sorted(RESERVED_DATUM_LETTERS))
    def test_rejects_reserved_lowercase_too(self, letter):
        # Normalisation happens before the reserved check, so 'i' is
        # rejected as surely as 'I'.
        with pytest.raises(ValueError, match='reserved'):
            validate_datum_letter(letter.lower())

    @pytest.mark.parametrize('bad', ['', 'AB', '1', '-', 'A1'])
    def test_rejects_non_single_letters(self, bad):
        with pytest.raises(ValueError, match='single letter'):
            validate_datum_letter(bad)

    def test_rejects_non_string(self):
        with pytest.raises(ValueError, match='string'):
            validate_datum_letter(1)


class TestDatumReference:

    def test_defaults_to_rfs_and_renders_bare(self):
        assert DatumReference('A').as_text() == 'A'
        assert DatumReference('A').as_text(ascii_only=True) == 'A'

    def test_carries_its_own_modifier(self):
        # The datum's modifier is independent of the zone's.
        d = DatumReference('B', Modifier.MMC)
        assert d.as_text() == 'BⓂ'
        assert d.as_text(ascii_only=True) == 'B(M)'

    def test_normalises_its_letter(self):
        assert DatumReference('b').letter == 'B'

    def test_rejects_a_non_modifier(self):
        with pytest.raises(ValueError, match='Modifier'):
            DatumReference('A', 'M')

    def test_is_frozen(self):
        with pytest.raises(Exception):
            DatumReference('A').letter = 'B'

    def test_mmc_letters_in_the_datum_cell(self):
        d = DatumReference('B', mmc=True)
        assert d.mmc is True
        assert d.lmc is False
        assert d.modifier is Modifier.RFS
        assert d.as_text() == 'BⓂ'
        assert d.as_text(ascii_only=True) == 'B(M)'

    def test_lmc_letters_in_the_datum_cell(self):
        d = DatumReference('B', lmc=True)
        assert d.lmc is True
        assert d.mmc is False
        assert d.as_text() == 'BⓁ'
        assert d.as_text(ascii_only=True) == 'B(L)'

    def test_mmc_does_not_double_letter_modifier_mmc(self):
        d = DatumReference('B', Modifier.MMC, mmc=True)
        assert d.mmc is True
        assert d.as_text() == 'BⓂ'
        assert d.as_text(ascii_only=True) == 'B(M)'
        assert d.as_text().count('Ⓜ') == 1
        assert d.as_text(ascii_only=True).count('(M)') == 1

    def test_lmc_does_not_double_letter_modifier_lmc(self):
        d = DatumReference('B', Modifier.LMC, lmc=True)
        assert d.lmc is True
        assert d.as_text() == 'BⓁ'
        assert d.as_text(ascii_only=True) == 'B(L)'
        assert d.as_text().count('Ⓛ') == 1

    def test_mmc_and_lmc_are_refused_together(self):
        with pytest.raises(ValueError, match='MMC and LMC'):
            DatumReference('B', mmc=True, lmc=True)

    def test_mmc_is_refused_with_modifier_lmc(self):
        with pytest.raises(ValueError, match='material condition'):
            DatumReference('B', Modifier.LMC, mmc=True)

    def test_lmc_is_refused_with_modifier_mmc(self):
        with pytest.raises(ValueError, match='material condition'):
            DatumReference('B', Modifier.MMC, lmc=True)

    def test_omitting_mmc_leaves_the_letter_plain(self):
        d = DatumReference('B')
        assert d.mmc is False
        assert d.lmc is False
        assert 'Ⓜ' not in d.as_text()
        assert '(M)' not in d.as_text(ascii_only=True)
        assert 'Ⓛ' not in d.as_text()
        assert '(L)' not in d.as_text(ascii_only=True)


# ── ToleranceZone ─────────────────────────────────────────────────────────────

class TestToleranceZone:

    def test_plain_value(self):
        assert ToleranceZone(0.05).as_text() == '0.050'

    def test_diametral_prefix(self):
        assert ToleranceZone(0.1, diametral=True).as_text() == '⌀0.100'
        assert ToleranceZone(0.1, diametral=True).as_text(
            ascii_only=True) == 'D0.100'

    def test_modifier_spacing_differs_between_forms(self):
        # Deliberate: the circled glyph needs air to read as its own
        # symbol; the parenthesised ASCII reads as one token and a
        # space would suggest a separate cell.
        z = ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC)
        assert z.as_text() == '⌀0.100 Ⓜ'
        assert z.as_text(ascii_only=True) == 'D0.100(M)'

    def test_precision_is_honoured(self):
        assert ToleranceZone(0.1, precision=1).as_text() == '0.1'
        assert ToleranceZone(0.1, precision=0).as_text() == '0'

    @pytest.mark.parametrize('bad', [0, -0.1])
    def test_rejects_non_positive(self, bad):
        with pytest.raises(ValueError, match='positive'):
            ToleranceZone(bad)

    @pytest.mark.parametrize('bad', ['0.1', None, True])
    def test_rejects_non_numeric(self, bad):
        with pytest.raises(ValueError, match='number'):
            ToleranceZone(bad)

    def test_rejects_negative_precision(self):
        with pytest.raises(ValueError, match='precision'):
            ToleranceZone(0.1, precision=-1)

    def test_tangent_plane_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, tangent_plane=True)
        assert z.tangent_plane is True
        assert z.as_text() == '0.050 Ⓣ'
        assert z.as_text(ascii_only=True) == '0.050(T)'

    def test_tangent_plane_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            tangent_plane=True)
        assert z.as_text() == '⌀0.100 Ⓜ Ⓣ'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(T)'

    def test_omitting_tangent_plane_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.tangent_plane is False
        assert 'Ⓣ' not in z.as_text()
        assert '(T)' not in z.as_text(ascii_only=True)

    def test_unequally_disposed_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, unequally_disposed=True)
        assert z.unequally_disposed is True
        assert z.as_text() == '0.050 Ⓤ'
        assert z.as_text(ascii_only=True) == '0.050(U)'

    def test_unequally_disposed_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            unequally_disposed=True)
        assert z.as_text() == '⌀0.100 Ⓜ Ⓤ'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(U)'

    def test_unequally_disposed_composes_with_tangent_plane(self):
        z = ToleranceZone(
            0.05, tangent_plane=True, unequally_disposed=True)
        assert z.as_text() == '0.050 Ⓣ Ⓤ'
        assert z.as_text(ascii_only=True) == '0.050(T)(U)'

    def test_omitting_unequally_disposed_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.unequally_disposed is False
        assert 'Ⓤ' not in z.as_text()
        assert '(U)' not in z.as_text(ascii_only=True)

    def test_the_offset_letters_after_u(self):
        z = ToleranceZone(0.05, unequally_disposed_offset=0.1)
        assert z.unequally_disposed is True
        assert z.unequally_disposed_offset == pytest.approx(0.1)
        assert z.as_text() == '0.050 Ⓤ 0.100'
        assert z.as_text(ascii_only=True) == '0.050(U)0.100'

    def test_glyph_only_zone_has_no_offset(self):
        z = ToleranceZone(0.05, unequally_disposed=True)
        assert z.unequally_disposed_offset is None
        assert z.as_text() == '0.050 Ⓤ'
        assert z.as_text(ascii_only=True) == '0.050(U)'

    def test_the_offset_composes_with_mmc_and_tangent_plane(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            tangent_plane=True, unequally_disposed_offset=0.05)
        assert z.as_text() == '⌀0.100 Ⓜ Ⓣ Ⓤ 0.050'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(T)(U)0.050'

    def test_a_negative_zone_offset_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            ToleranceZone(0.05, unequally_disposed_offset=-0.1)

    def test_a_bool_zone_offset_is_refused(self):
        with pytest.raises(ValueError, match='not a flag'):
            ToleranceZone(0.05, unequally_disposed_offset=True)

    def test_translation_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, translation=True)
        assert z.translation is True
        assert z.as_text() == '0.050 ▶'
        assert z.as_text(ascii_only=True) == '0.050(>)'

    def test_translation_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            translation=True)
        assert z.as_text() == '⌀0.100 Ⓜ ▶'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(>)'

    def test_translation_composes_with_unequally_disposed(self):
        z = ToleranceZone(
            0.05, unequally_disposed=True, translation=True)
        assert z.as_text() == '0.050 Ⓤ ▶'
        assert z.as_text(ascii_only=True) == '0.050(U)(>)'

    def test_translation_composes_with_the_offset_after_u(self):
        z = ToleranceZone(
            0.05, unequally_disposed_offset=0.1, translation=True)
        assert z.as_text() == '0.050 Ⓤ 0.100 ▶'
        assert z.as_text(ascii_only=True) == '0.050(U)0.100(>)'

    def test_omitting_translation_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.translation is False
        assert '▶' not in z.as_text()
        assert '(>)' not in z.as_text(ascii_only=True)

    def test_derived_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, derived=True)
        assert z.derived is True
        assert z.as_text() == '0.050 Ⓓ'
        assert z.as_text(ascii_only=True) == '0.050(D)'

    def test_derived_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            derived=True)
        assert z.as_text() == '⌀0.100 Ⓜ Ⓓ'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(D)'

    def test_derived_composes_with_translation(self):
        z = ToleranceZone(
            0.05, translation=True, derived=True)
        assert z.as_text() == '0.050 ▶ Ⓓ'
        assert z.as_text(ascii_only=True) == '0.050(>)(D)'

    def test_derived_composes_with_the_offset_after_u(self):
        z = ToleranceZone(
            0.05, unequally_disposed_offset=0.1, derived=True)
        assert z.as_text() == '0.050 Ⓤ 0.100 Ⓓ'
        assert z.as_text(ascii_only=True) == '0.050(U)0.100(D)'

    def test_omitting_derived_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.derived is False
        assert 'Ⓓ' not in z.as_text()
        assert '(D)' not in z.as_text(ascii_only=True)

    def test_unit_basis_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, unit_basis=True)
        assert z.unit_basis is True
        assert z.as_text() == '0.050 UB'
        assert z.as_text(ascii_only=True) == '0.050(UB)'

    def test_unit_basis_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            unit_basis=True)
        assert z.as_text() == '⌀0.100 Ⓜ UB'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(UB)'

    def test_unit_basis_composes_with_derived(self):
        z = ToleranceZone(
            0.05, derived=True, unit_basis=True)
        assert z.as_text() == '0.050 Ⓓ UB'
        assert z.as_text(ascii_only=True) == '0.050(D)(UB)'

    def test_unit_basis_composes_with_the_offset_after_u(self):
        z = ToleranceZone(
            0.05, unequally_disposed_offset=0.1, unit_basis=True)
        assert z.as_text() == '0.050 Ⓤ 0.100 UB'
        assert z.as_text(ascii_only=True) == '0.050(U)0.100(UB)'

    def test_omitting_unit_basis_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.unit_basis is False
        assert 'UB' not in z.as_text()
        assert '(UB)' not in z.as_text(ascii_only=True)

    def test_average_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, average=True)
        assert z.average is True
        assert z.as_text() == '0.050 AVG'
        assert z.as_text(ascii_only=True) == '0.050(AVG)'

    def test_average_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            average=True)
        assert z.as_text() == '⌀0.100 Ⓜ AVG'
        assert z.as_text(ascii_only=True) == 'D0.100(M)(AVG)'

    def test_average_composes_with_unit_basis(self):
        z = ToleranceZone(
            0.05, unit_basis=True, average=True)
        assert z.as_text() == '0.050 UB AVG'
        assert z.as_text(ascii_only=True) == '0.050(UB)(AVG)'

    def test_average_composes_with_derived(self):
        z = ToleranceZone(
            0.05, derived=True, average=True)
        assert z.as_text() == '0.050 Ⓓ AVG'
        assert z.as_text(ascii_only=True) == '0.050(D)(AVG)'

    def test_average_composes_with_the_offset_after_u(self):
        z = ToleranceZone(
            0.05, unequally_disposed_offset=0.1, average=True)
        assert z.as_text() == '0.050 Ⓤ 0.100 AVG'
        assert z.as_text(ascii_only=True) == '0.050(U)0.100(AVG)'

    def test_omitting_average_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.average is False
        assert 'AVG' not in z.as_text()
        assert '(AVG)' not in z.as_text(ascii_only=True)

    def test_mmc_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, mmc=True)
        assert z.mmc is True
        assert z.lmc is False
        assert z.as_text() == '0.050 Ⓜ'
        assert z.as_text(ascii_only=True) == '0.050(M)'

    def test_lmc_letters_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, lmc=True)
        assert z.lmc is True
        assert z.mmc is False
        assert z.as_text() == '0.050 Ⓛ'
        assert z.as_text(ascii_only=True) == '0.050(L)'

    def test_mmc_composes_with_average(self):
        z = ToleranceZone(0.05, average=True, mmc=True)
        assert z.as_text() == '0.050 AVG Ⓜ'
        assert z.as_text(ascii_only=True) == '0.050(AVG)(M)'

    def test_lmc_composes_with_average(self):
        z = ToleranceZone(0.05, average=True, lmc=True)
        assert z.as_text() == '0.050 AVG Ⓛ'
        assert z.as_text(ascii_only=True) == '0.050(AVG)(L)'

    def test_mmc_composes_with_unit_basis(self):
        z = ToleranceZone(0.05, unit_basis=True, mmc=True)
        assert z.as_text() == '0.050 UB Ⓜ'
        assert z.as_text(ascii_only=True) == '0.050(UB)(M)'

    def test_mmc_does_not_double_letter_modifier_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC, mmc=True)
        assert z.mmc is True
        assert z.as_text() == '⌀0.100 Ⓜ'
        assert z.as_text(ascii_only=True) == 'D0.100(M)'

    def test_lmc_does_not_double_letter_modifier_lmc(self):
        z = ToleranceZone(0.05, modifier=Modifier.LMC, lmc=True)
        assert z.lmc is True
        assert z.as_text() == '0.050 Ⓛ'
        assert z.as_text(ascii_only=True) == '0.050(L)'

    def test_mmc_and_lmc_are_refused_together(self):
        with pytest.raises(ValueError, match='MMC and LMC'):
            ToleranceZone(0.05, mmc=True, lmc=True)

    def test_mmc_is_refused_with_modifier_lmc(self):
        with pytest.raises(ValueError, match='material condition'):
            ToleranceZone(0.05, modifier=Modifier.LMC, mmc=True)

    def test_lmc_is_refused_with_modifier_mmc(self):
        with pytest.raises(ValueError, match='material condition'):
            ToleranceZone(0.05, modifier=Modifier.MMC, lmc=True)

    def test_omitting_mmc_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.mmc is False
        assert z.lmc is False
        assert 'Ⓜ' not in z.as_text()
        assert '(M)' not in z.as_text(ascii_only=True)
        assert 'Ⓛ' not in z.as_text()
        assert '(L)' not in z.as_text(ascii_only=True)

    def test_reference_letters_parentheses_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, reference=True)
        assert z.reference is True
        assert z.as_text() == '(0.050)'
        assert z.as_text(ascii_only=True) == '(0.050)'

    def test_reference_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            reference=True)
        assert z.as_text() == '(⌀0.100 Ⓜ)'
        assert z.as_text(ascii_only=True) == '(D0.100(M))'

    def test_reference_composes_with_translation(self):
        z = ToleranceZone(
            0.05, translation=True, reference=True)
        assert z.as_text() == '(0.050 ▶)'
        assert z.as_text(ascii_only=True) == '(0.050(>))'

    def test_reference_composes_with_the_offset_after_u(self):
        z = ToleranceZone(
            0.05, unequally_disposed_offset=0.1, reference=True)
        assert z.as_text() == '(0.050 Ⓤ 0.100)'
        assert z.as_text(ascii_only=True) == '(0.050(U)0.100)'

    def test_omitting_reference_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.reference is False
        assert z.as_text() == '0.050'
        assert z.as_text(ascii_only=True) == '0.050'

    def test_basic_letters_the_ted_box_in_the_fcf_cell(self):
        z = ToleranceZone(0.05, basic=True)
        assert z.basic is True
        assert z.as_text() == '[0.050]'
        assert z.as_text(ascii_only=True) == '[0.050]'

    def test_basic_composes_with_mmc(self):
        z = ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            basic=True)
        assert z.as_text() == '[⌀0.100 Ⓜ]'
        assert z.as_text(ascii_only=True) == '[D0.100(M)]'

    def test_basic_composes_with_translation(self):
        z = ToleranceZone(
            0.05, translation=True, basic=True)
        assert z.as_text() == '[0.050 ▶]'
        assert z.as_text(ascii_only=True) == '[0.050(>)]'

    def test_basic_composes_with_derived(self):
        z = ToleranceZone(
            0.05, derived=True, basic=True)
        assert z.as_text() == '[0.050 Ⓓ]'
        assert z.as_text(ascii_only=True) == '[0.050(D)]'

    def test_basic_composes_with_unit_basis(self):
        z = ToleranceZone(
            0.05, unit_basis=True, basic=True)
        assert z.as_text() == '[0.050 UB]'
        assert z.as_text(ascii_only=True) == '[0.050(UB)]'

    def test_basic_composes_with_average(self):
        z = ToleranceZone(
            0.05, average=True, basic=True)
        assert z.as_text() == '[0.050 AVG]'
        assert z.as_text(ascii_only=True) == '[0.050(AVG)]'

    def test_basic_composes_with_mmc(self):
        z = ToleranceZone(0.05, mmc=True, basic=True)
        assert z.as_text() == '[0.050 Ⓜ]'
        assert z.as_text(ascii_only=True) == '[0.050(M)]'

    def test_basic_composes_with_lmc(self):
        z = ToleranceZone(0.05, lmc=True, basic=True)
        assert z.as_text() == '[0.050 Ⓛ]'
        assert z.as_text(ascii_only=True) == '[0.050(L)]'

    def test_basic_composes_with_the_offset_after_u(self):
        z = ToleranceZone(
            0.05, unequally_disposed_offset=0.1, basic=True)
        assert z.as_text() == '[0.050 Ⓤ 0.100]'
        assert z.as_text(ascii_only=True) == '[0.050(U)0.100]'

    def test_basic_and_reference_are_refused_together(self):
        with pytest.raises(ValueError, match='theoretically exact'):
            ToleranceZone(0.05, basic=True, reference=True)

    def test_omitting_basic_leaves_the_zone_plain(self):
        z = ToleranceZone(0.05)
        assert z.basic is False
        assert z.as_text() == '0.050'
        assert z.as_text(ascii_only=True) == '0.050'


# ── FeatureControlFrame validation ────────────────────────────────────────────

class TestFrameValidation:

    def test_minimal_frame(self):
        f = _position()
        assert f.datums == ()
        assert f.pos is None

    def test_form_tolerance_rejects_datums(self):
        """A form tolerance constrains a feature against itself."""
        for characteristic in sorted(FORM_CHARACTERISTICS, key=lambda c: c.name):
            with pytest.raises(ValueError, match='form tolerance'):
                FeatureControlFrame(
                    characteristic=characteristic,
                    zone=ToleranceZone(0.05),
                    datums=(DatumReference('A'),),
                )

    def test_form_tolerance_without_datums_is_fine(self):
        for characteristic in FORM_CHARACTERISTICS:
            FeatureControlFrame(characteristic=characteristic,
                                zone=ToleranceZone(0.05))

    def test_three_datums_allowed(self):
        f = _position(datums=(DatumReference('A'), DatumReference('B'),
                              DatumReference('C')))
        assert len(f.datums) == MAX_DATUM_REFERENCES

    def test_four_datums_rejected(self):
        """Primary, secondary, tertiary — a fourth describes nothing."""
        with pytest.raises(ValueError, match='at most 3'):
            _position(datums=tuple(DatumReference(c) for c in 'ABCD'))

    def test_repeated_letter_rejected(self):
        with pytest.raises(ValueError, match='distinct'):
            _position(datums=(DatumReference('A'), DatumReference('A')))

    def test_repeated_letter_rejected_even_with_different_modifiers(self):
        # A is either primary or secondary, not both, whatever the
        # material condition.
        with pytest.raises(ValueError, match='distinct'):
            _position(datums=(DatumReference('A'),
                              DatumReference('A', Modifier.MMC)))

    def test_bare_string_datum_rejected_with_a_useful_message(self):
        with pytest.raises(ValueError, match='DatumReference'):
            _position(datums=('A',))

    def test_datums_normalised_to_a_tuple(self):
        f = _position(datums=[DatumReference('A')])
        assert isinstance(f.datums, tuple)

    @pytest.mark.parametrize('characteristic',
                             sorted(DIAMETRAL_ZONE_CHARACTERISTICS,
                                    key=lambda c: c.name))
    def test_diametral_zone_allowed_where_meaningful(self, characteristic):
        datums = () if characteristic in FORM_CHARACTERISTICS \
            else (DatumReference('A'),)
        FeatureControlFrame(characteristic=characteristic,
                            zone=ToleranceZone(0.1, diametral=True),
                            datums=datums)

    def test_diametral_zone_rejected_where_meaningless(self):
        with pytest.raises(ValueError, match='diametral'):
            FeatureControlFrame(characteristic=Characteristic.FLATNESS,
                                zone=ToleranceZone(0.1, diametral=True))

    def test_rejects_a_non_characteristic(self):
        with pytest.raises(ValueError, match='Characteristic'):
            FeatureControlFrame(characteristic='POSITION',
                                zone=ToleranceZone(0.1))

    def test_rejects_a_non_zone(self):
        with pytest.raises(ValueError, match='ToleranceZone'):
            FeatureControlFrame(characteristic=Characteristic.POSITION,
                                zone=0.1)

    def test_pos_normalised_to_a_tuple(self):
        assert _position(pos=[10, 20]).pos == (10, 20)

    def test_datum_letters_are_not_checked_against_a_part(self):
        # Deliberate: a drawing is often written before the part is
        # finished, so "does datum Z exist" is a render-time question
        # (D5.3), not a construction-time one.
        _position(datums=(DatumReference('Z'),))


# ── The canonical text form (design doc D5-6) ─────────────────────────────────

class TestAsText:

    def test_the_documented_unicode_example(self):
        f = _position(
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
                    DatumReference('C')),
        )
        assert f.as_text() == '|⌖|⌀0.100 Ⓜ|A|BⓂ|C|'

    def test_the_documented_ascii_example(self):
        f = _position(
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
                    DatumReference('C')),
        )
        assert f.as_text(ascii_only=True) == '|POS|D0.100(M)|A|B(M)|C|'

    def test_form_tolerance_has_two_cells(self):
        f = FeatureControlFrame(characteristic=Characteristic.FLATNESS,
                                zone=ToleranceZone(0.05))
        assert f.as_text() == '|⏥|0.050|'
        assert f.as_text(ascii_only=True) == '|FLT|0.050|'

    def test_tangent_plane_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, tangent_plane=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 Ⓣ|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(T)|A|'

    def test_the_t_widens_the_fcf_cell(self):
        """Wave 186: FCF tangent-plane furniture widens the zone cell."""
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        circled_t = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, tangent_plane=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert circled_t.rows[0][0].text == '0.050(T)'
        assert plain.rows[0][0].text == '0.050'
        assert circled_t.width > plain.width

    def test_zone_runs_emit_tangent_plane_furniture(self):
        """Released TikZ sheet constructs the circled T."""
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import TANGENT_PLANE_MACRO

        runs = _zone_runs(ToleranceZone(0.05, tangent_plane=True))
        assert ('sym', TANGENT_PLANE_MACRO) in runs
        assert runs[0] == ('text', '0.050')
        assert runs[-1] == ('sym', TANGENT_PLANE_MACRO)

    def test_zone_runs_omit_tangent_plane_when_plain(self):
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import TANGENT_PLANE_MACRO

        runs = _zone_runs(ToleranceZone(0.05))
        assert ('sym', TANGENT_PLANE_MACRO) not in runs

    def test_zone_runs_place_t_after_the_modifier(self):
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import (
            DIAMETER_MACRO, TANGENT_PLANE_MACRO,
        )

        runs = _zone_runs(ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            tangent_plane=True))
        macros = [value for kind, value in runs if kind == 'sym']
        assert macros[0] == DIAMETER_MACRO
        assert macros[-1] == TANGENT_PLANE_MACRO

    def test_unequally_disposed_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, unequally_disposed=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 Ⓤ|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(U)|A|'

    def test_the_u_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        circled_u = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, unequally_disposed=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert circled_u.rows[0][0].text == '0.050(U)'
        assert plain.rows[0][0].text == '0.050'
        assert circled_u.width > plain.width

    def test_profile_surface_letters_u_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PROFILE_SURFACE,
            zone=ToleranceZone(0.05, unequally_disposed=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⌓|0.050 Ⓤ|A|'
        assert f.as_text(ascii_only=True) == '|PROFS|0.050(U)|A|'

    def test_the_offset_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, unequally_disposed_offset=0.1),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 Ⓤ 0.100|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(U)0.100|A|'

    def test_the_offset_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        glyph_only = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, unequally_disposed=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        offset = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, unequally_disposed_offset=0.1),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert glyph_only.rows[0][0].text == '0.050(U)'
        assert offset.rows[0][0].text == '0.050(U)0.100'
        assert offset.width > glyph_only.width

    def test_profile_surface_letters_the_offset_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PROFILE_SURFACE,
            zone=ToleranceZone(0.05, unequally_disposed_offset=0.1),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⌓|0.050 Ⓤ 0.100|A|'
        assert f.as_text(ascii_only=True) == '|PROFS|0.050(U)0.100|A|'

    def test_translation_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, translation=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 ▶|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(>)|A|'

    def test_the_triangle_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        triangle = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert triangle.rows[0][0].text == '0.050(>)'
        assert plain.rows[0][0].text == '0.050'
        assert triangle.width > plain.width

    def test_the_triangle_composes_with_u_and_widens_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        u_only = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.PERPENDICULARITY,
                zone=ToleranceZone(0.05, unequally_disposed_offset=0.1),
                datums=(DatumReference('A'),),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.PERPENDICULARITY,
                zone=ToleranceZone(
                    0.05, unequally_disposed_offset=0.1, translation=True),
                datums=(DatumReference('A'),),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert u_only.rows[0][0].text == '0.050(U)0.100'
        assert both.rows[0][0].text == '0.050(U)0.100(>)'
        assert both.width > u_only.width

    def test_derived_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, derived=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 Ⓓ|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(D)|A|'

    def test_the_derived_note_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        derived = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, derived=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert derived.rows[0][0].text == '0.050(D)'
        assert plain.rows[0][0].text == '0.050'
        assert derived.width > plain.width

    def test_zone_runs_emit_derived_furniture(self):
        """Released TikZ sheet constructs the circled D."""
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import DERIVED_MACRO

        runs = _zone_runs(ToleranceZone(0.05, derived=True))
        assert ('sym', DERIVED_MACRO) in runs
        assert runs[0] == ('text', '0.050')
        assert runs[-1] == ('sym', DERIVED_MACRO)

    def test_zone_runs_omit_derived_when_plain(self):
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import DERIVED_MACRO

        runs = _zone_runs(ToleranceZone(0.05))
        assert ('sym', DERIVED_MACRO) not in runs

    def test_zone_runs_place_d_after_the_tangent_plane(self):
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import (
            DERIVED_MACRO, DIAMETER_MACRO, TANGENT_PLANE_MACRO,
        )

        runs = _zone_runs(ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            tangent_plane=True, derived=True))
        macros = [value for kind, value in runs if kind == 'sym']
        assert macros[0] == DIAMETER_MACRO
        assert macros[-2] == TANGENT_PLANE_MACRO
        assert macros[-1] == DERIVED_MACRO

    def test_derived_composes_with_the_triangle_and_widens_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        triangle = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True, derived=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert triangle.rows[0][0].text == '0.050(>)'
        assert both.rows[0][0].text == '0.050(>)(D)'
        assert both.width > triangle.width

    def test_zone_runs_emit_unit_basis_furniture(self):
        """Released TikZ sheet letters UB after the zone value."""
        from kenforma.drawing.annotation._symbols import UNIT_BASIS_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05, unit_basis=True))
        assert ('text', f' {UNIT_BASIS_SYMBOL["latex"]}') in runs
        assert runs[0] == ('text', '0.050')
        assert runs[-1] == ('text', f' {UNIT_BASIS_SYMBOL["latex"]}')

    def test_zone_runs_omit_unit_basis_when_plain(self):
        from kenforma.drawing.annotation._symbols import UNIT_BASIS_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05))
        assert ('text', f' {UNIT_BASIS_SYMBOL["latex"]}') not in runs

    def test_zone_runs_place_ub_after_derived(self):
        from kenforma.drawing.annotation._symbols import UNIT_BASIS_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import (
            DERIVED_MACRO, DIAMETER_MACRO, TANGENT_PLANE_MACRO,
        )

        runs = _zone_runs(ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            tangent_plane=True, derived=True, unit_basis=True))
        macros = [value for kind, value in runs if kind == 'sym']
        assert macros[0] == DIAMETER_MACRO
        assert macros[-2] == TANGENT_PLANE_MACRO
        assert macros[-1] == DERIVED_MACRO
        assert runs[-1] == ('text', f' {UNIT_BASIS_SYMBOL["latex"]}')

    def test_zone_runs_emit_average_furniture(self):
        """Released TikZ sheet letters AVG after the zone value."""
        from kenforma.drawing.annotation._symbols import AVERAGE_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05, average=True))
        assert ('text', f' {AVERAGE_SYMBOL["latex"]}') in runs
        assert runs[0] == ('text', '0.050')
        assert runs[-1] == ('text', f' {AVERAGE_SYMBOL["latex"]}')

    def test_zone_runs_omit_average_when_plain(self):
        from kenforma.drawing.annotation._symbols import AVERAGE_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05))
        assert ('text', f' {AVERAGE_SYMBOL["latex"]}') not in runs

    def test_zone_runs_place_avg_after_unit_basis(self):
        from kenforma.drawing.annotation._symbols import (
            AVERAGE_SYMBOL, UNIT_BASIS_SYMBOL,
        )
        from kenforma.drawing.annotation.gdt import _zone_runs
        from kenforma.drawing.backend._tikz_symbols import (
            DERIVED_MACRO, DIAMETER_MACRO, TANGENT_PLANE_MACRO,
        )

        runs = _zone_runs(ToleranceZone(
            0.1, diametral=True, modifier=Modifier.MMC,
            tangent_plane=True, derived=True, unit_basis=True,
            average=True))
        macros = [value for kind, value in runs if kind == 'sym']
        assert macros[0] == DIAMETER_MACRO
        assert macros[-2] == TANGENT_PLANE_MACRO
        assert macros[-1] == DERIVED_MACRO
        assert runs[-2] == ('text', f' {UNIT_BASIS_SYMBOL["latex"]}')
        assert runs[-1] == ('text', f' {AVERAGE_SYMBOL["latex"]}')

    def test_zone_runs_emit_reference_furniture(self):
        """Released TikZ sheet wraps the zone cell in parentheses."""
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05, reference=True))
        assert runs[0] == ('text', '(')
        assert runs[-1] == ('text', ')')
        assert runs[1] == ('text', '0.050')

    def test_zone_runs_omit_reference_when_plain(self):
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05))
        assert ('text', '(') not in runs
        assert ('text', ')') not in runs

    def test_zone_runs_wrap_average_inside_reference(self):
        from kenforma.drawing.annotation._symbols import AVERAGE_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05, average=True, reference=True))
        assert runs[0] == ('text', '(')
        assert runs[-1] == ('text', ')')
        assert runs[-2] == ('text', f' {AVERAGE_SYMBOL["latex"]}')
        assert runs.count(('text', '(')) == 1
        assert runs.count(('text', ')')) == 1

    def test_zone_runs_emit_basic_furniture(self):
        """Released TikZ sheet wraps the zone cell in a TED box."""
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05, basic=True))
        assert runs[0] == ('text', '[')
        assert runs[-1] == ('text', ']')
        assert runs[1] == ('text', '0.050')

    def test_zone_runs_omit_basic_when_plain(self):
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05))
        assert ('text', '[') not in runs
        assert ('text', ']') not in runs

    def test_zone_runs_wrap_average_inside_basic(self):
        from kenforma.drawing.annotation._symbols import AVERAGE_SYMBOL
        from kenforma.drawing.annotation.gdt import _zone_runs

        runs = _zone_runs(ToleranceZone(0.05, average=True, basic=True))
        assert runs[0] == ('text', '[')
        assert runs[-1] == ('text', ']')
        assert runs[-2] == ('text', f' {AVERAGE_SYMBOL["latex"]}')
        assert runs.count(('text', '[')) == 1
        assert runs.count(('text', ']')) == 1

    def test_unit_basis_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, unit_basis=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 UB|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(UB)|A|'

    def test_the_unit_basis_note_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        unit_basis = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, unit_basis=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert unit_basis.rows[0][0].text == '0.050(UB)'
        assert plain.rows[0][0].text == '0.050'
        assert unit_basis.width > plain.width

    def test_unit_basis_composes_with_derived_and_widens_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        derived = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, derived=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, derived=True, unit_basis=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert derived.rows[0][0].text == '0.050(D)'
        assert both.rows[0][0].text == '0.050(D)(UB)'
        assert both.width > derived.width

    def test_average_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, average=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 AVG|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(AVG)|A|'

    def test_the_average_note_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        average = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, average=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert average.rows[0][0].text == '0.050(AVG)'
        assert plain.rows[0][0].text == '0.050'
        assert average.width > plain.width

    def test_average_composes_with_unit_basis_and_widens_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        unit_basis = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, unit_basis=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, unit_basis=True, average=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert unit_basis.rows[0][0].text == '0.050(UB)'
        assert both.rows[0][0].text == '0.050(UB)(AVG)'
        assert both.width > unit_basis.width

    def test_mmc_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, mmc=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 Ⓜ|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(M)|A|'

    def test_lmc_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, lmc=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|0.050 Ⓛ|A|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050(L)|A|'

    def test_the_mmc_note_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        mmc = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, mmc=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert mmc.rows[0][0].text == '0.050(M)'
        assert plain.rows[0][0].text == '0.050'
        assert mmc.width > plain.width

    def test_mmc_composes_with_average_and_widens_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        average = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, average=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, average=True, mmc=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert average.rows[0][0].text == '0.050(AVG)'
        assert both.rows[0][0].text == '0.050(AVG)(M)'
        assert both.width > average.width

    def test_diametral_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.STRAIGHTNESS,
            zone=ToleranceZone(0.1, diametral=True),
        )
        assert f.as_text() == '|⏤|⌀0.100|'
        assert f.as_text(ascii_only=True) == '|STR|D0.100|'

    def test_the_diametral_prefix_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.STRAIGHTNESS,
                zone=ToleranceZone(0.1),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        diametral = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.STRAIGHTNESS,
                zone=ToleranceZone(0.1, diametral=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert diametral.rows[0][0].text == 'D0.100'
        assert plain.rows[0][0].text == '0.100'
        assert diametral.width > plain.width

    def test_diametral_does_not_double_letter(self):
        z = ToleranceZone(0.1, diametral=True)
        assert z.diametral is True
        assert z.as_text() == '⌀0.100'
        assert z.as_text(ascii_only=True) == 'D0.100'
        assert z.as_text().count('⌀') == 1
        assert z.as_text(ascii_only=True).count('D') == 1

    def test_datum_mmc_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05),
            datums=(DatumReference('A'), DatumReference('B', mmc=True)),
        )
        assert f.as_text() == '|⊥|0.050|A|BⓂ|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050|A|B(M)|'

    def test_datum_lmc_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05),
            datums=(DatumReference('A', lmc=True),),
        )
        assert f.as_text() == '|⊥|0.050|AⓁ|'
        assert f.as_text(ascii_only=True) == '|PERP|0.050|A(L)|'

    def test_the_datum_mmc_note_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.PERPENDICULARITY,
                zone=ToleranceZone(0.05),
                datums=(DatumReference('B'),),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        mmc = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.PERPENDICULARITY,
                zone=ToleranceZone(0.05),
                datums=(DatumReference('B', mmc=True),),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert mmc.rows[0][-1].text == 'B(M)'
        assert plain.rows[0][-1].text == 'B'
        assert mmc.width > plain.width

    def test_datum_mmc_does_not_double_letter_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.POSITION,
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(
                DatumReference('A'),
                DatumReference('B', Modifier.MMC, mmc=True),
                DatumReference('C'),
            ),
        )
        assert f.as_text() == '|⌖|⌀0.100 Ⓜ|A|BⓂ|C|'
        assert f.as_text(ascii_only=True) == '|POS|D0.100(M)|A|B(M)|C|'
        assert f.as_text().count('Ⓜ') == 2

    def test_reference_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, reference=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|(0.050)|A|'
        assert f.as_text(ascii_only=True) == '|PERP|(0.050)|A|'

    def test_the_parentheses_widen_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        parenthed = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, reference=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert parenthed.rows[0][0].text == '(0.050)'
        assert plain.rows[0][0].text == '0.050'
        assert parenthed.width > plain.width

    def test_the_parentheses_compose_with_the_triangle_and_widen_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        triangle = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True, reference=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert triangle.rows[0][0].text == '0.050(>)'
        assert both.rows[0][0].text == '(0.050(>))'
        assert both.width > triangle.width

    def test_basic_lands_in_the_fcf_cell(self):
        f = FeatureControlFrame(
            characteristic=Characteristic.PERPENDICULARITY,
            zone=ToleranceZone(0.05, basic=True),
            datums=(DatumReference('A'),),
        )
        assert f.as_text() == '|⊥|[0.050]|A|'
        assert f.as_text(ascii_only=True) == '|PERP|[0.050]|A|'

    def test_the_ted_box_widens_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        boxed = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, basic=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert boxed.rows[0][0].text == '[0.050]'
        assert plain.rows[0][0].text == '0.050'
        assert boxed.width > plain.width

    def test_the_ted_box_composes_with_the_triangle_and_widens_further(self):
        from kenforma.drawing.annotation.gdt import compute_frame_geometry

        triangle = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        both = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05, translation=True, basic=True),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert triangle.rows[0][0].text == '0.050(>)'
        assert both.rows[0][0].text == '[0.050(>)]'
        assert both.width > triangle.width

    @pytest.mark.parametrize('characteristic', list(Characteristic))
    def test_every_characteristic_renders_both_ways(self, characteristic):
        datums = () if characteristic in FORM_CHARACTERISTICS \
            else (DatumReference('A'),)
        f = FeatureControlFrame(characteristic=characteristic,
                                zone=ToleranceZone(0.1), datums=datums)
        assert f.as_text().startswith(
            '|' + CHARACTERISTIC_GLYPHS[characteristic])
        assert f.as_text(ascii_only=True).startswith(
            '|' + characteristic.value)

    @pytest.mark.parametrize('characteristic', list(Characteristic))
    def test_ascii_form_is_pure_ascii(self, characteristic):
        # The point of the fallback: it must survive a renderer with no
        # Unicode coverage at all.
        datums = () if characteristic in FORM_CHARACTERISTICS \
            else (DatumReference('A', Modifier.LMC),)
        f = FeatureControlFrame(
            characteristic=characteristic,
            zone=ToleranceZone(0.1, modifier=Modifier.MMC), datums=datums)
        f.as_text(ascii_only=True).encode('ascii')     # raises if not

    def test_cell_count_matches_the_frame(self):
        f = _position(datums=(DatumReference('A'), DatumReference('B')))
        # characteristic + zone + 2 datums, so 4 cells → 5 pipes.
        assert f.as_text().count('|') == 5

    def test_str_is_the_unicode_form(self):
        f = _position()
        assert str(f) == f.as_text()


# ── The Annotation contract ───────────────────────────────────────────────────

class TestAnnotationContract:

    def test_never_uses_a_default_tolerance(self):
        # Drawing.export audits every annotation before dispatching; a
        # frame always carries its own zone.
        assert _position().uses_default_tolerance() is False

    def test_render_of_an_unanchored_frame_raises_rather_than_returning(self):
        # Until D5.3 this raised NotImplementedError, because nothing
        # could draw a frame at all. The renderer now exists, so the
        # guarantee moves rather than disappearing: a frame with
        # neither an applies_to nor a pos has nowhere to go, and
        # raising is still what keeps it out of the "drawn" column.
        # AnchorUnresolved is skippable exactly as NotImplementedError
        # was, so the end-to-end behaviour below is unchanged.
        from kenforma.drawing.backend._backend_base import AnchorUnresolved

        with pytest.raises(AnchorUnresolved, match='applies_to'):
            _position().render(None, None)

    def test_an_unanchorable_frame_is_recorded_as_a_skip(self, tmp_path):
        # The PR #29 semantics, end to end: a frame that cannot be
        # placed costs that annotation and says so, rather than losing
        # it silently. Before D5.3 no frame could be drawn at all and
        # this asserted on the not-implemented reason; the sheet-level
        # contract it exists to protect is identical.
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        d = Drawing(sheet=Sheet.B())
        d.annotations.append(_position())
        backend = get_backend('svg')
        out = tmp_path / 'x.svg'
        backend.render(d, out)

        assert out.is_file()
        assert len(backend.skipped) == 1
        assert backend.skipped[0].annotation_type == 'FeatureControlFrame'
        assert 'applies_to' in backend.skipped[0].reason
        assert '<!-- skipped FeatureControlFrame' in out.read_text(encoding='utf-8')

    def test_a_frame_with_a_bare_pos_needs_no_anchor(self, tmp_path):
        # The other half of the rule above: a frame the author placed
        # explicitly is drawable on its own. This is what stops the
        # anchor check from rejecting a legitimate floating frame.
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.drawing.annotation.gdt import FeatureControlFrame

        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(100.0, 100.0),
        )
        d = Drawing(sheet=Sheet.B())
        d.annotations.append(frame)
        backend = get_backend('svg')
        out = tmp_path / 'x.svg'
        backend.render(d, out)

        assert backend.skipped == []
        assert 'feature-control-frame' in out.read_text(encoding='utf-8')


# ── CompositeFrame ────────────────────────────────────────────────────────────

class TestCompositeFrame:

    def _composite(self, upper_val=0.5, lower_val=0.1,
                   lower_datums=None) -> CompositeFrame:
        return CompositeFrame(
            upper=_position(zone=ToleranceZone(upper_val, diametral=True),
                            datums=(DatumReference('A'), DatumReference('B'),
                                    DatumReference('C'))),
            lower=_position(zone=ToleranceZone(lower_val, diametral=True),
                            datums=lower_datums
                            if lower_datums is not None
                            else (DatumReference('A'),)),
        )

    def test_shares_the_characteristic(self):
        assert self._composite().characteristic is Characteristic.POSITION

    def test_mismatched_characteristics_rejected(self):
        with pytest.raises(ValueError, match='one characteristic'):
            CompositeFrame(
                upper=_position(),
                lower=FeatureControlFrame(
                    characteristic=Characteristic.PERPENDICULARITY,
                    zone=ToleranceZone(0.05),
                    datums=(DatumReference('A'),)),
            )

    def test_lower_must_not_be_looser_than_upper(self):
        """The lower segment is the tighter, feature-relating control."""
        with pytest.raises(ValueError, match='tighter'):
            self._composite(upper_val=0.1, lower_val=0.5)

    def test_equal_zones_allowed(self):
        self._composite(upper_val=0.2, lower_val=0.2)

    def test_rejects_a_non_frame(self):
        with pytest.raises(ValueError, match='FeatureControlFrame'):
            CompositeFrame(upper=_position(), lower='tighter')

    def test_anchor_comes_from_the_upper_segment(self):
        sentinel = object()
        c = CompositeFrame(
            upper=_position(applies_to=sentinel),
            lower=_position(zone=ToleranceZone(0.05)),
        )
        assert c.applies_to is sentinel

    def test_text_form_joins_both_segments(self):
        c = self._composite()
        text = c.as_text()
        assert ' // ' in text
        assert text.split(' // ')[0] == c.upper.as_text()
        assert text.split(' // ')[1] == c.lower.as_text()

    def test_ascii_text_form_is_pure_ascii(self):
        self._composite().as_text(ascii_only=True).encode('ascii')

    def test_never_uses_a_default_tolerance(self):
        assert self._composite().uses_default_tolerance() is False

    def test_render_of_an_unanchored_composite_raises(self):
        # Same move as the single frame's: D5.3 replaced "cannot be
        # drawn yet" with "cannot be placed", and both are skippable.
        from kenforma.drawing.backend._backend_base import AnchorUnresolved

        with pytest.raises(AnchorUnresolved, match='applies_to'):
            self._composite().render(None, None)

    def test_pos_comes_from_the_upper_segment(self):
        # One box, one position. The anchoring pass reads frame.pos for
        # every frame kind, so a CompositeFrame has to have one.
        c = self._composite()
        assert c.pos is None
        placed = CompositeFrame(
            upper=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.5, diametral=True),
                datums=(DatumReference('A'),),
                pos=(120.0, 90.0),
            ),
            lower=FeatureControlFrame(
                characteristic=Characteristic.POSITION,
                zone=ToleranceZone(0.1, diametral=True),
                datums=(DatumReference('A'),),
            ),
        )
        assert placed.pos == (120.0, 90.0)

    def test_of_is_the_sheet_consume(self):
        """Wave 227 leftover: CompositeFrame.of is the stacked-box consume."""
        assert hasattr(CompositeFrame, 'of')
        assert callable(CompositeFrame.of)


# ── Exported from the annotation package ──────────────────────────────────────

def test_exported_from_annotation_package():
    import kenforma.drawing.annotation as pkg
    for name in ('Characteristic', 'Modifier', 'ToleranceZone',
                 'DatumReference', 'FeatureControlFrame', 'CompositeFrame'):
        assert hasattr(pkg, name), f'{name} not exported'
        assert name in pkg.__all__, f'{name} missing from __all__'


def _boxes_meet(a, b) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


class TestDatumModifierGlyphBoxes:
    def test_circled_m_does_not_overlap_the_datum_letter(self):
        letter, modifier = datum_glyph_boxes(
            DatumReference('B', Modifier.MMC))
        assert modifier is not None
        assert not _boxes_meet(letter, modifier)
        assert letter[2] <= modifier[0]
        assert modifier[0] - letter[2] >= FCF_MODIFIER_GAP_MM - 1e-9

    def test_circled_l_does_not_overlap_the_datum_letter(self):
        letter, modifier = datum_glyph_boxes(
            DatumReference('A', Modifier.LMC))
        assert modifier is not None
        assert not _boxes_meet(letter, modifier)

    def test_a_plain_datum_has_no_modifier_box(self):
        letter, modifier = datum_glyph_boxes(DatumReference('C'))
        assert letter is not None
        assert modifier is None

    def test_svg_emits_the_letter_and_circled_m_as_two_texts(self, tmp_path):
        import re

        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        frame = FeatureControlFrame(
            characteristic=Characteristic.POSITION,
            zone=ToleranceZone(0.1),
            datums=(DatumReference('B', Modifier.MMC),),
            pos=(100.0, 100.0),
        )
        drawing = Drawing(sheet=Sheet.B())
        drawing.annotations.append(frame)
        out = tmp_path / 'fcf.svg'
        get_backend('svg').render(drawing, out)
        svg = out.read_text(encoding='utf-8')
        chunk = svg[svg.index('class="feature-control-frame"'):]

        def sheet_x(content):
            match = re.search(
                r'transform="translate\(([-0-9.]+),[-0-9.]+\)[^"]*"'
                r'[^>]*>\s*<text[^>]*>'
                + re.escape(content)
                + r'</text>',
                chunk,
            )
            assert match, f'{content!r} is not its own <text> in the frame'
            return float(match.group(1))

        letter_x = sheet_x('B')
        modifier_x = sheet_x('Ⓜ')
        advance = _run_piece_width('text', 'B')
        assert abs(modifier_x - letter_x) >= advance + FCF_MODIFIER_GAP_MM - 1e-9

        from kenforma.drawing.annotation._svg_helpers import svg_font_size
        from kenforma.drawing.annotation.gdt import FCF_TEXT_HEIGHT_MM
        from tests.test_drawing_sheet_collisions import _text_advance

        em = float(svg_font_size(FCF_TEXT_HEIGHT_MM))
        letter_w = _text_advance('B', em, None)
        modifier_w = _text_advance('Ⓜ', em, None)
        gap = (modifier_x - modifier_w / 2.0) - (letter_x + letter_w / 2.0)
        # Translate attributes are ``fmt`` to 0.001 mm; the reserved
        # gap is still ``FCF_MODIFIER_GAP_MM``.
        assert gap >= FCF_MODIFIER_GAP_MM - 1e-3
