"""l39_440 review (r1070_): editing an existing helix sweep must not
rewrite a radius / pitch the form could not read (``radius=R``)."""
import pytest

pytest.importorskip('PyQt6')

from kenforma.ui.feature_edit import _apply_sweep_edit, sweep_edit_from_source  # noqa: E402
from kenforma.ui.sweep_dialog import SweepPlaceDialog  # noqa: E402

HDR = ("from kenforma.units import mm\nfrom kenforma.part import Part\n\n"
       "part = Part(name='coil')\nR = 5 * mm\nP = 3 * mm\n")


@pytest.mark.parametrize('radius, pitch', [
    ('R', '15.0 * mm'), ('R', 'P'), ('20.0 * mm', 'P')])
def test_ok_on_an_untouched_edit_keeps_named_helix_args(qapp, radius, pitch):
    helix = (f"Helix = part.helix(radius={radius}, pitch={pitch}, "
             "turns=2, hand='right', name='Helix')\n")
    src = HDR + helix + "part.sweep(profile, path_feature=Helix, name='Coil')\n"
    edit = sweep_edit_from_source(src, 'Coil')
    form = SweepPlaceDialog(None, unit='mm', edit=edit, title='Edit Coil')
    dialog = form._build()
    try:
        out = form.collect()
        res = _apply_sweep_edit(src, out, unit='mm')
        assert helix in res.text
    finally:
        dialog.deleteLater()
