"""Generate the 4 lightweight seamless channel-packed PNG textures for RE Silk V2.4.

All images are saved vertically flipped (arr[::-1]) so row 0 of our math (v=0) maps
directly to Blender UV V=0 (bottom) and v=1 maps directly to Blender UV V=1 (top).

Outputs to src/cyrene_silk_oneclick/assets/textures/:
  - overlock_stitch_256.png   (256x256, R=diagonal overlock relief, G=thread AO, B=corded edge ripple)
  - knit_loop_256.png         (256x256, R=interlocking jersey height, G=yarn density/pore alpha, B=diagonal filament sheen)
  - french_lace_512x256.png   (512x256, R=Chantilly botanical embroidery relief, G=hex tulle+embroidery alpha, B=dual scalloped silhouette)
  - tear_ladder_512.png       (512x512, R=weft ladder rungs+track, G=rolled rim+twin dark rails, B=jagged frayed rip perforation)
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parent.parent
TEX_DIR = ROOT / "src" / "cyrene_silk_oneclick" / "assets" / "textures"


def _smoothstep(edge0, edge1, x: np.ndarray) -> np.ndarray:
    denom = np.asarray(edge1, dtype=np.float32) - np.asarray(edge0, dtype=np.float32)
    safe = np.where(np.abs(denom) < 1e-8, 1e-8, denom)
    t = np.clip((x - edge0) / safe, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _save_png(arr: np.ndarray, path: Path) -> None:
    # Flip vertically so mathematical v=0 (bottom) maps to Blender UV V=0 (bottom row of PNG).
    flipped = arr[::-1, :, :]
    # Mild quantization of lowest 1 bit trims PNG entropy cleanly with zero visual banding.
    arr_u8 = np.clip(np.rint(flipped * 255.0), 0, 255).astype(np.uint8)
    arr_u8 = (arr_u8 & 0xFE)
    img = Image.fromarray(arr_u8, mode="RGB")
    img.save(path, format="PNG", optimize=True, compress_level=9)
    print(f"Wrote {path.name}: {img.size[0]}x{img.size[1]}, {path.stat().st_size:,} B")


def _downsample(arr: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    h, w, c = arr.shape
    if h == out_h and w == out_w:
        return arr
    out = np.empty((out_h, out_w, c), dtype=np.float32)
    for ch in range(c):
        pil = Image.fromarray(np.clip(arr[:, :, ch] * 255.0, 0, 255).astype(np.uint8), mode="L")
        pil = pil.resize((out_w, out_h), Image.Resampling.LANCZOS)
        out[:, :, ch] = np.asarray(pil, dtype=np.float32) / 255.0
    return out


def _tile_noise(u: np.ndarray, v: np.ndarray, freq_u: int, freq_v: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grid = rng.random((freq_v, freq_u), dtype=np.float32)
    fu = (u * freq_u) % freq_u
    fv = (v * freq_v) % freq_v
    i0 = np.floor(fu).astype(np.int32)
    j0 = np.floor(fv).astype(np.int32)
    i1 = (i0 + 1) % freq_u
    j1 = (j0 + 1) % freq_v
    du = fu - i0
    dv = fv - j0
    su = du * du * (3.0 - 2.0 * du)
    sv = dv * dv * (3.0 - 2.0 * dv)
    c00 = grid[j0, i0]
    c10 = grid[j0, i1]
    c01 = grid[j1, i0]
    c11 = grid[j1, i1]
    return (c00 * (1.0 - su) + c10 * su) * (1.0 - sv) + (c01 * (1.0 - su) + c11 * su) * sv


def _seg_dist(px: np.ndarray, py: np.ndarray, ax: float, ay: float, bx: float, by: float) -> tuple[np.ndarray, np.ndarray]:
    vx, vy = bx - ax, by - ay
    denom = vx * vx + vy * vy + 1e-12
    t = np.clip(((px - ax) * vx + (py - ay) * vy) / denom, 0.0, 1.0)
    dx = px - (ax + t * vx)
    dy = py - (ay + t * vy)
    return np.sqrt(dx * dx + dy * dy), t


def generate_overlock_stitch(size: int = 256) -> np.ndarray:
    """Authentic 3-thread diagonal alternating overlock / serger hem stitch (10 loops per U tile).

    v=0 is inner fabric side, v=1 is outer cut edge (flipped on save for Blender UV).
    """
    ss = 2
    h = w = size * ss
    u = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)[:, None]

    cycles = 10.0  # 10 stitches per 12mm tile => 1.2mm stitch pitch
    # Authentic diagonal slant: across v in [0.16, 0.90] (span=0.74), upper looper advances +0.55 cycle
    # and lower looper returns -0.45 cycle, meeting cleanly at inner lockstitch (v=0.16) and outer purl (v=0.90)!
    v_norm = np.clip((v - 0.16) / 0.74, 0.0, 1.0)
    band_env = _smoothstep(0.06, 0.17, v) * _smoothstep(0.99, 0.89, v)

    # Upper diagonal whip looper (visible prominent slanted cords at ~37 deg in physical mm space!)
    phase_u = (u * cycles - v_norm * 0.50) % 1.0
    du_thread = np.abs(phase_u - 0.5) * 2.0
    r_u = np.clip(du_thread / 0.56, 0.0, 1.0)
    arch_u = np.sqrt(np.clip(1.0 - r_u * r_u, 0.0, 1.0))
    ply_u = 0.90 + 0.10 * np.sin(2.0 * math.pi * (v_norm * 6.0 + u * cycles * 2.0))
    # Tuck slightly at lockstitch and purl junctions
    whip_upper = arch_u * ply_u * band_env * (0.82 + 0.18 * np.sin(math.pi * v_norm))

    # Lower alternating diagonal looper (opposite slant, interlocked at v_norm=0 and v_norm=1!)
    phase_l = (u * cycles + v_norm * 0.50) % 1.0
    dl_thread = np.abs(phase_l - 0.5) * 2.0
    r_l = np.clip(dl_thread / 0.48, 0.0, 1.0)
    arch_l = np.sqrt(np.clip(1.0 - r_l * r_l, 0.0, 1.0)) * 0.62
    whip_lower = arch_l * band_env

    # Inner lockstitch needle-line at v=0.16 (aligns directly with looper nodes at phase=0.5!)
    lock_d = np.abs(v - 0.16) / 0.055
    lock_arch = np.sqrt(np.clip(1.0 - np.clip(lock_d, 0.0, 1.0) ** 2, 0.0, 1.0))
    lock_dash = 0.76 + 0.24 * np.cos(2.0 * math.pi * (u * cycles - 0.5))
    lock_line = lock_arch * lock_dash * 0.84

    # Outer purl interlocking cord at v=0.90 (peaks align at phase=0.0 where upper & lower loopers meet!)
    purl_d = np.abs(v - 0.90) / 0.075
    purl_arch = np.sqrt(np.clip(1.0 - np.clip(purl_d, 0.0, 1.0) ** 2, 0.0, 1.0))
    purl_knot = 0.78 + 0.22 * np.cos(2.0 * math.pi * u * cycles)
    purl_cord = purl_arch * purl_knot * 0.96

    # Soft base folded cushion inside hem band
    cushion = 0.20 * np.maximum(0.0, np.sin(math.pi * v_norm)) ** 0.70 * band_env
    height = np.maximum.reduce([cushion + whip_lower * 0.52, cushion * 0.6 + whip_upper * 0.84, lock_line, purl_cord])
    height = np.clip(height, 0.0, 1.0)

    # G channel: AO = 1.0 outside hem margins, dark ONLY in crevices between threads & needle pits between loops!
    in_hem = _smoothstep(0.05, 0.15, v) * _smoothstep(0.99, 0.92, v)
    # Needle punctures sit between loop crossings (u*cycles mod 1 near 0.0, i.e., |phase-0.5| near 0.5)
    pit_u = np.minimum((u * cycles) % 1.0, 1.0 - ((u * cycles) % 1.0))
    needle_pit = np.exp(-(((v - 0.16) / 0.042) ** 2 + (pit_u / 0.12) ** 2))
    crevice_ao = 0.46 + 0.54 * height - 0.24 * needle_pit
    ao = np.clip(1.0 - in_hem * (1.0 - np.clip(crevice_ao, 0.22, 1.0)), 0.22, 1.0)

    # B channel: crisp scalloped purl silhouette envelope (fully covers purl at v=0.90 with visible loop ripple)
    scallop = 0.5 + 0.5 * np.cos(2.0 * math.pi * u * cycles)
    outer_edge = 0.945 + 0.040 * scallop
    cord_mask = _smoothstep(0.06, 0.15, v) * _smoothstep(outer_edge + 0.012, outer_edge - 0.012, v)

    out = np.stack([height, ao, np.clip(cord_mask, 0.0, 1.0)], axis=-1)
    return _downsample(out, size, size)


def generate_knit_loop(size: int = 256) -> np.ndarray:
    """Authentic interlocking V-shaped single-jersey weft-knit loops (8 wales x 8 courses).

    Each loop spans y in [-0.20, +1.22] (>1.4 course heights) so the rounded top head tucks
    behind the pinched legs of the course above, forming continuous nested V-columns with
    teardrop/diamond interstice pores (matching macro reference 夹指袜 (6).jpg right panel).
    """
    ss = 2
    h = w = size * ss
    u = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)[:, None]

    wales = 8
    courses = 8
    gu = (u * wales) % 1.0
    gv = (v * courses) % 1.0

    # Construct an authentic smooth, strictly non-self-intersecting single-jersey loop polyline
    # from piecewise cubic Hermite / smooth control points across x in [-0.5, +0.5], y in [-0.18, +1.22]:
    #   P0: (-0.50, -0.16) sinker bottom left (tucked behind previous loop)
    #   P1: (-0.28,  0.04) left foot rising forward (+Z) over previous head
    #   P2: (-0.17,  0.46) left V-leg leaning inward toward waist (high +Z!)
    #   P3: (-0.29,  0.96) left shoulder expanding into rounded head arch (dipping to -Z)
    #   P4: ( 0.00,  1.22) top head crown (recessed -Z, tucked cleanly behind next course's legs!)
    #   P5..P8: exact mirror on +x side!
    ctrl_x = np.array([-0.50, -0.34, -0.18, -0.27, -0.18, 0.00, 0.18, 0.27, 0.18, 0.34, 0.50], dtype=np.float32)
    ctrl_y = np.array([-0.16,  0.02,  0.44,  0.92,  1.15, 1.22, 1.15, 0.92, 0.44, 0.02, -0.16], dtype=np.float32)
    # Depth Z: legs at y=0.2..0.65 arch forward (0.95), head crown at y=1.15..1.22 tucks behind (0.44),
    # sinker at y=-0.16 tucks behind (0.48) so adjacent courses weave realistically over-and-under!
    ctrl_z = np.array([0.48,  0.76,  0.96,  0.64,  0.48, 0.44, 0.48, 0.64, 0.96, 0.76,  0.48], dtype=np.float32)

    # Catmull-Rom smooth interpolation across control points (zero sharp kinks, zero self-crossing!)
    pts_x, pts_y, pts_z = [], [], []
    n_ctrl = len(ctrl_x)
    sub = 6
    for i in range(n_ctrl - 1):
        p0x = ctrl_x[max(0, i - 1)]
        p1x = ctrl_x[i]
        p2x = ctrl_x[i + 1]
        p3x = ctrl_x[min(n_ctrl - 1, i + 2)]
        p0y = ctrl_y[max(0, i - 1)]
        p1y = ctrl_y[i]
        p2y = ctrl_y[i + 1]
        p3y = ctrl_y[min(n_ctrl - 1, i + 2)]
        p0z = ctrl_z[max(0, i - 1)]
        p1z = ctrl_z[i]
        p2z = ctrl_z[i + 1]
        p3z = ctrl_z[min(n_ctrl - 1, i + 2)]
        # Enforce periodic horizontal tangent at loop endpoints (-0.5, +0.5)
        if i == 0:
            p0x, p0y, p0z = -0.66, 0.02, 0.76
        if i == n_ctrl - 2:
            p3x, p3y, p3z = 0.66, 0.02, 0.76
        for s in range(sub):
            t = s / float(sub)
            t2, t3 = t * t, t * t * t
            def _cr(a, b, c, d):
                return 0.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3)
            pts_x.append(_cr(p0x, p1x, p2x, p3x))
            pts_y.append(_cr(p0y, p1y, p2y, p3y))
            pts_z.append(_cr(p0z, p1z, p2z, p3z))
    pts_x.append(float(ctrl_x[-1]))
    pts_y.append(float(ctrl_y[-1]))
    pts_z.append(float(ctrl_z[-1]))

    lx = np.asarray(pts_x, dtype=np.float32)
    ly = np.asarray(pts_y, dtype=np.float32)
    lz = np.asarray(pts_z, dtype=np.float32)
    dlx = np.gradient(lx)
    dly = np.gradient(ly)
    l_slope = np.clip(0.5 + 0.48 * (dlx / np.sqrt(dlx * dlx + dly * dly + 1e-8)), 0.0, 1.0)

    yarn_r = 0.125
    height = np.zeros((h, w), dtype=np.float32)
    density = np.zeros((h, w), dtype=np.float32)
    sheen_dir = np.full((h, w), 0.5, dtype=np.float32)

    # Sample overlapping neighbor courses (j_off in -1, 0, 1) and wales (i_off in -1, 0, 1)
    for j_off in (-1, 0, 1):
        py = gv - j_off
        for i_off in (-1, 0, 1):
            px = gu - 0.5 - i_off
            best_h = np.zeros((h, w), dtype=np.float32)
            best_d = np.full((h, w), 9.0, dtype=np.float32)
            best_s = np.full((h, w), 0.5, dtype=np.float32)
            for k in range(len(lx) - 1):
                d_seg, t_seg = _seg_dist(px, py, float(lx[k]), float(ly[k]), float(lx[k + 1]), float(ly[k + 1]))
                z_seg = lz[k] * (1.0 - t_seg) + lz[k + 1] * t_seg
                s_seg = l_slope[k] * (1.0 - t_seg) + l_slope[k + 1] * t_seg
                rn = np.clip(d_seg / yarn_r, 0.0, 1.0)
                profile = np.sqrt(np.clip(1.0 - rn * rn, 0.0, 1.0))
                cand_h = profile * z_seg
                closer = cand_h > best_h
                best_h = np.where(closer, cand_h, best_h)
                best_d = np.minimum(best_d, d_seg)
                best_s = np.where(closer, s_seg, best_s)
            over = best_h > height
            height = np.where(over, best_h, height)
            sheen_dir = np.where(over, best_s, sheen_dir)
            cand_dens = _smoothstep(yarn_r * 1.15, yarn_r * 0.52, best_d)
            density = np.maximum(density, cand_dens)

    # Fine filament micro-texture on yarn surface
    micro = _tile_noise(u, v, 32, 32, seed=23)
    height = np.clip(height * (0.92 + 0.12 * micro), 0.0, 1.0)
    # Clean teardrop/diamond pores drop down to 0.10 transmission floor
    density = np.clip(0.10 + 0.90 * density, 0.0, 1.0)

    out = np.stack([height, density, sheen_dir], axis=-1)
    return _downsample(out, size, size)


def _rounded_petal_sdf(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    angle: float,
    length: float,
    width: float,
    cupped: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Smooth cupped rose petal or botanical leaf SDF with ZERO sharp-tip pinch artifacts."""
    ca, sa = math.cos(angle), math.sin(angle)
    dx, dy = px - cx, py - cy
    lx = dx * ca + dy * sa
    ly = -dx * sa + dy * ca
    # Exact rounded-egg / cupped-petal implicit function (C1-smooth at both base and tip!)
    mid_x = 0.52 * length
    rx = 0.52 * length
    xn = (lx - mid_x) / max(rx, 1e-6)
    if cupped:
        # Cupped rose petal: wider near outer half (xn > 0), gently tapered near base (xn < 0)
        local_w = width * (0.86 + 0.24 * np.clip(xn, -1.0, 1.0))
        yn = ly / np.maximum(local_w, 1e-6)
        # Soft heart/rose dimple on outer rim
        dimple = 0.08 * np.exp(-((yn / 0.34) ** 2)) * _smoothstep(0.45, 1.0, xn)
        d_norm = np.sqrt(xn * xn + yn * yn) - (1.0 - dimple)
        sdf = d_norm * min(rx, width)
    else:
        # Botanical pointed leaf: graceful almond envelope with smooth rounded tip
        t = np.clip(lx / max(length, 1e-6), 0.0, 1.0)
        # Smooth almond width profile using sin(pi*t)^0.85, clamped smoothly at ends via elliptical cap
        env = width * (np.maximum(0.0, np.sin(math.pi * t)) ** 0.82)
        d_y = np.abs(ly) - env
        d_cap = np.maximum(-lx, lx - length)
        sdf = np.where(
            (d_y > 0.0) & (d_cap > 0.0),
            np.sqrt(d_y * d_y + d_cap * d_cap),
            np.maximum(d_y, d_cap),
        )
    t_ax = np.clip(lx / max(length, 1e-6), 0.0, 1.0)
    v_rad = np.clip(ly / max(width, 1e-6), -1.2, 1.2)
    return sdf, t_ax, v_rad


def _rose_medallion(
    u: np.ndarray,
    v: np.ndarray,
    cx: float,
    cy: float,
    radius: float,
    aspect: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Painter's-order layered French Chantilly rose blossom (opaque inner petals occlude outer petals)."""
    du = ((u - cx + 0.5) % 1.0) - 0.5
    dv = (v - cy) / aspect
    r = np.sqrt(du * du + dv * dv)
    ang = np.arctan2(dv, du)

    emb = np.zeros_like(u)
    alpha_occ = np.zeros_like(u)

    def _paint_petal(sdf, t_ax, v_rad, base_val, rim_val):
        nonlocal emb, alpha_occ
        fill = _smoothstep(0.0035, -0.0035, sdf)
        # Satin directional shading inside petal + raised cordonnet edge
        satin = base_val * (0.72 + 0.22 * np.sin(math.pi * t_ax) - 0.08 * np.abs(v_rad))
        cord = _smoothstep(0.0075, 0.0020, np.abs(sdf + 0.0025)) * rim_val
        petal_h = np.maximum(fill * satin, cord * _smoothstep(0.005, -0.001, sdf))
        # Painter's order: new inner petal OVERWRITES outer petal's interior & rim!
        cov = _smoothstep(0.0045, -0.0020, sdf)
        emb = emb * (1.0 - cov) + petal_h * cov
        alpha_occ = np.maximum(alpha_occ, cov)

    # Layer 1 (back): 5 broad rounded cupped outer petals (rich jet-black silk density!)
    for k in range(5):
        a = k * (2.0 * math.pi / 5.0) + 0.20
        sdf, t_ax, v_rad = _rounded_petal_sdf(du, dv, 0.0, 0.0, a, radius * 1.02, radius * 0.48, cupped=True)
        _paint_petal(sdf, t_ax, v_rad, 0.88, 0.98)

    # Layer 2 (mid): 5 staggered overlapping mid petals (cleanly occlude outer petal outlines!)
    for k in range(5):
        a = (k + 0.5) * (2.0 * math.pi / 5.0) + 0.20
        sdf, t_ax, v_rad = _rounded_petal_sdf(du, dv, 0.0, 0.0, a, radius * 0.70, radius * 0.36, cupped=True)
        _paint_petal(sdf, t_ax, v_rad, 0.93, 0.99)

    # Layer 3 (front center): tight rosebud cup + spiral cordonnet core
    bud_r = radius * 0.31
    bud_cov = _smoothstep(bud_r + 0.004, bud_r - 0.004, r)
    spiral_ring = _smoothstep(0.16, 0.03, np.abs((r / max(bud_r, 1e-5)) - 0.62 - 0.14 * np.sin(2.0 * ang)))
    core_dot = _smoothstep(radius * 0.12, radius * 0.04, r)
    bud_h = np.maximum(0.84 * bud_cov, np.maximum(spiral_ring * 0.98, core_dot * 1.0))
    emb = emb * (1.0 - bud_cov) + bud_h * bud_cov
    alpha_occ = np.maximum(alpha_occ, bud_cov)
    return emb, alpha_occ


def _hex_tulle(u: np.ndarray, v: np.ndarray, freq_u: float, aspect: float) -> np.ndarray:
    """True regular hexagonal Chantilly honeycomb tulle mesh (strictly periodic in U)."""
    sx = u * freq_u
    sy = v * (freq_u / aspect)
    s3 = math.sqrt(3.0)
    ax = (sx % 1.0) - 0.5
    ay = (sy % s3) - 0.5 * s3
    bx = ((sx + 0.5) % 1.0) - 0.5
    by = ((sy + 0.5 * s3) % s3) - 0.5 * s3
    use_a = (ax * ax + ay * ay) < (bx * bx + by * by)
    hx = np.abs(np.where(use_a, ax, bx))
    hy = np.abs(np.where(use_a, ay, by))
    d_center_to_edge = np.maximum(hx, hx * 0.5 + hy * (0.5 * s3))
    dist_to_wall = 0.5 - d_center_to_edge
    wall = _smoothstep(0.115, 0.045, dist_to_wall)
    knot = _smoothstep(0.14, 0.04, np.sqrt((hx - 0.5) ** 2 + (hy - 0.5 / s3) ** 2))
    return np.clip(np.maximum(wall * 0.88, knot), 0.0, 1.0)


def generate_french_lace(width: int = 512, height: int = 256) -> np.ndarray:
    """Seamless French Chantilly wide lace band (2 scalloped repeats across 512x256).

    v=1 is top scalloped cuff edge, v=0 is bottom scalloped transition into sheer thigh!
    R = 3D botanical embroidery + cordonnet relief
    G = Chantilly hexagonal tulle + embroidery alpha
    B = Dual scalloped silhouette with delicate picot eyelashes
    """
    ss = 2
    w, h = width * ss, height * ss
    u = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)[:, None]

    # Calibrated physical aspect for 10 scallops (~4.4cm/scallop, 2 scallops/tile = 8.8cm) over ~6.2cm band height:
    # aspect = W_phys / H_phys = 8.8 / 6.2 ≈ 1.42 so dv = (v-cy)/aspect makes 1:1 circular roses & equilateral hex tulle!
    aspect = 1.42
    p2 = u * 2.0

    # 1. Dual multi-lobed Chantilly scalloped silhouette (soft rounded picots, zero shark-tooth spikes!)
    arch_main = 0.5 - 0.5 * np.cos(2.0 * math.pi * p2)
    arch_lobe = 0.5 - 0.5 * np.cos(6.0 * math.pi * p2)
    arch_fine = 0.5 - 0.5 * np.cos(10.0 * math.pi * p2)
    top_curve = 0.845 + 0.088 * (np.maximum(0.0, arch_main) ** 0.82) + 0.024 * arch_lobe + 0.006 * arch_fine
    # Subtle soft rounded picot eyelashes (0.006 amplitude, gentle cos^1.6, never jagged sawtooth!)
    picot_top = 0.0065 * np.maximum(0.0, np.cos(2.0 * math.pi * u * 32.0)) ** 1.6

    bot_main = 0.5 - 0.5 * np.cos(2.0 * math.pi * (p2 + 0.5))
    bot_lobe = 0.5 - 0.5 * np.cos(6.0 * math.pi * (p2 + 0.5))
    bot_curve = 0.115 - 0.052 * (np.maximum(0.0, bot_main) ** 0.85) - 0.014 * bot_lobe

    top_mask = _smoothstep(top_curve + picot_top + 0.004, top_curve + picot_top - 0.003, v)
    # Bottom silhouette terminates RIGHT ON bot_border (no pale bare-tulle gap strip below bot_border!)
    bot_mask = _smoothstep(bot_curve - 0.004, bot_curve + 0.004, v)
    silhouette = np.clip(top_mask * bot_mask, 0.0, 1.0)

    # 2. Raised satin cordonnet borders hugging both top & bottom scallops
    top_border = _smoothstep(0.024, 0.006, np.abs(v - (top_curve - 0.015))) * (0.90 + 0.10 * np.sin(2.0 * math.pi * u * 64.0))
    bot_border = _smoothstep(0.024, 0.006, np.abs(v - (bot_curve + 0.012))) * (0.90 + 0.10 * np.sin(2.0 * math.pi * u * 64.0))
    inner_top = _smoothstep(0.009, 0.0025, np.abs(v - (top_curve - 0.050))) * 0.82
    inner_bot = _smoothstep(0.009, 0.0025, np.abs(v - (bot_curve + 0.046))) * 0.82
    picot_emb = _smoothstep(0.008, 0.002, np.abs(v - (top_curve + picot_top * 0.45))) * _smoothstep(0.25, 0.80, np.cos(2.0 * math.pi * u * 32.0))

    embroidery = np.maximum.reduce([top_border, bot_border, inner_top, inner_bot, picot_emb * 0.88])

    # 3. Flowing organic scrolling S-vines spanning ~58% of band height
    vine_upper = 0.51 + 0.165 * np.sin(2.0 * math.pi * p2 - 0.35) + 0.035 * np.sin(4.0 * math.pi * p2)
    vine_lower = 0.49 - 0.155 * np.sin(2.0 * math.pi * p2 + 0.35) - 0.030 * np.sin(4.0 * math.pi * p2)
    embroidery = np.maximum(embroidery, _smoothstep(0.011, 0.003, np.abs(v - vine_upper)) * 0.88)
    embroidery = np.maximum(embroidery, _smoothstep(0.010, 0.0028, np.abs(v - vine_lower)) * 0.84)

    # 4. Rich connected botanical leaves filling open tulle pockets harmoniously (~58% frieze height!)
    for cx_base in (0.25, 0.75):
        du = ((u - cx_base + 0.5) % 1.0) - 0.5
        dv = (v - 0.50) / aspect
        leaf_specs = (
            (-0.095,  0.042,  2.55, 0.095, 0.032),
            ( 0.095,  0.042,  0.59, 0.095, 0.032),
            (-0.095, -0.042, -2.55, 0.095, 0.032),
            ( 0.095, -0.042, -0.59, 0.095, 0.032),
            (-0.038,  0.088,  1.95, 0.072, 0.026),
            ( 0.038,  0.088,  1.19, 0.072, 0.026),
            (-0.040, -0.088, -1.95, 0.072, 0.026),
            ( 0.040, -0.088, -1.19, 0.072, 0.026),
        )
        for lx0, ly0, lang, llen, lwid in leaf_specs:
            lsdf, t_ax, v_rad = _rounded_petal_sdf(du, dv, lx0, ly0, lang, llen, lwid, cupped=False)
            lfill = _smoothstep(0.0035, -0.0035, lsdf)
            midrib = _smoothstep(0.18, 0.02, np.abs(v_rad)) * _smoothstep(0.08, 0.85, t_ax) * lfill
            lcord = _smoothstep(0.0065, 0.0018, np.abs(lsdf + 0.001)) * _smoothstep(0.004, -0.001, lsdf)
            leaf_h = np.maximum(lfill * (0.78 + 0.16 * np.abs(v_rad)), np.maximum(midrib * 0.94, lcord * 0.96))
            embroidery = np.maximum(embroidery, leaf_h)

    for cx_val in (0.0, 0.5):
        du = ((u - cx_val + 0.5) % 1.0) - 0.5
        dv = (v - 0.49) / aspect
        for lx0, ly0, lang, llen, lwid in (
            (-0.056,  0.046,  2.22, 0.072, 0.026),
            ( 0.056,  0.046,  0.92, 0.072, 0.026),
            (-0.056, -0.046, -2.22, 0.072, 0.026),
            ( 0.056, -0.046, -0.92, 0.072, 0.026),
        ):
            lsdf, t_ax, v_rad = _rounded_petal_sdf(du, dv, lx0, ly0, lang, llen, lwid, cupped=False)
            lfill = _smoothstep(0.003, -0.003, lsdf)
            lcord = _smoothstep(0.006, 0.0018, np.abs(lsdf + 0.001)) * _smoothstep(0.004, -0.001, lsdf)
            embroidery = np.maximum(embroidery, np.maximum(lfill * 0.80, lcord * 0.94))

    # Paint lush circular layered Chantilly roses ON TOP (fills ~56% band height cleanly!)
    for cx_base in (0.25, 0.75):
        r_emb, r_occ = _rose_medallion(u, v, cx_base, 0.50, radius=0.142, aspect=aspect)
        embroidery = embroidery * (1.0 - r_occ) + r_emb * r_occ
    for cx_val in (0.0, 0.5):
        r2_emb, r2_occ = _rose_medallion(u, v, cx_val, 0.49, radius=0.080, aspect=aspect)
        embroidery = embroidery * (1.0 - r2_occ) + r2_emb * r2_occ

    # Staggered hexagonal point d'esprit dots on open tulle
    dx_a = (u * 14.0) % 1.0 - 0.5
    dy_a = (v * 7.0) % 1.0 - 0.5
    dx_b = ((u * 14.0 + 0.5) % 1.0) - 0.5
    dy_b = ((v * 7.0 + 0.5) % 1.0) - 0.5
    dot_d = np.minimum(np.sqrt(dx_a * dx_a + dy_a * dy_a), np.sqrt(dx_b * dx_b + dy_b * dy_b))
    dots = _smoothstep(0.10, 0.035, dot_d) * 0.72 * _smoothstep(0.18, 0.28, v) * _smoothstep(0.82, 0.72, v)
    embroidery = np.maximum(embroidery, dots)

    thread_tex = _tile_noise(u, v, 64, 32, seed=37)
    embroidery = np.clip(embroidery * (0.92 + 0.12 * thread_tex) * silhouette, 0.0, 1.0)

    # 5. Equilateral Chantilly hexagonal tulle mesh (freq_u=28, aspect=0.70 -> crisp visible honeycombs!)
    tulle = _hex_tulle(u, v, freq_u=28.0, aspect=aspect) * silhouette
    # Rich smoky tulle (0.18 veil + 0.62 filaments) & deep opaque embroidery (0.97) for Cycles/EEVEE parity!
    tulle_alpha = np.maximum(0.18 * silhouette, tulle * 0.62)
    lace_alpha = np.clip(np.maximum(tulle_alpha, embroidery * 0.97) * silhouette, 0.0, 1.0)
    relief = np.clip(np.maximum(embroidery, tulle * 0.26), 0.0, 1.0)

    out = np.stack([relief, lace_alpha, silhouette], axis=-1)
    return _downsample(out, height, width)


def generate_tear_ladder(size: int = 512) -> np.ndarray:
    """High-detail vertical stocking ladder run + central jagged frayed rip (512x512).

    R = horizontal weft float rungs + tapered ladder track (cleanly masked OUT of the open rip hole!)
    G = twin dark rolled vertical border rails + curled rip cord rim (open cleanly at ladder mouths!)
    B = organic jagged hoop-tension perforation with curved sagging frayed fibers
    """
    ss = 2
    h = w = size * ss
    u = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)[:, None]

    cx = u - 0.5
    cy = v - 0.5
    abs_y = np.abs(cy)

    n_low = _tile_noise(u, v, 6, 8, seed=51) - 0.5
    n_mid = _tile_noise(u, v, 18, 24, seed=52) - 0.5
    n_hi = _tile_noise(u, v, 56, 72, seed=53) - 0.5
    n_fine = _tile_noise(u, v, 128, 128, seed=54) - 0.5

    wx = cx + 0.010 * n_low + 0.003 * n_mid
    abs_wx = np.abs(wx)

    # Smooth stairstep taper (knit-wale step-downs without blocky pixel jaggies!)
    y_norm = np.clip(abs_y / 0.45, 0.0, 1.0)
    steps = y_norm * 7.0
    smooth_step = (np.floor(steps) + _smoothstep(0.18, 0.82, steps % 1.0)) / 7.0
    step_y = 0.65 * y_norm + 0.35 * smooth_step
    ladder_half_w = 0.014 + 0.045 * np.power(np.clip(1.0 - step_y, 0.0, 1.0), 1.35) + 0.010 * n_mid
    in_y = _smoothstep(0.47, 0.42, abs_y)
    track_mask = _smoothstep(ladder_half_w + 0.005, ladder_half_w - 0.005, abs_wx) * in_y

    # 1. Central asymmetric jagged hoop-tension rip perforation (B channel — organic angled tear, never symmetric oval!)
    rx, ry = 0.19, 0.104
    cy_skew = cy + 0.24 * wx + 0.038 * n_low
    d_ell = np.sqrt((wx / rx) ** 2 + (cy_skew / ry) ** 2)
    fray_jag = 0.36 * n_low + 0.24 * n_mid + 0.16 * n_hi + 0.07 * n_fine
    d_rip = d_ell + fray_jag
    raw_hole = _smoothstep(1.02, 0.88, d_rip)

    # Delicate curved frayed wisps bridging near the jagged rip corners (NOT straight barcode scanlines!)
    sag = 0.022 * (1.0 - np.clip(abs_wx / 0.22, 0.0, 1.0) ** 2) + 0.015 * n_low
    wisp_phase = ((v + sag + 0.010 * n_mid) * 30.0) % 1.0
    wisp_thin = _smoothstep(0.11, 0.025, np.abs(wisp_phase - 0.5))
    wisp_clump = _smoothstep(0.12, 0.34, n_mid + 0.65 * n_hi)
    near_rim = _smoothstep(0.56, 0.90, d_rip) * raw_hole
    stray_wisps = wisp_thin * wisp_clump * near_rim * 0.82
    b_channel = np.clip(raw_hole * (1.0 - stray_wisps), 0.0, 1.0)

    # 2. Horizontal weft float rungs (R channel) — CLEANLY MASKED OUT inside the open rip!
    bow = 0.008 * (1.0 - np.clip(abs_wx / np.maximum(ladder_half_w, 0.01), 0.0, 1.0) ** 2)
    rung_phase = ((v + bow + 0.010 * n_mid + 0.011 * n_low) * 78.0) % 1.0
    d_rung = np.abs(rung_phase - 0.5) * 2.0
    rung_profile = np.sqrt(np.clip(1.0 - np.clip(d_rung / 0.40, 0.0, 1.0) ** 2, 0.0, 1.0))
    rung_id = np.floor((v + 0.003 * n_mid) * 78.0) / 78.0
    rung_var = 0.59 + 0.41 * _tile_noise(np.full_like(u, 0.25), rung_id, 4, 48, seed=61)
    # Suppress intact rungs inside the rip hole (keep only tiny fading stubs right at rip mouth)
    hole_clear = 1.0 - _smoothstep(0.98, 0.84, d_rip)
    track_clean = track_mask * hole_clear
    r_channel = np.clip(track_clean * (0.24 + 0.76 * rung_profile * rung_var), 0.0, 1.0)

    # 3. G channel: smooth twin dark rolled vertical border rails + tight curled rip rim OPEN at ladder mouths!
    rail_d = np.abs(abs_wx - (ladder_half_w + 0.007))
    rail_arch = np.sqrt(np.clip(1.0 - np.clip(rail_d / 0.008, 0.0, 1.0) ** 2, 0.0, 1.0)) * in_y
    rail_twist = 0.90 + 0.10 * np.sin(v * 78.0 * 2.0 * math.pi)
    ladder_rails = rail_arch * rail_twist * hole_clear

    rim_t = np.clip((d_rip - 0.94) / 0.20, 0.0, 1.0)
    rim_arch = np.sin(math.pi * rim_t) * _smoothstep(0.92, 0.97, d_rip) * _smoothstep(1.16, 1.10, d_rip)
    # Open the rolled rim cleanly where the rip enters the vertical ladder track so rails flow seamlessly!
    mouth_open = 1.0 - track_mask * 0.92
    rim_cord = rim_arch * (0.88 + 0.12 * n_hi) * (1.0 - b_channel * 0.9) * mouth_open

    g_channel = np.clip(np.maximum(ladder_rails * 0.54, rim_cord), 0.0, 1.0)

    out = np.stack([r_channel, g_channel, b_channel], axis=-1)
    return _downsample(out, size, size)


def main() -> None:
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    specs = (
        ("overlock_stitch_256.png", generate_overlock_stitch, 256),
        ("knit_loop_256.png", generate_knit_loop, 256),
        ("french_lace_512x256.png", generate_french_lace, (512, 256)),
        ("tear_ladder_512.png", generate_tear_ladder, 512),
    )
    total_bytes = 0
    for filename, fn, dims in specs:
        arr = fn(*dims) if isinstance(dims, tuple) else fn(dims)
        out_path = TEX_DIR / filename
        _save_png(arr, out_path)
        total_bytes += out_path.stat().st_size
    print(f"Total textures size: {total_bytes:,} B ({total_bytes / 1024.0:.1f} KB)")


if __name__ == "__main__":
    main()
