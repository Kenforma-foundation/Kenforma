# Parasolid import spike (OCC seat)

**Date:** 2026-11-01
**Seat:** OCC
**Base:** `main` `bc43cd9a`
**Andrew:** approved a public `import_parasolid` on 2026-11-01.
**Decision (Andrew, 2026-11-01 8:35 AM CT):** the converter is the
Open CASCADE Parasolid Import SDK plus a thin `xt2step` wrapper.
It is licensed separately and is not bundled. Install it on `PATH`
as `xt2step`, or point `KENFORMA_PARASOLID_CONVERTER` at the
executable.

Kenforma already imports STEP (`Part.import_step`) and IGES
(`Part.import_iges`). Parasolid `.x_t` / `.x_b` is the missing
interop row in [`competitive-feature-matrix.md`](competitive-feature-matrix.md).
This note answers whether OCCT 8.0.1 / pythonocc-core 8.0.1.2 can
read those files, lists the converter candidates that were
considered, and records the chosen path. The code that follows
the decision is [`kenforma/export/parasolid_converter.py`](../kenforma/export/parasolid_converter.py):
a LibreDWG-shaped subprocess, not a reader. The Python contract
did not change when the converter was chosen.

Not user-visible. No File-menu entry, no palette command, no
`Part.import_parasolid`. The public call is

```python
from kenforma.export.parasolid_converter import import_parasolid

import_parasolid(part, 'vendor/housing.x_t', name='Housing')
```

That converts to a temporary STEP file and then runs the existing
STEP import. `kenforma/__init__.py`, `kenforma/export/iges.py`, and
`kenforma/export/step.py` are not edited.

## Does OCCT 8.0.1 / pythonocc-core 8.0.1.2 have an x_t reader?

No.

Community OCCT 8.0.1 and the conda-forge `pythonocc-core=8.0.1.2`
wrapper expose data-exchange readers for STEP, IGES, STL, VRML,
OBJ, PLY, glTF, and native B-rep / XCAF. They do not expose a
Parasolid XT / XB reader.

pythonocc-core 8.0.1.2 (14 Oct 2026, requires OpenCASCADE 8.0.1)
added the DE provider modules dispatched by `DE_Wrapper` from the
file extension ([NEWS](https://github.com/tpaviot/pythonocc-core/blob/master/NEWS)):

| pythonocc module | Format |
| --- | --- |
| `OCC.Core.DE_Wrapper` | dispatcher |
| `OCC.Core.DESTEP` | STEP |
| `OCC.Core.DEIGES` | IGES |
| `OCC.Core.DESTL` | STL |
| `OCC.Core.DEVRML` | VRML |
| `OCC.Core.DEOBJ` | OBJ |
| `OCC.Core.DEPLY` | PLY |
| `OCC.Core.DEGLTF` | glTF |
| `OCC.Core.DEBREP` | OCCT B-rep |
| `OCC.Core.DEXCAF` | XCAF document |

Kenforma's existing readers are the older control classes, not the
DE providers: `OCC.Core.STEPControl` (`STEPControl_Reader`, S1
import) and `OCC.Core.IGESControl` / `OCC.Core.IGESCAFControl`
(IGES import). Mesh write uses `OCC.Core.StlAPI`. Session
machinery sits in `OCC.Core.XSControl`.

None of the following modules exist in this wrap, and none of the
modules above accept `.x_t` or `.x_b`:

- `OCC.Core.XTControl`
- `OCC.Core.DEXT`
- `OCC.Core.DEParasolid`
- `OCC.Core.Parasolid`

Open CASCADE's Parasolid X_T / X_B import is a **commercial**
add-on ([Parasolid Import SDK](https://occt3d.com/components/parasolid-import/)).
It is not in community OCCT 8.0.1 and is not wrapped by
pythonocc-core 8.0.1.2. The 2017–2018 OCCT forum answer is still
the fact: the Parasolid component is commercial; there is no
pythonocc sample ([archive](https://occt3d.com/dev/content/pythonocc-reading-parasolid/)).

So an `.x_t` file cannot enter Kenforma through pythonocc-core
alone. The only in-tree route is convert-to-STEP, then
`Part.import_step`.

## Candidate converters

Parasolid is Siemens IP. There is no OSI-licensed CLI that can
legally parse `.x_t` / `.x_b`. Every real converter below is
proprietary. None of them is in this tree, the wheel, the sdist,
an installer, or a Docker image. Kenforma must not auto-download
one.

The spike's subprocess contract is three arguments, no flags:

```text
xt2step <src.x_t> <dest.step>
```

`.x_b` uses the same argv shape (`src` is the Parasolid path).
The chosen SDK is not a CLI, so the thin wrapper below is what
Kenforma actually execs.

| Converter | What it is | SPDX / licence | Notes |
| --- | --- | --- | --- |
| **Open CASCADE Parasolid Import SDK** (chosen) | In-process X_T / X_B reader into OCCT shapes | `LicenseRef-Proprietary` (commercial SDK; licensed separately; quote) | Andrew, 2026-11-01 8:35 AM CT. Same vendor family as pythonocc-core. Not in community OCCT 8.0.1. The thin `xt2step` wrapper reads XT and writes STEP with `STEPControl_Writer`. Names and colours are available through the document API. Not in the wheel, sdist, installer, or a Docker image. |
| CAD Exchanger CLI (`ExchangerConv`) | Standalone translator | `LicenseRef-Proprietary` (node-lock / floating; subscription or perpetual; SDK is a separate development + distribution fee) | Common x_t → STEP CLI. Argv is not `[cli, src, dest]`; a user wrapper would adapt it. |
| Datakit CrossManager | Standalone GUI / CLI translator | `LicenseRef-Proprietary` (engine + per read format + per write format; single / floating / remote) | Parasolid read and STEP write are separate licensed modules. CLI on Windows, Linux, macOS. |
| HOOPS Exchange (Tech Soft 3D) | C++ import SDK, 30+ CAD formats | `LicenseRef-Proprietary` (evaluation then quote) | Not a 3-arg CLI. Integrates with Siemens Parasolid. Would be an in-process dependency, not a LibreDWG-style subprocess. |
| Siemens Parasolid | The kernel itself | `LicenseRef-Proprietary` (kernel licence) | Not a file converter. [`docs/research/cam-2026.md`](research/cam-2026.md) already records: a licensed kernel is not recommended. |

LibreDWG is not a candidate. It reads DWG, not Parasolid.

## Decision

**Chosen (Andrew, 2026-11-01 8:35 AM CT):** Open CASCADE Parasolid
Import SDK plus a thin `xt2step` wrapper. The other rows stay as
rejected alternatives.

The SDK is licensed separately. Kenforma does not bundle it, link
it, download it, or add a lockfile root. Detection is `xt2step` on
`PATH`, or `KENFORMA_PARASOLID_CONVERTER` as a path override. The
subprocess stays optional: no converter raises
`ParasolidConverterError` with `NO_CONVERTER_MESSAGE`. The licence
map denies `LicenseRef-Proprietary` when *linked*; this path stays
a subprocess so it is not linked.

Public import is still `import_parasolid(part, path, name=None)` in
`kenforma.export.parasolid_converter`. It writes a temporary STEP
and calls the existing `Part.import_step`. Timeout is 60 s. No
network in the converter module. No UI. Follow-up: whether
`Part.import_parasolid` and a File-menu entry land.

Do not take a Siemens Parasolid kernel licence for this row.

## `xt2step` wrapper

The SDK reads X_T / X_B into OCCT shapes. Kenforma never loads that
SDK. The wrapper is a small executable the user installs, named
`xt2step` (or any path in `KENFORMA_PARASOLID_CONVERTER`).

Argv — exactly three arguments, no flags:

```text
xt2step <src.x_t> <dest.step>
```

| argv | meaning |
| --- | --- |
| `xt2step` | the executable (PATH basename, or the env override) |
| `src.x_t` | input Parasolid path (`.x_b` is the same slot) |
| `dest.step` | output STEP path Kenforma will hand to `Part.import_step` |

Exit codes and dest check — this is the converter contract; the
wrapper must honour it. After exit `0`, Kenforma reads the dest
header and refuses anything that is empty or does not start with
`ISO-10303-21` (`ParasolidConverterError.code` is `bad_output`).

| exit | Kenforma | `code` |
| --- | --- | --- |
| `0` and `dest.step` is a non-empty `ISO-10303-21` file | success; import the STEP | — |
| `0` but dest missing, empty, or not `ISO-10303-21` | `ParasolidConverterError` | `bad_output` |
| non-zero | `ParasolidConverterError` (stderr, else stdout, else `exit N`) | `converter_failed` |
| still running at 60 s | `ParasolidConverterError` (`timed out`) | `timeout` |
| converter not on PATH / env | `ParasolidConverterError` (`NO_CONVERTER_MESSAGE`) | `converter_missing` |

The wrapper reads the source with the Open CASCADE Parasolid Import
SDK and writes STEP with `STEPControl_Writer`. It does not open a
socket. Kenforma does not ship this binary.
