"""
tests/test_named_face_hud.py
============================
Seat 5 bet #5: named-face HUD — hover badge, insert, guided rename.

Pins the chrome contract — badge text, one-key insert, structured
unnamed-face refuse + rename_face — so a silent no-op or a missing
hover name cannot land quietly. Decision 5: only the strings that
promise a behaviour.

No Qt. The window paints what ``named_face_hud`` names.

What is not in this slice
-------------------------
* Auto-naming ML / CADFS (parked).
* A rewrite of ``ui/gl/``.
* DualBrep / Sync clone / sheet-metal ribbons / chat-exec AI.
"""

from kenforma.ui.named_face_hud import (
    GUIDED_RENAME_DONE,
    HUD_HINT,
    INSERT_DONE,
    INSERT_EMPTY,
    INSERT_HINT,
    MATE_UNNAMED_BECAUSE,
    RENAME_FACE_CALL,
    RENAME_FACE_FIX,
    RENAME_HINT,
    SHEET_HOVER,
    SHEET_INSERT,
    SHEET_INSERT_ROW,
    SHEET_SCOPE,
    SHEET_UNNAMED,
    UNNAMED_BADGE,
    UNNAMED_FACE_CODE,
    FaceHud,
    guided_rename_snippet,
    hud_from_pick,
    hud_from_report,
    is_unnamed_refuse,
    pick_is_unnamed,
    unnamed_face_fix,
    unnamed_face_message,
)
from kenforma.ui.picking import FacePick, Refusal, as_face_pick


class TestDecision5Strings:
    """Behaviour promises, not every caption."""

    def test_the_badge_is_the_identifier(self):
        hud = FaceHud(instance_name='plate', identifier='Pad.top', named=True)
        assert hud.badge == 'Pad.top'
        assert hud.insertable == 'Pad.top'
        assert hud.visible

    def test_unnamed_badge_is_not_a_blank(self):
        hud = FaceHud(instance_name='plate', named=False)
        assert hud.badge == UNNAMED_BADGE
        assert hud.insertable == ''
        assert UNNAMED_BADGE != ''

    def test_empty_hud_is_hidden(self):
        assert FaceHud().badge == ''
        assert not FaceHud().visible

    def test_insert_names_the_id(self):
        assert '{identifier}' in INSERT_DONE
        assert INSERT_DONE.format(identifier='Pad.top') == (
            'Inserted face id: Pad.top')
        assert SHEET_INSERT in INSERT_EMPTY
        assert 'named face' in INSERT_EMPTY.lower()

    def test_rename_face_is_the_product_path(self):
        assert 'rename_face' in RENAME_FACE_CALL
        assert RENAME_FACE_CALL in RENAME_FACE_FIX
        assert RENAME_FACE_CALL in RENAME_HINT
        assert 'F5' in RENAME_FACE_FIX
        assert RENAME_FACE_CALL in GUIDED_RENAME_DONE
        assert guided_rename_snippet() == RENAME_FACE_CALL

    def test_unnamed_refuse_has_a_stable_code(self):
        assert UNNAMED_FACE_CODE == 'UNNAMED_FACE'
        assert 'has no name' in unnamed_face_message('plate')
        assert RENAME_FACE_CALL in unnamed_face_fix()
        assert MATE_UNNAMED_BECAUSE in unnamed_face_fix(MATE_UNNAMED_BECAUSE)

    def test_help_promises_hover_insert_and_refuse(self):
        assert 'Hover' in HUD_HINT
        assert SHEET_INSERT in HUD_HINT
        assert 'rename_face' in HUD_HINT
        assert INSERT_HINT.startswith(SHEET_INSERT)

    def test_the_shortcuts_are_viewport_scoped(self):
        assert SHEET_INSERT == 'I'
        assert SHEET_SCOPE == '3D view'
        assert SHEET_INSERT in SHEET_INSERT_ROW
        assert 'badge' in SHEET_HOVER.lower()
        assert 'rename_face' in SHEET_UNNAMED


class TestTheSheetSourceAgrees:
    """Ctrl+? HTML lives in mainwindow; pin it without importing Qt."""

    def test_the_sheet_names_hover_insert_and_refuse(self):
        from kenforma.ui.primary_chrome import always_tier_sheet_html
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        always = always_tier_sheet_html()
        assert SHEET_INSERT_ROW in always
        assert SHEET_SCOPE in always
        rows = dict(shortcut_sheet_rows())
        assert SHEET_INSERT in rows
        assert 'face' in rows[SHEET_INSERT].lower()
        assert SHEET_HOVER not in rows.values()
        assert SHEET_UNNAMED not in rows.values()


class TestHudFromPick:
    def test_a_named_result_is_the_identifier(self):
        class Result:
            instance_name = 'bracket'
            face = 'Pad.top'

        hud = hud_from_pick(Result())
        assert hud.named
        assert hud.badge == 'Pad.top'

    def test_a_face_pick_reads_the_same(self):
        hud = hud_from_pick(FacePick('bracket', 'Pad.top'))
        assert hud.badge == 'Pad.top'

    def test_an_unnamed_hit_is_the_unnamed_badge(self):
        class Result:
            instance_name = 'bracket'
            face = None

        hud = hud_from_pick(Result())
        assert not hud.named
        assert hud.badge == UNNAMED_BADGE
        assert pick_is_unnamed(Result()) is True

    def test_a_miss_is_empty(self):
        class Result:
            instance_name = None
            face = None

        assert hud_from_pick(Result()) == FaceHud()
        assert hud_from_pick(None) == FaceHud()
        assert pick_is_unnamed(Result()) is False


class TestHudFromReport:
    def test_a_report_keeps_the_identifier(self):
        class Report:
            instance_name = 'plate'
            identifier = 'Plate.top'

        assert hud_from_report(Report()).badge == 'Plate.top'


class TestUnnamedRefuseIsStructured:
    def test_as_face_pick_pins_the_code(self):
        got = as_face_pick(FacePick('plate', ''))
        assert isinstance(got, Refusal)
        assert got.error_code == UNNAMED_FACE_CODE
        assert is_unnamed_refuse(got)
        assert RENAME_FACE_CALL in got.fix

    def test_a_dict_unnamed_hit_pins_the_code(self):
        got = as_face_pick({'instance': 'plate', 'face': None})
        assert isinstance(got, Refusal)
        assert got.error_code == UNNAMED_FACE_CODE
        assert is_unnamed_refuse(got)

    def test_a_miss_is_not_unnamed(self):
        got = as_face_pick(None)
        assert isinstance(got, Refusal)
        assert got.error_code != UNNAMED_FACE_CODE
        assert not is_unnamed_refuse(got)
