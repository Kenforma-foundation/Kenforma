"""Cross-Discipline Regression Gate v13 (Sprints 85-88).

Chains Sprints 85-88 pure-Python engineering engines and OCC B-Rep builders
(including Hero Assembly v7 5-solid liquid rocket engine) end-to-end.
"""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET
import pytest

from kenforma.additive.ebm_thermal import EbmProcessSpec, analyze_ebm_thermal
from kenforma.assembly.hexapod_kinematics import (
    HexapodPose,
    HexapodSpec,
    evaluate_hexapod_workspace,
    solve_hexapod_ik,
)
from kenforma.cam.wire_edm_process import WireEdmSpec, plan_wire_edm_process
from kenforma.drawing.gdt_frame_svg import (
    CompositeFeatureControlFrame,
    DatumRef,
    FcfSegment,
    FeatureControlFrame,
    render_composite_fcf_svg,
    render_fcf_svg,
)
from kenforma.export.as9102_fair_export import (
    As9102FairPackage,
    As9102Form1,
    As9102Form2Item,
    As9102Form3Char,
    CertificateOfConformance,
    evaluate_fair_package,
    export_fair_json,
    verify_fair_seal,
)
from kenforma.export.erp_bom_exporter import BOMNode, export_erp_bom_package, rollup_erp_bom
from kenforma.fem.composite_delamination import CompositeDelamSpec, analyze_composite_delamination
from kenforma.mold.compression_molding import CompressionMoldingSpec, analyze_compression_molding
from kenforma.physics.aeroelastic_flutter import AeroelasticWingSpec, analyze_aeroelastic_flutter
from kenforma.physics.rocket_nozzle_cooling import RocketNozzleCoolingSpec, analyze_rocket_nozzle_cooling
from kenforma.plm.lifecycle_lca import BomLcaItem, evaluate_lifecycle_lca
from kenforma.routing.cleanroom_hvac import (
    CleanroomSpec,
    DuctSegment,
    HepaFilterBank,
    PressureDoor,
    evaluate_cleanroom_hvac,
)
from kenforma.toolbox.cam_follower import CamFollowerSpec, analyze_cam_follower
from kenforma.units import meter, mm


def test_gate_v13_propulsion_manufacturing_gdt_and_fair_chain() -> None:
    """Chain nozzle cooling -> EBM thermal -> Wire EDM -> GD&T FCF -> AS9102 FAIR."""
    nozzle = analyze_rocket_nozzle_cooling(RocketNozzleCoolingSpec())
    assert nozzle.thrust_vac_kn > 0.0
    assert nozzle.isp_vac_s > 200.0
    assert nozzle.throat_t_wall_hot_k > nozzle.throat_t_wall_cold_k > 0.0

    ebm = analyze_ebm_thermal(EbmProcessSpec())
    assert ebm.beam_power_w > 0.0
    assert ebm.melt_pool_depth_um > 0.0
    assert ebm.build_rate_cm3_hr > 0.0

    edm = plan_wire_edm_process(WireEdmSpec())
    assert edm.total_passes >= 2
    assert edm.final_ra_um > 0.0
    assert edm.total_cycle_time_min > 0.0

    fcf = render_fcf_svg(
        FeatureControlFrame(
            characteristic="cylindricity",
            tolerance=0.025 * mm,
            datums=(),
            upper_text="THROAT BORE",
        )
    )
    comp = render_composite_fcf_svg(
        CompositeFeatureControlFrame(
            characteristic="position",
            segments=(
                FcfSegment(0.20 * mm, diameter_zone=True, modifier="MMC", datums=(DatumRef("A"), DatumRef("B"))),
                FcfSegment(0.05 * mm, diameter_zone=True, modifier="MMC", datums=(DatumRef("A"),)),
            ),
        )
    )
    assert ET.fromstring(fcf.svg).tag.endswith("svg")
    assert ET.fromstring(comp.svg).tag.endswith("svg")

    fair_pkg = As9102FairPackage(
        form1=As9102Form1(
            part_number="KF-RKT-085",
            part_name="Regenerative Thrust Chamber",
            part_revision="A",
            serial_number="SN-085-01",
            fair_identifier="FAIR-S85-001",
            organization_name="Kenforma Propulsion",
            date_iso="2026-12-07",
        ),
        form2=(
            As9102Form2Item("process", "EBM Ti-6Al-4V Build", "AMS 4998", "InHouseAM", "EBM-LOT-1", True, True),
            As9102Form2Item("process", "Wire EDM Injector Ports", "AS9100", "InHouseEDM", "EDM-LOT-1", True, True),
        ),
        form3=(
            As9102Form3Char(1, "A1", "Throat Isp Vacuum > 200 s", "CRITICAL", 300.0, -100.0, 150.0, "s", nozzle.isp_vac_s),
            As9102Form3Char(2, "B2", "EDM Surface Finish <= 2.0 um", "MAJOR", 1.0, -1.0, 1.0, "um", edm.final_ra_um),
        ),
        coc=CertificateOfConformance(
            coc_number="COC-S85-001",
            lot_number="LOT-85",
            quantity=1,
            compliance_statement="Conforms to AS9102C.",
            quality_rep="QA Lead",
            date_iso="2026-12-07",
        ),
    )
    fair_ev = evaluate_fair_package(fair_pkg)
    assert fair_ev.overall_status == "PASS"
    assert verify_fair_seal(export_fair_json(fair_pkg)) is True


def test_gate_v13_structures_kinematics_molding_and_cleanroom_chain() -> None:
    """Chain composite delam + flutter -> SMC molding -> hexapod -> cam -> cleanroom HVAC."""
    delam = analyze_composite_delamination(
        CompositeDelamSpec(
            material="im7_8552_epoxy",
            laminate_thickness_mm=4.0,
            applied_g_i_j_m2=60.0,
            applied_g_ii_j_m2=120.0,
        )
    )
    assert delam.bk_critical_gc_j_m2 > 0.0
    assert delam.delam_growth_sf > 1.0

    flutter = analyze_aeroelastic_flutter(
        AeroelasticWingSpec(
            semi_span_m=4.5,
            mean_chord_m=1.2,
            torsional_stiffness_gj_nm2=1.8e5,
            bending_freq_hz=4.5,
            torsion_freq_hz=14.0,
        )
    )
    assert flutter.flutter_speed_m_s > 0.0
    assert flutter.divergence_speed_m_s > 0.0

    smc = analyze_compression_molding(CompressionMoldingSpec())
    assert smc.required_press_tonnage_kn > 0.0
    assert 0.0 < smc.demold_cure_degree <= 1.0

    hex_spec = HexapodSpec()
    ik = solve_hexapod_ik(hex_spec, HexapodPose(tx_mm=5.0, ty_mm=-3.0, tz_mm=10.0, rx_deg=1.5))
    ws = evaluate_hexapod_workspace(hex_spec)
    assert ik.is_feasible is True
    assert len(ik.leg_lengths_mm) == 6
    assert ws.max_tx_mm > 0.0 and ws.nominal_condition_number > 0.0

    cam = analyze_cam_follower(CamFollowerSpec())
    assert cam.prime_circle_radius_mm > 0.0
    assert cam.hertz_contact_stress_mpa > 0.0

    hvac = evaluate_cleanroom_hvac(
        rooms=[CleanroomSpec("IntegrationBay", iso_class=6, length=8.0 * meter, width=6.0 * meter, height=3.0 * meter)],
        ducts=[DuctSegment("MainSupply", length=18.0 * meter, diameter=650.0 * mm, flow_m3_s=4.4, k_fittings=1.5)],
        doors=[PressureDoor("IntegrationBay", "Airlock", door_width=1.0 * meter, undercut_height=8.0 * mm, delta_p_pa=15.0)],
        hepa_bank=HepaFilterBank(grade="HEPA H14", loading_fraction=0.4),
    )
    assert hvac.all_cascades_compliant is True
    assert hvac.fan.sfp_w_per_m3_s > 0.0


def test_gate_v13_erp_bom_and_lifecycle_lca_chain(tmp_path: Path) -> None:
    """Chain ERP BOM rollup -> ISO 14040 embodied carbon LCA & CBAM sensitivity."""
    root = BOMNode(
        part_number="ASM-8500",
        description="Propulsion Gimbal Assembly",
        make_or_buy="MAKE",
        unit_cost_usd=250.0,
        lead_time_days=5.0,
        unit_mass_kg=0.0,
        children=(
            BOMNode("PRT-8501", "Chamber", make_or_buy="MAKE", unit_cost_usd=1800.0, lead_time_days=14.0, unit_mass_kg=12.0, material="stainless_304"),
            BOMNode("PRT-8502", "Gimbal Frame", make_or_buy="MAKE", unit_cost_usd=640.0, lead_time_days=8.0, unit_mass_kg=8.5, material="aluminum_6061"),
            BOMNode("PRT-8503", "Fastener Kit", make_or_buy="BUY", quantity=4, unit_cost_usd=15.0, lead_time_days=3.0, unit_mass_kg=0.25, material="steel_carbon"),
        ),
    )
    bom = rollup_erp_bom(root)
    pkg = export_erp_bom_package(root, tmp_path)
    assert bom.total_mass_kg == pytest.approx(21.5)
    assert bom.total_bom_cost_usd > 2500.0
    assert Path(pkg.csv_path).exists() and Path(pkg.json_path).exists() and Path(pkg.xml_path).exists()

    lca_items = [
        BomLcaItem(r.part_number, r.description, r.material, mass_kg=r.extended_mass_kg, recycled_content_frac=0.4)
        for r in bom.rows
        if r.extended_mass_kg > 0.0
    ]
    lca = evaluate_lifecycle_lca("Propulsion Gimbal Assembly", lca_items, cbam_prices_eur_per_t=(60.0, 120.0))
    assert lca.total_mass_kg == pytest.approx(bom.total_mass_kg)
    assert lca.cradle_to_gate_kgco2e > 0.0
    assert lca.cbam_sensitivity[1].cbam_liability_eur > lca.cbam_sensitivity[0].cbam_liability_eur


@pytest.mark.occ
def test_gate_v13_occ_hero_rocket_engine_and_brep_builders(tmp_path: Path) -> None:
    """Exercise Hero Assembly v7 (5-solid rocket engine), planetary carrier & truss node in OCC."""
    from kenforma.features.occ_hero_rocket_engine import (
        RocketEngineSpec,
        build_hero_rocket_engine_brep,
        export_hero_rocket_engine_step,
    )
    from kenforma.features.occ_planetary_carrier import PlanetaryCarrierSpec, build_planetary_carrier
    from kenforma.features.occ_truss_node import TrussNodeSpec, build_truss_node_occ

    hero = build_hero_rocket_engine_brep(RocketEngineSpec())
    assert hero.is_valid is True
    assert hero.n_solids == 5
    assert hero.total_mass_kg > 0.0
    step_out = tmp_path / "hero_rocket_v7.step"
    exported = export_hero_rocket_engine_step(hero, step_out)
    assert Path(exported).exists() and Path(exported).stat().st_size > 1000

    carrier = build_planetary_carrier(PlanetaryCarrierSpec())
    assert carrier.is_valid is True
    assert carrier.volume_mm3 > 0.0

    truss = build_truss_node_occ(TrussNodeSpec())
    assert truss.is_valid is True
    assert truss.volume_mm3 > 0.0
    assert truss.mass_kg > 0.0
