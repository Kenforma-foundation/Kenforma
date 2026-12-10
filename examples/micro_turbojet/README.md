# Micro-turbojet

Teaching assembly of a small turbojet. Twenty-one parts, thirty
instances, sixty-nine mates. The compressor, diffuser, NGV and
turbine are two-guide lofted NACA airfoils
(`airfoils.py` in this folder: hub and tip sections, LE/TE
rails; the mid-span table is plot-only). The compressor is an
axial-flow row. The diffuser is a radial r–θ vaned row
(chord in the disk). This is not a flight engine.

Open `examples/micro_turbojet/micro_turbojet.kenforma` and press F5,
or run:

```bash
kenforma run examples/micro_turbojet/micro_turbojet.kenforma
```

Notes: [`docs/micro-turbojet-2026-09-25/README.md`](../../docs/micro-turbojet-2026-09-25/README.md).

| File | Role |
|------|------|
| `micro_turbojet.kenforma` | Assembly — tunnel is ground; 30 instances, 69 mates |
| `airfoils.py` | Hub / tip NACA tables (mid-span is plot-only) and the two-guide loft helper |
| `micro_turbojet_tunnel.kenforma` | Ground body, front bearing seat |
| `micro_turbojet_shaft.kenforma` | Rotor shaft (`SHAFT_DIA`, `CASING_LENGTH`) |
| `micro_turbojet_bearing.kenforma` | Ring bearing (two instances) |
| `micro_turbojet_housing_rear.kenforma` | Aft bearing housing, seated in the NGV hub |
| `micro_turbojet_compressor.kenforma` | Twelve axial-flow two-guide lofted NACA compressor blades (hub / tip, LE/TE rails) |
| `micro_turbojet_turbine.kenforma` | Eight two-guide lofted NACA turbine blades (hub / tip, LE/TE rails) |
| `micro_turbojet_sleeve_front.kenforma` | Front hub sleeve |
| `micro_turbojet_sleeve_aft.kenforma` | Aft hub sleeve |
| `micro_turbojet_nut.kenforma` | Nose nut |
| `micro_turbojet_nut_hot.kenforma` | Tail nut |
| `micro_turbojet_diffuser.kenforma` | Twelve radial vaned two-guide lofted NACA diffuser vanes (hub / tip, LE/TE rails) |
| `micro_turbojet_casing.kenforma` | Outer casing (`CASING_LENGTH`) |
| `micro_turbojet_intake.kenforma` | Intake bell |
| `micro_turbojet_ngv.kenforma` | Eight two-guide lofted NACA NGV vanes (hub / tip, LE/TE rails) |
| `micro_turbojet_exhaust.kenforma` | Exhaust cone |
| `micro_turbojet_liner_outer.kenforma` | Outer combustor liner |
| `micro_turbojet_liner_inner.kenforma` | Inner combustor liner |
| `micro_turbojet_combustor_head.kenforma` | Combustor head |
| `micro_turbojet_fuel_manifold.kenforma` | Fuel ring |
| `micro_turbojet_vaporiser.kenforma` | Vaporiser (six instances) |
| `micro_turbojet_screw.kenforma` | Intake screw (four instances) |
