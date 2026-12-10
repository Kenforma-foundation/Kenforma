"""
kenforma.ui.first_hour
======================
Wave 219 UI leftover (Decision 4′ 0.1 IN): the in-app
install → sketch → boolean → drawing path.

The written sheet a new user can still open: Help → Hour path
raises the dock; **Read more** shows :data:`FIRST_HOUR_HTML`.
The **guided** path is the same Help → Hour path command
(:mod:`kenforma.ui.hour_path`) and ``kenforma tour``. Linux
install steps live in ``INSTALL.md``. This module does not
import Qt.

What this slice is
------------------
* Linux ``venv`` install (Windows path noted, not rewritten).
* One shipped part that lands a sketch on a named face, a
  union, and a declared shop-sheet □.
* One teaching ``.kendraw`` that consumes that □ and binds
  a dimension to the same face the 3D sketch used.

What this slice is not
----------------------
* A redo of #1450 JARVIS ``suppress_feature``.
* DualBrep / CADFS (parked).
* ``smooth_union`` (still unbuilt).
* FEM hosts (``lifting_eye``, ``pipe_expansion_loop``) — those
  teach pad+cut / sweep, not Union, and would grow the hour.
"""

from __future__ import annotations

from pathlib import Path

#: Repo-relative paths the first-hour sheet names. Tests pin
#: these strings so a rename cannot leave Help pointing at air.
FIRST_HOUR_DOC = 'docs/first-hour.md'
FIRST_HOUR_EXAMPLE = 'examples/first_hour.kenforma'
FIRST_HOUR_DRAWING = 'docs/first-hour/first_hour.kendraw'
INSTALL_DOC = 'INSTALL.md'

#: Systems that stay comments. A class, import, or call is out
#: of scope for this leftover — same pin as format-spec v0.1.
PARKED_SYSTEMS = frozenset({'DualBrep', 'CADFS'})

#: The Help → Hour path sheet. Module constant so its *claims*
#: can be asserted without building a modal dialog — the same
#: reason ``SHORTCUT_SHEET_HTML`` is a constant.
FIRST_HOUR_HTML = """
<style>
  body  { color: #cdd6f4; font-family: 'JetBrains Mono', monospace; font-size: 12px; }
  h3    { color: #89b4fa; margin: 16px 0 6px 0; border-bottom: 1px solid #313244; padding-bottom: 4px; }
  p, li { color: #a6adc8; }
  code  { color: #f9e2af; }
  ol    { padding-left: 22px; }
</style>

<h3>Hour path</h3>
<p>Install on Linux, land a sketch, a union, and a
drawing that letters shop-sheet □. The <b>guided</b> walk is
<b>Help → Hour path</b> (or <code>kenforma tour</code>).
Full writeup: <code>docs/first-hour.md</code>. Linux steps
also live in <code>INSTALL.md</code>.</p>

<h3>1. Linux install (venv)</h3>
<p>Debian / Ubuntu. A venv is required — system pip is
externally managed.</p>
<pre>sudo apt update &amp;&amp; sudo apt install -y python3.12 python3.12-venv python3-pip git
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[ui]"
python -m kenforma.ui</pre>
<p>Windows is the same venv, from PowerShell: Python 3.12
from python.org (Add to PATH) + Git for Windows, then
<code>py -3.12 -m venv .venv</code> and
<code>.\\.venv\\Scripts\\Activate.ps1</code>. Not the
primary path this hour.</p>

<h3>2. Sketch + boolean</h3>
<p>File → Open hour-path sample
(<code>examples/first_hour.kenforma</code>), then F5. A
40 mm pad, a boss sketched on <code>Pad.top</code> with
<code>part.plane_from_face</code> (no plane equation), two
extrudes, <code>part.union</code>. The boss shares no
volume with the pad, so <code>difference(Pad, Boss)</code>
removes no material and <code>intersection(Pad, Boss)</code>
is refused. <code>smooth_union</code>
still refuses. Never stub-warn theater.</p>

<h3>3. Shop-sheet drawing</h3>
<p>The part declares a square size
(<code>square=True</code> on Pad.side_0 → Pad.side_2) and a
thickness on <code>Pad.top</code> → Pad.bottom — the same
face the 3D sketch used. Open
<code>docs/first-hour/first_hour.kendraw</code> and F5. The
LinearDimension consumes □ on the rail and binds the front
view to <code>Pad.top</code>. Drawing preview needs
pythonocc-core (conda-forge); without it the file still
authors and <code>kenforma check</code> still builds the
part.</p>

<h3>Out of this hour</h3>
<p>JARVIS / suppress_feature is a different leftover
(#1450). DualBrep and CADFS stay parked. FEM hosts
(<code>lifting_eye</code>, <code>pipe_expansion_loop</code>)
are later teaching parts, not this path.</p>
"""


def repo_root() -> Path:
    """``kenforma/ui/first_hour.py`` → repository root."""
    return Path(__file__).resolve().parent.parent.parent


def first_hour_paths(root: Path | None = None) -> dict[str, Path]:
    """Absolute paths the first-hour sheet names."""
    base = root or repo_root()
    return {
        'doc': base / FIRST_HOUR_DOC,
        'example': base / FIRST_HOUR_EXAMPLE,
        'drawing': base / FIRST_HOUR_DRAWING,
        'install': base / INSTALL_DOC,
    }
