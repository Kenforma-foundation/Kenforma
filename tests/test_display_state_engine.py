"""Tests for runtime Display States engine & glTF material export (Sprint 105 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.part.display_state_engine import DisplayStateEngine, VisualOverride


def test_display_states_switching_overrides_and_json_gltf() -> None:
    eng = DisplayStateEngine('Default')
    eng.create_state('XRay_Inspection', linked_configuration='Inspect_Cfg')
    eng.activate('XRay_Inspection')

    housing_ov = VisualOverride(rgba=(0.2, 0.5, 0.9, 0.35), display_mode='shaded', metallic=0.1, roughness=0.2)
    face_ov = VisualOverride(rgba=(0.95, 0.1, 0.1, 1.0), display_mode='wireframe')
    eng.set_body_override('Housing', housing_ov)
    eng.set_face_override('Housing.top', face_ov)

    # Precedence: face -> body -> default
    assert eng.resolve_appearance('Housing', 'Housing.top') == face_ov
    assert eng.resolve_appearance('Housing', 'Housing.side_0') == housing_ov
    assert eng.resolve_appearance('Housing').transparency == pytest.approx(0.65)
    assert eng.resolve_appearance('UnknownBody') == eng.active_state.default_override

    # Configuration-linked activation
    eng.activate('Default')
    assert eng.active_name == 'Default'
    activated = eng.activate_for_configuration('Inspect_Cfg')
    assert activated is not None and activated.name == 'XRay_Inspection'

    # glTF 2.0 material export
    mats = eng.export_gltf_materials()
    assert len(mats) == 3
    blend_mats = [m for m in mats if m['alphaMode'] == 'BLEND']
    assert len(blend_mats) == 1

    # JSON round-trip
    raw = eng.to_json()
    reloaded = DisplayStateEngine.from_json(raw)
    assert reloaded.active_name == 'XRay_Inspection'
    assert reloaded.resolve_appearance('Housing', 'Housing.top') == face_ov


def test_display_states_validation_and_zero_occ_probe() -> None:
    with pytest.raises(ValueError, match='display_mode'):
        VisualOverride(display_mode='invalid')

    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.part.display_state_engine import DisplayStateEngine\n'
        'e = DisplayStateEngine()\n'
        'assert e.active_name == "Default"\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
