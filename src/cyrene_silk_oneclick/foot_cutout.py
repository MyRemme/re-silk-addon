"""Anatomical foot anchor detection, metric SDF cutouts, hem arc-length, and 3D piping GN."""

from __future__ import annotations

import math
from array import array
from typing import Iterable

import bmesh
import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree


# Individual attributes kept for inspection/GN/backward compatibility:
SANDAL_SDF_ATTR = "RE_Sandal_SDF"
THONG_SDF_ATTR = "RE_Thong_SDF"
HEM_ARC_ATTR = "RE_Hem_Arc"
IS_PIPING_ATTR = "RE_Is_Piping"
PIPE_V_ATTR = "RE_Pipe_V"
TOE_COORD_ATTR = "RE_Toe_Coord"
TOE_SIDE_ATTR = "RE_Toe_Side"

# Packed attributes read by shaders (cuts 7 shader attribute slots down to 2 for EEVEE Next!):
#   RE_Cutout_SDF (FLOAT_COLOR / RGBA): R=sandal_sdf, G=thong_sdf, B=toe panel X, A=toe_coord
#   RE_Hem_Data   (FLOAT_VECTOR / XYZ): X=hem_arc, Y=is_piping, Z=toe panel Y or pipe_v
CUTOUT_SDF_PACKED_ATTR = "RE_Cutout_SDF"
HEM_DATA_PACKED_ATTR = "RE_Hem_Data"

PIPING_MOD_NAME = "RE_丝袜实体锁边"
PIPING_GN_NAME = "RE_丝袜实体包边V24"
PIPING_GN_VERSION = "2.4.11"

TOE_COORD_VERSION = 9
TOE_COORD_VERSION_KEY = "re_silk_toe_coord_version"


def _clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else (hi if value > hi else value)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) <= 1e-12:
        return 1.0 if x >= edge1 else 0.0
    t = _clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _smin(a: float, b: float, k: float) -> float:
    if k <= 1e-9:
        return a if a < b else b
    h = _clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b * (1.0 - h) + a * h - k * h * (1.0 - h)


def _smax(a: float, b: float, k: float) -> float:
    return -_smin(-a, -b, k)


def _connected_components(items: Iterable[int], neighbors) -> Iterable[list[int]]:
    unseen = set(items)
    for seed in items:
        if seed not in unseen:
            continue
        unseen.remove(seed)
        comp = [seed]
        for item in comp:
            for nb in neighbors(item):
                if nb in unseen:
                    unseen.remove(nb)
                    comp.append(nb)
        yield comp


def _find_source_body_points(obj) -> list[Vector]:
    """Return rest-space vertices of the underlying body mesh (if present) for exact 5-toe cleft detection."""
    source_name = obj.get("re_silk_source_body") if hasattr(obj, "get") else None
    body = bpy.data.objects.get(source_name) if source_name else None
    if body is None or body.type != "MESH" or body == obj:
        for mod_name in ("RE_Web_Fit", "RE_Pose_Refit"):
            mod = obj.modifiers.get(mod_name)
            if mod is not None and mod.type == "SHRINKWRAP" and mod.target and mod.target.type == "MESH" and mod.target != obj:
                body = mod.target
                break
    if body is None or body.type != "MESH" or body == obj:
        arm = next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object is not None), None)
        best = None
        best_verts = len(obj.data.vertices)
        for cand in bpy.data.objects:
            if cand == obj or cand.type != "MESH":
                continue
            if arm is not None and any(m.type == "ARMATURE" and m.object == arm for m in cand.modifiers):
                n_verts = len(cand.data.vertices)
                if n_verts > best_verts:
                    best = cand
                    best_verts = n_verts
        body = best
    if body is None or body.type != "MESH":
        return []
    to_local = obj.matrix_world.inverted_safe() @ body.matrix_world
    return [to_local @ v.co for v in body.data.vertices]


def _detect_toe_cleft(
    local_samples: list[tuple[float, float, float]],
    body_local: list[tuple[float, float, float]],
    foot_len: float,
    u_sole: float,
) -> tuple[float, float, float, float, float]:
    """Locate 2nd-3rd toe cleft from forefoot silhouette concavity (never hardcoded 0.40).

    Returns (m_cleft, a_cleft, m_lat_ff, m_med_ff, a_hallux_tip).
    Input tuples are (a_rel, m_medial, u_height) where positive m_medial points medially (big toe side).
    """
    src = body_local if len(body_local) >= 60 else local_samples
    ff = [(a, m, u) for a, m, u in src if a >= 0.62 * foot_len and u <= u_sole + 0.36 * foot_len]
    if len(ff) < 12:
        ff = [(a, m, u) for a, m, u in local_samples if a >= 0.55 * foot_len]
    if not ff:
        return 0.0, 0.82 * foot_len, -0.03, 0.03, foot_len

    m_lat_ff = min(m for _, m, _ in ff)
    m_med_ff = max(m for _, m, _ in ff)
    w_ff = max(m_med_ff - m_lat_ff, 1e-4)

    n_bins = 24
    front_ext: list[float | None] = [None] * n_bins
    bin_m = [m_med_ff - (i + 0.5) * w_ff / n_bins for i in range(n_bins)]
    for a, m, _ in ff:
        frac_from_med = _clamp((m_med_ff - m) / w_ff, 0.0, 0.999999)
        idx = int(frac_from_med * n_bins)
        cur = front_ext[idx]
        if cur is None or a > cur:
            front_ext[idx] = a

    valid_idxs = [i for i, v in enumerate(front_ext) if v is not None]
    best_idx = None
    if len(valid_idxs) >= 4:
        for i in range(n_bins):
            if front_ext[i] is None:
                left = max((j for j in valid_idxs if j < i), default=valid_idxs[0])
                right = min((j for j in valid_idxs if j > i), default=valid_idxs[-1])
                if left == right:
                    front_ext[i] = front_ext[left]
                else:
                    t = (i - left) / (right - left)
                    front_ext[i] = front_ext[left] * (1.0 - t) + front_ext[right] * t

        # Strictly search the anatomical 2nd-3rd cleft band (41%..64% inward from medial border)
        # matching toe_web.py's measured interdigital channel between digits II and III.
        b_lo = max(9, int(0.41 * n_bins))
        b_hi = min(n_bins - 4, int(0.64 * n_bins))
        best_depth = 0.0
        min_depth = 0.0018 * (foot_len / 0.21)
        for b in range(b_lo, b_hi + 1):
            peak_med = max(front_ext[max(1, b - 4):b])
            peak_lat = max(front_ext[b + 1:min(n_bins, b + 5)])
            valley_ref = min(peak_med, peak_lat)
            depth = valley_ref - front_ext[b]
            if depth > best_depth:
                best_depth = depth
                best_idx = b

        if best_idx is not None and best_depth >= min_depth:
            y_l = front_ext[best_idx - 1]
            y_c = front_ext[best_idx]
            y_r = front_ext[best_idx + 1]
            denom = y_l - 2.0 * y_c + y_r
            shift = _clamp(0.5 * (y_l - y_r) / denom, -0.45, 0.45) if abs(denom) > 1e-8 else 0.0
            m_cleft = bin_m[best_idx] - shift * (w_ff / n_bins)
        else:
            best_idx = None
            peak_a = max(front_ext[i] for i in valid_idxs)
            med_peak_bins = [i for i in range(n_bins // 2) if front_ext[i] >= peak_a - 0.04 * foot_len]
            if med_peak_bins:
                hallux_mid = med_peak_bins[0] + 0.54 * (med_peak_bins[-1] - med_peak_bins[0])
                cleft_frac = _clamp((hallux_mid + 0.5) / n_bins + 0.30, 0.47, 0.58)
            else:
                cleft_frac = 0.535
            m_cleft = m_med_ff - cleft_frac * w_ff
    else:
        m_cleft = m_med_ff - 0.535 * w_ff

    hallux_pts = [a for a, m, _ in ff if m >= m_cleft]
    a_hallux_tip = max(hallux_pts) if hallux_pts else foot_len

    # Estimate true interdigital web base depth from cleft geometry (sits ~16% behind toe tip,
    # right where the 2nd & 3rd toes separate — never overshooting onto the plantar toe pad!).
    if best_idx is not None and front_ext[best_idx] is not None:
        a_valley = float(front_ext[best_idx])
        a_cleft = _clamp(min(a_valley - 0.125 * foot_len, a_hallux_tip - 0.155 * foot_len), 0.75 * foot_len, 0.84 * foot_len)
    else:
        a_cleft = _clamp(a_hallux_tip - 0.160 * foot_len, 0.75 * foot_len, 0.84 * foot_len)
    return m_cleft, a_cleft, m_lat_ff, m_med_ff, a_hallux_tip


def _compute_foot_sdfs(
    points: list[Vector],
    normals: list[Vector],
    foot_verts: list[int],
    ankle_verts: list[int],
    origin: Vector,
    base: float,
    leg_span: float,
    center: Vector,
    body_points: list[Vector],
    sandal_sdf: array,
    thong_sdf: array,
    toe_coord: array,
    toe_side: array,
    panel: array,
) -> None:
    """Compute metric SDFs (meters: <0 fabric, =0 edge, >0 bare skin) for one foot."""
    offsets = [points[i] - origin for i in foot_verts]
    offsets_xy = [Vector((o.x, o.y, 0.0)) for o in offsets]
    furthest_idx = max(range(len(foot_verts)), key=lambda k: offsets_xy[k].length_squared)
    furthest = offsets_xy[furthest_idx]
    if furthest.length_squared <= 1e-16:
        return

    forward_xy = sum(offsets_xy, Vector()) / len(offsets_xy)
    symmetric = forward_xy.length < 0.08 * furthest.length
    if symmetric:
        direction = furthest.normalized()
        rear = min(o.dot(direction) for o in offsets_xy)
        symmetric = -rear >= 0.9 * furthest.length
        forward_xy = Vector((0.0, -1.0, 0.0)) if symmetric else direction
    else:
        forward_xy.normalize()

    xy_along = [o.dot(forward_xy) for o in offsets_xy]
    xy_min, xy_max = min(xy_along), max(xy_along)
    foot_len_xy = max(xy_max - xy_min, 1e-4)
    rear_z = sorted(points[foot_verts[k]].z for k in range(len(foot_verts)) if xy_along[k] <= xy_min + 0.30 * foot_len_xy)
    front_z = sorted(points[foot_verts[k]].z for k in range(len(foot_verts)) if xy_along[k] >= xy_max - 0.30 * foot_len_xy)
    heel_sole_z = rear_z[max(0, len(rear_z) // 10)] if rear_z else base
    toe_sole_z = front_z[max(0, len(front_z) // 10)] if front_z else base
    heel_drop = heel_sole_z - toe_sole_z
    if heel_drop > 0.03 * foot_len_xy:
        slope_vec = forward_xy * (0.70 * foot_len_xy) + Vector((0.0, 0.0, -heel_drop))
        forward = slope_vec.normalized() if abs(slope_vec.normalized().z) < 0.72 else forward_xy
    else:
        forward = forward_xy

    side_axis = Vector((0.0, 0.0, 1.0)).cross(forward_xy)
    side_axis = side_axis.normalized() if side_axis.length > 1e-6 else Vector((1.0, 0.0, 0.0))
    medial_sign = 1.0 if (center - origin).dot(side_axis) >= 0.0 else -1.0
    medial = side_axis * medial_sign
    up = side_axis.cross(forward)
    if up.z < 0.0:
        up = -up
    up = up.normalized() if up.length > 1e-6 else Vector((0.0, 0.0, 1.0))

    all_local_verts = sorted(set(foot_verts) | set(ankle_verts))
    raw_a = {i: (points[i] - origin).dot(forward) for i in all_local_verts}
    raw_m = {i: (points[i] - origin).dot(medial) for i in all_local_verts}
    raw_u = {i: (points[i] - origin).dot(up) for i in all_local_verts}

    a_rear = min(raw_a[i] for i in foot_verts)
    a_tip = max(raw_a[i] for i in foot_verts)
    foot_len = max(a_tip - a_rear, 1e-4)
    u_sole = min(raw_u[i] for i in foot_verts)
    m_vals = [raw_m[i] for i in foot_verts]
    m_lat_all, m_med_all = min(m_vals), max(m_vals)
    foot_w = max(m_med_all - m_lat_all, 1e-4)

    foot_scale = _clamp(foot_len / 0.21, 0.74, 1.25)

    ankle_a_vals = [raw_a[i] - a_rear for i in ankle_verts]
    ankle_m_vals = [raw_m[i] for i in ankle_verts]
    ankle_u_vals = [raw_u[i] for i in ankle_verts]
    a_ankle_front = max(ankle_a_vals) if ankle_a_vals else 0.44 * foot_len
    m_ankle = (sum(ankle_m_vals) / len(ankle_m_vals)) if ankle_m_vals else 0.5 * (m_lat_all + m_med_all)
    ankle_h = min(
        (min(ankle_u_vals) - u_sole) if ankle_u_vals else 0.42 * foot_len,
        0.46 * foot_len,
    )
    ankle_h = max(ankle_h, 0.28 * foot_len)

    heel_pts = [i for i in foot_verts if (raw_a[i] - a_rear) <= 0.26 * foot_len]
    m_heel = (sum(raw_m[i] for i in heel_pts) / len(heel_pts)) if heel_pts else m_ankle

    local_samples = [(raw_a[i] - a_rear, raw_m[i], raw_u[i]) for i in foot_verts]
    body_local = []
    if body_points:
        pad = 0.015
        for bp in body_points:
            d = bp - origin
            a_b = d.dot(forward) - a_rear
            if -pad <= a_b <= foot_len + pad:
                m_b = d.dot(medial)
                if m_lat_all - pad <= m_b <= m_med_all + pad:
                    u_b = d.dot(up)
                    if u_sole - pad <= u_b <= u_sole + ankle_h + 0.04:
                        body_local.append((a_b, m_b, u_b))
    m_cleft_det, a_cleft, m_lat_ff, m_med_ff, _ = _detect_toe_cleft(local_samples, body_local, foot_len, u_sole)
    # Keep the coarse strap centered near digits II and III; web fit below overrides with measured walls.
    w_ff_span = max(m_med_ff - m_lat_ff, 1e-4)
    m_cleft = _clamp(m_cleft_det, m_med_ff - 0.62 * w_ff_span, m_med_ff - 0.44 * w_ff_span)
    m_mid_ff = 0.5 * (m_lat_ff + m_med_ff)
    m_half_ff = max(0.5 * (m_med_ff - m_lat_ff), 1e-4)

    n_slices = 12
    slice_umin: list[float | None] = [None] * n_slices
    slice_umax: list[float | None] = [None] * n_slices
    for a_r, _, u_v in local_samples:
        if u_v > u_sole + 0.60 * foot_len:
            continue
        si = int(_clamp(a_r / foot_len, 0.0, 0.9999) * n_slices)
        if slice_umin[si] is None or u_v < slice_umin[si]:
            slice_umin[si] = u_v
        if slice_umax[si] is None or u_v > slice_umax[si]:
            slice_umax[si] = u_v

    def _interp_slice(arr_vals, fallback):
        valid = [k for k, val in enumerate(arr_vals) if val is not None]
        if not valid:
            return [fallback] * n_slices
        res = list(arr_vals)
        for k in range(n_slices):
            if res[k] is None:
                l = max((j for j in valid if j < k), default=valid[0])
                r = min((j for j in valid if j > k), default=valid[-1])
                res[k] = res[l] if l == r else res[l] + (res[r] - res[l]) * ((k - l) / (r - l))
        return res

    s_umin = _interp_slice(slice_umin, u_sole)
    s_umax = _interp_slice(slice_umax, u_sole + 0.04)

    def _u_mid_at(a_r: float) -> tuple[float, float]:
        pos = _clamp(a_r / foot_len, 0.0, 1.0) * (n_slices - 1)
        i0 = int(math.floor(pos))
        i1 = min(n_slices - 1, i0 + 1)
        t = pos - i0
        lo_u = s_umin[i0] * (1.0 - t) + s_umin[i1] * t
        hi_u = s_umax[i0] * (1.0 - t) + s_umax[i1] * t
        return lo_u + 0.44 * max(hi_u - lo_u, 0.008), max(hi_u - lo_u, 0.008)

    a_start_coord = max(0.28 * foot_len, a_ankle_front * 0.58)
    if symmetric:
        a_start_coord = 0.35 * foot_len
    a_span_coord = max(foot_len - a_start_coord, 1e-4)

    # Calibrated Style 1 (Thong) geometry matching 夹指袜 (2)-(8).jpg:
    # - Broad concave V-hood dorsal Y-tongue (~5.5cm at anterior ankle -> ~8.4mm diving cleanly into 2nd-3rd cleft)
    # - Smooth rounded spoon heel cup (rear ~30% at center, curving gracefully back around sides)
    # - Unbroken plantar sole strap (~13mm at heel flare -> ~9mm mid-arch -> ~7.5mm into 2nd-3rd cleft)
    a_tongue_start = _clamp(a_ankle_front * 0.84, 0.28 * foot_len, 0.45 * foot_len)
    w_tongue_start = 0.0275 * foot_scale
    w_tongue_tip = 0.0036 * foot_scale
    a_heel_cup = 0.305 * foot_len
    u_arch_apex = u_sole + 0.64 * ankle_h
    a_heel_join = 0.250 * foot_len

    # Style 0 (Sandal smooth U-cut): oblique metatarsal cut with flat-bottomed concave dorsal U (ZERO ^ beak!).
    a_sandal_base = 0.63 * foot_len

    for idx in all_local_verts:
        a_r = raw_a[idx] - a_rear
        m_v = raw_m[idx]
        u_v = raw_u[idx]
        n_up = normals[idx].dot(up)
        u_mid, u_thick = _u_mid_at(a_r)

        dorsal_metric = (u_v - u_mid) / max(u_thick * 0.5, 0.006)
        dorsal_w = _smoothstep(-0.35, 0.35, 0.55 * n_up + 0.65 * dorsal_metric)
        # Fully saturated dorsal weight across top of foot for Sandal U-cut so it never forms a central ridge/beak!
        dorsal_w_flat = _smoothstep(-0.45, 0.05, 0.55 * n_up + 0.65 * dorsal_metric)
        s_norm = _clamp((m_v - m_mid_ff) / m_half_ff, -1.0, 1.0)
        m_heel_norm = _clamp((m_v - m_heel) / max(0.5 * foot_w, 1e-4), -1.2, 1.2)

        # ------------------------------------------------------------------
        # Legacy RE_Toe_Coord [0, 1] & RE_Toe_Side [-1, 1]
        # ------------------------------------------------------------------
        if a_r > a_start_coord and u_v < u_sole + ankle_h + 0.03:
            u_plateau_legacy = _smoothstep(1.0, 0.22, abs(s_norm))
            u_scoop_norm = 0.025 * a_span_coord * dorsal_w_flat * u_plateau_legacy
            eff_a = a_r - 0.13 * (m_v - m_mid_ff) + u_scoop_norm
            lin = _clamp((eff_a - a_start_coord) / a_span_coord, 0.0, 1.0)
            if lin > toe_coord[idx]:
                toe_coord[idx] = lin
                toe_side[idx] = s_norm
                # A separate fine-gauge toe panel avoids the conformal UV pole.
                # Fan out the dorsal grid as it rolls over the front and sides.
                drop = _clamp((u_mid - u_v) / max(.018, foot_w * .34), -.65, .65)
                panel[2 * idx] = (m_v - m_mid_ff) * (1.17 + .42 * drop)
                panel[2 * idx + 1] = (a_r - .69 * foot_len) * (1.17 + .48 * drop)

        # ------------------------------------------------------------------
        # Style 0: Pure C-infinity smooth concave Sandal U-cut (ZERO ^ beak!)
        # ------------------------------------------------------------------
        a_sandal_edge = a_sandal_base + 0.10 * (m_v - m_mid_ff) + 0.0075 * foot_scale * (s_norm * s_norm)
        sdf_sandal = a_r - a_sandal_edge
        ankle_fade = _smoothstep(u_sole + 0.82 * ankle_h, u_sole + 1.04 * ankle_h, u_v)
        if ankle_fade > 0.0:
            sdf_sandal = sdf_sandal * (1.0 - ankle_fade) + min(sdf_sandal, -0.05) * ankle_fade

        # ------------------------------------------------------------------
        # Style 1: Thong Y-tongue + Spoon Heel Cup + Continuous Plantar Sole Strap
        # ------------------------------------------------------------------
        h_norm = _clamp((u_v - u_sole) / max(ankle_h, 0.02), 0.0, 1.5)
        sdf_leg = u_arch_apex - u_v
        # Smooth oval spoon heel cup wrapping heel pad (no boxy flat edge or protruding side ears!).
        heel_oval = 0.022 * foot_scale * (1.0 - dorsal_w) * (m_heel_norm * m_heel_norm)
        side_arch_curve = 0.016 * foot_scale * (h_norm ** 1.3)
        a_heel_edge = a_heel_cup + side_arch_curve - heel_oval
        sdf_heel = a_r - a_heel_edge
        sdf_cup = _smin(sdf_leg, sdf_heel, 0.018 * foot_scale)

        # Dorsal Y-tongue: broad concave V-hood sweeping cleanly down instep into 2nd-3rd toe web!
        t_d = _clamp((a_r - a_tongue_start) / max(a_cleft - a_tongue_start, 1e-4), 0.0, 1.0)
        m_d_center = m_ankle + (m_cleft - m_ankle) * (t_d ** 1.15)
        w_d = w_tongue_tip + (w_tongue_start - w_tongue_tip) * ((1.0 - t_d) ** 1.35)
        d_d_lat = abs(m_v - m_d_center) - w_d
        # Dive straight into interdigital web (no hairpin U-turn sitting on top of dorsal toes!).
        d_d_front = a_r - (a_cleft + 0.0035 * foot_scale)
        d_d_rear = (a_tongue_start - 0.018 * foot_scale) - a_r
        cleft_wrap_d = _smoothstep(0.76, 0.96, t_d)
        d_d_surf = (u_mid - u_v) * 1.40 - cleft_wrap_d * 0.032 * foot_scale
        sdf_dorsal_tongue = _smax(
            d_d_lat,
            _smax(d_d_front, _smax(d_d_rear, d_d_surf, 0.004 * foot_scale), 0.004 * foot_scale),
            0.0035 * foot_scale,
        )

        # Continuous Plantar Sole Strap: sleek Ref-7 profile with natural heel-to-arch concave flare!
        t_s = _clamp((a_r - a_heel_join) / max(a_cleft - a_heel_join, 1e-4), 0.0, 1.0)
        m_s_center = m_heel + (m_cleft - m_heel) * t_s
        tip_taper = 1.0 - 0.16 * _smoothstep(0.84, 1.0, t_s)
        heel_flare = 0.0030 * ((1.0 - t_s) ** 2.0)
        w_s = (0.0041 - 0.0024 * t_s + heel_flare) * tip_taper * foot_scale
        d_s_lat = abs(m_v - m_s_center) - w_s
        d_s_front = a_r - (a_cleft + 0.0025 * foot_scale)
        d_s_rear = (a_heel_join - 0.018 * foot_scale) - a_r
        cleft_wrap_s = _smoothstep(0.76, 0.95, t_s)
        d_s_surf = (u_v - (u_mid + 0.0045 * foot_scale)) * 1.25 - cleft_wrap_s * 0.032 * foot_scale
        sdf_sole_strap = _smax(
            d_s_lat,
            _smax(d_s_front, _smax(d_s_rear, d_s_surf, 0.0030 * foot_scale), 0.0030 * foot_scale),
            0.0020 * foot_scale,
        )

        # Smooth generous sewing fillets fusing sole strap + dorsal tongue + spoon heel cup!
        sdf_straps = _smin(sdf_dorsal_tongue, sdf_sole_strap, 0.005 * foot_scale)
        sdf_thong = _smin(sdf_cup, sdf_straps, 0.020 * foot_scale)

        # ------------------------------------------------------------------
        if sdf_sandal > sandal_sdf[idx]:
            sandal_sdf[idx] = sdf_sandal
        if sdf_thong > thong_sdf[idx]:
            thong_sdf[idx] = sdf_thong


def _compute_hem_arc_from_sdf(points: list[Vector], faces: list[tuple[int, ...]], sdf_vals: array) -> array:
    """Extract marching zero-crossing contour loops from SDF and project metric arc length to vertices."""
    n_verts = len(points)
    hem_arc = array("f", [0.0]) * n_verts
    if n_verts == 0 or not faces:
        return hem_arc

    edge_point: dict[tuple[int, int], int] = {}
    contour_pts: list[Vector] = []
    adj: list[list[int]] = []

    def _get_crossing(a: int, b: int) -> int:
        key = (a, b) if a < b else (b, a)
        existing = edge_point.get(key)
        if existing is not None:
            return existing
        sa, sb = sdf_vals[a], sdf_vals[b]
        denom = sa - sb
        t = _clamp(sa / denom, 0.0, 1.0) if abs(denom) > 1e-12 else 0.5
        pt = points[a].lerp(points[b], t)
        pid = len(contour_pts)
        contour_pts.append(pt)
        adj.append([])
        edge_point[key] = pid
        return pid

    for poly in faces:
        if len(poly) < 3:
            continue
        v0 = poly[0]
        for k in range(1, len(poly) - 1):
            tri = (v0, poly[k], poly[k + 1])
            crossings = []
            for e0, e1 in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                s0, s1 = sdf_vals[e0], sdf_vals[e1]
                if (s0 <= 0.0 < s1) or (s1 <= 0.0 < s0):
                    crossings.append(_get_crossing(e0, e1))
            if len(crossings) == 2 and crossings[0] != crossings[1]:
                p0, p1 = crossings
                if p1 not in adj[p0]:
                    adj[p0].append(p1)
                if p0 not in adj[p1]:
                    adj[p1].append(p0)

    if not contour_pts:
        return hem_arc

    arc_vals = [0.0] * len(contour_pts)
    visited = [False] * len(contour_pts)
    order = sorted(range(len(contour_pts)), key=lambda i: len(adj[i]))
    for start in order:
        if visited[start] or not adj[start]:
            continue
        cur = start
        prev = -1
        dist = 0.0
        while True:
            visited[cur] = True
            arc_vals[cur] = dist
            nxt = None
            for nb in adj[cur]:
                if nb != prev and not visited[nb]:
                    nxt = nb
                    break
            if nxt is None:
                break
            dist += (contour_pts[nxt] - contour_pts[cur]).length
            prev = cur
            cur = nxt

    kd = KDTree(len(contour_pts))
    for i, pt in enumerate(contour_pts):
        kd.insert(pt, i)
    kd.balance()

    for idx, pt in enumerate(points):
        if abs(sdf_vals[idx]) <= 0.035:
            _, nearest_idx, _ = kd.find(pt)
            hem_arc[idx] = arc_vals[nearest_idx]
    return hem_arc


def _write_point_float_attr(mesh, bm, name: str, values: array) -> None:
    attr = mesh.attributes.get(name)
    valid = attr is not None and attr.domain == "POINT" and attr.data_type == "FLOAT"
    if bm is not None:
        layer = bm.verts.layers.float.get(name)
        if layer is None:
            if attr is not None and not valid:
                raise ValueError(f"{name} 必须是点域浮点属性")
            layer = bm.verts.layers.float.new(name)
        for vert in bm.verts:
            vert[layer] = values[vert.index]
    else:
        if not valid:
            if attr is not None:
                mesh.attributes.remove(attr)
            attr = mesh.attributes.new(name=name, type="FLOAT", domain="POINT")
        if values:
            attr.data.foreach_set("value", values)


def _write_packed_attributes(
    mesh,
    bm,
    sandal_sdf: array,
    thong_sdf: array,
    toe_coord: array,
    hem_arc: array,
    panel: array,
) -> None:
    """Write packed shader attributes (RE_Cutout_SDF RGBA + RE_Hem_Data XYZ) to minimize EEVEE vertex attr slots."""
    n = len(sandal_sdf)
    rgba = array("f", [0.0]) * (4 * n)
    vec3 = array("f", [0.0]) * (3 * n)
    for i in range(n):
        o4 = 4 * i
        rgba[o4] = sandal_sdf[i]
        rgba[o4 + 1] = thong_sdf[i]
        rgba[o4 + 2] = panel[2*i]
        rgba[o4 + 3] = toe_coord[i]
        o3 = 3 * i
        vec3[o3] = hem_arc[i]
        vec3[o3 + 1] = 0.0  # is_piping = 0 on base stocking mesh
        vec3[o3 + 2] = panel[2*i+1]  # pipe_v only on generated piping

    if bm is not None:
        c_layer = bm.verts.layers.float_color.get(CUTOUT_SDF_PACKED_ATTR)
        if c_layer is None:
            c_layer = bm.verts.layers.float_color.new(CUTOUT_SDF_PACKED_ATTR)
        v_layer = bm.verts.layers.float_vector.get(HEM_DATA_PACKED_ATTR)
        if v_layer is None:
            v_layer = bm.verts.layers.float_vector.new(HEM_DATA_PACKED_ATTR)
        for vert in bm.verts:
            i = vert.index
            vert[c_layer] = (sandal_sdf[i], thong_sdf[i], panel[2*i], toe_coord[i])
            vert[v_layer] = Vector((hem_arc[i], 0.0, panel[2*i+1]))
    else:
        c_attr = mesh.attributes.get(CUTOUT_SDF_PACKED_ATTR)
        if c_attr is None or c_attr.domain != "POINT" or c_attr.data_type != "FLOAT_COLOR":
            if c_attr is not None:
                mesh.attributes.remove(c_attr)
            c_attr = mesh.attributes.new(name=CUTOUT_SDF_PACKED_ATTR, type="FLOAT_COLOR", domain="POINT")
        if n:
            c_attr.data.foreach_set("color", rgba)

        v_attr = mesh.attributes.get(HEM_DATA_PACKED_ATTR)
        if v_attr is None or v_attr.domain != "POINT" or v_attr.data_type != "FLOAT_VECTOR":
            if v_attr is not None:
                mesh.attributes.remove(v_attr)
            v_attr = mesh.attributes.new(name=HEM_DATA_PACKED_ATTR, type="FLOAT_VECTOR", domain="POINT")
        if n:
            v_attr.data.foreach_set("vector", vec3)


def ensure_foot_cutout_attributes(obj, regions=(), force: bool = False, active_style: int = 1) -> bool:
    """Compute and store metric foot cutout SDFs, packed shader attrs, hem arc, and legacy toe coords."""
    mesh = obj.data
    c_attr = mesh.attributes.get(CUTOUT_SDF_PACKED_ATTR)
    v_attr = mesh.attributes.get(HEM_DATA_PACKED_ATTR)
    required_floats = (TOE_COORD_ATTR, TOE_SIDE_ATTR, SANDAL_SDF_ATTR, THONG_SDF_ATTR, HEM_ARC_ATTR)
    all_valid = (
        c_attr is not None and c_attr.domain == "POINT" and c_attr.data_type == "FLOAT_COLOR"
        and v_attr is not None and v_attr.domain == "POINT" and v_attr.data_type == "FLOAT_VECTOR"
        and all(
            (attr := mesh.attributes.get(name)) is not None
            and attr.domain == "POINT"
            and attr.data_type == "FLOAT"
            for name in required_floats
        )
    )
    if not force and all_valid and mesh.get(TOE_COORD_VERSION_KEY) == TOE_COORD_VERSION:
        return False

    bm = bmesh.from_edit_mesh(mesh) if mesh.is_editmode else None
    if bm is not None:
        bm.verts.index_update()
        bm.normal_update()
        points = [v.co.copy() for v in bm.verts]
        normals = [v.normal.copy() for v in bm.verts]
        edges = [(e.verts[0].index, e.verts[1].index) for e in bm.edges]
        faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    else:
        points = [v.co.copy() for v in mesh.vertices]
        normals = [v.normal.copy() for v in mesh.vertices]
        edges = [tuple(e.vertices) for e in mesh.edges]
        faces = [tuple(p.vertices) for p in mesh.polygons]

    n = len(points)
    if n == 0:
        return False

    sandal_sdf = array("f", [-0.08]) * n
    thong_sdf = array("f", [-0.08]) * n
    toe_coord = array("f", [0.0]) * n
    toe_side = array("f", [0.0]) * n
    panel = array("f", [0.0]) * (2*n)

    body_points = _find_source_body_points(obj)

    z = [p.z for p in points]
    global_base = min(z)
    global_span = max(z) - global_base
    if global_span > 1e-8:
        neighbors = [[] for _ in range(n)]
        for a, b in edges:
            neighbors[a].append(b)
            neighbors[b].append(a)

        foot_parts = []
        for leg in _connected_components(range(n), neighbors.__getitem__):
            base = min(z[i] for i in leg)
            if base > global_base + 0.12 * global_span:
                continue
            span = max(z[i] for i in leg) - base
            if span <= 1e-8 or (span < 0.15 * global_span and len(leg) < 20):
                continue
            # An ankle gap can leave a short, detached foot island. Using
            # 15% of that island cuts through the toes and loses the instep.
            ankle_low = base + min(.72 * span, .15 * global_span)
            ankle_high = base + min(span, .22 * global_span)
            lower = {i for i in leg if z[i] <= ankle_high}
            for foot in _connected_components(sorted(lower), lambda i: (j for j in neighbors[i] if j in lower)):
                sole = [i for i in foot if z[i] < ankle_low]
                ankle = [i for i in foot if z[i] >= ankle_low]
                if not sole:
                    continue
                if not ankle:
                    higher = {j for i in foot for j in neighbors[i] if z[j] > ankle_high}
                    if not higher:
                        continue
                    nearest_z = min(z[i] for i in higher)
                    ankle = [i for i in higher if z[i] <= nearest_z + 0.03 * span]
                origin = sum((points[i] for i in ankle), Vector()) / len(ankle)
                foot_parts.append((sole, ankle, origin, base, span))

        if foot_parts:
            if len(foot_parts) >= 2:
                center = sum((p[2] for p in foot_parts), Vector()) / len(foot_parts)
            else:
                center = Vector((0.0, foot_parts[0][2].y, foot_parts[0][2].z))
            for sole, ankle, origin, base, span in foot_parts:
                _compute_foot_sdfs(
                    points, normals, sole, ankle, origin, base, span, center, body_points,
                    sandal_sdf, thong_sdf, toe_coord, toe_side, panel,
                )

            # Laplacian SDF smoothing ONLY on sandal_sdf (4 passes erases single-vertex ridge pimples cleanly);
            # never erode thin 2-sided straps (thong_sdf) toward positive bare skin!
            def _smooth_sdf(vals: array, iters: int, weight: float) -> None:
                for _ in range(iters):
                    prev = vals[:]
                    for i, nbs in enumerate(neighbors):
                        if nbs and abs(prev[i]) < 0.045:
                            mean_nb = sum(prev[j] for j in nbs) / len(nbs)
                            vals[i] = prev[i] * (1.0 - weight) + mean_nb * weight

            _smooth_sdf(sandal_sdf, 6, 0.55)

    if mesh.get("re_silk_webs"):
        from .toe_web import fit_web
        fit_web(points, edges, list(mesh["re_silk_webs"]), thong_sdf)
        shoe = mesh.attributes.get("RE_Shoe_Strap")
        if shoe:
            for j, value in enumerate(shoe.data):
                mark, thong, _ = value.vector
                if mark > .5:
                    thong_sdf[j] = thong

    active_sdf = {0: sandal_sdf, 1: thong_sdf}.get(active_style, thong_sdf)
    hem_arc = _compute_hem_arc_from_sdf(points, faces, active_sdf)

    _write_point_float_attr(mesh, bm, TOE_COORD_ATTR, toe_coord)
    _write_point_float_attr(mesh, bm, TOE_SIDE_ATTR, toe_side)
    _write_point_float_attr(mesh, bm, SANDAL_SDF_ATTR, sandal_sdf)
    _write_point_float_attr(mesh, bm, THONG_SDF_ATTR, thong_sdf)
    _write_point_float_attr(mesh, bm, HEM_ARC_ATTR, hem_arc)
    _write_packed_attributes(mesh, bm, sandal_sdf, thong_sdf, toe_coord, hem_arc, panel)

    if bm is not None:
        bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
    else:
        mesh.update()
    mesh[TOE_COORD_VERSION_KEY] = TOE_COORD_VERSION
    return True


def refresh_hem_arc_for_style(obj, style: int, opening: float = 0.48) -> bool:
    """Recompute RE_Hem_Arc & packed RE_Hem_Data cleanly for the chosen cutout style."""
    mesh = obj.data
    attr_name = {0: SANDAL_SDF_ATTR, 1: THONG_SDF_ATTR}.get(style, THONG_SDF_ATTR)
    attr = mesh.attributes.get(attr_name)
    if attr is None or len(attr.data) != len(mesh.vertices):
        return ensure_foot_cutout_attributes(obj, force=True, active_style=style)
    n = len(mesh.vertices)
    sdf_vals = array("f", [0.0]) * n
    attr.data.foreach_get("value", sdf_vals)
    if style == 0:
        shift = (opening - 0.48) * 0.11
        for i in range(n):
            sdf_vals[i] += shift
    points = [v.co.copy() for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    hem_arc = _compute_hem_arc_from_sdf(points, faces, sdf_vals)
    _write_point_float_attr(mesh, None, HEM_ARC_ATTR, hem_arc)

    vec3 = array("f", [0.0]) * (3 * n)
    v_attr = mesh.attributes.get(HEM_DATA_PACKED_ATTR)
    if v_attr is None or v_attr.domain != "POINT" or v_attr.data_type != "FLOAT_VECTOR":
        if v_attr is not None:
            mesh.attributes.remove(v_attr)
        v_attr = mesh.attributes.new(name=HEM_DATA_PACKED_ATTR, type="FLOAT_VECTOR", domain="POINT")
    if n:
        v_attr.data.foreach_get("vector", vec3)
        vec3[::3] = hem_arc
        v_attr.data.foreach_set("vector", vec3)
    mesh.update()
    return True


# ---------------------------------------------------------------------------
# Lightweight Geometry Nodes 3D Physical Piping Strip (RE_丝袜实体包边V24)
# ---------------------------------------------------------------------------

def _gn_add_socket(tree, name: str, in_out: str, socket_type: str, default=None, min_val=None, max_val=None):
    if hasattr(tree, "interface"):
        sock = tree.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    else:
        coll = tree.inputs if in_out == "INPUT" else tree.outputs
        sock = coll.new(socket_type, name)
    if default is not None and hasattr(sock, "default_value"):
        sock.default_value = default
    if min_val is not None and hasattr(sock, "min_value"):
        sock.min_value = min_val
    if max_val is not None and hasattr(sock, "max_value"):
        sock.max_value = max_val
    return sock


def _gn_socket_id(tree, name: str) -> str | None:
    if hasattr(tree, "interface"):
        for item in tree.interface.items_tree:
            if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name == name:
                return item.identifier
        return None
    for item in tree.inputs:
        if item.name == name:
            return item.identifier
    return None


def _build_piping_gn_group() -> bpy.types.NodeTree:
    """Build or retrieve the lightweight 3D physical piping GN group (Blender 3.6–5.2)."""
    for grp in bpy.data.node_groups:
        if (grp.bl_idname == "GeometryNodeTree" and grp.name.split(".")[0] == PIPING_GN_NAME
                and grp.get("re_silk_pipe_ver") == PIPING_GN_VERSION):
            return grp

    # Remove stale older versions of the piping tree cleanly.
    old = bpy.data.node_groups.get(PIPING_GN_NAME)
    if old is not None and old.users == 0:
        bpy.data.node_groups.remove(old)

    tree = bpy.data.node_groups.new(PIPING_GN_NAME, "GeometryNodeTree")
    _gn_add_socket(tree, "Geometry", "INPUT", "NodeSocketGeometry")
    _gn_add_socket(tree, "Enable", "INPUT", "NodeSocketBool", default=True)
    _gn_add_socket(tree, "Style", "INPUT", "NodeSocketInt", default=1, min_val=0, max_val=1)
    _gn_add_socket(tree, "Opening", "INPUT", "NodeSocketFloat", default=0.48, min_val=0.0, max_val=1.0)
    _gn_add_socket(tree, "Piping Width", "INPUT", "NodeSocketFloat", default=0.0022, min_val=0.0004, max_val=0.0045)
    _gn_add_socket(tree, "Piping Thickness", "INPUT", "NodeSocketFloat", default=0.00055, min_val=0.0002, max_val=0.0015)
    _gn_add_socket(tree, "Surface Offset", "INPUT", "NodeSocketFloat", default=0.00025, min_val=0.0, max_val=0.0015)
    _gn_add_socket(tree, "Material", "INPUT", "NodeSocketMaterial")
    _gn_add_socket(tree, "Skin", "INPUT", "NodeSocketObject")
    _gn_add_socket(tree, "Geometry", "OUTPUT", "NodeSocketGeometry")

    nodes = tree.nodes
    links = tree.links

    def new(kind, loc, **props):
        nd = nodes.new(kind)
        nd.location = loc
        for k, v in props.items():
            setattr(nd, k, v)
        return nd

    def link(out_sock, in_sock):
        links.new(out_sock, in_sock)

    def sock_in(nd, name, stype=None):
        for s in nd.inputs:
            if s.name == name and (stype is None or s.type == stype):
                return s
        return nd.inputs[name]

    def sock_out(nd, name, stype=None):
        for s in nd.outputs:
            if s.name == name and (stype is None or s.type == stype):
                return s
        return nd.outputs[name]

    def set_mode(nd, value):
        if hasattr(nd, "mode"):
            nd.mode = value
        elif "Mode" in nd.inputs:
            sock = nd.inputs["Mode"]
            for cand in (value, value.title(), value.upper()):
                try:
                    sock.default_value = cand
                    return
                except TypeError:
                    continue

    gin = new("NodeGroupInput", (-1500, 0))
    gout = new("NodeGroupOutput", (5370, 320))

    # 1. Isolate foot-region faces (stocking_h < 0.28) and subdivide Level=1 for crisp, gap-free boundary extraction!
    attr_h_init = new("GeometryNodeInputNamedAttribute", (-1280, 420), data_type="FLOAT")
    attr_h_init.inputs["Name"].default_value = "stocking_h"
    cmp_foot_zone = new("FunctionNodeCompare", (-1080, 420), data_type="FLOAT", operation="LESS_THAN")
    link(sock_out(attr_h_init, "Attribute", "VALUE"), sock_in(cmp_foot_zone, "A", "VALUE"))
    sock_in(cmp_foot_zone, "B", "VALUE").default_value = 0.28

    sep_foot = new("GeometryNodeSeparateGeometry", (-900, 320), domain="FACE")
    link(gin.outputs["Geometry"], sep_foot.inputs["Geometry"])
    link(cmp_foot_zone.outputs["Result"], sep_foot.inputs["Selection"])

    subd_foot = new("GeometryNodeSubdivideMesh", (-720, 320))
    link(sep_foot.outputs["Selection"], subd_foot.inputs["Mesh"])
    subd_foot.inputs["Level"].default_value = 1

    # 2. Select active SDF attribute based on Style (0=Sandal+shift, 1=Thong)
    attr_sandal = new("GeometryNodeInputNamedAttribute", (-1180, 120), data_type="FLOAT")
    attr_sandal.inputs["Name"].default_value = SANDAL_SDF_ATTR
    attr_thong = new("GeometryNodeInputNamedAttribute", (-1180, -40), data_type="FLOAT")
    attr_thong.inputs["Name"].default_value = THONG_SDF_ATTR

    sub_open = new("ShaderNodeMath", (-980, 180), operation="SUBTRACT")
    link(gin.outputs["Opening"], sub_open.inputs[0])
    sub_open.inputs[1].default_value = 0.48
    mul_shift = new("ShaderNodeMath", (-820, 180), operation="MULTIPLY")
    link(sub_open.outputs[0], mul_shift.inputs[0])
    mul_shift.inputs[1].default_value = 0.11
    add_sandal = new("ShaderNodeMath", (-660, 120), operation="ADD")
    link(sock_out(attr_sandal, "Attribute", "VALUE"), add_sandal.inputs[0])
    link(mul_shift.outputs[0], add_sandal.inputs[1])

    cmp_s1 = new("FunctionNodeCompare", (-960, -320), data_type="INT", operation="GREATER_EQUAL")
    link(gin.outputs["Style"], sock_in(cmp_s1, "A", "INT"))
    sock_in(cmp_s1, "B", "INT").default_value = 1

    sw_01 = new("GeometryNodeSwitch", (-500, 40), input_type="FLOAT")
    link(cmp_s1.outputs["Result"], sw_01.inputs["Switch"])
    link(add_sandal.outputs[0], sock_in(sw_01, "False", "VALUE"))
    link(sock_out(attr_thong, "Attribute", "VALUE"), sock_in(sw_01, "True", "VALUE"))

    cmp_open = new("FunctionNodeCompare", (-960, -600), data_type="FLOAT", operation="GREATER_THAN")
    link(gin.outputs["Opening"], sock_in(cmp_open, "A", "VALUE"))
    sock_in(cmp_open, "B", "VALUE").default_value = 0.005
    and_active = new("FunctionNodeBooleanMath", (-740, -600), operation="AND")
    link(gin.outputs["Enable"], and_active.inputs[0])
    link(cmp_open.outputs["Result"], and_active.inputs[1])

    # 3. Start with the boundary of the selected faces.
    cmp_fabric = new("FunctionNodeCompare", (-140, -40), data_type="FLOAT", operation="LESS_EQUAL")
    link(sock_out(sw_01, "Output", "VALUE"), sock_in(cmp_fabric, "A", "VALUE"))
    sock_in(cmp_fabric, "B", "VALUE").default_value = 0.0

    sep_fabric = new("GeometryNodeSeparateGeometry", (40, 140), domain="FACE")
    link(subd_foot.outputs["Mesh"], sep_fabric.inputs["Geometry"])
    link(cmp_fabric.outputs["Result"], sep_fabric.inputs["Selection"])

    edge_nb = new("GeometryNodeInputMeshEdgeNeighbors", (40, -40))
    cmp_bdy = new("FunctionNodeCompare", (220, -40), data_type="INT", operation="EQUAL")
    link(edge_nb.outputs["Face Count"], sock_in(cmp_bdy, "A", "INT"))
    sock_in(cmp_bdy, "B", "INT").default_value = 1

    # Exclude the upper cut border of the isolated foot patch (stocking_h > 0.24).
    attr_h = new("GeometryNodeInputNamedAttribute", (40, -220), data_type="FLOAT")
    attr_h.inputs["Name"].default_value = "stocking_h"
    cmp_foot = new("FunctionNodeCompare", (220, -220), data_type="FLOAT", operation="LESS_THAN")
    link(sock_out(attr_h, "Attribute", "VALUE"), sock_in(cmp_foot, "A", "VALUE"))
    sock_in(cmp_foot, "B", "VALUE").default_value = 0.24

    and_foot_bdy = new("FunctionNodeBooleanMath", (380, -100), operation="AND")
    link(cmp_bdy.outputs["Result"], and_foot_bdy.inputs[0])
    link(cmp_foot.outputs["Result"], and_foot_bdy.inputs[1])

    m2c = new("GeometryNodeMeshToCurve", (540, 120))
    link(sep_fabric.outputs["Selection"], m2c.inputs["Mesh"])
    link(and_foot_bdy.outputs["Boolean"], m2c.inputs["Selection"])

    # 4. Smooth the coarse path before locating the actual interpolated cut.
    resample = new("GeometryNodeResampleCurve", (700, 120))
    set_mode(resample, "LENGTH")
    link(m2c.outputs["Curve"], resample.inputs["Curve"])
    resample.inputs["Length"].default_value = 0.00085

    pos_node1 = new("GeometryNodeInputPosition", (540, -180))
    blur_pos1 = new("GeometryNodeBlurAttribute", (700, -180), data_type="FLOAT_VECTOR")
    link(pos_node1.outputs["Position"], sock_in(blur_pos1, "Value", "VECTOR"))
    blur_pos1.inputs["Iterations"].default_value = 9
    blur_pos1.inputs["Weight"].default_value = 0.45

    set_pos1 = new("GeometryNodeSetPosition", (860, 120))
    link(resample.outputs["Curve"], set_pos1.inputs["Geometry"])
    link(sock_out(blur_pos1, "Value", "VECTOR"), set_pos1.inputs["Position"])

    # Project the smoothed curve onto the zero of the *evaluated* shader SDF.
    # Face selection alone can put the cord entirely outside a coarse sandal
    # opening. A short secant across the fabric edge also works after rigging.
    nrm_src = new("GeometryNodeInputNormal", (680, -480))
    def sample_field(value, kind, location, at=None):
        node = new("GeometryNodeSampleNearestSurface", location,
                   data_type="FLOAT_VECTOR" if kind == "VECTOR" else "FLOAT")
        link(sep_foot.outputs["Selection"], node.inputs["Mesh"])
        link(value, sock_in(node, "Value", kind))
        if at is not None:
            link(at, node.inputs["Sample Position"])
        return sock_out(node, "Value", kind)

    normal = sample_field(nrm_src.outputs["Normal"], "VECTOR", (-660,-830))
    tangent = new("GeometryNodeInputTangent", (-660,-1050))
    across = new("ShaderNodeVectorMath", (-460,-820), operation="CROSS_PRODUCT")
    link(normal, across.inputs[0])
    link(tangent.outputs[0], across.inputs[1])
    sdf = sock_out(sw_01, "Output", "VALUE")
    offsets = []
    for i, distance in enumerate((-.0018, .0018)):
        y = -810-260*i
        delta = new("ShaderNodeVectorMath", (-260,y), operation="SCALE")
        link(across.outputs[0],delta.inputs[0])
        delta.inputs["Scale"].default_value = distance
        point = new("ShaderNodeVectorMath", (-70,y), operation="ADD")
        link(pos_node1.outputs[0],point.inputs[0])
        link(delta.outputs[0],point.inputs[1])
        offsets.append(sample_field(sdf, "VALUE", (120,y), point.outputs[0]))
    slope = new("ShaderNodeMath", (320,-930), operation="SUBTRACT")
    link(offsets[1],slope.inputs[0])
    link(offsets[0],slope.inputs[1])
    center = sample_field(sdf,"VALUE",(320,-670))
    ratio = new("ShaderNodeMath", (500,-750), operation="DIVIDE")
    link(center,ratio.inputs[0])
    link(slope.outputs[0],ratio.inputs[1])
    bounded = new("ShaderNodeClamp", (680,-750))
    link(ratio.outputs[0], bounded.inputs[0])
    bounded.inputs[1].default_value = -.5
    bounded.inputs[2].default_value = .5
    length = new("ShaderNodeMath", (860,-750), operation="MULTIPLY")
    link(bounded.outputs[0],length.inputs[0])
    length.inputs[1].default_value = -.0036
    correction = new("ShaderNodeVectorMath", (1050,-750), operation="SCALE")
    link(across.outputs[0],correction.inputs[0])
    link(length.outputs[0],correction.inputs["Scale"])
    project = new("GeometryNodeSetPosition", (1250,-750))
    link(set_pos1.outputs["Geometry"], project.inputs["Geometry"])
    link(correction.outputs[0], project.inputs["Offset"])

    # Shrinkwrap onto the stocking and offset along its surface normal.
    sample_pos = new("GeometryNodeSampleNearestSurface", (860, -200), data_type="FLOAT_VECTOR")
    link(gin.outputs["Geometry"], sample_pos.inputs["Mesh"])
    pos_src = new("GeometryNodeInputPosition", (680, -340))
    link(pos_src.outputs["Position"], sock_in(sample_pos, "Value", "VECTOR"))

    sample_nrm = new("GeometryNodeSampleNearestSurface", (860, -400), data_type="FLOAT_VECTOR")
    link(gin.outputs["Geometry"], sample_nrm.inputs["Mesh"])
    link(nrm_src.outputs["Normal"], sock_in(sample_nrm, "Value", "VECTOR"))

    # Restrict the lift itself before sweeping. On the subdivided shell the
    # opposite toe can be closer than the requested offset.
    skin = new("GeometryNodeObjectInfo", (880, -1500), transform_space="RELATIVE")
    link(gin.outputs["Skin"], skin.inputs["Object"])
    lookahead = new("ShaderNodeMath", (880, -1210), operation="MULTIPLY")
    link(gin.outputs["Surface Offset"], lookahead.inputs[0])
    lookahead.inputs[1].default_value = 3.0
    wall = new("GeometryNodeRaycast", (1100, -1210), data_type="FLOAT", label="Opposing skin")
    link(skin.outputs["Geometry"], wall.inputs["Target Geometry"])
    link(sock_out(sample_pos, "Value", "VECTOR"), wall.inputs["Source Position"])
    link(sock_out(sample_nrm, "Value", "VECTOR"), wall.inputs["Ray Direction"])
    link(lookahead.outputs[0], wall.inputs["Ray Length"])
    third = new("ShaderNodeMath", (1310, -1210), operation="DIVIDE")
    link(wall.outputs["Hit Distance"], third.inputs[0])
    third.inputs[1].default_value = 3.0
    lift = new("GeometryNodeSwitch", (1510, -1210), input_type="FLOAT", label="Safe lift")
    link(wall.outputs["Is Hit"], lift.inputs["Switch"])
    link(gin.outputs["Surface Offset"], sock_in(lift, "False", "VALUE"))
    link(third.outputs[0], sock_in(lift, "True", "VALUE"))
    nrm_scale = new("ShaderNodeVectorMath", (1710, -510), operation="SCALE")
    link(sock_out(sample_nrm, "Value", "VECTOR"), nrm_scale.inputs[0])
    link(sock_out(lift, "Output", "VALUE"), nrm_scale.inputs["Scale"])

    # Smooth at the original pitch, then shorten chords before projecting back
    # onto the cloth. A dense sampling of the already swept mesh is too late.
    fine = new("GeometryNodeResampleCurve", (1490, -750), label="Web chord length")
    set_mode(fine, "LENGTH")
    link(project.outputs["Geometry"], fine.inputs["Curve"])
    # Sandal edges need short chords too, especially near the sole.
    fine.inputs["Length"].default_value = .00025
    set_pos2 = new("GeometryNodeSetPosition", (1710, -750))
    link(fine.outputs["Curve"], set_pos2.inputs["Geometry"])
    link(sock_out(sample_pos, "Value", "VECTOR"), set_pos2.inputs["Position"])
    link(nrm_scale.outputs["Vector"], set_pos2.inputs["Offset"])

    # Dampen single-point opposing-wall snap kinks along the 0.25mm resampled curve.
    blur_pos2 = new("GeometryNodeBlurAttribute", (1890, -960), data_type="FLOAT_VECTOR")
    link(pos_src.outputs["Position"], sock_in(blur_pos2, "Value", "VECTOR"))
    blur_pos2.inputs["Iterations"].default_value = 3
    blur_pos2.inputs["Weight"].default_value = 0.35
    set_pos3 = new("GeometryNodeSetPosition", (1920, -750))
    link(set_pos2.outputs["Geometry"], set_pos3.inputs["Geometry"])
    link(sock_out(blur_pos2, "Value", "VECTOR"), set_pos3.inputs["Position"])

    # Find the channel from *inside* both toes. A nearest-point query alone
    # can snap to the other toe as the clearance falls below one stitch.
    # Work on curve points, before the sweep, so the ten profile vertices
    # receive one correction and the radius test uses the corrected center.
    def channel_center(geometry, x, relax):
        def node(kind, col, row, **props):
            return new(kind, (x+190*col, -3500-250*row), **props)

        def vec(op, a, b, col, row):
            n = node("ShaderNodeVectorMath", col, row, operation=op)
            link(a, n.inputs[0])
            if op == "SCALE":
                if isinstance(b, float):
                    n.inputs["Scale"].default_value = b
                else:
                    link(b, n.inputs["Scale"])
            elif b is not None:
                link(b, n.inputs[1])
            return n.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]

        def calc(op, a, b, col, row):
            n = node("ShaderNodeMath", col, row, operation=op)
            for i, v in enumerate((a, b)):
                if isinstance(v, float):
                    n.inputs[i].default_value = v
                else:
                    link(v, n.inputs[i])
            return n.outputs[0]

        pos = pos_src.outputs[0]
        nearest = node("GeometryNodeSampleNearestSurface", 0, 1, data_type="FLOAT_VECTOR")
        link(skin.outputs["Geometry"], nearest.inputs["Mesh"])
        link(nrm_src.outputs[0], sock_in(nearest, "Value", "VECTOR"))
        axis = vec("NORMALIZE", sock_out(nearest, "Value", "VECTOR"), None, 1, 1)
        reach = .0013
        hits = []
        for row, sign in enumerate((1., -1.)):
            direction = vec("SCALE", axis, sign, 2, row*2)
            start = vec("ADD", pos, vec("SCALE", direction, -reach, 3, row*2), 4, row*2)
            ray = node("GeometryNodeRaycast", 5, row*2, data_type="FLOAT", label="Web wall exit")
            link(skin.outputs["Geometry"], ray.inputs["Target Geometry"])
            link(start, ray.inputs["Source Position"])
            link(direction, ray.inputs["Ray Direction"])
            ray.inputs["Ray Length"].default_value = 2*reach
            facing = vec("DOT_PRODUCT", direction, ray.outputs["Hit Normal"], 6, row*2)
            hits.append((ray.outputs["Hit Distance"], ray.outputs["Hit Normal"],
                         calc("GREATER_THAN", facing, .7, 7, row*2)))
        (a, na, va), (b, nb, vb) = hits
        valid = calc("MULTIPLY", va, vb, 8, 1)
        gap = calc("SUBTRACT", 2*reach, calc("ADD", a, b, 7, 3), 8, 3)
        if relax:
            # Slide tangentially toward widening space only at a pinch.
            # Blur the displacement along each spline, never across toes.
            slope = vec("ADD", na, nb, 8, 4)
            along = vec("DOT_PRODUCT", slope, axis, 9, 4)
            across = vec("SUBTRACT", slope, vec("SCALE", axis, along, 10, 4), 11, 4)
            deficit = calc("MAXIMUM", calc("SUBTRACT", .00018, gap, 9, 3), 0., 10, 3)
            step = calc("MINIMUM", calc("MULTIPLY", deficit, 3., 11, 3), .00065, 12, 3)
            delta = vec("SCALE", vec("NORMALIZE", across, None, 12, 4),
                        calc("MULTIPLY", step, valid, 13, 3), 14, 3)
            smooth = node("GeometryNodeBlurAttribute", 15, 3, data_type="FLOAT_VECTOR")
            link(delta, sock_in(smooth, "Value", "VECTOR"))
            smooth.inputs["Iterations"].default_value = 5
            delta = sock_out(smooth, "Value", "VECTOR")
        else:
            # Fade to the artist's original path in a wide or open channel.
            weight = node("ShaderNodeMapRange", 9, 3)
            link(gap, weight.inputs["Value"])
            weight.inputs["From Min"].default_value = .0005
            weight.inputs["From Max"].default_value = .0012
            weight.inputs["To Min"].default_value = 1.
            weight.inputs["To Max"].default_value = 0.
            blend = calc("MULTIPLY", weight.outputs[0], valid, 10, 1)
            half = calc("MULTIPLY", calc("SUBTRACT", a, b, 9, 0), .5, 10, 0)
            delta = vec("SCALE", axis, calc("MULTIPLY", half, blend, 11, 0), 12, 0)
        adjusted = node("GeometryNodeSetPosition", 16, 0, label="Web centerline")
        link(geometry, adjusted.inputs["Geometry"])
        link(delta, adjusted.inputs["Offset"])
        return adjusted.outputs["Geometry"], None if relax else blend

    relaxed, _ = channel_center(set_pos3.outputs["Geometry"], -1500, True)
    curve_ready, centered = channel_center(relaxed, 1900, False)
    # Blender 4.0 has Set Curve Normal but lacks the FREE normal input.
    if bpy.app.version >= (4, 1, 0):
        set_cnrm = new("GeometryNodeSetCurveNormal", (1040, 280))
        set_mode(set_cnrm, "FREE")
        link(curve_ready, set_cnrm.inputs["Curve"])
        if "Normal" in set_cnrm.inputs:
            link(sock_out(sample_nrm, "Value", "VECTOR"), set_cnrm.inputs["Normal"])
        curve_ready = set_cnrm.outputs["Curve"]

    # Capture Spline Length along path curve & Factor around profile curve, then store packed RE_Hem_Data on swept mesh!
    spline_param = new("GeometryNodeSplineParameter", (860, 380))
    store_arc = new("GeometryNodeStoreNamedAttribute", (1040, 440), data_type="FLOAT", domain="POINT")
    link(curve_ready, store_arc.inputs["Geometry"])
    store_arc.inputs["Name"].default_value = HEM_ARC_ATTR
    link(spline_param.outputs["Length"], sock_in(store_arc, "Value", "VALUE"))

    # Flat elliptical profile: X = thickness/2 (along surface normal), Y = width/2 (flat along skin!)
    prof_circle = new("GeometryNodeCurvePrimitiveCircle", (860, 600))
    prof_circle.inputs["Resolution"].default_value = 10
    prof_circle.inputs["Radius"].default_value = 1.0

    prof_param = new("GeometryNodeSplineParameter", (860, 760))
    store_pv = new("GeometryNodeStoreNamedAttribute", (1020, 620), data_type="FLOAT", domain="POINT")
    link(prof_circle.outputs["Curve"], store_pv.inputs["Geometry"])
    store_pv.inputs["Name"].default_value = PIPE_V_ATTR
    link(prof_param.outputs["Factor"], sock_in(store_pv, "Value", "VALUE"))

    half_t = new("ShaderNodeMath", (860, 900), operation="MULTIPLY")
    link(gin.outputs["Piping Thickness"], half_t.inputs[0])
    half_t.inputs[1].default_value = 0.5
    half_w = new("ShaderNodeMath", (860, 1020), operation="MULTIPLY")
    link(gin.outputs["Piping Width"], half_w.inputs[0])
    half_w.inputs[1].default_value = 0.5
    if bpy.app.version < (4, 1, 0):
        half_t.inputs[1].default_value = 0.40
        half_w.inputs[1].default_value = 0.40

    comb_scale = new("ShaderNodeCombineXYZ", (1020, 940))
    link(half_t.outputs[0], comb_scale.inputs["X"])
    link(half_w.outputs[0], comb_scale.inputs["Y"])
    comb_scale.inputs["Z"].default_value = 1.0

    xform_prof = new("GeometryNodeTransform", (1180, 660))
    link(store_pv.outputs["Geometry"], xform_prof.inputs["Geometry"])
    link(comb_scale.outputs["Vector"], xform_prof.inputs["Scale"])

    # Carry the center of each cross section through the sweep. The closest
    # normal alone cannot see the opposite wall of a narrow toe channel.
    def capture(geo, value, kind, label, loc):
        node = new("GeometryNodeCaptureAttribute", loc, domain="POINT", label=label)
        field_type = "FLOAT" if kind == "VALUE" else kind
        if hasattr(node, "capture_items"):
            node.capture_items.new(field_type, label)
        else:
            node.data_type = "FLOAT_VECTOR" if kind == "VECTOR" else field_type
        link(geo, node.inputs["Geometry"])
        link(value, next(s for s in node.inputs if s.type == kind and s.enabled))
        return node.outputs["Geometry"], next(s for s in node.outputs if s.type == kind and s.enabled)

    index = new("GeometryNodeInputIndex", (1270, 80))
    curve, protected = capture(store_arc.outputs["Geometry"], centered, "VALUE", "Web", (1060, 390))
    curve, ring = capture(curve, index.outputs[0], "INT", "Ring", (1260, 390))
    curve, root = capture(curve, pos_src.outputs[0], "VECTOR", "Center", (1460, 390))

    c2m = new("GeometryNodeCurveToMesh", (1660, 320))
    link(curve, c2m.inputs["Curve"])
    link(xform_prof.outputs["Geometry"], c2m.inputs["Profile Curve"])
    if "Fill Caps" in c2m.inputs:
        c2m.inputs["Fill Caps"].default_value = True

    # Trace each actual ellipse radius against the evaluated body in modifier
    # space. Leave room for the chords between successive rings. A missing
    # skin (sandal) or an unobstructed radius leaves the artist's profile intact.
    frame = new("NodeFrame", (1700, 320), label="30 SAMPLE · Toe clearance")
    radial = new("ShaderNodeVectorMath", (1720, 40), operation="SUBTRACT")
    link(pos_src.outputs[0], radial.inputs[0])
    link(root, radial.inputs[1])
    reach = new("ShaderNodeVectorMath", (1920, 40), operation="LENGTH")
    link(radial.outputs[0], reach.inputs[0])
    limit = new("ShaderNodeMath", (2120, 40), operation="MULTIPLY")
    link(reach.outputs["Value"], limit.inputs[0])
    limit.inputs[1].default_value = 2.0
    ray = new("GeometryNodeRaycast", (2330, 40), data_type="FLOAT")
    link(skin.outputs["Geometry"], ray.inputs["Target Geometry"])
    link(root, ray.inputs["Source Position"])
    link(radial.outputs[0], ray.inputs["Ray Direction"])
    link(limit.outputs[0], ray.inputs["Ray Length"])
    # Reduce the radial constraints to ONE scale per ring. Clipping individual
    # vertices leaves skewed faces spanning the inside of the bend. The 8-norm
    # bounds the maximum from above without depending on profile vertex order.
    ratio = new("ShaderNodeMath", (2540, 40), operation="DIVIDE")
    link(limit.outputs[0], ratio.inputs[0])
    link(ray.outputs["Hit Distance"], ratio.inputs[1])
    power = new("ShaderNodeMath", (2740, 40), operation="POWER")
    link(ratio.outputs[0], power.inputs[0])
    power.inputs[1].default_value = 8.0
    hits = new("ShaderNodeMath", (2940, 40), operation="MULTIPLY")
    link(power.outputs[0], hits.inputs[0])
    link(ray.outputs["Is Hit"], hits.inputs[1])
    total = new("GeometryNodeAccumulateField", (3140, 40), data_type="FLOAT", domain="POINT")
    link(hits.outputs[0], sock_in(total, "Value", "VALUE"))
    link(ring, total.inputs["Group ID"])
    floor = new("ShaderNodeMath", (3340, 40), operation="MAXIMUM")
    link(sock_out(total, "Total", "VALUE"), floor.inputs[0])
    floor.inputs[1].default_value = 1.0
    scale = new("ShaderNodeMath", (3540, 40), operation="POWER")
    link(floor.outputs[0], scale.inputs[0])
    scale.inputs[1].default_value = -1.0/8
    inset = new("ShaderNodeVectorMath", (3740, 40), operation="SCALE")
    link(radial.outputs[0], inset.inputs[0])
    link(scale.outputs[0], inset.inputs["Scale"])
    fit = new("GeometryNodeSetPosition", (3940, 320))
    link(c2m.outputs["Mesh"], fit.inputs["Geometry"])
    link(root, fit.inputs["Position"])
    link(inset.outputs[0], fit.inputs["Offset"])
    for node in (radial, reach, limit, ray, ratio, power, hits, total, floor, scale, inset, fit):
        node.parent = frame

    # Pack (RE_Hem_Arc, 1.0, RE_Pipe_V) into RE_Hem_Data vector on piping vertices for shader!
    read_arc = new("GeometryNodeInputNamedAttribute", (2950, 40), data_type="FLOAT")
    read_arc.inputs["Name"].default_value = HEM_ARC_ATTR
    read_pv = new("GeometryNodeInputNamedAttribute", (2950, -180), data_type="FLOAT")
    read_pv.inputs["Name"].default_value = PIPE_V_ATTR
    comb_hem = new("ShaderNodeCombineXYZ", (3150, 40))
    link(sock_out(read_arc, "Attribute", "VALUE"), comb_hem.inputs["X"])
    comb_hem.inputs["Y"].default_value = 1.0  # is_piping = 1.0!
    link(sock_out(read_pv, "Attribute", "VALUE"), comb_hem.inputs["Z"])

    store_hem_packed = new("GeometryNodeStoreNamedAttribute", (3350, 320), data_type="FLOAT_VECTOR", domain="POINT")
    link(fit.outputs["Geometry"], store_hem_packed.inputs["Geometry"])
    store_hem_packed.inputs["Name"].default_value = HEM_DATA_PACKED_ATTR
    link(comb_hem.outputs["Vector"], sock_in(store_hem_packed, "Value", "VECTOR"))

    set_smooth = new("GeometryNodeSetShadeSmooth", (3570, 320))
    link(store_hem_packed.outputs["Geometry"], set_smooth.inputs["Geometry"])
    set_smooth.inputs["Shade Smooth"].default_value = True

    # CRITICAL: Assign the stocking's active material to the 3D piping so it matches color & overlock shader!
    set_mat = new("GeometryNodeSetMaterial", (3770, 320))
    link(set_smooth.outputs["Geometry"], set_mat.inputs["Geometry"])
    link(gin.outputs["Material"], set_mat.inputs["Material"])

    join_geo = new("GeometryNodeJoinGeometry", (3970, 320))
    # The profile sweep can cut across a raised seam even if its center
    # clears the skin. Recheck the swept vertices against the posed mesh,
    # capping lift by opposing-wall width so narrow toe webs never clip the adjacent toe.
    def lift_contact(geometry, offset, loc, channel_share=0.42):
        def vmath(op, x, y, col, row):
            n = new("ShaderNodeVectorMath", (loc+col,-1850+row), operation=op)
            link(x,n.inputs[0])
            if y is not None:
                link(y,n.inputs[1])
            return n.outputs["Value" if op in {"DOT_PRODUCT","LENGTH"} else "Vector"]
        def scalar(op,x,y,col,row):
            n = new("ShaderNodeMath",(loc+col,-1850+row),operation=op)
            for k,val in enumerate((x,y)):
                if isinstance(val,float):
                    n.inputs[k].default_value=val
                else:
                    link(val,n.inputs[k])
            return n.outputs[0]
        def sample(field, row):
            n=new("GeometryNodeSampleNearestSurface",(loc,-1850+row),data_type="FLOAT_VECTOR")
            link(skin.outputs["Geometry"],n.inputs["Mesh"])
            link(field, sock_in(n,"Value","VECTOR"))
            return sock_out(n,"Value","VECTOR")
        contact=sample(pos_src.outputs[0],0)
        normal=sample(nrm_src.outputs[0],-280)
        normal=vmath('NORMALIZE',normal,None,200,-280)
        diff=vmath('SUBTRACT',pos_src.outputs[0],contact,200,0)
        signed=vmath('DOT_PRODUCT',diff,normal,400,0)
        distance=vmath('LENGTH',diff,None,400,-220)
        # A fixed 20 micron bias can skip a nearly closed web. The first
        # outward-facing hit is an exit from overlapping skin, not free space.
        bias = offset * .002
        eps_nrm=new("ShaderNodeVectorMath",(loc+200,-2520),operation="SCALE")
        link(normal,eps_nrm.inputs[0])
        eps_nrm.inputs["Scale"].default_value=bias
        ray_start=vmath('ADD',contact,eps_nrm.outputs[0],400,-670)
        opp_ray=new("GeometryNodeRaycast",(loc+600,-2520),data_type="FLOAT",label="Opposing toe wall")
        link(skin.outputs["Geometry"],opp_ray.inputs["Target Geometry"])
        link(ray_start,opp_ray.inputs["Source Position"])
        link(normal,opp_ray.inputs["Ray Direction"])
        opp_ray.inputs["Ray Length"].default_value=offset*24.
        facing=vmath('DOT_PRODUCT',normal,opp_ray.outputs["Hit Normal"],800,-920)
        entering=scalar('LESS_THAN',facing,0.,1000,-920)
        depth=scalar('MULTIPLY',opp_ray.outputs["Hit Distance"],entering,1200,-920)
        wall_w=scalar('ADD',depth,bias,800,-670)
        wall_cap=scalar('MULTIPLY',wall_w,channel_share,1000,-670)
        capped_off=scalar('MINIMUM',offset,wall_cap,1200,-670)
        safe_off=new("GeometryNodeSwitch",(loc+1400,-2520),input_type="FLOAT",label="Channel-safe offset")
        link(opp_ray.outputs["Is Hit"],safe_off.inputs["Switch"])
        sock_in(safe_off,"False","VALUE").default_value=offset
        link(capped_off,sock_in(safe_off,"True","VALUE"))
        push=scalar('SUBTRACT',sock_out(safe_off,"Output","VALUE"),signed,600,0)
        correction=scalar('MAXIMUM',push,0.,800,0)
        # In a confined channel also retract overshoot from the preceding
        # shrinkwrap. In open space preserve the artist's original profile.
        narrow=scalar('LESS_THAN',wall_w,offset*2.,1200,-1150)
        retract=scalar('MULTIPLY',narrow,opp_ray.outputs["Is Hit"],1400,-1150)
        over=scalar('MINIMUM',scalar('SUBTRACT',scalar('MULTIPLY',wall_w,.49,800,-1150),
                                     signed,1000,-1350),0.,1200,-1350)
        correction=scalar('ADD',correction,scalar('MULTIPLY',retract,over,1400,-1350),1600,0)
        local=scalar('LESS_THAN',distance,.0030,600,-220)
        vector=new("ShaderNodeVectorMath",(loc+1020,-1850),operation="SCALE")
        link(normal,vector.inputs[0])
        if loc != 1600:
            free = scalar('SUBTRACT',1.,protected,1700,-320)
            correction = scalar('MULTIPLY',correction,free,1900,-320)
        link(correction,vector.inputs["Scale"])
        displace=new("GeometryNodeSetPosition",(loc+1220,-1850),label="Posed skin clearance")
        link(geometry,displace.inputs["Geometry"])
        if loc == 1600:
            zone = new("FunctionNodeBooleanMath",(loc+840,-2300),operation="AND")
            link(cmp_foot_zone.outputs["Result"],zone.inputs[0])
            link(local,zone.inputs[1])
            local = zone.outputs[0]
        link(local,displace.inputs["Selection"])
        link(vector.outputs[0],displace.inputs["Offset"])
        return displace.outputs["Geometry"]

    cloth = lift_contact(gin.outputs["Geometry"],.00060,1600,channel_share=0.44)
    # Anchor the rim on the corrected shell so its center doesn't cut
    # through the body where edges of two surface patches meet.
    link(cloth, sep_foot.inputs["Geometry"])
    link(cloth, sample_pos.inputs["Mesh"])
    link(cloth, sample_nrm.inputs["Mesh"])
    link(cloth, join_geo.inputs["Geometry"])
    link(lift_contact(set_mat.outputs["Geometry"],.00055,3200,channel_share=0.28), join_geo.inputs["Geometry"])

    final_sw = new("GeometryNodeSwitch", (4170, 320), input_type="GEOMETRY")
    link(and_active.outputs["Boolean"], next(s for s in final_sw.inputs if s.name == 'Switch' and s.enabled))
    link(gin.outputs["Geometry"], sock_in(final_sw, "False", "GEOMETRY"))
    link(join_geo.outputs["Geometry"], sock_in(final_sw, "True", "GEOMETRY"))
    link(sock_out(final_sw, "Output", "GEOMETRY"), gout.inputs["Geometry"])
    for node in (read_arc, read_pv, comb_hem, store_hem_packed, set_smooth, set_mat, join_geo, final_sw):
        node.location.x += 1000

    tree["re_silk_pipe_ver"] = PIPING_GN_VERSION
    return tree


def get_piping_modifier(obj):
    if obj is None or obj.type != "MESH":
        return None
    mod = obj.modifiers.get(PIPING_MOD_NAME)
    if mod is not None and mod.type == "NODES":
        return mod
    return None


def _set_mod_input(mod, tree, name: str, val) -> None:
    sid = _gn_socket_id(tree, name)
    if not sid:
        return
    if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
        prop = getattr(mod.properties.inputs, sid, None)
        if prop is not None and hasattr(prop, "value"):
            if isinstance(val, bpy.types.ID) or val is None:
                prop.value = val
            else:
                prop.value = type(prop.value)(val)
            return
    try:
        mod[sid] = val
    except Exception:
        pass


def _denier_piping_dims(obj, default_w: float, default_t: float) -> tuple[float, float]:
    """Scale 3D piping cord delicately for sheer stockings (15-30D) vs chunky velvet (50-80D)."""
    mat = obj.active_material if obj is not None else None
    tree = getattr(mat, "node_tree", None) if mat is not None else None
    if tree is not None:
        for nd in tree.nodes:
            if nd.bl_idname == "ShaderNodeGroup" and nd.node_tree is not None and "丹尼尔厚度 (D)" in nd.inputs:
                d = float(nd.inputs["丹尼尔厚度 (D)"].default_value)
                t = _clamp((d - 15.0) / 45.0, 0.0, 1.0)
                return 0.00060 + 0.00046 * t, 0.00018 + 0.00010 * t
    return default_w, default_t


def sync_piping_modifier(
    obj,
    *,
    enabled: bool = True,
    style: int = 1,
    opening: float = 0.0,
    width: float | None = None,
    thickness: float | None = None,
    offset: float = 0.00011,
) -> bpy.types.Modifier | None:
    """Attach/update the lightweight 3D piping GN modifier right after the stocking drive stack."""
    if obj is None or obj.type != "MESH":
        return None
    if width is None or thickness is None:
        dw, dt = _denier_piping_dims(obj, 0.0019, 0.00048)
        width = dw if width is None else width
        thickness = dt if thickness is None else thickness
    tree = _build_piping_gn_group()
    mod = get_piping_modifier(obj)
    if mod is None:
        mod = obj.modifiers.new(PIPING_MOD_NAME, "NODES")
    mod.node_group = tree

    if obj.modifiers[-1] != mod:
        try:
            obj.modifiers.move(obj.modifiers.find(mod.name), len(obj.modifiers) - 1)
        except Exception:
            pass

    active = bool(enabled and opening > 0.005)
    mod.show_viewport = active
    mod.show_render = active

    from .toe_web import FIT
    web_fit = obj.modifiers.get(FIT)
    fit = web_fit or obj.modifiers.get("RE_Pose_Refit")
    skin = fit.target if fit and fit.type == 'SHRINKWRAP' else None
    for name, val in (
        ("Enable", active),
        ("Style", int(style)),
        ("Opening", float(opening)),
        ("Piping Width", float(width)),
        ("Piping Thickness", float(thickness)),
        ("Surface Offset", float(offset)),
        ("Material", obj.active_material),
        ("Skin", skin),
    ):
        _set_mod_input(mod, tree, name, val)
    obj.update_tag()
    return mod


def sync_piping_material(obj) -> None:
    """Keep the 3D piping modifier's Material & denier-scaled dimensions synced."""
    mod = get_piping_modifier(obj)
    if mod is None or mod.node_group is None:
        return
    w, t = _denier_piping_dims(obj, 0.0019, 0.00048)
    _set_mod_input(mod, mod.node_group, "Material", obj.active_material)
    _set_mod_input(mod, mod.node_group, "Piping Width", w)
    _set_mod_input(mod, mod.node_group, "Piping Thickness", t)
    obj.update_tag()
