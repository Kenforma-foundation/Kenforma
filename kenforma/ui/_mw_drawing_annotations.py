"""
kenforma.ui._mw_drawing_annotations
===================================
Drawing / GD&T / PMI annotation placement mixin for :class:`KenformaMainWindow`.

Extracted from :mod:`kenforma.ui.mainwindow` to keep the primary window
module well below the repository file-size ceiling with zero behavioral
change.
"""

from __future__ import annotations


class _DrawingAnnotationsMixin:
    """Drawing and GD&T annotation placement actions for KenformaMainWindow."""

    def _place_datum_from_menu(self) -> None:
        """Drawing ▸ Mark as datum — the selected named face."""
        self._place_datum_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_datum_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).as_datum`` on ``identifier``."""
        from kenforma.ui.datum_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Datums belong on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as datum writes '
                'part.named_face(...).as_datum on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_datum_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_datum_place(self, identifier: str):
        """The Mark-as-datum form. Tests replace this seam."""
        from kenforma.ui.datum_dialog import ask_datum_place
        from kenforma.ui.datum_emit import used_letters
        from kenforma.ui.datum_place import next_datum_letter

        try:
            letter = next_datum_letter(used_letters(self._editor.text()))
        except ValueError:
            letter = 'A'
        return ask_datum_place(self, identifier, letter=letter)

    def _place_tolerance_from_menu(self) -> None:
        """Drawing ▸ Declare tolerance — the selected named face."""
        self._place_tolerance_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tolerance_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).tolerance`` on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.tolerance_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Tolerances belong on a part. Open the part, then declare one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Declare tolerance writes '
                'part.named_face(...).tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tolerance_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tolerance_place(self, identifier: str):
        """The Declare-tolerance form. Tests replace this seam."""
        from kenforma.ui.tolerance_dialog import ask_tolerance_place
        from kenforma.ui.tolerance_place import default_characteristic

        return ask_tolerance_place(
            self, identifier,
            characteristic=default_characteristic(
                self._face_kind_for(identifier)))

    def _place_dimension_from_menu(self) -> None:
        """Drawing ▸ Declare dimension — the selected named face."""
        self._place_dimension_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dimension_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).dimension`` on ``identifier``."""
        from kenforma.ui.dimension_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Dimensions belong on a part. Open the part, then declare one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Declare dimension writes '
                'part.named_face(...).dimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dimension_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dimension_place(self, identifier: str):
        """The Declare-dimension form. Tests replace this seam."""
        from kenforma.ui.dimension_dialog import ask_dimension_place
        from kenforma.ui.dimension_place import (
            SINGLE_FACE_KINDS, default_kind, default_nominal,
            suggest_to_face,
        )

        kind = default_kind(self._face_kind_for(identifier))
        others = self._other_named_faces(identifier)
        to = '' if kind in SINGLE_FACE_KINDS else suggest_to_face(
            identifier, others)
        return ask_dimension_place(
            self, identifier,
            kind=kind,
            nominal=default_nominal(
                kind, radius_mm=self._face_radius_mm_for(identifier)),
            to=to,
        )

    def _place_color_from_menu(self) -> None:
        """Features ▸ Paint this face — the selected named face."""
        self._place_color_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_color_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).set_color`` on ``identifier``."""
        from kenforma.ui.color_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Colours belong on a part. Open the part, then paint one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Paint this face writes '
                'part.named_face(...).set_color on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_color_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_color_place(self, identifier: str):
        """The Paint-this-face form. Tests replace this seam."""
        from kenforma.ui.color_dialog import ask_color_place
        from kenforma.ui.color_place import DEFAULT_HEX

        return ask_color_place(self, identifier, hex=DEFAULT_HEX)

    def _place_present_from_menu(self) -> None:
        """Drawing ▸ Place PMI here — the selected named face."""
        self._place_present_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_present_on_face(self, identifier: str = '') -> None:
        """Chain ``part.named_face(...).present_at`` on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.present_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Presentation belongs on a part. Open the part, then place PMI.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Place PMI here writes '
                'part.named_face(...).present_at on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_present_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_present_place(self, identifier: str):
        """The Place-PMI-here form. Tests replace this seam."""
        from kenforma.ui.present_dialog import ask_present_place
        from kenforma.ui.present_place import default_text_point

        x, y, z = default_text_point(
            getattr(self, '_last_part', None), identifier)
        return ask_present_place(self, identifier, x=x, y=y, z=z)

    def _place_alias_from_menu(self) -> None:
        """Features ▸ Name this face — the selected named face."""
        self._place_alias_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_alias_on_face(self, identifier: str = '') -> None:
        """Write ``part.rename_face`` on ``identifier``."""
        from kenforma.ui.alias_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Aliases belong on a part. Open the part, then name one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Name this face writes '
                'part.rename_face on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_alias_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_alias_place(self, identifier: str):
        """The Name-this-face form. Tests replace this seam."""
        from kenforma.ui.alias_dialog import ask_alias_place
        from kenforma.ui.alias_roles import (
            default_alias, suggest_role_aliases, taken_face_owners,
        )

        existing = self._face_alias_for(identifier)
        taken = taken_face_owners(
            identifier,
            rows=self._named_face_rows(),
            source=self._editor.text(),
        )
        kind = self._face_kind_for(identifier)
        return ask_alias_place(
            self, identifier,
            alias=existing or default_alias(
                identifier, taken=taken, kind=kind),
            suggestions=suggest_role_aliases(
                identifier, taken=taken, kind=kind),
            taken=taken,
            kind=kind,
        )

    def _named_face_rows(self) -> tuple:
        """Named-faces panel rows, or () when the panel is not loaded."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        if model is None or not hasattr(model, 'all_rows'):
            return ()
        return tuple(model.all_rows())

    def _place_nts_from_menu(self) -> None:
        """Drawing ▸ Mark as not to scale — the selected named face."""
        self._place_nts_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_nts_on_face(self, identifier: str = '') -> None:
        """Write ``not_to_scale=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.nts_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Not-to-scale belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as not to scale writes '
                'not_to_scale=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_nts_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_nts_place(self, identifier: str):
        """The Mark-as-not-to-scale form. Tests replace this seam."""
        from kenforma.ui.nts_dialog import ask_nts_place

        return ask_nts_place(self, identifier)

    def _place_sl_from_menu(self) -> None:
        """Drawing ▸ Mark as MAX / MIN — the selected named face."""
        self._place_sl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sl_on_face(self, identifier: str = '') -> None:
        """Write ``maximum=True`` / ``minimum=True`` on the last dimension."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sl_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Single-limit belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as MAX / MIN writes '
                'maximum=True or minimum=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sl_place(self, identifier: str):
        """The Mark-as-MAX/MIN form. Tests replace this seam."""
        from kenforma.ui.sl_dialog import ask_sl_place

        return ask_sl_place(self, identifier)

    def _place_nx_from_menu(self) -> None:
        """Drawing ▸ Mark as nX — the selected named face."""
        self._place_nx_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_nx_on_face(self, identifier: str = '') -> None:
        """Write ``places=N`` on the last dimension on ``identifier``."""
        from kenforma.ui.nx_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Repetitive nX belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as nX writes '
                'places=N on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_nx_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_nx_place(self, identifier: str):
        """The Mark-as-nX form. Tests replace this seam."""
        from kenforma.ui.nx_dialog import ask_nx_place

        return ask_nx_place(self, identifier)

    def _place_st_from_menu(self) -> None:
        """Drawing ▸ Mark as ST — the selected named face."""
        self._place_st_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_st_on_face(self, identifier: str = '') -> None:
        """Write ``statistical=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.st_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Statistical belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as ST writes '
                'statistical=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_st_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_st_place(self, identifier: str):
        """The Mark-as-ST form. Tests replace this seam."""
        from kenforma.ui.st_dialog import ask_st_place

        return ask_st_place(self, identifier)

    def _place_al_from_menu(self) -> None:
        """Drawing ▸ Mark as arc length — the selected named face."""
        self._place_al_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_al_on_face(self, identifier: str = '') -> None:
        """Write ``arc_length=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.al_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Arc length belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as arc length writes '
                'arc_length=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_al_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_al_place(self, identifier: str):
        """The Mark-as-arc-length form. Tests replace this seam."""
        from kenforma.ui.al_dialog import ask_al_place

        return ask_al_place(self, identifier)

    def _place_sph_from_menu(self) -> None:
        """Drawing ▸ Mark as spherical — the selected named face."""
        self._place_sph_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sph_on_face(self, identifier: str = '') -> None:
        """Write ``spherical=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sph_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Spherical belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as spherical writes '
                'spherical=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sph_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sph_place(self, identifier: str):
        """The Mark-as-spherical form. Tests replace this seam."""
        from kenforma.ui.sph_dialog import ask_sph_place

        return ask_sph_place(self, identifier)

    def _place_cr_from_menu(self) -> None:
        """Drawing ▸ Mark as CR — the selected named face."""
        self._place_cr_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cr_on_face(self, identifier: str = '') -> None:
        """Write ``controlled_radius=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.cr_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'CR belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as CR writes '
                'controlled_radius=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cr_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cr_place(self, identifier: str):
        """The Mark-as-CR form. Tests replace this seam."""
        from kenforma.ui.cr_dialog import ask_cr_place

        return ask_cr_place(self, identifier)

    def _place_sq_from_menu(self) -> None:
        """Drawing ▸ Mark as square — the selected named face."""
        self._place_sq_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sq_on_face(self, identifier: str = '') -> None:
        """Write ``square=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sq_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Square belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as square writes '
                'square=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sq_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sq_place(self, identifier: str):
        """The Mark-as-square form. Tests replace this seam."""
        from kenforma.ui.sq_dialog import ask_sq_place

        return ask_sq_place(self, identifier)

    def _place_dp_from_menu(self) -> None:
        """Drawing ▸ Mark as deep — the selected named face."""
        self._place_dp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dp_on_face(self, identifier: str = '') -> None:
        """Write ``depth=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.dp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Deep belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as deep writes '
                'depth=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dp_place(self, identifier: str):
        """The Mark-as-deep form. Tests replace this seam."""
        from kenforma.ui.dp_dialog import ask_dp_place

        return ask_dp_place(self, identifier)

    def _place_cb_from_menu(self) -> None:
        """Drawing ▸ Mark as counterbore — the selected named face."""
        self._place_cb_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cb_on_face(self, identifier: str = '') -> None:
        """Write ``counterbore=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.cb_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Counterbore belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as counterbore writes '
                'counterbore=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cb_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cb_place(self, identifier: str):
        """The Mark-as-counterbore form. Tests replace this seam."""
        from kenforma.ui.cb_dialog import ask_cb_place

        return ask_cb_place(self, identifier)

    def _place_cs_from_menu(self) -> None:
        """Drawing ▸ Mark as countersink — the selected named face."""
        self._place_cs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cs_on_face(self, identifier: str = '') -> None:
        """Write ``countersink=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.cs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Countersink belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as countersink writes '
                'countersink=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cs_place(self, identifier: str):
        """The Mark-as-countersink form. Tests replace this seam."""
        from kenforma.ui.cs_dialog import ask_cs_place

        return ask_cs_place(self, identifier)

    def _place_sf_from_menu(self) -> None:
        """Drawing ▸ Mark as spotface — the selected named face."""
        self._place_sf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sf_on_face(self, identifier: str = '') -> None:
        """Write ``spotface=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.sf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Spotface belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as spotface writes '
                'spotface=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sf_place(self, identifier: str):
        """The Mark-as-spotface form. Tests replace this seam."""
        from kenforma.ui.sf_dialog import ask_sf_place

        return ask_sf_place(self, identifier)

    def _place_tp_from_menu(self) -> None:
        """Drawing ▸ Mark as taper — the selected named face."""
        self._place_tp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tp_on_face(self, identifier: str = '') -> None:
        """Write ``taper=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.tp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Taper belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as taper writes '
                'taper=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tp_place(self, identifier: str):
        """The Mark-as-taper form. Tests replace this seam."""
        from kenforma.ui.tp_dialog import ask_tp_place

        return ask_tp_place(self, identifier)

    def _place_slo_from_menu(self) -> None:
        """Drawing ▸ Mark as slope — the selected named face."""
        self._place_slo_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_slo_on_face(self, identifier: str = '') -> None:
        """Write ``slope=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.slo_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Slope belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as slope writes '
                'slope=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_slo_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_slo_place(self, identifier: str):
        """The Mark-as-slope form. Tests replace this seam."""
        from kenforma.ui.slo_dialog import ask_slo_place

        return ask_slo_place(self, identifier)

    def _place_chf_from_menu(self) -> None:
        """Drawing ▸ Mark as chamfer — the selected named face."""
        self._place_chf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_chf_on_face(self, identifier: str = '') -> None:
        """Write ``chamfer=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.chf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Chamfer belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as chamfer writes '
                'chamfer=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_chf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_chf_place(self, identifier: str):
        """The Mark-as-chamfer form. Tests replace this seam."""
        from kenforma.ui.chf_dialog import ask_chf_place

        return ask_chf_place(self, identifier)

    def _place_thr_from_menu(self) -> None:
        """Drawing ▸ Mark as thru — the selected named face."""
        self._place_thr_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_thr_on_face(self, identifier: str = '') -> None:
        """Write ``thru=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.thr_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Thru belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as thru writes '
                'thru=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_thr_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_thr_place(self, identifier: str):
        """The Mark-as-thru form. Tests replace this seam."""
        from kenforma.ui.thr_dialog import ask_thr_place

        return ask_thr_place(self, identifier)

    def _place_typ_from_menu(self) -> None:
        """Drawing ▸ Mark as TYP — the selected named face."""
        self._place_typ_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_typ_on_face(self, identifier: str = '') -> None:
        """Write ``typical=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.typ_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'TYP belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as TYP writes '
                'typical=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_typ_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_typ_place(self, identifier: str):
        """The Mark-as-TYP form. Tests replace this seam."""
        from kenforma.ui.typ_dialog import ask_typ_place

        return ask_typ_place(self, identifier)

    def _place_eqsp_from_menu(self) -> None:
        """Drawing ▸ Mark as EQ SP — the selected named face."""
        self._place_eqsp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_eqsp_on_face(self, identifier: str = '') -> None:
        """Write ``equally_spaced=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.eqsp_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'EQ SP belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as EQ SP writes '
                'equally_spaced=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_eqsp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_eqsp_place(self, identifier: str):
        """The Mark-as-EQ-SP form. Tests replace this seam."""
        from kenforma.ui.eqsp_dialog import ask_eqsp_place

        return ask_eqsp_place(self, identifier)

    def _place_cf_from_menu(self) -> None:
        """Drawing ▸ Mark as CF — the selected named face."""
        self._place_cf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cf_on_face(self, identifier: str = '') -> None:
        """Write ``continuous_feature=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.cf_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'CF belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as CF writes '
                'continuous_feature=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cf_place(self, identifier: str):
        """The Mark-as-CF form. Tests replace this seam."""
        from kenforma.ui.cf_dialog import ask_cf_place

        return ask_cf_place(self, identifier)

    def _place_btw_from_menu(self) -> None:
        """Drawing ▸ Mark as between — the selected named face."""
        self._place_btw_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_btw_on_face(self, identifier: str = '') -> None:
        """Write ``between=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.btw_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Between belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as between writes '
                'between=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_btw_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_btw_place(self, identifier: str):
        """The Mark-as-between form. Tests replace this seam."""
        from kenforma.ui.btw_dialog import ask_btw_place

        return ask_btw_place(self, identifier)

    def _place_aa_from_menu(self) -> None:
        """Drawing ▸ Mark as all around — the selected named face."""
        self._place_aa_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_aa_on_face(self, identifier: str = '') -> None:
        """Write ``all_around=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.aa_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'All around belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as all around writes '
                'all_around=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_aa_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_aa_place(self, identifier: str):
        """The Mark-as-all-around form. Tests replace this seam."""
        from kenforma.ui.aa_dialog import ask_aa_place

        return ask_aa_place(self, identifier)

    def _place_ao_from_menu(self) -> None:
        """Drawing ▸ Mark as all over — the selected named face."""
        self._place_ao_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ao_on_face(self, identifier: str = '') -> None:
        """Write ``all_over=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.ao_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'All over belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as all over writes '
                'all_over=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ao_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ao_place(self, identifier: str):
        """The Mark-as-all-over form. Tests replace this seam."""
        from kenforma.ui.ao_dialog import ask_ao_place

        return ask_ao_place(self, identifier)

    def _place_le_from_menu(self) -> None:
        """Drawing ▸ Mark as leader-elbow — the selected named face."""
        self._place_le_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_le_on_face(self, identifier: str = '') -> None:
        """Write ``all_around=True`` so the leader-elbow circle paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.le_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Leader-elbow belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as leader-elbow writes '
                'all_around=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_le_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_le_place(self, identifier: str):
        """The Mark-as-leader-elbow form. Tests replace this seam."""
        from kenforma.ui.le_dialog import ask_le_place

        return ask_le_place(self, identifier)

    def _place_dc_from_menu(self) -> None:
        """Drawing ▸ Mark as double-circle — the selected named face."""
        self._place_dc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dc_on_face(self, identifier: str = '') -> None:
        """Write ``all_over=True`` so the all-over double circle paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.dc_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Double-circle belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as double-circle writes '
                'all_over=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dc_place(self, identifier: str):
        """The Mark-as-double-circle form. Tests replace this seam."""
        from kenforma.ui.dc_dialog import ask_dc_place

        return ask_dc_place(self, identifier)

    def _place_cfh_from_menu(self) -> None:
        """Drawing ▸ Mark as CF hexagon — the selected named face."""
        self._place_cfh_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cfh_on_face(self, identifier: str = '') -> None:
        """Write ``continuous_feature=True`` so the CF hexagon paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.cfh_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'CF hexagon belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as CF hexagon writes '
                'continuous_feature=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cfh_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cfh_place(self, identifier: str):
        """The Mark-as-CF-hexagon form. Tests replace this seam."""
        from kenforma.ui.cfh_dialog import ask_cfh_place

        return ask_cfh_place(self, identifier)

    def _place_btwe_from_menu(self) -> None:
        """Drawing ▸ Mark as between A/B — the selected named face."""
        self._place_btwe_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_btwe_on_face(self, identifier: str = '') -> None:
        """Write ``between_from`` / ``between_to`` so ↔ A/B paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.btwe_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Between A/B belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as between A/B writes '
                'between_from / between_to on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_btwe_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_btwe_place(self, identifier: str):
        """The Mark-as-between-A/B form. Tests replace this seam."""
        from kenforma.ui.btwe_dialog import ask_btwe_place

        return ask_btwe_place(self, identifier)

    def _place_dtt_from_menu(self) -> None:
        """Drawing ▸ Mark as datum target — the selected named face."""
        self._place_dtt_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dtt_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).datum_target`` on ``identifier``."""
        from kenforma.ui.dtt_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Datum targets belong on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as datum target writes '
                'part.named_face(...).datum_target on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dtt_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dtt_place(self, identifier: str):
        """The Mark-as-datum-target form. Tests replace this seam."""
        from kenforma.ui.dtt_dialog import ask_dtt_place
        from kenforma.ui.dtt_emit import used_indexes
        from kenforma.ui.dtt_place import next_target_index

        index = next_target_index(used_indexes(self._editor.text(), identifier))
        return ask_dtt_place(self, identifier, index=index)

    def _place_cfc_from_menu(self) -> None:
        """Drawing ▸ Mark as composite FCF — the selected named face."""
        self._place_cfc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cfc_on_face(self, identifier: str = '') -> None:
        """Write ``composite=`` so the stacked FCF paints."""
        from kenforma.ui.cfc_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Composite FCF belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as composite FCF writes '
                'composite= on the last tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cfc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cfc_place(self, identifier: str):
        """The Mark-as-composite-FCF form. Tests replace this seam."""
        from kenforma.ui.cfc_dialog import ask_cfc_place
        from kenforma.ui.cfc_emit import default_lower_zone, last_tolerance_hint

        hint = last_tolerance_hint(self._editor.text(), identifier)
        return ask_cfc_place(
            self, identifier,
            zone=default_lower_zone(hint.zone),
            diametral=hint.diametral,
            datums=hint.datums[:1],
            upper=hint.zone,
        )

    def _place_mdt_from_menu(self) -> None:
        """Drawing ▸ Mark as movable datum target — the selected named face."""
        self._place_mdt_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_mdt_on_face(self, identifier: str = '') -> None:
        """Write ``datum_target(..., movable=True)`` on ``identifier``."""
        from kenforma.ui.mdt_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Movable datum targets belong on a part. Open the part, '
                'then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as movable datum '
                'target writes part.named_face(...).datum_target(..., '
                'movable=True) on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_mdt_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_mdt_place(self, identifier: str):
        """The Mark-as-movable-datum-target form. Tests replace this seam."""
        from kenforma.ui.dtt_emit import used_indexes
        from kenforma.ui.dtt_place import next_target_index
        from kenforma.ui.mdt_dialog import ask_mdt_place

        index = next_target_index(used_indexes(self._editor.text(), identifier))
        return ask_mdt_place(self, identifier, index=index)

    def _place_env_from_menu(self) -> None:
        """Drawing ▸ Mark as envelope — the selected named face."""
        self._place_env_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_env_on_face(self, identifier: str = '') -> None:
        """Write ``envelope=True`` on the last feature-of-size dimension."""
        from kenforma.ui.env_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Envelope belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as envelope writes '
                'envelope=True on the last feature-of-size dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_env_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_env_place(self, identifier: str):
        """The Mark-as-envelope form. Tests replace this seam."""
        from kenforma.ui.env_dialog import ask_env_place

        return ask_env_place(self, identifier)

    def _place_fs_from_menu(self) -> None:
        """Drawing ▸ Mark as free state — the selected named face."""
        self._place_fs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fs_on_face(self, identifier: str = '') -> None:
        """Write ``free_state=True`` on the last size or angle."""
        from kenforma.ui.fs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Free state belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as free state writes '
                'free_state=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fs_place(self, identifier: str):
        """The Mark-as-free-state form. Tests replace this seam."""
        from kenforma.ui.fs_dialog import ask_fs_place

        return ask_fs_place(self, identifier)

    def _place_prj_from_menu(self) -> None:
        """Drawing ▸ Mark as projected — the selected named face."""
        self._place_prj_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_prj_on_face(self, identifier: str = '') -> None:
        """Write ``projected=True`` on the last size or angle."""
        from kenforma.ui.prj_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Projected belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as projected writes '
                'projected=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_prj_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_prj_place(self, identifier: str):
        """The Mark-as-projected form. Tests replace this seam."""
        from kenforma.ui.prj_dialog import ask_prj_place

        return ask_prj_place(self, identifier)

    def _place_ind_from_menu(self) -> None:
        """Drawing ▸ Mark as independency — the selected named face."""
        self._place_ind_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ind_on_face(self, identifier: str = '') -> None:
        """Write ``independency=True`` on the last feature-of-size dimension."""
        from kenforma.ui.ind_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Independency belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as independency writes '
                'independency=True on the last feature-of-size dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ind_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ind_place(self, identifier: str):
        """The Mark-as-independency form. Tests replace this seam."""
        from kenforma.ui.ind_dialog import ask_ind_place

        return ask_ind_place(self, identifier)

    def _place_tpl_from_menu(self) -> None:
        """Drawing ▸ Mark as tangent plane — the selected named face."""
        self._place_tpl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tpl_on_face(self, identifier: str = '') -> None:
        """Write ``tangent_plane=True`` on the last size or angle."""
        from kenforma.ui.tpl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Tangent plane belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as tangent plane writes '
                'tangent_plane=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tpl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tpl_place(self, identifier: str):
        """The Mark-as-tangent-plane form. Tests replace this seam."""
        from kenforma.ui.tpl_dialog import ask_tpl_place

        return ask_tpl_place(self, identifier)

    def _place_udp_from_menu(self) -> None:
        """Drawing ▸ Mark as unequally disposed — the selected named face."""
        self._place_udp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_udp_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed=True`` on the last size or angle."""
        from kenforma.ui.udp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Unequally disposed belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as unequally disposed writes '
                'unequally_disposed=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_udp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_udp_place(self, identifier: str):
        """The Mark-as-unequally-disposed form. Tests replace this seam."""
        from kenforma.ui.udp_dialog import ask_udp_place

        return ask_udp_place(self, identifier)

    def _place_trl_from_menu(self) -> None:
        """Drawing ▸ Mark as translation — the selected named face."""
        self._place_trl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_trl_on_face(self, identifier: str = '') -> None:
        """Write ``translation=True`` on the last size or angle."""
        from kenforma.ui.trl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Translation belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as translation writes '
                'translation=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_trl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_trl_place(self, identifier: str):
        """The Mark-as-translation form. Tests replace this seam."""
        from kenforma.ui.trl_dialog import ask_trl_place

        return ask_trl_place(self, identifier)

    def _place_ftl_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF translation — the selected named face."""
        self._place_ftl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ftl_on_face(self, identifier: str = '') -> None:
        """Write ``translation=True`` on the last tolerance."""
        from kenforma.ui.ftl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF translation belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF translation writes '
                'translation=True on the last tolerance '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ftl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ftl_place(self, identifier: str):
        """The Mark-as-FCF-translation form. Tests replace this seam."""
        from kenforma.ui.ftl_dialog import ask_ftl_place

        return ask_ftl_place(self, identifier)

    def _place_fud_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF unequally disposed — the selected named face."""
        self._place_fud_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fud_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed=True`` on the last tolerance."""
        from kenforma.ui.fud_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF unequally disposed belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF unequally '
                'disposed writes unequally_disposed=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fud_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fud_place(self, identifier: str):
        """The Mark-as-FCF-unequally-disposed form. Tests replace this seam."""
        from kenforma.ui.fud_dialog import ask_fud_place

        return ask_fud_place(self, identifier)

    def _place_fudo_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF unequally disposed offset — selected face."""
        self._place_fudo_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fudo_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed_offset=`` on the last tolerance."""
        from kenforma.ui.fudo_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF unequally disposed offset belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF unequally '
                'disposed offset writes unequally_disposed_offset= '
                'on the last tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fudo_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fudo_place(self, identifier: str):
        """The Mark-as-FCF-unequally-disposed-offset form. Tests replace this."""
        from kenforma.ui.fudo_dialog import ask_fudo_place

        return ask_fudo_place(self, identifier)

    def _place_ftp_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF tangent plane — the selected named face."""
        self._place_ftp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ftp_on_face(self, identifier: str = '') -> None:
        """Write ``tangent_plane=True`` on the last tolerance."""
        from kenforma.ui.ftp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF tangent plane belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF tangent '
                'plane writes tangent_plane=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ftp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ftp_place(self, identifier: str):
        """The Mark-as-FCF-tangent-plane form. Tests replace this seam."""
        from kenforma.ui.ftp_dialog import ask_ftp_place

        return ask_ftp_place(self, identifier)

    def _place_fdv_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF derived — the selected named face."""
        self._place_fdv_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fdv_on_face(self, identifier: str = '') -> None:
        """Write ``derived=True`` on the last tolerance."""
        from kenforma.ui.fdv_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF derived belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF derived '
                'writes derived=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fdv_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fdv_place(self, identifier: str):
        """The Mark-as-FCF-derived form. Tests replace this seam."""
        from kenforma.ui.fdv_dialog import ask_fdv_place

        return ask_fdv_place(self, identifier)

    def _place_fub_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF unit-basis — the selected named face."""
        self._place_fub_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fub_on_face(self, identifier: str = '') -> None:
        """Write ``unit_basis=True`` on the last tolerance."""
        from kenforma.ui.fub_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF unit-basis belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF unit-basis '
                'writes unit_basis=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fub_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fub_place(self, identifier: str):
        """The Mark-as-FCF-unit-basis form. Tests replace this seam."""
        from kenforma.ui.fub_dialog import ask_fub_place

        return ask_fub_place(self, identifier)

    def _place_fav_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF average — the selected named face."""
        self._place_fav_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fav_on_face(self, identifier: str = '') -> None:
        """Write ``average=True`` on the last tolerance."""
        from kenforma.ui.fav_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF average belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF average '
                'writes average=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fav_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fav_place(self, identifier: str):
        """The Mark-as-FCF-average form. Tests replace this seam."""
        from kenforma.ui.fav_dialog import ask_fav_place

        return ask_fav_place(self, identifier)

    def _place_frf_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF reference — the selected named face."""
        self._place_frf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_frf_on_face(self, identifier: str = '') -> None:
        """Write ``reference=True`` on the last tolerance."""
        from kenforma.ui.frf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF reference belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF reference '
                'writes reference=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_frf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_frf_place(self, identifier: str):
        """The Mark-as-FCF-reference form. Tests replace this seam."""
        from kenforma.ui.frf_dialog import ask_frf_place

        return ask_frf_place(self, identifier)

    def _place_fba_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF basic — the selected named face."""
        self._place_fba_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fba_on_face(self, identifier: str = '') -> None:
        """Write ``basic=True`` on the last tolerance."""
        from kenforma.ui.fba_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF basic belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF basic '
                'writes basic=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fba_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fba_place(self, identifier: str):
        """The Mark-as-FCF-basic form. Tests replace this seam."""
        from kenforma.ui.fba_dialog import ask_fba_place

        return ask_fba_place(self, identifier)

    def _place_ref_from_menu(self) -> None:
        """Drawing ▸ Mark as reference — the selected named face."""
        self._place_ref_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ref_on_face(self, identifier: str = '') -> None:
        """Write ``reference=True`` on the last dimension."""
        from kenforma.ui.ref_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Reference belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as reference writes '
                'reference=True on the last dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ref_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ref_place(self, identifier: str):
        """The Mark-as-reference form. Tests replace this seam."""
        from kenforma.ui.ref_dialog import ask_ref_place

        return ask_ref_place(self, identifier)

    def _place_bas_from_menu(self) -> None:
        """Drawing ▸ Mark as basic — the selected named face."""
        self._place_bas_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_bas_on_face(self, identifier: str = '') -> None:
        """Write ``basic=True`` on the last size or location dimension."""
        from kenforma.ui.bas_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Basic belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as basic writes '
                'basic=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_bas_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_bas_place(self, identifier: str):
        """The Mark-as-basic form. Tests replace this seam."""
        from kenforma.ui.bas_dialog import ask_bas_place

        return ask_bas_place(self, identifier)

    def _place_drv_from_menu(self) -> None:
        """Drawing ▸ Mark as derived — the selected named face."""
        self._place_drv_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_drv_on_face(self, identifier: str = '') -> None:
        """Write ``derived=True`` on the last size or location dimension."""
        from kenforma.ui.drv_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Derived belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as derived writes '
                'derived=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_drv_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_drv_place(self, identifier: str):
        """The Mark-as-derived form. Tests replace this seam."""
        from kenforma.ui.drv_dialog import ask_drv_place

        return ask_drv_place(self, identifier)

    def _place_ub_from_menu(self) -> None:
        """Drawing ▸ Mark as unit-basis — the selected named face."""
        self._place_ub_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ub_on_face(self, identifier: str = '') -> None:
        """Write ``unit_basis=True`` on the last size or location dimension."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.ub_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Unit-basis belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as unit-basis writes '
                'unit_basis=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ub_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ub_place(self, identifier: str):
        """The Mark-as-unit-basis form. Tests replace this seam."""
        from kenforma.ui.ub_dialog import ask_ub_place

        return ask_ub_place(self, identifier)

    def _place_avg_from_menu(self) -> None:
        """Drawing ▸ Mark as average — the selected named face."""
        self._place_avg_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_avg_on_face(self, identifier: str = '') -> None:
        """Write ``average=True`` on the last size or location dimension."""
        from kenforma.ui.avg_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Average belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as average writes '
                'average=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_avg_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_avg_place(self, identifier: str):
        """The Mark-as-average form. Tests replace this seam."""
        from kenforma.ui.avg_dialog import ask_avg_place

        return ask_avg_place(self, identifier)

    def _place_mmc_from_menu(self) -> None:
        """Drawing ▸ Mark as MMC / LMC — the selected named face."""
        self._place_mmc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_mmc_on_face(self, identifier: str = '') -> None:
        """Write ``modifier=Modifier.MMC`` / ``LMC`` on the last FCF zone."""
        from kenforma.ui.mmc_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'MMC / LMC belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as MMC / LMC writes '
                'modifier=Modifier.MMC or modifier=Modifier.LMC on the '
                'last FCF zone on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_mmc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_mmc_place(self, identifier: str):
        """The Mark-as-MMC/LMC form. Tests replace this seam."""
        from kenforma.ui.mmc_dialog import ask_mmc_place

        return ask_mmc_place(self, identifier)

    def _place_dia_from_menu(self) -> None:
        """Drawing ▸ Mark as diametral — the selected named face."""
        self._place_dia_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dia_on_face(self, identifier: str = '') -> None:
        """Write ``diametral=True`` on the last FCF zone."""
        from kenforma.ui.dia_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Diametral belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as diametral writes '
                'diametral=True on the last FCF zone on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dia_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dia_place(self, identifier: str):
        """The Mark-as-diametral form. Tests replace this seam."""
        from kenforma.ui.dia_dialog import ask_dia_place

        return ask_dia_place(self, identifier)

    def _place_dmmc_from_menu(self) -> None:
        """Drawing ▸ Mark as datum MMC / LMC — the selected named face."""
        self._place_dmmc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dmmc_on_face(self, identifier: str = '') -> None:
        """Write DatumReference.modifier MMC / LMC on the last FCF datum."""
        from kenforma.ui.dmmc_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Datum MMC / LMC belongs on a part. Open the part, '
                'then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as datum MMC / LMC '
                'writes DatumReference.modifier MMC / LMC on the last '
                'FCF datum on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dmmc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dmmc_place(self, identifier: str):
        """The Mark-as-datum-MMC/LMC form. Tests replace this seam."""
        from kenforma.ui.dmmc_dialog import ask_dmmc_place

        return ask_dmmc_place(self, identifier)

    def _place_aro_from_menu(self) -> None:
        """Drawing ▸ Mark as arrows outside — the selected named face."""
        self._place_aro_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_aro_on_face(self, identifier: str = '') -> None:
        """Write ``arrows_outside=True`` on the last DeclaredDimension."""
        from kenforma.ui.aro_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Arrows outside belongs on a part. Open the part, '
                'then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as arrows outside '
                'writes arrows_outside=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_aro_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_aro_place(self, identifier: str):
        """The Mark-as-arrows-outside form. Tests replace this seam."""
        from kenforma.ui.aro_dialog import ask_aro_place

        return ask_aro_place(self, identifier)

    def _place_lim_from_menu(self) -> None:
        """Drawing ▸ Mark as limit — the selected named face."""
        self._place_lim_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_lim_on_face(self, identifier: str = '') -> None:
        """Write ``limit=True`` on the last DeclaredDimension."""
        from kenforma.ui.lim_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Limit belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as limit writes '
                'limit=True on the last DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_lim_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_lim_place(self, identifier: str):
        """The Mark-as-limit form. Tests replace this seam."""
        from kenforma.ui.lim_dialog import ask_lim_place

        return ask_lim_place(self, identifier)

    def _place_udo_from_menu(self) -> None:
        """Drawing ▸ Mark as unequally disposed offset — selected face."""
        self._place_udo_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_udo_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed_offset=`` on the last size or angle."""
        from kenforma.ui.udo_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Unequally disposed offset belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as unequally '
                'disposed offset writes unequally_disposed_offset= '
                'on the last size or angle on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_udo_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_udo_place(self, identifier: str):
        """The Mark-as-unequally-disposed-offset form. Tests replace this."""
        from kenforma.ui.udo_dialog import ask_udo_place

        return ask_udo_place(self, identifier)

    def _place_pm_from_menu(self) -> None:
        """Drawing ▸ Mark as plus-minus — the selected named face."""
        self._place_pm_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_pm_on_face(self, identifier: str = '') -> None:
        """Write ``plus_minus=`` on the last DeclaredDimension."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.pm_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Plus-minus belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as plus-minus '
                'writes plus_minus= on the last DeclaredDimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_pm_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_pm_place(self, identifier: str):
        """The Mark-as-plus-minus form. Tests replace this seam."""
        from kenforma.ui.pm_dialog import ask_pm_place

        return ask_pm_place(self, identifier)

    def _place_apm_from_menu(self) -> None:
        """Drawing ▸ Mark as asymmetric plus/minus — the selected named face."""
        self._place_apm_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_apm_on_face(self, identifier: str = '') -> None:
        """Write ``plus=`` / ``minus=`` on the last DeclaredDimension."""
        from kenforma.ui.apm_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Asymmetric plus/minus belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as asymmetric '
                'plus/minus writes plus= / minus= on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_apm_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_apm_place(self, identifier: str):
        """The Mark-as-asymmetric-plus/minus form. Tests replace this."""
        from kenforma.ui.apm_dialog import ask_apm_place

        return ask_apm_place(self, identifier)

    def _place_dsz_from_menu(self) -> None:
        """Drawing ▸ Mark as diametral size — the selected named face."""
        self._place_dsz_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dsz_on_face(self, identifier: str = '') -> None:
        """Write ``diametral=True`` on the last DeclaredDimension."""
        from kenforma.ui.dsz_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Diametral size belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as diametral '
                'size writes diametral=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dsz_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dsz_place(self, identifier: str):
        """The Mark-as-diametral-size form. Tests replace this seam."""
        from kenforma.ui.dsz_dialog import ask_dsz_place

        return ask_dsz_place(self, identifier)

    def _place_msz_from_menu(self) -> None:
        """Drawing ▸ Mark as MMC / LMC size — the selected named face."""
        self._place_msz_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_msz_on_face(self, identifier: str = '') -> None:
        """Write ``mmc=True`` / ``lmc=True`` on the last DeclaredDimension."""
        from kenforma.ui.msz_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'MMC / LMC size belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as MMC / LMC '
                'size writes mmc=True or lmc=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_msz_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_msz_place(self, identifier: str):
        """The Mark-as-MMC/LMC-size form. Tests replace this seam."""
        from kenforma.ui.msz_dialog import ask_msz_place

        return ask_msz_place(self, identifier)

    def _place_sth_from_menu(self) -> None:
        """Drawing ▸ Mark as ST hexagon — the selected named face."""
        self._place_sth_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sth_on_face(self, identifier: str = '') -> None:
        """Write ``statistical=True`` so the ST hexagon paints."""
        from kenforma.ui.sth_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'ST hexagon belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as ST '
                'hexagon writes statistical=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sth_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sth_place(self, identifier: str):
        """The Mark-as-ST-hexagon form. Tests replace this seam."""
        from kenforma.ui.sth_dialog import ask_sth_place

        return ask_sth_place(self, identifier)

    def _place_ori_from_menu(self) -> None:
        """Drawing ▸ Mark as origin circle — the selected named face."""
        self._place_ori_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ori_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to ORIGIN so the origin circle paints."""
        from kenforma.ui.ori_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Origin circle belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as origin '
                'circle writes DimensionKind.ORIGIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ori_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ori_place(self, identifier: str):
        """The Mark-as-origin-circle form. Tests replace this seam."""
        from kenforma.ui.ori_dialog import ask_ori_place

        return ask_ori_place(self, identifier)

    def _place_chn_from_menu(self) -> None:
        """Drawing ▸ Mark as chain form — the selected named face."""
        self._place_chn_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_chn_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to CHAIN so the chain form paints."""
        from kenforma.ui.chn_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Chain form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as chain '
                'form writes DimensionKind.CHAIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_chn_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_chn_place(self, identifier: str):
        """The Mark-as-chain-form form. Tests replace this seam."""
        from kenforma.ui.chn_dialog import ask_chn_place

        return ask_chn_place(self, identifier)

    def _place_bsl_from_menu(self) -> None:
        """Drawing ▸ Mark as baseline form — the selected named face."""
        self._place_bsl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_bsl_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to BASELINE so the baseline form paints."""
        from kenforma.ui.bsl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Baseline form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as baseline '
                'form writes DimensionKind.BASELINE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_bsl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_bsl_place(self, identifier: str):
        """The Mark-as-baseline-form form. Tests replace this seam."""
        from kenforma.ui.bsl_dialog import ask_bsl_place

        return ask_bsl_place(self, identifier)

    def _place_odn_from_menu(self) -> None:
        """Drawing ▸ Mark as ordinate form — the selected named face."""
        self._place_odn_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_odn_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to ORDINATE so the ordinate form paints."""
        from kenforma.ui.odn_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Ordinate form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as ordinate '
                'form writes DimensionKind.ORDINATE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_odn_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_odn_place(self, identifier: str):
        """The Mark-as-ordinate-form form. Tests replace this seam."""
        from kenforma.ui.odn_dialog import ask_odn_place

        return ask_odn_place(self, identifier)

    def _place_tld_from_menu(self) -> None:
        """Drawing ▸ Mark as through-line diameter — the selected named face."""
        self._place_tld_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tld_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETRAL to DIAMETER so the through-line paints."""
        from kenforma.ui.tld_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Through-line diameter belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as through-line '
                'diameter writes DimensionKind.DIAMETER on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tld_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tld_place(self, identifier: str):
        """The Mark-as-through-line-diameter form. Tests replace this seam."""
        from kenforma.ui.tld_dialog import ask_tld_place

        return ask_tld_place(self, identifier)

    def _place_hcs_from_menu(self) -> None:
        """Drawing ▸ Mark as hole callout — the selected named face."""
        self._place_hcs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_hcs_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETRAL to HOLE so the hole-callout stack paints."""
        from kenforma.ui.hcs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Hole callout belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as hole '
                'callout writes DimensionKind.HOLE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_hcs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_hcs_place(self, identifier: str):
        """The Mark-as-hole-callout form. Tests replace this seam."""
        from kenforma.ui.hcs_dialog import ask_hcs_place

        return ask_hcs_place(self, identifier)

    def _place_aar_from_menu(self) -> None:
        """Drawing ▸ Mark as angular arc — the selected named face."""
        self._place_aar_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_aar_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to ANGULAR so the angular arc paints."""
        from kenforma.ui.aar_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Angular arc belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as angular '
                'arc writes DimensionKind.ANGULAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_aar_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_aar_place(self, identifier: str):
        """The Mark-as-angular-arc form. Tests replace this seam."""
        from kenforma.ui.aar_dialog import ask_aar_place

        return ask_aar_place(self, identifier)

    def _place_rad_from_menu(self) -> None:
        """Drawing ▸ Mark as radial — the selected named face."""
        self._place_rad_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_rad_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETRAL to RADIAL so the circular leader letters R."""
        from kenforma.ui.rad_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Radial belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as radial '
                'writes DimensionKind.RADIAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_rad_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_rad_place(self, identifier: str):
        """The Mark-as-radial form. Tests replace this seam."""
        from kenforma.ui.rad_dialog import ask_rad_place

        return ask_rad_place(self, identifier)

    def _place_dlf_from_menu(self) -> None:
        """Drawing ▸ Mark as diametral form — the selected named face."""
        self._place_dlf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dlf_on_face(self, identifier: str = '') -> None:
        """Rewrite the last RADIAL to DIAMETRAL so the circular leader letters the diameter prefix."""
        from kenforma.ui.dlf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Diametral form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as diametral '
                'form writes DimensionKind.DIAMETRAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dlf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dlf_place(self, identifier: str):
        """The Mark-as-diametral-form form. Tests replace this seam."""
        from kenforma.ui.dlf_dialog import ask_dlf_place

        return ask_dlf_place(self, identifier)

    def _place_lnf_from_menu(self) -> None:
        """Drawing ▸ Mark as linear form — the selected named face."""
        self._place_lnf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_lnf_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ORIGIN to LINEAR so the offset span paints."""
        from kenforma.ui.lnf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Linear form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as linear '
                'form writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_lnf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_lnf_place(self, identifier: str):
        """The Mark-as-linear-form form. Tests replace this seam."""
        from kenforma.ui.lnf_dialog import ask_lnf_place

        return ask_lnf_place(self, identifier)

    def _place_ofs_from_menu(self) -> None:
        """Drawing ▸ Mark as offset span — the selected named face."""
        self._place_ofs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ofs_on_face(self, identifier: str = '') -> None:
        """Rewrite the last CHAIN to LINEAR so the offset span paints."""
        from kenforma.ui.ofs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Offset span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as offset '
                'span writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ofs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ofs_place(self, identifier: str):
        """The Mark-as-offset-span form. Tests replace this seam."""
        from kenforma.ui.ofs_dialog import ask_ofs_place

        return ask_ofs_place(self, identifier)

    def _place_dln_from_menu(self) -> None:
        """Drawing ▸ Mark as dimension line — the selected named face."""
        self._place_dln_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dln_on_face(self, identifier: str = '') -> None:
        """Rewrite the last BASELINE to LINEAR so the dimension line paints."""
        from kenforma.ui.dln_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Dimension line belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as dimension '
                'line writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dln_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dln_place(self, identifier: str):
        """The Mark-as-dimension-line form. Tests replace this seam."""
        from kenforma.ui.dln_dialog import ask_dln_place

        return ask_dln_place(self, identifier)

    def _place_ars_from_menu(self) -> None:
        """Drawing ▸ Mark as arrowed span — the selected named face."""
        self._place_ars_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ars_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ORDINATE to LINEAR so the arrowed span paints."""
        from kenforma.ui.ars_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Arrowed span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as arrowed '
                'span writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ars_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ars_place(self, identifier: str):
        """The Mark-as-arrowed-span form. Tests replace this seam."""
        from kenforma.ui.ars_dialog import ask_ars_place

        return ask_ars_place(self, identifier)

    def _place_rml_from_menu(self) -> None:
        """Drawing ▸ Mark as rim leader — the selected named face."""
        self._place_rml_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_rml_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETER to DIAMETRAL so the rim leader paints."""
        from kenforma.ui.rml_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Rim leader belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as rim '
                'leader writes DimensionKind.DIAMETRAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_rml_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_rml_place(self, identifier: str):
        """The Mark-as-rim-leader form. Tests replace this seam."""
        from kenforma.ui.rml_dialog import ask_rml_place

        return ask_rml_place(self, identifier)

    def _place_crl_from_menu(self) -> None:
        """Drawing ▸ Mark as circular leader — the selected named face."""
        self._place_crl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_crl_on_face(self, identifier: str = '') -> None:
        """Rewrite the last HOLE to DIAMETRAL so the circular leader paints."""
        from kenforma.ui.crl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Circular leader belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as circular '
                'leader writes DimensionKind.DIAMETRAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_crl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_crl_place(self, identifier: str):
        """The Mark-as-circular-leader form. Tests replace this seam."""
        from kenforma.ui.crl_dialog import ask_crl_place

        return ask_crl_place(self, identifier)

    def _place_lsp_from_menu(self) -> None:
        """Drawing ▸ Mark as linear span — the selected named face."""
        self._place_lsp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_lsp_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ANGULAR to LINEAR so the linear span paints."""
        from kenforma.ui.lsp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Linear span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as linear '
                'span writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_lsp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_lsp_place(self, identifier: str):
        """The Mark-as-linear-span form. Tests replace this seam."""
        from kenforma.ui.lsp_dialog import ask_lsp_place

        return ask_lsp_place(self, identifier)

    def _place_oah_from_menu(self) -> None:
        """Drawing ▸ Mark as origin arrowhead — the selected named face."""
        self._place_oah_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_oah_on_face(self, identifier: str = '') -> None:
        """Rewrite the last CHAIN to ORIGIN so the origin arrowhead paints."""
        from kenforma.ui.oah_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Origin arrowhead belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as origin '
                'arrowhead writes DimensionKind.ORIGIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_oah_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_oah_place(self, identifier: str):
        """The Mark-as-origin-arrowhead form. Tests replace this seam."""
        from kenforma.ui.oah_dialog import ask_oah_place

        return ask_oah_place(self, identifier)

    def _place_afl_from_menu(self) -> None:
        """Drawing ▸ Mark as adjacent-feature line — the selected named face."""
        self._place_afl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_afl_on_face(self, identifier: str = '') -> None:
        """Rewrite the last BASELINE to CHAIN so #834 paints."""
        from kenforma.ui.afl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Adjacent-feature line belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as adjacent-'
                'feature line writes DimensionKind.CHAIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_afl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_afl_place(self, identifier: str):
        """The Mark-as-adjacent-feature-line form. Tests replace this seam."""
        from kenforma.ui.afl_dialog import ask_afl_place

        return ask_afl_place(self, identifier)

    def _place_sos_from_menu(self) -> None:
        """Drawing ▸ Mark as shared-origin stack — the selected named face."""
        self._place_sos_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sos_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ORDINATE to BASELINE so #830 paints."""
        from kenforma.ui.sos_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Shared-origin stack belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as shared-'
                'origin stack writes DimensionKind.BASELINE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sos_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sos_place(self, identifier: str):
        """The Mark-as-shared-origin-stack form. Tests replace this seam."""
        from kenforma.ui.sos_dialog import ask_sos_place

        return ask_sos_place(self, identifier)

    def _place_ors_from_menu(self) -> None:
        """Drawing ▸ Mark as opposite-rim span — the selected named face."""
        self._place_ors_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ors_on_face(self, identifier: str = '') -> None:
        """Rewrite the last HOLE to DIAMETER so #815 paints."""
        from kenforma.ui.ors_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Opposite-rim span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as opposite-'
                'rim span writes DimensionKind.DIAMETER on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ors_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ors_place(self, identifier: str):
        """The Mark-as-opposite-rim-span form. Tests replace this seam."""
        from kenforma.ui.ors_dialog import ask_ors_place

        return ask_ors_place(self, identifier)

    def _face_alias_for(self, identifier: str) -> str:
        """The Named faces panel's current alias, if it has one."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        if model is None or not identifier:
            return ''
        row = model.row_for_identifier(identifier)
        return (getattr(row, 'alias', '') or '') if row is not None else ''

    def _other_named_faces(self, identifier: str) -> tuple:
        """Every named-face id the panel knows, except ``identifier``."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        if model is None:
            return ()
        return tuple(
            row.identifier for row in model.all_rows()
            if getattr(row, 'identifier', '')
            and row.identifier != identifier)

    def _face_radius_mm_for(self, identifier: str):
        """The Named faces panel's predicted radius, if it has one."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        row = None
        if model is not None and identifier:
            row = model.row_for_identifier(identifier)
        return getattr(row, 'radius_mm', None)

    def _face_kind_for(self, identifier: str) -> str:
        """The Named faces panel's kind for ``identifier``, if it has one."""
        stored = getattr(self, '_selected_face_kind', '') or ''
        if stored:
            return stored
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        row = None
        if model is not None and identifier:
            row = model.row_for_identifier(identifier)
        return getattr(row, 'kind', '') or ''

    def _ask_draft_place(self, identifier: str):
        """The Place-draft form. Tests replace this seam."""
        from kenforma.ui.draft_dialog import ask_draft_place

        return ask_draft_place(
            self, identifier, unit=self._file_angle_unit(),
            taken_names=self._feature_names_in_use())

    def _ask_shell_place(self, identifier: str):
        """Modeless Place-shell. Tests replace this seam."""
        from kenforma.ui.shell_dialog import open_shell_place

        open_shell_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use(),
            on_commit=self._write_shell_placement,
        )
        return None

    def _ask_thicken_place(self, identifier: str):
        """The Place-thicken form. Tests replace this seam."""
        from kenforma.ui.thicken_dialog import ask_thicken_place

        return ask_thicken_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use())
