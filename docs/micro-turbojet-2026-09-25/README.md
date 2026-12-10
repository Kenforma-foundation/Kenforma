# Micro-turbojet, 25 September 2026

A teaching assembly of a small turbojet. Twenty-one parts, thirty
instances, sixty-nine mates. The liner-stop windows and the liner
holes open the diffuser exit into the flame tube. The compressor,
diffuser, NGV and turbine are two-guide lofted NACA airfoils
(hub and tip sections, LE/TE rails; the mid-span table is
plot-only). The compressor is an axial-flow row. The
diffuser is a radial r–θ vaned row: the chord lies in
the disk. This is not a flight engine.

Open `examples/micro_turbojet/micro_turbojet.kenforma` and press F5,
or run
`kenforma run examples/micro_turbojet/micro_turbojet.kenforma`.

The part list lives in
[`examples/micro_turbojet/README.md`](../../examples/micro_turbojet/README.md).

## What you are looking at

Air comes in the intake bell, through a twelve-blade axial-flow
compressor and a radial vaned diffuser, then through four windows in the
liner stop. Eight holes in the forward liner, ahead of the NGV
skirt, let that air into the flame tube instead of leaving it in
the annulus. At casing length 62 mm the skirt covers the aft
liner, so a hole there would not admit air. The combustor is two
liners and a head. Fuel sits in a ring with a passage, and six
bored vaporisers cross the outer liner. The nozzle ring is an
open annulus with eight vanes. The exhaust cone is open: its
pilot is cut through the flange, and the cone bore at the turbine
is r = 36 mm, outside the blade tip.

The compressor, NGV and turbine are two-guide lofted
airfoils in the θ–z flowpath plane: hub and tip NACA sections
plus LE/TE rails, patterned about Z. The chord runs mostly
along the axis, staggered 30–60° from +Z toward +θ, more at
the tip. The diffuser is a radial r–θ vaned row on
`offset_plane(XY, z)`: the chord lies in the disk, from the
compressor exit out to the flange bore. Camber, t/c and
stagger come from the per-row table in `airfoils.py`. Rotors
and the NGV have opposite camber; the turbine turns the
flow. The compressor is an axial-flow row: from the front
each blade is a thin sliver. The three axial rows are not
the r–θ section `examples/turbine_vane.kenforma` extrudes
along Z, and they are not plates fanned out like spokes.

The rotor is a shaft, a twelve-blade axial-flow compressor, an
eight-blade turbine, two ring bearings, two hub sleeves and two
hex nuts. The sleeves sit between the nuts and the hubs. They
do not go into the wheel bores.

The tunnel is the ground body. It holds the front bearing. The rear
housing seats in the NGV hub, on a shoulder, so the bearing load
goes through the vanes into the casing. It is not hung on the shaft.

## Stations

+Z is aft. The tunnel flange is at z = 0.

| Station | World z |
|---|---|
| Compressor wheel | −32 mm to −20 mm, in the intake bell |
| Diffuser inlet face | −16 mm |
| Casing front flange | −6 mm |
| Liner stop | 6 mm |
| Front bearing seat floor | 10 mm |
| Outer liner | 6 mm to 52 mm |
| Casing aft flange, casing length 62 mm | 56 mm |
| NGV flange, then the hub, 8 mm | 56 mm to 64 mm |
| Exhaust flange, on the NGV flange | 60 mm |
| Turbine front | 64 mm |

The NGV skirt starts 24 mm forward of its flange, at 32 mm, and the
liner ends at 52 mm, so they overlap by 20 mm. At casing length
78 mm the skirt starts at 48 mm and the overlap is 4 mm. The pilot
still engages.

The exhaust pilot is 0.3 mm larger in radius than the NGV spigot,
and the spigot runs 3 mm into that 4 mm pilot. That clearance is
what lets the spigot locate the cone.

The shaft's front shoulder is a fixed station. Its turbine shoulder
is `CASING_LENGTH + 48` mm in the shaft's own frame, which the
placement puts at world `CASING_LENGTH + 2` mm. Growing the casing
from 62 mm to 78 mm moves the casing aft flange, the NGV, the
exhaust and the turbine aft by 16 mm together. The liner stop does
not move, so the outer liner stays. The housing shoulder is the
same plane as the shaft's aft shoulder, so the two stay aligned
when the casing grows.

Shoulder to shoulder at the baseline is 52 mm: the front shoulder
face is at 10 mm and the aft shoulder face is at 62 mm. The bearings are 7 mm wide and sit against those faces, so the centre
span is 45 mm. The span grows with `CASING_LENGTH`, because the aft bearing
follows the turbine shoulder.

## Parameters

`SHAFT_DIA` is 8 mm. It is written, the same way, in the shaft, the
bearing, both sleeves, both wheels and both nuts. Journals and seats
are `SHAFT_DIA`. Bores of the bearing, the sleeves and the wheels are
`SHAFT_DIA + 0.4` mm. Nut bores are `SHAFT_DIA + 0.5` mm. Set it to
10 mm in every one of those files and the journal radius becomes
5 mm. The wheel bore radius becomes 5.2 mm. The mates still solve,
and the solids still clear.

`CASING_LENGTH` is 62 mm, in the casing and in the shaft. Set both
to 78 mm. The hot end moves 16 mm. The liner does not.

`WHEEL_DIA` is 66 mm on both wheels. It sizes the tip: the compressor
section's outer vertex, and the turbine tip station, sit at
`WHEEL_DIA / 2`. It is not a mate. The turbine tip is inside the
cone bore.

Bolt circles are parameters, copied into each part that shares the
circle, because a part file cannot import another:

| Circle | Diameter | Parts |
|---|---|---|
| `BCD_IF04` | 40 mm | tunnel, diffuser |
| `BCD_IF09` | 92 mm | diffuser, intake |
| `BCD_IF11` | 100 mm | casing, NGV, exhaust |

The holes are clearance holes. One circle, the intake, is four screw
instances. The others are clocked by a single hole axis. The NGV
flange carries `BCD_IF11`, so that index clocks a real hole.

## How a mate is named

Every mate names a face. The named faces are the joint. Planes are coincident, cylinders are
concentric, and one index hole clocks the compressor roll against
the shaft. The file places each instance on those faces. A test
then shifts the free instances 0.4 mm in Z, so the cold start is
not already solved, and solves with the sparse backend. The runner's
own pass can take no iteration, because the file's poses already
satisfy the mates.

A coincident residual is the gap along the first face's frame
normal. It does not require the normals to oppose. Eight mates have
frame normals in the same direction. They are commented in
`examples/micro_turbojet/micro_turbojet.kenforma`: the seat floor and the shaft
shoulder share a plane but not a radius, and the revolve faces
(turbine hub, compressor face, casing front, screw land) report a
frame normal that is not the side the metal is on. The metals in
those joints sit on opposite sides of the plane.

A concentric mate lines up two axes. It does not cut a clearance.
The clearances are in the solids: liner bore Ø34 on a tunnel Ø33.2
(0.4 mm radial), head plug Ø64 in a liner counterbore Ø65, NGV
skirt bore Ø67 on a liner Ø66, exhaust pilot 0.3 mm radial on the
NGV spigot.

## Interfaces

The assembly comments the joints as IF-01 … IF-18. Those IDs
match this table.

| Row | What it holds | Mates |
|-----|----------------|-------|
| IF-03 | Shaft journals in the tunnel seats, both bearings on the shoulders, rear housing in the NGV hub | concentric + coincident |
| IF-01 | Compressor hub on the shaft seat and shoulder, clocked by the index hole | concentric + coincident |
| IF-02 | Turbine hub on the shaft seat and shoulder; no index, roll free | concentric + coincident |
| IF-13, IF-14 | Sleeves between each nut and its hub | coincident + concentric |
| IF-04 | Diffuser on the tunnel flange, clocked by hole 0 | coincident + two concentrics |
| IF-05 | Casing on the diffuser | coincident + concentric |
| IF-06 | Outer liner tab on the casing stop | coincident |
| IF-07 | Nozzle-ring pilot on the liner's outside | concentric only |
| IF-08 | Nozzle ring on the casing's aft flange | coincident + concentric |
| IF-09 | Intake on the diffuser, clocked by hole 0, plus four screws | coincident + concentrics |
| IF-11 | Exhaust clocked to the casing's aft taps | one concentric |
| IF-12 | Inner liner centred on the tunnel | concentric only |
| IF-15, IF-16 | Combustor head between the two liners | coincident + concentric |
| IF-18 | Exhaust flange on the nozzle ring | coincident + concentric |
| IF-10, IF-17 | Six vaporisers: port, stub, and the butt that stops the radial slide | three each |

## What was left out

* The intake bore is a straight r = 36 cylinder inside the bell.
* Bearings are rings, not balls. Both are trapped between integral
  shaft steps, so as modelled they cannot be slid into place.
* Threads are not modelled. A screw is a plain cylinder in a
  clearance hole.
* The NGV and the turbine have the same count, eight. Solidity
  is about 0.3, and there is no throat.
* The mid-span airfoil table is plot-only; the loft uses hub and
  tip.
* The drawings for these parts are not in this example.

## Pictures

The intake bell is on the right and the exhaust is on the left.
The casing and the bell are drawn partly transparent, which is how
the file sets them.

A clip through the axis. The cut passes the diffuser vanes, the
liner, the nozzle vanes and both wheels.

![Half section](micro-turbojet-section.png)

The same camera after `CASING_LENGTH` is set to 78 mm in the shaft
and the casing. The nozzle ring, the exhaust and the turbine sit
16 mm further aft. The intake bell does not move.

![After the casing-length edit](micro-turbojet-edited.png)

Looking down the axis, from the intake. Each blade is a thin
sliver: the chord lies in the θ–z plane, so the cambered
airfoil is the side view, not the front.

![Looking down the axis](micro-turbojet-axial.png)

A side view of the compressor row. The camber and the 38–52°
stagger from the axis are the shape that the front slivers hide.

![Compressor side](micro-turbojet-side.png)

## Rebuild check

```bash
kenforma run examples/micro_turbojet/micro_turbojet.kenforma -v
```

No errors and no warnings. Sixty-nine mates, residual under 1e-8.
The file's poses already meet the mates. The test's cold solve,
after the 0.4 mm shift, takes at least one iteration.
