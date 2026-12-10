"""
diagnose_vane.py — Run from kenforma/ root directory.
Tests the turbine vane SDF entirely in Python (no GPU).
Prints:
  1. Feature list and GLSL op count
  2. Python SDF values at key points
  3. CPU raycast across the vane (should show INSIDE pixels)
  4. Full GLSL sdf_scene function

Usage:
    cd kenforma
    python diagnose_vane.py
"""

import sys
import math
sys.path.insert(0, '.')

from kenforma.runner import KenformaRunner
from kenforma.ui.gl_viewport import GlslSdfCompiler, _FRAG_TEMPLATE

print("=" * 60)
print("KENFORMA TURBINE VANE DIAGNOSTIC")
print("=" * 60)

# ── 1. Run the file ────────────────────────────────────────────
r = KenformaRunner().run('examples/turbine_vane.kenforma')
print(f"\n[1] Runner: success={r.success}")
if r.errors:
    print(f"    ERRORS: {r.errors}")
part = r.part

print(f"\n[2] Features ({len(list(part.active_features))}):")
for f in part.active_features:
    print(f"    {f.name:20s}  kind={f.kind}")
    if f.kind in ('sketch',):
        po = f.params.get('plane_offset', 'MISSING')
        print(f"      plane_offset = {po}")

# ── 2. GLSL ───────────────────────────────────────────────────
glsl = GlslSdfCompiler().compile(part)
lines = glsl.strip().split('\n')
print(f"\n[3] GLSL sdf_scene: {len(lines)} lines, {glsl.count('float d')} ops")
print("\nFirst 15 ops:")
for l in lines[:16]:
    print(f"    {l}")

# ── 3. Python SDF ─────────────────────────────────────────────
print("\n[4] Python SDF spot checks:")

def sdf_ellipse2d(px, py, a, b):
    px, py = abs(px), abs(py)
    t = math.atan2(a*py + 1e-10, b*px + 1e-10)
    for _ in range(8):
        ct = math.cos(t); st = math.sin(t)
        ex = a*ct; ey = b*st
        g  = (px - ex)*a*st - (py - ey)*b*ct
        gp = a*a*st*st + (px-ex)*a*ct + b*b*ct*ct + (py-ey)*b*st
        t -= g / (gp + 1e-10)
    ex = a*math.cos(t); ey = b*math.sin(t)
    dist = math.sqrt((px-ex)**2 + (py-ey)**2)
    inside = (px/a)**2 + (py/b)**2 <= 1.0
    return -dist if inside else dist

def sdf_cylinder_z(px, py, pz, r, h):
    d_r = math.sqrt(px*px + py*py) - r
    d_z = abs(pz) - h*0.5
    return min(max(d_r, d_z), 0.0) + math.sqrt(max(d_r,0)**2 + max(d_z,0)**2)

def sdf_ellipse_z(px, py, pz, a, b, angle, h):
    ca = math.cos(-angle); sa = math.sin(-angle)
    qx = ca*px - sa*py; qy = sa*px + ca*py
    r2d = sdf_ellipse2d(qx, qy, a, b)
    dz  = abs(pz) - h*0.5
    return math.sqrt(max(r2d,0)**2 + max(dz,0)**2) + min(max(r2d,dz), 0)

# Vane 1 params from GLSL
V_CX, V_CY, V_CZ = 0.082550, 0.000000, 0.003810
V_A, V_B, V_ANG, V_H = 0.022860, 0.002794, 0.261799, 0.007620

# Cool hole 1 params from GLSL
C_CX, C_CY, C_CZ = 0.082550, 0.000000, 0.011430
C_R, C_H = 0.001016, 0.007620

# Disk
D_R_OUT, D_R_IN, D_CZ, D_H = 0.114300, 0.050800, 0.003810, 0.007620

def full_sdf(px, py, pz):
    """Python SDF matching the first few ops of the GLSL"""
    # Disk annular ring
    d1 = sdf_cylinder_z(px, py, pz - D_CZ, D_R_OUT, D_H)
    d2 = sdf_cylinder_z(px, py, pz - D_CZ, D_R_IN,  D_H)
    d3 = max(d1, -d2)
    # Vane 1
    d4 = sdf_ellipse_z(px - V_CX, py - V_CY, pz - V_CZ, V_A, V_B, V_ANG, V_H)
    d5 = min(d3, d4)
    # CoolCut 1
    d6 = sdf_cylinder_z(px - C_CX, py - C_CY, pz - C_CZ, C_R, C_H)
    d7 = max(d5, -d6)
    return d7, d4, d6

# Test points
test_pts = [
    ("Vane1 center",         V_CX,      V_CY,      V_CZ),
    ("Vane1 surface +X",     V_CX+V_A,  V_CY,      V_CZ),
    ("Vane1 1mm outside",    V_CX+V_A+0.001, V_CY, V_CZ),
    ("Disk center top face", 0.0,       0.0,       D_CZ+D_H/2),
    ("Origin",               0.0,       0.0,       0.0),
    ("CoolCut center",       C_CX,      C_CY,      C_CZ),
]

for label, px, py, pz in test_pts:
    total, vane, cool = full_sdf(px, py, pz)
    print(f"    {label:30s}: total={total:+.5f}  vane={vane:+.5f}  cool={cool:+.5f}")

# ── 4. CPU raycast ────────────────────────────────────────────
print("\n[5] CPU raycast (XZ slice at Y=0, Z=V_CZ):")
print("    Scanning X from 0.04m to 0.13m — expect INSIDE at vane (X≈0.06..0.10)")
print("    '.' = outside, '#' = inside vane, 'D' = inside disk")

row = ""
xs = [0.04 + i*0.001 for i in range(90)]
for px in xs:
    d_total, d_vane, d_cool = full_sdf(px, 0, V_CZ)
    d_disk = max(
        sdf_cylinder_z(px, 0, V_CZ - D_CZ, D_R_OUT, D_H),
        -sdf_cylinder_z(px, 0, V_CZ - D_CZ, D_R_IN, D_H)
    )
    if d_vane < 0:
        row += '#'
    elif d_disk < 0:
        row += 'D'
    else:
        row += '.'
print(f"    X={xs[0]:.3f}m {'':->20s} X={xs[-1]:.3f}m")
print(f"    {row}")

# ── 5. Shader compile check (no GPU needed — just syntax) ─────
print("\n[6] GLSL full sdf_scene:")
for l in lines:
    print(f"    {l}")

print("\n[7] Checking if plane_offset is stored in sketch params:")
for f in part.features:
    if f.kind == 'sketch':
        po = f.params.get('plane_offset', 'MISSING KEY')
        print(f"    {f.name}: plane_offset={po}")

print("\n=== END DIAGNOSTIC ===")
