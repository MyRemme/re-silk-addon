# Author: MyRemme
# Homepage: https://space.bilibili.com/1746890498
# Repository: https://github.com/MyRemme/re-silk-addon

import math
from array import array
from bisect import bisect_right
from contextlib import contextmanager
from heapq import heappop, heappush

import bpy
from . import tear_geometry
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty
from bpy.types import Operator, Panel, PropertyGroup

from . import foot_cutout, mask_paint, materials, presets_io, toe_web, mmd_fit
from .fishnet_uv import solve_periodic_uv


GN_PRE = "RE_丝袜前置记录"
GN_DRIVE = "RE_丝袜真实物理应变驱动"
STOCKING_GAP = "紧贴安全间距 (米)"
SHEER_GAP = 0.00022
FISHNET_GAP = 0.00028
_TOE_CLEARANCE = 0.00020
MITTEN_CAP_VG = "RE_Mitten_Cap"
POSE_REFIT_MOD = "RE_Pose_Refit"
_LEGACY_GAPS = (0.00015, 0.0005, 0.00075)
_CUFF_CUT_MARGIN = 0.025
_GLARE_NODE = "RE_Silk_Sparkle_Glare"
METRIC_UV_VERSION = 2
METRIC_UV_VERSION_KEY = "re_silk_metric_uv_version"
FISHNET_UV_VERSION = 2
FISHNET_UV_VERSION_KEY = "re_silk_fishnet_uv_version"
TOE_COORD_VERSION = foot_cutout.TOE_COORD_VERSION
TOE_COORD_VERSION_KEY = foot_cutout.TOE_COORD_VERSION_KEY
AUTHOR_URL = "https://space.bilibili.com/1746890498"
REPO_URL = "https://github.com/MyRemme/re-silk-addon"

PRESET_ITEMS = materials.PRESET_ITEMS

GN_DRIVE_SLIDERS = (
    ("紧贴安全间距 (米)", "紧贴安全间距 (米)"),
    ("袜口物理裁切高度 %", "袜口物理裁切高度 %"),
    ("主曲率凸起透肤权重", "主曲率凸起透肤权重"),
    ("凹陷堆积增厚权重", "凹陷堆积增厚权重"),
    ("物理拉伸应变灵敏度", "物理拉伸应变灵敏度"),
    ("物理受压起皱灵敏度", "物理受压起皱灵敏度"),
    ("应变平滑扩散迭代", "应变平滑扩散迭代"),
)

def resolve_engine(scene, engine_mode):
    if engine_mode == "CYCLES":
        return "CYCLES"
    if engine_mode == "EEVEE":
        return "EEVEE"
    return "CYCLES" if scene.render.engine == "CYCLES" else "EEVEE"


def _patch_drive_gap(gn_drive):
    if gn_drive.library is not None or gn_drive.get("re_silk_gn_ver") == "2.4.0":
        return
    candidates = [link for link in gn_drive.links if link.from_node.bl_idname == "NodeGroupInput"
                  and link.from_socket.name == STOCKING_GAP and link.to_node.bl_idname == "ShaderNodeMath"
                  and link.to_node.operation == "ADD"]
    link = next((link for link in candidates if link.to_node.name == "Math.005"), None)
    if link is None:
        if len(candidates) != 1:
            return
        link = candidates[0]
    gap, target = link.from_socket, link.to_socket
    x, y = link.to_node.location
    added = []
    try:
        cap = gn_drive.nodes.new("GeometryNodeInputNamedAttribute")
        added.append(cap)
        cap.data_type = "FLOAT"
        cap.inputs["Name"].default_value = MITTEN_CAP_VG
        cap.location = (x - 660, y - 360)

        inverse = gn_drive.nodes.new("ShaderNodeMath")
        added.append(inverse)
        inverse.operation = "SUBTRACT"
        inverse.label = "Exclude mitten toe cap"
        inverse.use_clamp = True
        inverse.inputs[0].default_value = 1.0
        inverse.location = (x - 440, y - 360)
        attr = cap.outputs.get("Attribute")
        gn_drive.links.new(attr if attr is not None else cap.outputs[0], inverse.inputs[1])

        masked_gap = gn_drive.nodes.new("ShaderNodeMath")
        added.append(masked_gap)
        masked_gap.operation = "MULTIPLY"
        masked_gap.label = "Fit clearance outside mitten cap"
        masked_gap.location = (x - 220, y - 360)
        gn_drive.links.new(gap, masked_gap.inputs[0])
        gn_drive.links.new(inverse.outputs[0], masked_gap.inputs[1])
        gn_drive.links.new(masked_gap.outputs[0], target)
        gn_drive["re_silk_gn_ver"] = "2.4.0"
    except Exception:
        for node in reversed(added):
            gn_drive.nodes.remove(node)
        if not target.is_linked:
            gn_drive.links.new(gap, target)
        raise


def ensure_node_groups():
    gn_pre, gn_drive = materials.ensure_library_node_groups((GN_PRE, GN_DRIVE))
    _patch_drive_gap(gn_drive)
    for ng in (gn_pre, gn_drive):
        if hasattr(ng, "is_modifier"):
            ng.is_modifier = True
        ng.use_fake_user = True
    return gn_pre, gn_drive


def _get_gn_socket_id(ng, socket_name):
    """Cross-version socket identifier lookup (Blender 3.6 ng.inputs vs 4.0+ ng.interface)."""
    if ng is None:
        return None
    if hasattr(ng, "interface"):
        for item in ng.interface.items_tree:
            if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name == socket_name:
                return item.identifier
    elif hasattr(ng, "inputs"):
        for inp in ng.inputs:
            if inp.name == socket_name:
                return inp.identifier
    return None


def get_gn_input_value(mod, socket_name):
    if mod is None or mod.node_group is None:
        return None
    sock_id = _get_gn_socket_id(mod.node_group, socket_name)
    if not sock_id:
        return None
    if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
        p = getattr(mod.properties.inputs, sock_id, None)
        return getattr(p, "value", None) if p is not None else None
    try:
        return mod[sock_id]
    except KeyError:
        return None


def set_gn_input_value(mod, socket_name, value):
    if mod is None or mod.node_group is None:
        return False
    sock_id = _get_gn_socket_id(mod.node_group, socket_name)
    if not sock_id:
        return False
    if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
        p = getattr(mod.properties.inputs, sock_id, None)
        if p is not None and hasattr(p, "value"):
            p.value = type(p.value)(value)
            return True
        return False
    try:
        mod[sock_id] = value
        return True
    except Exception:
        return False


def draw_gn_input_prop(layout, mod, socket_name, label):
    if mod is None or mod.node_group is None:
        return
    sock_id = _get_gn_socket_id(mod.node_group, socket_name)
    if not sock_id:
        return
    if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
        p = getattr(mod.properties.inputs, sock_id, None)
        if p is not None and hasattr(p, "value"):
            layout.prop(p, "value", text=label)
    else:
        try:
            _ = mod[sock_id]
            layout.prop(mod, f'["{sock_id}"]', text=label)
        except KeyError:
            pass


def weld_stocking_seams(mesh, dist=2e-4):
    """Merge unwelded UV/material-split vertices so curvature and smoothing stay continuous."""
    if mesh.shape_keys is not None or len(mesh.vertices) == 0:
        return 0
    bm = bmesh.new()
    bm.from_mesh(mesh)
    before = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=dist)
    after = len(bm.verts)
    if after < before:
        bm.to_mesh(mesh)
        mesh.update()
    bm.free()
    return before - after


def fill_foot_holes(mesh):
    """Cap small open holes in the foot/toe region (such as separated toenail sockets) with smooth domed geometry."""
    if mesh.shape_keys is not None or len(mesh.vertices) == 0:
        return 0
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.normal_update()
    if len(bm.verts) == 0:
        bm.free()
        return 0

    zs = [v.co.z for v in bm.verts]
    zmin, zmax = min(zs), max(zs)
    span = zmax - zmin
    if span < 1e-4:
        bm.free()
        return 0

    b_edges = [
        e for e in bm.edges
        if e.is_boundary and max(v.co.z for v in e.verts) <= zmin + 0.08 * span
    ]
    deform_layer = bm.verts.layers.deform.active
    uv_layers = list(bm.loops.layers.uv)
    visited = set()
    filled = 0

    for e in b_edges:
        if e in visited:
            continue
        stack = [e]
        comp = []
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            comp.append(cur)
            for v in cur.verts:
                for ne in v.link_edges:
                    if ne.is_boundary and ne not in visited:
                        stack.append(ne)

        vs = list({v for ed in comp for v in ed.verts})
        if not (3 <= len(vs) <= 48):
            continue
        if not all(sum(1 for ed in comp if v in ed.verts) == 2 for v in vs):
            continue

        center = sum((v.co for v in vs), Vector()) / len(vs)
        radius = max((v.co - center).length for v in vs)
        if radius > 0.025 * span:
            continue

        avg_n = sum((v.normal for v in vs), Vector())
        if avg_n.length < 1e-5:
            continue
        avg_n.normalize()

        w_sum = {}
        if deform_layer is not None:
            for v in vs:
                for gi, w in v[deform_layer].items():
                    w_sum[gi] = w_sum.get(gi, 0.0) + w / len(vs)

        rim_uv = {}
        uv_avg = {}
        for uvl in uv_layers:
            uv_map = {}
            pts = []
            for v in vs:
                v_pts = [lp[uvl].uv.copy() for lp in v.link_loops]
                if v_pts:
                    uv_map[v] = sum(v_pts, Vector((0.0, 0.0))) / len(v_pts)
                    pts.extend(v_pts)
            rim_uv[uvl] = uv_map
            uv_avg[uvl] = sum(pts, Vector((0.0, 0.0))) / max(len(pts), 1)

        res = bmesh.ops.contextual_create(bm, geom=comp)
        for f in res.get("faces", []):
            poke_res = bmesh.ops.poke(bm, faces=[f])
            center_verts = set(poke_res.get("verts", []))
            for cv in center_verts:
                cv.co = center + avg_n * (radius * 0.35)
                if deform_layer is not None:
                    for gi, w in w_sum.items():
                        cv[deform_layer][gi] = w
            for nf in poke_res.get("faces", []):
                nf.smooth = True
                for lp in nf.loops:
                    for uvl in uv_layers:
                        if lp.vert in center_verts:
                            lp[uvl].uv = uv_avg[uvl]
                        elif lp.vert in rim_uv[uvl]:
                            lp[uvl].uv = rim_uv[uvl][lp.vert]
                nf.normal_update()
                if nf.normal.dot(avg_n) < 0.0:
                    nf.normal_flip()
            filled += 1

    if filled > 0:
        bm.to_mesh(mesh)
        mesh.update()
    bm.free()
    return filled


_INSTEP_BLEND_WIDTH = 0.030


class _FootRegion:
    def __init__(self, heel, fwd, cut, toe_points, foot_points):
        self.heel = heel
        self.fwd = fwd
        vertical = Vector((0.0, 0.0, 1.0))
        self.side = vertical.cross(fwd).normalized()
        self.up = fwd.cross(self.side).normalized()
        self.cut = cut
        rear = min(self.axis(p) for p in foot_points)
        self.start = max(rear, cut - 0.022)
        self.transition_start = max(rear, cut - _INSTEP_BLEND_WIDTH)
        self.bounds = []
        for axis in (self.side, self.up):
            values = [(p - heel).dot(axis) for p in toe_points]
            self.bounds.append((min(values) - 0.012, max(values) + 0.012))
        self.end = max(self.axis(p) for p in toe_points) + 0.012
        self.vertices = {}
        self.coarse_collar = False

    def axis(self, point):
        return (point - self.heel).dot(self.fwd)

    def contains(self, point, t):
        return self.start <= t <= self.end and all(
            lo <= (point - self.heel).dot(axis) <= hi
            for axis, (lo, hi) in zip((self.side, self.up), self.bounds)
        )

    def directions(self, transform=None):
        axes = (self.fwd, self.side, self.up)
        if transform is not None:
            axes = tuple((transform @ axis).normalized() for axis in axes)
        fwd, side, up = axes
        diagonals = tuple(
            (fwd * a + side * b + up * c).normalized()
            for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)
        )
        return (fwd, -fwd, side, -side, up, -up, *diagonals)


def _armature(obj):
    return next((m.object for m in obj.modifiers if m.type == 'ARMATURE' and m.object), None)


def _nail_materials(mesh):
    keys = ('nail', '趾甲', '指甲', '爪')
    return {i for i, mat in enumerate(mesh.materials) if mat and any(k in mat.name.lower() for k in keys)}


def _nearby_nails(target, source=None):
    """Yield nails and fitted toe inserts that close sockets in the skin."""
    inverse = target.matrix_world.inverted_safe()
    bottom = min(v.co.z for v in target.data.vertices)
    foot = [v.co for v in target.data.vertices if v.co.z <= bottom + 0.16]
    xmin, xmax = min(p.x for p in foot) - 0.035, max(p.x for p in foot) + 0.035
    ymin, ymax = min(p.y for p in foot) - 0.035, max(p.y for p in foot) + 0.035
    zmin, zmax = bottom - 0.03, bottom + 0.18
    rig = _armature(target)
    view_layer = getattr(bpy.context, 'view_layer', None)
    collision_keys = ('mmd_tools_rigid', 'rigid', 'collider', 'collision', 'hitbox')
    accessory_keys = (
        'shoe', 'boot', 'heel', 'sandal', 'sock', 'stocking', 'ring', 'band', 'strap', 'cloth',
        'dress', 'skirt', 'pant', 'belt', 'bow', 'flower', 'metal', 'hair', 'tail', 'body', 'skin', 'leg',
        '鞋', '靴', '袜', '环', '带', '裙', '衣', '饰', '花', '结',
    )

    def overlaps(point):
        return xmin <= point.x <= xmax and ymin <= point.y <= ymax and zmin <= point.z <= zmax

    sockets = None

    def fitted_insert(obj):
        # Some models replace a narrow strip of toe skin with a separate
        # ring. Require coincident boundary vertices, not just proximity.
        nonlocal sockets
        if sockets is None:
            bm = bmesh.new()
            try:
                bm.from_mesh(target.data)
                rim = [v.co.copy() for v in bm.verts if v.is_boundary and v.co.z < bottom + .055]
            finally:
                bm.free()
            sockets = KDTree(max(1, len(rim)))
            for index, point in enumerate(rim):
                sockets.insert(point, index)
            sockets.balance()
        transform = inverse @ obj.matrix_world
        matches = set()
        for vertex in obj.data.vertices:
            p = transform @ vertex.co
            if p.z < bottom + .055 and overlaps(p):
                matches.update(i for _, i, _ in sockets.find_range(p, .00005))
                if len(matches) >= 6:
                    return True
        return False

    for obj in bpy.data.objects:
        if obj in (target, source) or obj.type != 'MESH' or not obj.data.vertices:
            continue
        if (obj.hide_viewport or obj.hide_render or obj.rigid_body is not None
                or obj.display_type in {'WIRE', 'BOUNDS'}
                or getattr(obj, 'mmd_type', 'NONE') not in ('NONE', 'MESH', '')):
            continue
        material_names = [mat.name.lower() for mat in obj.data.materials if mat is not None]
        if (any(key in name for name in material_names for key in collision_keys)
                or any(key in collection.name.lower() for collection in obj.users_collection
                       for key in ('rigidbody', 'collider'))):
            continue
        if view_layer is not None and obj.name in view_layer.objects and not obj.visible_get(view_layer=view_layer):
            continue
        obj_rig = _armature(obj)
        if obj_rig is not None and obj_rig != rig:
            continue
        materials = _nail_materials(obj.data)
        name = obj.name.lower()
        named = any(key in name for key in ('nail', '趾甲', '指甲', '爪'))
        explicit = named or bool(materials)
        if (not explicit and rig is not None and obj_rig == rig
                and any(key in name for key in ('metal', 'ring', '趾环', '趾戒', '金属'))
                and fitted_insert(obj)):
            yield obj, None
            continue
        if not explicit and (
            (rig is not None and obj_rig != rig) or len(obj.data.vertices) >= 1200
            or any(key in name for key in accessory_keys)
            or any(key in mat_name for mat_name in material_names for key in accessory_keys)
        ):
            continue
        transform = inverse @ obj.matrix_world
        points = [transform @ v.co for v in obj.data.vertices]
        if explicit:
            relevant = points if named else (points[index] for face in obj.data.polygons
                                              if face.material_index in materials for index in face.vertices)
            if any(overlaps(point) for point in relevant):
                yield obj, None if named else materials
            continue
        heights = [point.z for point in points]
        low, high = min(heights), max(heights)
        if low >= bottom - 0.015 and high <= bottom + 0.10 and high - low <= 0.055:
            if any(overlaps(point) for point in points):
                yield obj, None


def _mesh_surface(mesh, transform, materials=None):
    mesh.calc_loop_triangles()
    reverse = transform.to_3x3().determinant() < 0.0
    return (
        [transform @ v.co for v in mesh.vertices],
        [tuple(reversed(t.vertices)) if reverse else tuple(t.vertices) for t in mesh.loop_triangles
         if materials is None or mesh.polygons[t.polygon_index].material_index in materials],
        [tuple(f.vertices) for f in mesh.polygons if materials is None or f.material_index in materials],
    )


def _obstacle_surface(region, surfaces):
    """Clip original triangles to the transition plane, then sample their vertices, edges and faces."""
    points, triangles, samples = [], [], []
    for rest, coords, faces, polygons in surfaces:
        ts = [region.axis(p) for p in rest]
        axis_a, axis_b = region.side, region.up
        (lo_a, hi_a), (lo_b, hi_b) = region.bounds
        origin = region.heel
        in_zone = [region.start <= t <= region.end and lo_a <= (p - origin).dot(axis_a) <= hi_a
                   and lo_b <= (p - origin).dot(axis_b) <= hi_b for p, t in zip(rest, ts)]
        vertex_ids, crossings, normals, edge_normals = {}, {}, {}, {}
        for face in faces:
            if not any(in_zone[i] for i in face):
                continue
            clipped = []
            for a, b in zip(face, face[1:] + face[:1]):
                if ts[a] >= region.start:
                    if a not in vertex_ids:
                        vertex_ids[a] = len(points)
                        points.append(coords[a])
                    clipped.append(vertex_ids[a])
                if (ts[a] < region.start < ts[b]) or (ts[b] < region.start < ts[a]):
                    edge = tuple(sorted((a, b)))
                    if edge not in crossings:
                        crossings[edge] = len(points)
                        points.append(coords[a].lerp(coords[b], (region.start - ts[a]) / (ts[b] - ts[a])))
                    clipped.append(crossings[edge])
            if len(clipped) < 3:
                continue
            for b, c in zip(clipped[1:], clipped[2:]):
                a = clipped[0]
                cross = (points[b] - points[a]).cross(points[c] - points[a])
                if cross.length_squared < 1e-20:
                    continue
                face_normal = cross.normalized()
                triangles.append((a, b, c))
                samples.append(((points[a] + points[b] + points[c]) / 3, face_normal))
                for i, j in ((a, b), (b, c), (c, a)):
                    normals.setdefault(i, Vector())
                    normals[i] += cross
                    if (points[i] - points[j]).length_squared > 0.002 ** 2:
                        edge = (i, j) if i < j else (j, i)
                        edge_normals.setdefault(edge, Vector())
                        edge_normals[edge] += cross
        samples.extend((points[i], n.normalized()) for i, n in normals.items())
        samples.extend(((points[a] + points[b]) * 0.5, n.normalized()) for (a, b), n in edge_normals.items())
        for polygon in polygons:
            if len(polygon) == 3 or not any(in_zone[i] for i in polygon):
                continue
            center = sum((rest[i] for i in polygon), Vector()) / len(polygon)
            if region.contains(center, region.axis(center)):
                p = sum((coords[i] for i in polygon), Vector()) / len(polygon)
                n = sum((normals.get(vertex_ids.get(i), Vector()) for i in polygon), Vector()).normalized()
                samples.append((p, n))
    tree = BVHTree.FromPolygons(points, triangles, all_triangles=True) if triangles else None
    return points, triangles, samples, tree


def _ray_inside(tree, point, normal, directions):
    """Resolve ambiguous nearest-face signs at concavities and at triangle edges."""
    outward = inward = 0
    for direction in (normal, *directions):
        if direction.length_squared < 0.5:
            continue
        _, hit_normal, _, _ = tree.ray_cast(point, direction)
        if hit_normal is None:
            continue  # The leg may have an open cuff.
        facing = hit_normal.dot(direction)
        outward += facing > 0.03
        inward += facing < -0.03
    return outward > inward


def _self_intersection_count(tree, triangles):
    return sum(a < b and not any(i in triangles[b] for i in triangles[a]) for a, b in tree.overlap(tree))


def _clearance_changes(coords, faces, mutable, obstacle, directions, clearance, verify=False, outward=None, clearance_at=None, tree=None):
    """Keep the maximum deficit per triangle, then solve its outward displacement."""
    if tree is None:
        tree = BVHTree.FromPolygons(coords, faces, all_triangles=True)
    obstacle_points, obstacle_faces, samples, obstacle_tree = obstacle
    deficits = {}
    violations = 0

    def push(index, normal, amount):
        if outward is not None and (index not in deficits or amount > deficits[index][0]):
            reference = sum((outward[i] for i in faces[index]), Vector()).normalized()
            if reference.length_squared and normal.dot(reference) < 0.15:
                normal = reference
            deficits[index] = (amount, normal)

    for point, reference in samples:
        loc, normal, index, distance = tree.find_nearest(point)
        if loc is None:
            continue
        required = clearance_at(point) if clearance_at else clearance
        if not required:
            continue  # GN Drive offsets the retained instep and the flush join.
        outside = (point - loc).dot(normal) >= -1e-7
        if outside and distance > 1e-6:
            outside = not _ray_inside(tree, point, reference, directions)
        elif verify and distance >= required:
            # A clearly outward first hit resolves the common case with one ray.
            _, hit, _, _ = tree.ray_cast(point, reference)
            if hit is None or hit.dot(reference) <= 0.03:
                outside = not _ray_inside(tree, point, reference, directions)
        gap = -distance if outside else distance
        if gap < required - 2e-6:
            violations += 1
            push(index, normal, required - gap)

    # A BVH triangle intersection can catch a crossing between all of the samples.
    if obstacle_tree is not None:
        for fi, oi in tree.overlap(obstacle_tree):
            a, b, c = (coords[i] for i in faces[fi])
            normal = (b - a).cross(c - a).normalized()
            if normal.length_squared:
                penetration = max((obstacle_points[i] - a).dot(normal) for i in obstacle_faces[oi])
                required = clearance_at((a + b + c) / 3) if clearance_at else clearance
                if not required or (clearance_at and not any(clearance_at(obstacle_points[i]) for i in obstacle_faces[oi])):
                    continue
                violations += 1
                push(fi, normal, required + min(0.001, max(0.0, penetration)))
    constraints = {}
    for index, (amount, normal) in deficits.items():
        step = min(0.003, amount * 1.16)
        for vertex in faces[index]:
            falloff = mutable.get(vertex, 0.0)
            if falloff:
                constraints.setdefault(vertex, []).append((step * falloff, normal))

    changes = {}
    for vertex, planes in constraints.items():
        delta = Vector()
        reference = outward[vertex]
        planes.sort(key=lambda plane: plane[0], reverse=True)
        for _ in range(3):
            for step, normal in planes:
                deficit = step - delta.dot(normal)
                if deficit > 0.0:
                    delta += normal * deficit
            inward = delta.dot(reference)
            if inward < 0.0:
                delta -= reference * inward
            if delta.length_squared > 0.003 ** 2:
                delta.length = 0.003
        changes[vertex] = delta
    return changes, violations


def _transfer_cap_weights(cap_verts, toe_triangles, deform_layer, points, weights):
    # Cap weights are taken from original skin triangles, including on the sole.
    tree = BVHTree.FromPolygons(points, toe_triangles, all_triangles=True) if toe_triangles else None
    kd = KDTree(len(points))
    for i, point in enumerate(points):
        kd.insert(point, i)
    kd.balance()
    for vert in cap_verts:
        loc, _, index, _ = tree.find_nearest(vert.co) if tree is not None else (None, None, None, None)
        blended = {}
        if loc is not None:
            tri = toe_triangles[index]
            a, b, c = (points[i] for i in tri)
            ab, ac, ap = b - a, c - a, loc - a
            d00, d01, d11 = ab.dot(ab), ab.dot(ac), ac.dot(ac)
            determinant = d00 * d11 - d01 * d01
            if determinant > 1e-20:
                u = (d11 * ab.dot(ap) - d01 * ac.dot(ap)) / determinant
                v = (d00 * ac.dot(ap) - d01 * ab.dot(ap)) / determinant
                for i, weight in zip(tri, (1.0 - u - v, u, v)):
                    for group, value in weights[i].items():
                        blended[group] = blended.get(group, 0.0) + max(0.0, weight) * value
        if sum(blended.values()) < 1e-8:
            for _, i, distance in kd.find_n(vert.co, min(4, len(points))):
                for group, value in weights[i].items():
                    blended[group] = blended.get(group, 0.0) + value / (distance + 0.0005) ** 2
        total = sum(blended.values())
        if total > 0:
            for group, value in blended.items():
                if value > 0:
                    vert[deform_layer][group] = value / total

    # Soften changes between adjacent projected triangles, especially across toe clefts.
    # The scatter stays within the cap and retains the bone assignments from the toe zone.
    cap = set(cap_verts)
    for _ in range(7):
        updates = []
        for vert in cap_verts:
            adjacent = [e.other_vert(vert) for e in vert.link_edges if e.other_vert(vert) in cap]
            if not adjacent:
                continue
            own = dict(vert[deform_layer].items())
            if not own:
                continue
            blended = {i: 0.47 * w for i, w in own.items()}
            for neighbor in adjacent:
                for i, w in neighbor[deform_layer].items():
                    blended[i] = blended.get(i, 0.0) + 0.53 * w / len(adjacent)
            updates.append((vert, blended))
        for vert, blended in updates:
            total = sum(blended.values())
            for i, w in blended.items():
                vert[deform_layer][i] = w / total


def _diffuse_outward(changes, neighbors, outward, mask, passes=2):
    """Spread a pressure peak over the connected surface, preserving its outward constraint."""
    for _ in range(passes):
        spread = changes.copy()
        for i in {i for j in changes for i in neighbors.get(j, ()) if i in mask}:
            adjacent = neighbors[i]
            mean = sum((changes[j] for j in adjacent if j in changes), Vector()) / len(adjacent)
            normal = outward[i]
            own = changes.get(i, Vector())
            delta = own.lerp(mean, 0.65 * mask[i])
            if own.length_squared:
                # Preserve the correction along its original constraint direction.
                axis = own.normalized()
                delta += axis * max(0.0, (own - delta).dot(axis))
            delta += normal * max(0.0, -delta.dot(normal))
            if delta.length_squared > 1e-16:
                spread[i] = delta
        changes = spread
    return changes


def _fit_rest_foot(bm, faces, mutable, cap, obstacle, region, rings):
    """Fair the loft and resolve local clearance deficits."""
    surface = list(dict.fromkeys(v for f in faces for v in f.verts))
    indices = {v: i for i, v in enumerate(surface)}
    mask = {indices[v]: weight for v, weight in mutable.items() if v in indices}
    neighbors = {i: [indices[e.other_vert(v)] for e in v.link_edges if e.other_vert(v) in indices]
                 for v, i in indices.items() if i in mask}
    directions = region.directions()
    fair_ids = {indices[v] for v in cap}
    seam = set(rings[0])
    seam_ids = {indices[v] for v in seam}
    support_ids = {indices[w] for v in seam for edge in v.link_edges
                   if (w := edge.other_vert(v)) not in cap and w not in seam and indices.get(w) in mask}
    fair_ids.update(seam_ids | support_ids)

    across = {indices[v]: (indices[row[j - 1]], indices[row[(j + 1) % len(row)]])
              for row in rings for j, v in enumerate(row)}
    axial = {indices[v]: (indices[rings[k - 1][j]], indices[rings[k + 1][j]])
             for k, row in enumerate(rings[1:-1], 1) for j, v in enumerate(row)}

    blend_weights = {i: 1.0 if surface[i] in cap else
                     max(0.0, min(1.0, 1.0 + (region.axis(surface[i].co) - region.cut) / _INSTEP_BLEND_WIDTH))
                     for i in mask}
    blend_weights = {i: w * w * (3.0 - 2.0 * w) for i, w in blend_weights.items()}
    pit_budget = dict.fromkeys(mask, 0.00055)

    edge_faces = []
    for edge in {edge for v in cap | seam for edge in v.link_edges}:
        if edge.is_contiguous and all(f in faces for f in edge.link_faces):
            edge_faces.append(tuple(tuple(indices[v] for v in f.verts) for f in edge.link_faces))
    turn_budget = dict.fromkeys(mask, 0.00066)

    def ease_sharp_turns(coords, normals):
        # A sharp turn can be distributed across adjacent faces by a small
        # inward correction at the ridge. Keep ordinary convex crowns intact.
        shifted = [p + n * 0.0005 for p, n in zip(coords, normals)]

        def face_normal(face):
            origin = shifted[face[0]]
            return sum(((shifted[i] - origin).cross(shifted[j] - origin)
                        for i, j in zip(face[1:-1], face[2:])), Vector()).normalized()

        face_normals = {f: face_normal(f) for f in {f for pair in edge_faces for f in pair}}
        radians = math.radians(38)
        adjustments = {}
        for a, b in edge_faces:
            na, nb = face_normals[a], face_normals[b]
            excess = na.angle(nb, 0.0) - radians
            if excess <= 0.0:
                continue
            gradients = {}
            step = 0.00002
            for i in set(a + b):
                if i not in mask or turn_budget[i] <= 0.0:
                    continue
                p = shifted[i]
                shifted[i] = p - normals[i] * step
                angle = (face_normal(a) if i in a else na).angle(face_normal(b) if i in b else nb, 0.0)
                shifted[i] = p
                gradient = max(0.0, (excess + radians - angle) / step)
                if gradient > 0.0:
                    gradients[i] = gradient
            total = sum(g * g for g in gradients.values())
            for i, gradient in gradients.items():
                shift = min(turn_budget[i], 0.00016, 0.88 * excess * gradient / total)
                adjustments[i] = max(adjustments.get(i, 0.0), shift)
        for i, shift in adjustments.items():
            turn_budget[i] -= shift
        return {i: -normals[i] * shift for i, shift in adjustments.items()}

    def clearance_at(point):
        # Keep a 0.12 mm rest safety floor where fairing consumes the 0.35 mm
        # loft allowance. Verify the final clearance after the drive offset.
        t = max(0.0, min(1.0, (region.axis(point) - region.cut) / 0.006))
        return 0.00012 * t * t * (3.0 - 2.0 * t)

    def triangles():
        return [tuple(indices[lp.vert] for lp in tri) for tri in bm.calc_loop_triangles() if tri[0].face in faces]

    def apply(changes, tris, coords):
        active = [(a, b, c, (coords[b] - coords[a]).cross(coords[c] - coords[a]))
                  for a, b, c in tris if a in changes or b in changes or c in changes]
        trial = coords.copy()
        for i, delta in changes.items():
            trial[i] = coords[i] + delta
        for step in range(12):
            bad = set()
            for a, b, c, n in active:
                if n.length_squared > 1e-22 and (trial[b] - trial[a]).cross(trial[c] - trial[a]).dot(n) <= 0.30 * n.length_squared:
                    bad.update((a, b, c))
            bad.intersection_update(changes)
            if not bad:
                for i in changes:
                    surface[i].co = trial[i]
                return
            for i in bad:
                trial[i] = trial[i].lerp(coords[i], 0.5) if step < 8 else coords[i]

    def intersections(coords, tris):
        return _self_intersection_count(BVHTree.FromPolygons(coords, tris, all_triangles=True), tris)

    def take_step(changes, tris, coords):
        if not region.coarse_collar:
            apply(changes, tris, coords)
            return
        # A face orientation test alone cannot detect a crossing with another face.
        previous = intersections(coords, tris)
        for factor in (1.0, 0.5, 0.25):
            apply({i: d * factor for i, d in changes.items()}, tris, coords)
            if intersections([v.co for v in surface], tris) <= previous:
                return
            for i in changes:
                surface[i].co = coords[i]

    for iteration in range(24):
        bm.normal_update()
        coords = [v.co.copy() for v in surface]
        normals = [v.normal.copy() for v in surface]
        tris = triangles()
        if iteration < 12:
            fairing = {}
            for i, blend in blend_weights.items():
                if iteration < 6 and i not in fair_ids:
                    continue
                adjacent = neighbors[i]
                lengths = [(j, max(0.0015, (coords[j] - coords[i]).length)) for j in adjacent]
                delta = (sum(((coords[j] - coords[i]) / length for j, length in lengths), Vector())
                         / sum(1.0 / length for _, length in lengths))
                normal = normals[i]
                projection = delta.dot(normal)
                if iteration < 6:
                    if i in seam_ids or i in support_ids:
                        displacement = delta - normal * (0.30 * projection)
                        fairing[i] = displacement * min(0.25, 0.00026 / max(displacement.length, 1e-8))
                    else:
                        turn = max((1.0 - normal.dot(normals[j]) for j in adjacent), default=0.0)
                        strength = min(0.66, 0.37 + 0.85 * turn)
                        fairing[i] = strength * (delta - normal * (0.14 * projection))
                    continue
                tangent = delta - normal * projection
                strength = 0.28 if surface[i] in cap else 0.20
                tangent *= min(strength * blend, 0.00025 / max(tangent.length, 1e-8))
                # Opposed neighbors detect a pit along one direction even if
                # the surface curves outward along the other direction.
                facing = max(0.0, -normal.dot(region.up))
                directional = max(0.0, min(1.0, (facing - 0.45) / 0.40))
                for chords in (axial, across):
                    if i in chords:
                        j, k = chords[i]
                        a, b = coords[j] - coords[i], coords[k] - coords[i]
                        chord = a.lerp(b, a.length / max(1e-8, a.length + b.length))
                        projection = max(projection, directional * chord.dot(normal))
                lift = min(pit_budget[i], 0.00014, max(0.0, projection) * 0.44 * blend)
                pit_budget[i] -= lift
                fairing[i] = tangent + normal * lift
            if iteration >= 6:
                for i, shift in ease_sharp_turns(coords, normals).items():
                    fairing[i] += shift
            take_step(fairing, tris, coords)
            bm.normal_update()
            coords = [v.co.copy() for v in surface]
            normals = [v.normal.copy() for v in surface]
            tris = triangles()
        changes, violations = _clearance_changes(
            coords, tris, mask, obstacle, directions, _TOE_CLEARANCE, verify=True,
            outward=normals, clearance_at=clearance_at,
        )
        if not changes and iteration >= 11:
            return violations
        if changes:
            changes = {i: delta * min(1.0, 0.00035 / delta.length) for i, delta in changes.items() if delta.length}
            take_step(_diffuse_outward(changes, neighbors, normals, mask, passes=2), tris, coords)
    _, violations = _clearance_changes(
        [v.co.copy() for v in surface], triangles(), mask, obstacle, directions,
        _TOE_CLEARANCE, verify=True, clearance_at=clearance_at,
    )
    return violations


def _fair_sharp_cap(bm, faces, cap, obstacle, region):
    """Reduce sharp cap turns while preserving its join and skin clearance."""
    edges = {edge for vertex in cap for edge in vertex.link_edges if edge.is_contiguous}
    target_turn = math.radians(34)
    stop_turn = math.radians(39)
    bm.normal_update()
    if max((edge.calc_face_angle() for edge in edges), default=0.0) <= math.radians(42):
        return

    verts = list(dict.fromkeys(v for face in faces for v in face.verts))
    indices = {v: i for i, v in enumerate(verts)}
    geometry = [(edge, tuple(edge.link_faces)) for edge in edges]
    directions = region.directions()
    contact_tree = obstacle[3]
    mutable = {indices[v]: 1.0 for v in cap}
    budget = dict.fromkeys(cap, 0.003)
    step = 0.00002

    def clearance_at(point):
        return 0.000030 if region.axis(point) > region.cut + 0.003 else 0.0

    def score():
        turns = [edge.calc_face_angle() for edge in edges]
        return sum(max(0.0, angle - target_turn) ** 4 for angle in turns)

    def surface():
        coords = [v.co.copy() for v in verts]
        triangles = [tuple(indices[lp.vert] for lp in tri)
                     for tri in bm.calc_loop_triangles() if tri[0].face in faces]
        tree = BVHTree.FromPolygons(coords, triangles, all_triangles=True)
        pairs = _self_intersection_count(tree, triangles)
        changes, violations = _clearance_changes(
            coords, triangles, mutable, obstacle, directions, 0.000030,
            outward=[v.normal for v in verts], clearance_at=clearance_at,
        )
        return (pairs, violations), changes

    baseline, _ = surface()
    energy = score()
    for _ in range(55):
        if max(edge.calc_face_angle() for edge in edges) < stop_turn:
            return
        forces = {}
        for edge, (a, b) in geometry:
            angle = edge.calc_face_angle()
            excess = angle - target_turn
            if excess <= 0.0:
                continue
            gradients = {}
            for v in (set(a.verts) | set(b.verts)) & cap:
                if budget[v] <= 1e-7:
                    continue
                point = v.co.copy()
                gradient = Vector()
                for i in range(3):
                    v.co[i] += step
                    a.normal_update()
                    b.normal_update()
                    gradient[i] = (a.normal.angle(b.normal, 0.0) - angle) / step
                    v.co = point
                a.normal_update()
                b.normal_update()
                gradients[v] = gradient
            norm = sum(g.length_squared for g in gradients.values())
            if norm > 1e-8:
                for v, gradient in gradients.items():
                    forces.setdefault(v, Vector())
                    forces[v] -= gradient * (excess ** 3 / norm)
        if not forces:
            return
        previous = {v: v.co.copy() for v in forces}
        scale = 0.00019 / max(1e-8, max(change.length for change in forces.values()))
        for v, change in forces.items():
            change *= scale
            # Near contact, let the vertex move along the skin without using up
            # the clearance in its normal direction.
            _, normal, _, distance = contact_tree.find_nearest(v.co)
            if normal is not None and distance < 0.00050 and v.normal.dot(normal) > 0.4:
                change -= normal * min(0.0, change.dot(normal)) * (1.0 - distance / 0.00050)
            if change.length > budget[v]:
                change.length = budget[v]
        for factor in (1.0, 0.5, 0.25, 0.125, 0.0625):
            before = previous.copy()
            for v, change in forces.items():
                v.co = previous[v] + factor * change
            bm.normal_update()
            if score() < energy:
                trial, corrections = surface()
                # Restore contact after a tangential step changes which face
                # supports the skin. Accept only an independently checked result.
                for _ in range(3):
                    if trial[0] > baseline[0] or trial[1] <= baseline[1] or not corrections:
                        break
                    for i, change in corrections.items():
                        v = verts[i]
                        before.setdefault(v, v.co.copy())
                        remaining = budget[v] - (v.co - before[v]).length
                        if remaining > 0.0:
                            v.co += change * min(1.0, min(0.00014, remaining) / change.length)
                    bm.normal_update()
                    trial, corrections = surface()
                trial_energy = score()
                if trial_energy < energy and all(new <= old for new, old in zip(trial, baseline)):
                    energy, baseline = trial_energy, trial
                    for v, point in before.items():
                        budget[v] = max(0.0, budget[v] - (v.co - point).length)
                    break
            for v, point in before.items():
                v.co = point
        else:
            bm.normal_update()
            return


def _cut_foot(bm, geometry, origin, forward):
    result = bmesh.ops.bisect_plane(
        bm, geom=geometry, dist=1e-6, plane_co=origin, plane_no=forward,
        clear_outer=True, clear_inner=False,
    )
    cut_edges = [e for e in result['geom_cut'] if isinstance(e, bmesh.types.BMEdge) and e.is_valid and e.is_boundary]
    adj = {}
    for e in cut_edges:
        u, w = e.verts[0], e.verts[1]
        adj.setdefault(u, []).append(w)
        adj.setdefault(w, []).append(u)

    # Trace the closed components and choose the main perimeter.
    loops = []
    used_verts = set()
    for sv in adj:
        if sv in used_verts or len(adj[sv]) != 2:
            continue
        lp = [sv]
        prev_v = None
        cur_v = sv
        closed = False
        while True:
            used_verts.add(cur_v)
            if len(adj.get(cur_v, [])) != 2:
                break
            nxts = [x for x in adj[cur_v] if x != prev_v]
            if not nxts:
                break
            nxt = nxts[0]
            if nxt == sv:
                closed = True
                break
            if nxt in used_verts:
                break
            prev_v, cur_v = cur_v, nxt
            lp.append(cur_v)
        if closed:
            loops.append(lp)

    return sorted(loops, key=len, reverse=True), cut_edges


def _loop_edges(bm, loop):
    return [bm.edges.get((a, b)) for a, b in zip(loop, loop[1:] + loop[:1])]


def _weld_perimeter_vertex(bm, vertex, keep, edge, factor):
    deform = bm.verts.layers.deform.active
    if deform is not None:
        weights = {i: (1 - factor) * w for i, w in keep[deform].items()}
        for i, w in vertex[deform].items():
            weights[i] = weights.get(i, 0.0) + factor * w
        for i, w in weights.items():
            keep[deform][i] = w
    if factor:
        bmesh.ops.collapse_uvs(bm, edges=[edge])
    point = keep.co.lerp(vertex.co, factor)
    bmesh.ops.weld_verts(bm, targetmap={vertex: keep})
    keep.co = point


def _can_weld_edge(edge):
    a, b = edge.verts
    neighbors_a = {e.other_vert(a) for e in a.link_edges}
    neighbors_b = {e.other_vert(b) for e in b.link_edges}
    opposite = {v for f in edge.link_faces for v in f.verts if v not in (a, b)}
    return all(len(f.verts) == 3 for f in edge.link_faces) and neighbors_a & neighbors_b == opposite


def _repair_cut_triangles(bm, loop):
    """Rotate retained diagonals to avoid skinny triangles at the join."""
    def quality(a, b, c):
        normal = (b - a).cross(c - a)
        longest = max((b - a).length, (c - b).length, (a - c).length)
        return normal, normal.length / max(1e-8, longest)

    for _ in range(6):
        changed = False
        for seam in _loop_edges(bm, loop):
            if not seam or not seam.is_boundary:
                continue
            face = seam.link_faces[0]
            if len(face.verts) != 3 or 2.0 * face.calc_area() > 0.00165 * seam.calc_length():
                continue
            best = None
            for edge in face.edges:
                if not edge.is_contiguous or any(len(f.verts) != 3 for f in edge.link_faces):
                    continue
                a, b = edge.verts
                f, g = edge.link_faces
                if not any(lp.vert == a and lp.link_loop_next.vert == b for lp in f.loops):
                    a, b = b, a
                c = next(v for v in f.verts if v not in (a, b))
                d = next(v for v in g.verts if v not in (a, b))
                if bm.edges.get((c, d)):
                    continue
                fn, fq = quality(a.co, b.co, c.co)
                gn, gq = quality(b.co, a.co, d.co)
                n, nq = quality(c.co, d.co, b.co)
                m, mq = quality(d.co, c.co, a.co)
                ref = (fn + gn).normalized()
                score = min(nq, mq)
                if (score > 1.25 * min(fq, gq) and n.normalized().dot(ref) > 0.65
                        and m.normalized().dot(ref) > 0.65 and (best is None or score > best[0])):
                    best = (score, edge)
            if best and bmesh.utils.edge_rotate(best[1], False):
                changed = True
        if not changed:
            break


def _regularize_perimeter(bm, loop):
    """Resample the actual cut boundary, including the retained faces sharing it."""
    band = {f for v in loop for f in v.link_faces}
    bmesh.ops.triangulate(bm, faces=[f for f in band if len(f.verts) > 3], quad_method='BEAUTY')
    while len(loop) > 12:
        candidates = (e for e in sorted(_loop_edges(bm, loop), key=lambda e: e.calc_length())
                      if e.calc_length() < 0.0015 and e.is_boundary and _can_weld_edge(e)
                      and all(sum(link.is_boundary for link in v.link_edges) == 2 for v in e.verts))
        edge = next(candidates, None)
        if edge is None:
            break
        a, b = edge.verts
        loop.remove(b)
        _weld_perimeter_vertex(bm, b, a, edge, 0.5)

    ordered = []
    for a, b in zip(loop, loop[1:] + loop[:1]):
        ordered.append(a)
        edge = bm.edges.get((a, b))
        segments = math.ceil(edge.calc_length() / 0.0045)
        previous = a
        for remaining in range(segments, 1, -1):
            edge = bm.edges.get((previous, b))
            _, previous = bmesh.utils.edge_split(edge, previous, 1 / remaining)
            ordered.append(previous)
    if len(ordered) % 2:
        edges = _loop_edges(bm, ordered)
        i = max(range(len(edges)), key=lambda index: edges[index].calc_length())
        _, midpoint = bmesh.utils.edge_split(edges[i], ordered[i], 0.5)
        ordered.insert(i + 1, midpoint)
    band = {f for v in ordered for f in v.link_faces}
    bmesh.ops.triangulate(bm, faces=[f for f in band if len(f.verts) > 3], quad_method='BEAUTY')
    _repair_cut_triangles(bm, ordered)
    return ordered


def _convex_section(points):
    """Monotone-chain hull of the exact intersections in the transverse plane."""
    points = sorted(set(points))

    def half(ordered):
        result = []
        for point in ordered:
            while len(result) >= 2:
                a, b = result[-2:]
                cross = (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])
                if cross > 1e-12:
                    break
                result.pop()
            result.append(point)
        return result

    return half(points)[:-1] + half(reversed(points))[:-1]


def _section_edges(obstacle, region):
    points, faces, _, _ = obstacle
    axes = (region.fwd, region.side, region.up)
    coords = [tuple((p - region.heel).dot(axis) for axis in axes) for p in points]
    edges = {tuple(sorted((a, b))) for face in faces for a, b in zip(face, face[1:] + face[:1])}
    sections = [tuple(sorted((coords[a], coords[b]))) for a, b in edges]
    # A tensioned sock bridges the tips diagonally. Independent transverse
    # slices jump inward as soon as a shorter toe disappears from the slice.
    # Restrict the supporting chords to the cap, never the heel or instep.
    # Bridge across the toe tips only. Chords originating at the instep
    # tent the fabric above the nails, especially on high-arched feet.
    start = max(region.cut, max((p[0] for p in coords), default=region.cut) - .026)
    tips = [p for p in coords if p[0] >= start]
    if len(tips) >= 12:
        hull = bmesh.new()
        try:
            verts = [hull.verts.new(p) for p in tips]
            result = bmesh.ops.convex_hull(hull, input=verts, use_existing_faces=False)
            for edge in result["geom"]:
                if isinstance(edge, bmesh.types.BMEdge):
                    sections.append(tuple(sorted(tuple(v.co) for v in edge.verts)))
        finally:
            hull.free()
    return sections


def _section_hull(edges, t):
    intersections = []
    for a, b in edges:
        if not a[0] <= t <= b[0]:
            continue
        if b[0] - a[0] < 1e-9:
            intersections.extend((a[1:], b[1:]))
        else:
            f = (t - a[0]) / (b[0] - a[0])
            intersections.append((a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2])))
    return _convex_section(intersections)


def _section_planes(hull, clearance=_TOE_CLEARANCE):
    """Offset the supporting lines of a convex section by the rest clearance."""
    planes = []
    for a, b in zip(hull, hull[1:] + hull[:1]):
        edge = Vector((b[0] - a[0], b[1] - a[1]))
        if edge.length_squared > 1e-16:
            normal = Vector((edge.y, -edge.x)).normalized()
            planes.append((normal, normal.dot(Vector(a)) + clearance))
    return planes


def _toe_sections(bm, loop, normals, center, region, obstacle, count):
    """Loft across the toes, following the measured contour along the foot."""
    fwd, side, up = region.fwd, region.side, region.up
    edges = _section_edges(obstacle, region)
    tip = max((b[0] for _, b in edges), default=region.cut)
    length = tip - region.cut
    if length <= 1e-5:
        return [], []
    rim_t = tip - min(0.0022, 0.10 * length)
    width = max(0.001, max(abs((v.co - center).dot(side)) for v in loop))
    height = max(0.001, max(abs((v.co - center).dot(up)) for v in loop))
    blend_length = min(length * 0.50, max(0.014, 0.38 * width))
    angles = [math.atan2((v.co - center).dot(up) / height, (v.co - center).dot(side) / width) for v in loop]
    # Keep the angular map monotonic even when the cut has a concave sole.
    turns = [math.remainder(angles[i] - angles[i - 1], math.tau) for i in range(len(loop))]
    turns = [max(0.026, turn) for turn in turns]
    scale = math.tau / sum(turns)
    unwrapped = [angles[0]]
    for turn in turns[1:]:
        unwrapped.append(unwrapped[-1] + turn * scale)
    phase = sum(a - math.tau * i / len(loop) for i, a in enumerate(unwrapped)) / len(loop)
    count = max(count, math.ceil((rim_t - region.cut) / 0.0023))
    stations = []
    for k in range(1, count + 1):
        fraction = k / count
        t = region.cut + (rim_t - region.cut) * fraction
        hull = _section_hull(edges, t)
        if len(hull) < 3:
            return [], []
        planes = _section_planes(hull)
        center_sum = Vector((0.0, 0.0))
        area = 0.0
        for p, q in zip(hull, hull[1:] + hull[:1]):
            cross = p[0] * q[1] - p[1] * q[0]
            center_sum += (Vector(p) + Vector(q)) * cross
            area += cross
        xy = center_sum / (3 * area)
        origin = region.heel + fwd * t
        row, rays = [], []
        advance = t - region.cut
        blend = min(1.0, advance / blend_length)
        blend = blend * blend * (3.0 - 2.0 * blend)
        for i, vertex in enumerate(loop):
            a = unwrapped[i]
            even = phase + math.tau * i / len(loop)
            a += (even - a) * min(1.0, 1.4 * fraction ** 1.85)
            ray = Vector((width * math.cos(a), height * math.sin(a))).normalized()
            radius = min((d - n.dot(xy)) / n.dot(ray) for n, d in planes if n.dot(ray) > 1e-8)
            point = xy + ray * radius
            hit = origin + side * point.x + up * point.y
            if blend < 1.0:
                radial = side * ray.x + up * ray.y
                normal = normals[vertex]
                slope = -normal.dot(fwd) / max(0.35, normal.dot(radial))
                tangent = vertex.co + (fwd + radial * max(-1.1, min(1.1, slope))) * advance
                tangent += fwd * (t - region.axis(tangent))
                reach = min(0.018, (0.0012 + 0.70 * advance) * max(1.0, 0.07 / width))
                skin, skin_normal, _, _ = obstacle[3].ray_cast(tangent + radial * 0.018, -radial, 0.029)
                local = tangent
                if skin is not None and skin_normal.dot(radial) > 0.2 and skin_normal.dot(normal) > 0.0:
                    # Fade out the ray correction as it approaches the search limit.
                    delta = skin - tangent
                    proximity = min(1.0, 2.0 * max(0.0, 1.0 - delta.length / reach))
                    local += delta * proximity
                hit = (local + radial * (_TOE_CLEARANCE * blend)).lerp(hit, blend)
            row.append(hit)
            rays.append(side * ray.x + up * ray.y)
        stations.append((origin, xy, row, rays))

    rings = [loop]
    for k, (origin, center_2d, row, rays) in enumerate(stations):
        smoothed = []
        for i, (p, ray) in enumerate(zip(row, rays)):
            left, right = row[i - 1], row[(i + 1) % len(row)]
            circum = 0.07 * ((left + right) / 2 - p).dot(ray)
            axial = 0.0
            if 0 < k < len(stations) - 1:
                before, after = stations[k - 1][2][i], stations[k + 1][2][i]
                axial = 0.17 * ((before + after) / 2 - p).dot(ray)
            smoothed.append(p + ray * max(-0.00007, min(0.00009, circum + axial)))
        # The inherited instep remains flush while the toe rows form convex sections.
        progress = min(1.0, (region.axis(origin) - region.cut) / blend_length)
        if progress > 0.55:
            hull = _convex_section([((p - origin).dot(side), (p - origin).dot(up)) for p in smoothed])
            planes = _section_planes(hull, 0.0)
            for i, (p, ray) in enumerate(zip(smoothed, rays)):
                radial = Vector((ray.dot(side), ray.dot(up)))
                if planes and all(n.dot(center_2d) < d for n, d in planes):
                    radius = min((d - n.dot(center_2d)) / n.dot(radial) for n, d in planes if n.dot(radial) > 1e-8)
                    radial_base = Vector(((p - origin).dot(side), (p - origin).dot(up))) - center_2d
                    lift = min(0.00026, max(0.0, radius - radial_base.dot(radial)))
                    smoothed[i] = p + ray * (lift * progress)
        rings.append([bm.verts.new(p) for p in smoothed])
    # The grid meets the taper inside the last few millimeters of the envelope.
    front = [(t, planes) for t in (rim_t + (tip - rim_t) * i / 24 for i in range(25))
             if (planes := _section_planes(_section_hull(edges, t)))]
    return rings, front


def _fill_toe_grid(bm, rim, front, region):
    """Fill the front oval using opposite rails and project the patch onto the toe envelope."""
    count = len(rim)
    center = sum((v.co for v in rim), Vector()) / count
    width = max(abs((v.co - center).dot(region.side)) for v in rim)
    height = max(abs((v.co - center).dot(region.up)) for v in rim)
    half = count // 2
    span = max(2, min(half - 2, round(half * width / max(width + height, 1e-9))))
    # Keep the longer grid direction aligned across the width of the foot.
    corner = min(range(count), key=lambda i: (rim[i].co - center).dot(region.up) / max(height, 1e-9)
                 + (rim[(i + span // 2) % count].co - center).dot(region.up) / max(height, 1e-9)
                 + (rim[(i + span) % count].co - center).dot(region.up) / max(height, 1e-9))
    rim = rim[corner:] + rim[:corner]
    edges = _loop_edges(bm, rim)
    rails = edges[:span] + edges[half:half + span]
    # BMesh grid_fill takes two open rails. The other two arcs are its connectors.
    try:
        faces = bmesh.ops.grid_fill(bm, edges=rails, use_interp_simple=False, use_smooth=True)['faces']
    except ValueError:
        faces = []
    if not faces:
        # Coons interpolation uses the same four arcs when the native fill declines them.
        depth = half - span
        bottom = rim[:span + 1]
        right = rim[span:half + 1]
        top = list(reversed(rim[half:half + span + 1]))
        left = [rim[0], *reversed(rim[half + span:])]
        rows = [bottom]
        for y in range(1, depth):
            t = y / depth
            row = [left[y]]
            for x in range(1, span):
                u = x / span
                corners = bottom[0].co.lerp(bottom[-1].co, u).lerp(top[0].co.lerp(top[-1].co, u), t)
                co = bottom[x].co.lerp(top[x].co, t) + left[y].co.lerp(right[y].co, u) - corners
                row.append(bm.verts.new(co))
            rows.append(row + [right[y]])
        rows.append(top)
        faces = [bm.faces.new((row[i], row[i + 1], next_row[i + 1], next_row[i]))
                 for row, next_row in zip(rows, rows[1:]) for i in range(span)]

    # Orient the front to the loft before orienting the whole cap to the instep.
    if sum(edge.is_contiguous for edge in edges) * 2 < count:
        bmesh.ops.reverse_faces(bm, faces=faces)
    for face in faces:
        face.smooth = True
    boundary = set(rim)
    inside = list(dict.fromkeys(v for f in faces for v in f.verts if v not in boundary))
    fwd = region.fwd
    rim_t = region.axis(center)
    inner_neighbors = {v: [e.other_vert(v) for e in v.link_edges] for v in inside}
    for _ in range(32):
        locations = {v: sum((n.co for n in adj), Vector()) / len(adj) for v, adj in inner_neighbors.items()}
        for v, co in locations.items():
            v.co = co
    for v in inside:
        relative = v.co - region.heel
        xy = Vector((relative.dot(region.side), relative.dot(region.up)))
        advance = rim_t
        for (ta, a), (tb, b) in zip(front, front[1:]):
            da, db = (max(n.dot(xy) - d for n, d in planes) for planes in (a, b))
            if db <= 0.0:
                advance = tb
            elif da <= 0.0:
                advance = ta + (tb - ta) * (-da / (db - da))
        v.co += fwd * (advance - region.axis(v.co))
    # Fill small gaps in the front arc, using the projected grid rather than an
    # envelope from the whole foot. Fade the correction at the rim and the sole.
    envelope = _convex_section([((v.co - center).dot(region.side), region.axis(v.co)) for v in rim + inside])
    nose_edges = [(a, b) for a, b in zip(envelope, envelope[1:] + envelope[:1]) if a[0] > b[0]]
    for v in inside:
        across = (v.co - center).dot(region.side)
        depth = region.axis(v.co)
        front_t = max((b[1] + (a[1] - b[1]) * (across - b[0]) / (a[0] - b[0])
                       for a, b in nose_edges if b[0] <= across <= a[0]), default=depth)
        rise = min(1.0, max(0.0, (depth - rim_t) / 0.0015))
        v.co += fwd * min(0.00033, max(0.0, front_t - depth) * rise * 0.32)
    return faces, inside


def _toe_grid_uvs(grid_faces, interior, uv_layers):
    """Interpolate UVs across the grid and retain the loft's UVs at shared rim edges."""
    faces = set(grid_faces)
    interior = set(interior)
    rim = {v for f in faces for v in f.verts} - interior
    adjacent = {v: [e.other_vert(v) for e in v.link_edges] for v in interior}
    for layer in uv_layers:
        values = {}
        for v in rim:
            corners = [lp[layer].uv for lp in v.link_loops if lp.face not in faces]
            values[v] = sum(corners, Vector((0.0, 0.0))) / max(1, len(corners))
        center = sum(values.values(), Vector((0.0, 0.0))) / len(values)
        values.update(dict.fromkeys(interior, center))
        for _ in range(32):
            values.update({v: sum((values[w] for w in neighbors), Vector((0.0, 0.0))) / len(neighbors)
                           for v, neighbors in adjacent.items()})
        for f in grid_faces:
            for lp in f.loops:
                lp[layer].uv = values[lp.vert]
            for lp in f.loops:
                side = next((side for side in lp.edge.link_faces if side not in faces), None)
                if side is not None:
                    ends = {p.vert: p for p in side.loops}
                    lp[layer].uv = ends[lp.vert][layer].uv
                    other = lp.link_loop_next
                    other[layer].uv = ends[other.vert][layer].uv


def _preview_foot_cut(faces, heel, forward, cut):
    """Pick a cut behind any secondary loop, without mutating the original mesh."""
    face_spans = []
    vertices = {v for face in faces for v in face.verts}
    projections = {v: (v.co - heel).dot(forward) for v in vertices}
    for face in faces:
        ts = [projections[v] for v in face.verts]
        face_spans.append((min(ts), max(ts), face))
    candidates = []
    pinched = False
    rear_step = max(0.0025, (max(projections.values()) - min(projections.values())) * 0.004)
    for retreat in (0.0, 0.0005, 0.001, 0.0015, 0.002, 0.0025, 0.003, 0.0035,
                    0.004, 0.0045, 0.005, 0.006, 0.007, 0.008, 0.012, 0.018, 0.025,
                    *(0.025 + i * rear_step for i in range(1, 17))):
        t = cut - retreat
        strip = bmesh.new()
        try:
            vertices = {}
            crossing = {f for lo, hi, f in face_spans if lo <= t + 1e-6 and hi >= t - 1e-6}
            band = crossing | {near for f in crossing for e in f.edges for near in e.link_faces if near in faces}
            for face in band:
                for v in face.verts:
                    if v not in vertices:
                        vertices[v] = strip.verts.new(v.co)
                strip.faces.new([vertices[v] for v in face.verts])
            if not vertices:
                continue
            loops, edges = _cut_foot(
                strip, list(strip.verts) + list(strip.edges) + list(strip.faces), heel + forward * t, forward,
            )
            if loops and len(loops[0]) >= 8 and len(loops[0]) == len(edges):
                strip.normal_update()
                support_edges = {e for v in loops[0] for e in v.link_edges if e.is_manifold}
                fold = max((e.calc_face_angle() for e in support_edges), default=0.0)
                pinched |= not candidates and fold > math.pi / 2
                if fold > math.radians(60 if pinched else 90):
                    continue
                # Coarse support faces need more room to turn into the cap after subdivision.
                support_length = sum(e.calc_length() for e in edges) / len(edges)
                required = max(0.00125, 0.22 * support_length) if pinched else 0.00125
                local = _regularize_perimeter(strip, loops[0])
                minimum = min((2.0 * f.calc_area() / max(e.calc_length(), 1e-8)
                               for e in _loop_edges(strip, local) for f in e.link_faces), default=0.0)
                candidates.append((min(required, minimum) - retreat * 0.045, t))
                if minimum >= required or (not pinched and retreat >= 0.007):
                    break
        finally:
            strip.free()
    return max(candidates)[1] if candidates else None


def _detached_nail_islands(faces):
    """Identify nail-only components while preserving attached nail material faces."""
    remaining = set(faces)
    while remaining:
        queue = [remaining.pop()]
        island = []
        detached = True
        while queue:
            face = queue.pop()
            island.append(face)
            for vertex in face.verts:
                for neighbor in vertex.link_faces:
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        queue.append(neighbor)
                    elif neighbor not in faces:
                        detached = False
        if detached:
            yield island, {vertex for face in island for vertex in face.verts}


def _orient_cap(bm, cap, seam, origin):
    """Keep the retained leg's winding and orient the generated cap at its seam."""
    bm.normal_update()
    outward = sum(f.normal.dot(f.calc_center_median() - origin) for f in cap)
    agreements = disagreements = 0
    for a, b in zip(seam, seam[1:] + seam[:1]):
        edge = bm.edges.get((a, b))
        agreements += edge.is_contiguous
        disagreements += not edge.is_contiguous
    if disagreements > agreements or (agreements == disagreements and outward < 0):
        bmesh.ops.reverse_faces(bm, faces=list(cap))
        bm.normal_update()


def wrap_toes_as_mitten(target, regions=None, nail_sources=None, *, source=None, source_height=0.0, _retry=0):
    """Replace separated 5-toe geometry with a single smooth mitten stocking envelope enclosing all toes and nails."""
    mesh = target.data
    if mesh.shape_keys is not None or len(mesh.vertices) < 60:
        return 0
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.normal_update()
    if len(bm.verts) < 60:
        bm.free()
        return 0

    zs = [v.co.z for v in bm.verts]
    zmin, zmax = min(zs), max(zs)
    span = zmax - zmin
    if span < 0.05:
        bm.free()
        return 0

    # Extracting the legs must not change the ankle search or the heel-to-toe frame.
    # Use the source's height in stocking coordinates when the target is a subset.
    anatomy_span = max(span, source_height)
    if not source_height and source is not None and len(source.data.vertices) > len(mesh.vertices):
        transform = target.matrix_world.inverted_safe() @ source.matrix_world
        heights = [(transform @ v.co).z for v in source.data.vertices]
        anatomy_span = max(span, max(heights) - min(heights))
    foot_h = anatomy_span if anatomy_span < 0.25 else min(max(0.14 * anatomy_span, 0.10), 0.25 * anatomy_span)
    nail_materials = _nail_materials(mesh)
    merged_nails = {f for f in bm.faces if f.material_index in nail_materials}
    nail_islands = list(_detached_nail_islands(merged_nails))
    detached_verts = {v for _, vertices in nail_islands for v in vertices}
    foot_vs = {v for v in bm.verts if v.co.z <= zmin + foot_h and v not in detached_verts}
    seen = set()
    feet = []
    for v in foot_vs:
        if v in seen:
            continue
        stack = [v]
        comp = set()
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            comp.add(cur)
            for e in cur.link_edges:
                other = e.other_vert(cur)
                if other in foot_vs and other not in seen:
                    stack.append(other)
        if len(comp) >= 40:
            feet.append(comp)

    if not feet:
        bm.free()
        return 0

    deform_layer = bm.verts.layers.deform.active
    uv_layers = list(bm.loops.layers.uv)
    bm.verts.index_update()
    original = _mesh_surface(mesh, Matrix.Identity(4))
    obstacle_inputs = [(original[0], *original)]
    inverse = target.matrix_world.inverted_safe()
    if nail_sources is None:
        nail_sources = list(_nearby_nails(target))
    for obj, materials in nail_sources:
        surface = _mesh_surface(obj.data, inverse @ obj.matrix_world, materials)
        obstacle_inputs.append((surface[0], *surface))
    completed = []
    wrapped = 0
    evaluated_surface = None
    has_static_subdivision = (_armature(target) is None
                              and any(m.type == 'SUBSURF' and m.show_viewport for m in target.modifiers))

    for fset in feet:
        fset = {v for v in fset if v.is_valid}
        if len(fset) < 40:
            continue
        fzmax = max(v.co.z for v in fset)
        ankle_vs = [v for v in fset if v.co.z >= fzmax - 0.02]
        if not ankle_vs:
            continue
        ankle_c = sum((v.co for v in ankle_vs), Vector()) / len(ankle_vs)

        low_vs = [v for v in fset if v.co.z <= zmin + 0.06 * anatomy_span]
        if len(low_vs) < 10:
            f_zmid = 0.5 * (min(v.co.z for v in fset) + fzmax)
            low_vs = [v for v in fset if v.co.z <= f_zmid]
        if len(low_vs) < 10:
            continue

        far_vs = sorted(low_vs, key=lambda v: (v.co - ankle_c).length, reverse=True)[:max(10, len(low_vs) // 10)]
        tip_c = sum((v.co for v in far_vs), Vector()) / len(far_vs)
        heel_vs = sorted(low_vs, key=lambda v: (v.co - tip_c).length, reverse=True)[:max(10, len(low_vs) // 10)]
        heel_c = sum((v.co for v in heel_vs), Vector()) / len(heel_vs)
        fwd_vec = tip_c - heel_c
        if fwd_vec.length < 1e-4:
            continue
        fwd = fwd_vec.normalized()
        if abs(fwd.z) > 0.9:
            continue
        # Estimate yaw from bounding centers through the heel and the ball of the foot.
        # Averaging the farthest toe vertices alone biases the cut toward the longest toe.
        horizontal = Vector((fwd.x, fwd.y, 0.0)).normalized()
        for _ in range(2):
            cross = Vector((-horizontal.y, horizontal.x, 0.0))
            projections = [(v.co.dot(horizontal), v.co.dot(cross)) for v in low_vs]
            lo = min(t for t, _ in projections)
            length = max(t for t, _ in projections) - lo
            bands = [[(t, s) for t, s in projections if lo + a * length <= t <= lo + b * length]
                     for a, b in ((0.16, 0.43), (0.55, 0.77))]
            if not all(bands):
                break
            centers = [(sum(t for t, _ in band) / len(band),
                        0.5 * (min(s for _, s in band) + max(s for _, s in band))) for band in bands]
            along, across = (b - a for a, b in zip(*centers))
            horizontal = (horizontal * along + cross * across).normalized()
        # The forefoot direction follows the pitched ankle-to-toe axis. A mean
        # of heel and ankle directions avoids an almost grazing toe-tip cut.
        pitch = 0.59 * fwd.z + 0.41 * (tip_c - ankle_c).normalized().z
        fwd = horizontal * math.sqrt(1.0 - pitch ** 2) + Vector((0.0, 0.0, pitch))

        projs = {v: (v.co - heel_c).dot(fwd) for v in fset}
        pmin, pmax = min(projs.values()), max(projs.values())
        if pmax - pmin < 0.03:
            continue

        max_c = 0
        t_merge = None
        max_steps = max(2, int((pmax - pmin) * 0.65 / 0.002))
        for step in range(1, max_steps):
            t = pmax - step * 0.002
            sub = {v for v in fset if projs[v] >= t}
            vseen = set()
            comps = []
            for v in sub:
                if v in vseen:
                    continue
                q = [v]
                cnt = 0
                while q:
                    u = q.pop()
                    if u in vseen:
                        continue
                    vseen.add(u)
                    cnt += 1
                    for e in u.link_edges:
                        w = e.other_vert(u)
                        if w in sub and w not in vseen:
                            q.append(w)
                if cnt >= 4:
                    comps.append(cnt)
            if len(comps) > max_c:
                max_c = len(comps)
            if max_c >= 2 and len(comps) == 1:
                t_merge = t
                break

        if max_c < 2 or t_merge is None:
            continue

        foot_faces = {f for v in fset for f in v.link_faces}
        # Join the wrap behind the toe roots, before the toes split into islands.
        cut = t_merge - (.006,.013,.021,.028)[_retry]
        t_cut = _preview_foot_cut(foot_faces, heel_c, fwd, cut)
        if t_cut is None:
            continue
        plane_co = heel_c + fwd * t_cut

        toe_vertices = [v for v in fset if projs[v] >= t_cut - 0.004]
        if len(toe_vertices) < 12:
            continue
        toe_points = [v.co.copy() for v in toe_vertices]
        region = _FootRegion(heel_c, fwd, t_cut, toe_points, [v.co for v in fset])
        obstacle = _obstacle_surface(region, obstacle_inputs)
        if not obstacle[2]:
            continue

        foot_edges = {e for f in foot_faces for e in f.edges}
        foot_verts = {v for f in foot_faces for v in f.verts}
        loop_triangles = [tri for tri in bm.calc_loop_triangles() if tri[0].face in foot_faces]
        toe_ids = {v: i for i, v in enumerate(toe_vertices)}
        toe_triangles = [tuple(toe_ids[lp.vert] for lp in tri) for tri in loop_triangles
                         if all(lp.vert in toe_ids for lp in tri)]
        toe_weights = [dict(v[deform_layer].items()) for v in toe_vertices] if deform_layer else []

        cut_loops, cut_edges = _cut_foot(bm, list(foot_verts) + list(foot_edges) + list(foot_faces), plane_co, fwd)
        if len(cut_loops) != 1 or len(cut_loops[0]) != len(cut_edges):
            # Discard the BMesh transaction if the preview does not match the cut.
            bm.free()
            return 0
        perimeter = sum(edge.calc_length() for edge in cut_edges)
        region.coarse_collar = perimeter / len(cut_edges) > 0.014
        if region.coarse_collar and has_static_subdivision:
            # A coarse cage can contain sharp folds hidden by its live limit surface.
            # Sample the visible skin in the same local frame while retaining the cage join.
            if evaluated_surface is None:
                evaluated = target.evaluated_get(bpy.context.evaluated_depsgraph_get())
                surface_mesh = evaluated.to_mesh()
                try:
                    evaluated_surface = _mesh_surface(surface_mesh, inverse @ evaluated.matrix_world)
                finally:
                    evaluated.to_mesh_clear()
            visible = _obstacle_surface(region, [(evaluated_surface[0], *evaluated_surface), *obstacle_inputs[1:]])
            if visible[2]:
                obstacle = visible
        loop = _regularize_perimeter(bm, cut_loops[0])
        if not all(edge is not None and edge.is_boundary for edge in _loop_edges(bm, loop)):
            bm.free()
            return 0
        cut_center = sum((v.co for v in loop), Vector()) / len(loop)
        area_vec = Vector()
        for i in range(len(loop)):
            a = loop[i].co - cut_center
            b = loop[(i + 1) % len(loop)].co - cut_center
            area_vec += a.cross(b)
        if area_vec.dot(fwd) < 0.0:
            loop.reverse()

        M = len(loop)
        # Capture edge UV data from the remaining instep faces before adding new mitten cap faces
        edge_uv_info = []
        for i in range(M):
            v_i = loop[i]
            v_ni = loop[(i + 1) % M]
            e = bm.edges.get((v_i, v_ni))
            f_back = next((f for f in e.link_faces), None) if e and e.link_faces else None
            per_uv = {}
            if f_back is not None:
                mid_3d = 0.5 * (v_i.co + v_ni.co)
                back_verts = [fv for fv in f_back.verts if fv != v_i and fv != v_ni]
                back_3d = (
                    sum((fv.co for fv in back_verts), Vector()) / len(back_verts)
                    if back_verts
                    else mid_3d - fwd * 0.005
                )
                dist_fwd = max((mid_3d - back_3d).length, 1e-4)
                for uvl in uv_layers:
                    lp_i = next((lp for lp in f_back.loops if lp.vert == v_i), None)
                    lp_ni = next((lp for lp in f_back.loops if lp.vert == v_ni), None)
                    uv_i = lp_i[uvl].uv.copy() if lp_i is not None else Vector((0.0, 0.0))
                    uv_ni = lp_ni[uvl].uv.copy() if lp_ni is not None else uv_i.copy()
                    back_uvs = [lp[uvl].uv for lp in f_back.loops if lp.vert != v_i and lp.vert != v_ni]
                    if back_uvs:
                        mid_uv = 0.5 * (uv_i + uv_ni)
                        back_uv = sum(back_uvs, Vector((0.0, 0.0))) / len(back_uvs)
                        uv_dir = (mid_uv - back_uv) / dist_fwd
                        if uv_dir.length > 3.0:
                            uv_dir = uv_dir.normalized() * 3.0
                    else:
                        uv_dir = Vector((0.0, 0.0))
                    per_uv[uvl] = ((uv_i, uv_dir), (uv_ni, uv_dir))
            edge_uv_info.append(per_uv)

        # The two faces along a loft column must project the same corner when
        # their original instep UVs agree. Keep genuine chart seams at the join.
        for i, edge_uv in enumerate(edge_uv_info):
            prev_uv = edge_uv_info[i - 1]
            for layer in edge_uv.keys() & prev_uv.keys():
                uv, direction = edge_uv[layer][0]
                prev, prev_direction = prev_uv[layer][1]
                if (uv - prev).length_squared <= 1e-12:
                    corner = (uv.lerp(prev, 0.5), direction.lerp(prev_direction, 0.5))
                    edge_uv[layer] = (corner, edge_uv[layer][1])
                    prev_uv[layer] = (prev_uv[layer][0], corner)

        # Leave the cut flush and blend the fairing back into the instep.
        band = set(loop)
        for _ in range(2):
            band.update(e.other_vert(v) for v in tuple(band) for e in v.link_edges)
        mutable = dict.fromkeys(loop, 0.32)
        band.update(v for v in foot_verts if v.is_valid and region.axis(v.co) >= region.transition_start)
        for v in band - set(loop):
            distance = (v.co - plane_co).dot(fwd)
            blend = max(0.0, min(1.0, 1.0 + distance / _INSTEP_BLEND_WIDTH))
            if blend:
                mutable[v] = 0.3 * blend ** 3 * (10.0 + blend * (-15.0 + 6.0 * blend))
        bm.normal_update()
        normals = {v: sum((f.normal * f.calc_area() for f in v.link_faces), Vector()).normalized()
                   for v in mutable}
        # Smooth the normal field used to extend the instep tangent into the cap.
        for _ in range(3):
            normals = {v: n.lerp(sum((normals.get(e.other_vert(v), e.other_vert(v).normal)
                                       for e in v.link_edges), Vector()).normalized(), 0.4).normalized()
                       for v, n in normals.items()}
        for v in loop:
            up = max(0.0, normals[v].dot(region.up))
            mutable[v] = 0.45 - 0.37 * up * up
        origin = sum((v.co for v in loop), Vector()) / len(loop)
        rings, front = _toe_sections(bm, loop, normals, origin, region, obstacle, 16)
        if not rings:
            bm.free()
            return 0
        R = len(rings) - 1

        new_faces = []
        for r in range(R):
            for i in range(M):
                ni = (i + 1) % M
                f = bm.faces.new((rings[r][i], rings[r][ni], rings[r + 1][ni], rings[r + 1][i]))
                new_faces.append((r, i, f))
        grid, interior = _fill_toe_grid(bm, rings[R], front, region)
        cap_verts = [v for ring in rings[1:] for v in ring] + interior
        cap_set = set(cap_verts)
        cap_faces = {face for _, _, face in new_faces} | set(grid)
        if (not grid or any(len(v.link_edges) > 6 for v in cap_verts)
                or any(not edge.is_manifold for v in cap_verts for edge in v.link_edges)
                or any(len(f.verts) != 4 for f in grid)):
            bm.free()
            return 0
        mutable.update(dict.fromkeys(cap_verts, 1.0))
        transition = {f for v in band for f in v.link_faces}
        foot_faces = cap_faces | transition | {f for f in foot_faces if f.is_valid}
        _orient_cap(bm, cap_faces, loop, origin)
        if not all(edge.is_contiguous for edge in _loop_edges(bm, loop)):
            bm.free()
            return 0
        for f in transition:
            f.smooth = True
            for edge in f.edges:
                if edge.is_manifold and all(v in mutable for v in edge.verts):
                    edge.smooth = True

        # Compute cumulative arc length along each column for smooth UV extrapolation
        col_arc = [[0.0] * (R + 1) for _ in range(M)]
        for i in range(M):
            acc = 0.0
            for r in range(R):
                acc += (rings[r + 1][i].co - rings[r][i].co).length
                col_arc[i][r + 1] = acc

        for r, i, f in new_faces:
            ni = (i + 1) % M
            f.smooth = True
            per_uv = edge_uv_info[i]
            for uvl in uv_layers:
                if uvl not in per_uv:
                    continue
                (uv_i, dir_i), (uv_ni, dir_ni) = per_uv[uvl]
                for lp in f.loops:
                    if lp.vert == rings[r][i]:
                        lp[uvl].uv = uv_i + dir_i * col_arc[i][r]
                    elif lp.vert == rings[r][ni]:
                        lp[uvl].uv = uv_ni + dir_ni * col_arc[ni][r]
                    elif r < R and lp.vert == rings[r + 1][ni]:
                        lp[uvl].uv = uv_ni + dir_ni * col_arc[ni][r + 1]
                    elif r < R and lp.vert == rings[r + 1][i]:
                        lp[uvl].uv = uv_i + dir_i * col_arc[i][r + 1]
        _toe_grid_uvs(grid, interior, uv_layers)
        violations = _fit_rest_foot(bm, foot_faces, mutable, cap_set, obstacle, region, rings)
        _fair_sharp_cap(bm, foot_faces, cap_set, obstacle, region)
        bm.normal_update()
        seam_edges = _loop_edges(bm, loop)
        join_faces = cap_faces | {face for edge in seam_edges for face in edge.link_faces}
        bm.verts.index_update()
        triangles = [tuple(lp.vert.index for lp in tri) for tri in bm.calc_loop_triangles() if tri[0].face in join_faces]
        shell = BVHTree.FromPolygons([v.co for v in bm.verts], triangles, all_triangles=True)
        failed=any(e.calc_face_angle() >= math.pi / 2 for e in seam_edges) or _self_intersection_count(shell, triangles)
        if failed and len(mesh.vertices)>7000:
            # Fair only the involved rows. Retest both fold angle and non-adjacent
            # triangle intersections before committing the new toe envelope.
            around=set(loop)
            for _ in range(2):
                around.update(w for v in list(around) for e in v.link_edges for w in e.verts)
            for n in range(6):
                for _ in range(3):
                    bmesh.ops.smooth_vert(bm,verts=list(around),factor=.45,use_axis_x=True,use_axis_y=True,use_axis_z=True)
                bm.normal_update()
                triangles=[tuple(lp.vert.index for lp in tri) for tri in bm.calc_loop_triangles() if tri[0].face in join_faces]
                shell=BVHTree.FromPolygons([v.co for v in bm.verts],triangles,all_triangles=True)
                cuts=_self_intersection_count(shell,triangles)
                sharp=[e for e in seam_edges if e.calc_face_angle()>=math.pi/2]
                print('CAP',_retry,n,len(sharp),cuts,flush=True)
                if not cuts and not sharp:
                    failed=False
                    break
                around.update(cap_verts)
        if failed:
            bm.free()
            if _retry<3 and len(mesh.vertices)>7000:
                print('RE: retry folded toe join farther behind toe roots',_retry+1,flush=True)
                return wrap_toes_as_mitten(target,regions,nail_sources,source=source,
                                           source_height=source_height,_retry=_retry+1)
            print('RE 丝袜: skipped a toe wrap with a folded or intersecting join')
            return 0
        if violations:
            print(f'RE 丝袜: {violations} unresolved rest-space foot clearance constraints')
        if deform_layer is not None:
            _transfer_cap_weights(cap_verts, toe_triangles, deform_layer, toe_points, toe_weights)
        # Merged nail islands covered by the cap must not remain as inner stocking faces.
        covered_nails = [face for island, vertices in nail_islands if all(v.is_valid for v in vertices)
                         and all(region.contains(v.co, region.axis(v.co)) for v in vertices)
                         for face in island]
        if covered_nails:
            bmesh.ops.delete(bm, geom=covered_nails, context='FACES')
        # Retain the transition weights for deformation masks and evaluated fitting.
        region.start = region.transition_start
        completed.append((region, mutable))

        wrapped += 1

    if wrapped > 0:
        bm.verts.index_update()
        if regions is not None:
            for region, mutable in completed:
                region.vertices = {v.index: weight for v, weight in mutable.items() if v.is_valid}
                regions.append(region)
        bm.to_mesh(mesh)
        mesh.update()
    bm.free()
    return wrapped


def detect_crotch_z(mesh):
    """Detect crotch Z height when mesh includes both separated legs and a joined pelvis/waist."""
    if len(mesh.vertices) == 0:
        return None
    zs = [v.co.z for v in mesh.vertices]
    zmin, zmax = min(zs), max(zs)
    span = zmax - zmin
    if span <= 1e-4:
        return None

    has_two_legs_below = False
    for pct in range(15, 45, 5):
        lo = zmin + span * (pct / 100.0)
        hi = zmin + span * ((pct + 5) / 100.0)
        xs = [abs(v.co.x) for v in mesh.vertices if lo <= v.co.z <= hi]
        if xs and min(xs) >= 0.015:
            has_two_legs_below = True
            break
    if not has_two_legs_below:
        return None

    for pct in range(35, 95, 2):
        lo = zmin + span * (pct / 100.0)
        hi = zmin + span * ((pct + 3) / 100.0)
        xs = [abs(v.co.x) for v in mesh.vertices if lo <= v.co.z <= hi]
        if xs and min(xs) < 0.015:
            return lo
    return None


def compute_smart_cuff_height(mesh, length_mode="THIGH"):
    """Compute normalized stocking_h cuff top height tailored to leg-only vs waist-included meshes."""
    zs = [v.co.z for v in mesh.vertices]
    if not zs:
        return 0.872, False
    zmin, zmax = min(zs), max(zs)
    span = max(1e-4, zmax - zmin)
    crotch_z = detect_crotch_z(mesh)
    has_waist = crotch_z is not None and zmax > crotch_z * 1.12

    if length_mode == "PANTYHOSE":
        return 0.96, has_waist
    if length_mode == "KNEE":
        if has_waist:
            val = (crotch_z * 0.54 - zmin) / span
            return max(0.25, min(0.75, val)), True
        return 0.50, False

    if has_waist:
        val = (crotch_z * 0.90 - zmin) / span
        return max(0.30, min(0.92, val)), True
    return 0.872, False


def ensure_stocking_uv(mesh):
    if "Stocking_UV" in mesh.uv_layers:
        return False
    if len(mesh.uv_layers) == 0:
        mesh.uv_layers.new(name="Stocking_UV", do_init=True)
        return True
    prev_active = mesh.uv_layers.active
    mesh.uv_layers.new(name="Stocking_UV", do_init=True)
    if prev_active is not None:
        mesh.uv_layers.active = prev_active
    return True


_connected_components = foot_cutout._connected_components


def ensure_toe_coord_attribute(obj, regions=(), force=False):
    """Write metric foot cutout SDFs, hem arc length, and legacy forefoot coordinates."""
    return foot_cutout.ensure_foot_cutout_attributes(obj, regions=regions, force=force)


def _vertex_neighbors(vert):
    return (edge.other_vert(vert) for edge in vert.link_edges if edge.link_faces)


def _stocking_seam_path(start, end, allowed, penalty, edges=None):
    """Trace a single non-branching chain through the lowest-cost edges."""
    costs = {start: 0.0}
    parents = {}
    queue = [(0.0, start.index, start)]
    while queue:
        cost, _, vert = heappop(queue)
        if vert == end:
            path = []
            while vert != start:
                edge = parents[vert]
                path.append(edge)
                vert = edge.other_vert(vert)
            return path
        if cost > costs[vert]:
            continue
        for edge in vert.link_edges:
            other = edge.other_vert(vert)
            if other not in allowed or not edge.link_faces or (edges is not None and edge not in edges):
                continue
            step = max(edge.calc_length(), 1e-8) * (1.0 + (penalty[vert] + penalty[other]) * 0.5)
            total = cost + step
            if total < costs.get(other, math.inf):
                costs[other] = total
                parents[other] = edge
                heappush(queue, (total, other.index, other))
    return []


def _trace_sock_seam(leg, z_min, span, edges=None, top_boundary=None):
    ankle = z_min + 0.16 * span
    foot = [v for v in leg if v.co.z <= ankle]
    if len(foot) < 3:
        return
    foot_set = set(foot)
    above_ankle = [v for v in leg if ankle < v.co.z <= z_min + 0.30 * span]
    ankle_verts = above_ankle or sorted(leg, key=lambda v: abs(v.co.z - ankle))[:max(3, len(leg) // 12)]
    center = sum((v.co.xy for v in ankle_verts), Vector((0.0, 0.0))) / len(ankle_verts)
    toe_band = [v for v in foot if v.co.z <= z_min + 0.15 * span]
    toe_tip = max(toe_band, key=lambda v: (v.co.xy - center).length_squared)
    forward = toe_tip.co.xy - center
    if forward.length < 1e-6:
        forward = Vector((0.0, -1.0))
    forward.normalize()
    sideways = Vector((-forward.y, forward.x))
    # Estimate the center and surface extents at each height and along the bottom of the foot.
    projection = {v: ((v.co.xy - center).dot(sideways), (v.co.xy - center).dot(forward)) for v in leg}
    height_bands = {}
    sole_bands = {}
    band_size = max(span * 0.035, 1e-6)
    sole_band_size = band_size * 0.5
    for vert, (side, along) in projection.items():
        height_bands.setdefault(int((vert.co.z - z_min) / band_size), []).append((side, along))
        if vert in foot_set:
            sole_bands.setdefault(math.floor(along / sole_band_size), []).append((side, vert.co.z))
    for bands in (height_bands, sole_bands):
        for index, points in bands.items():
            sides, lengths = zip(*points)
            bands[index] = (min(sides), max(sides), min(lengths), max(lengths))

    back_cost = {}
    sole_cost = {}
    underside = set()
    for vert, (side, along) in projection.items():
        left, right, back, front = height_bands[int((vert.co.z - z_min) / band_size)]
        lateral_center = (left + right) * 0.5
        rear = (along - back) / max(front - back, band_size)
        lateral = abs(side - lateral_center) / max(right - left, band_size)
        back_cost[vert] = 30.0 * lateral + 75.0 * rear ** 3
        if vert in foot_set:
            left, right, bottom, crest = sole_bands[math.floor(along / sole_band_size)]
            lateral = abs(side - (left + right) * 0.5) / max(right - left, band_size)
            rise = max(0.0, (vert.co.z - bottom) / band_size)
            sole_cost[vert] = 35.0 * lateral + 60.0 * rise ** 2
            if vert.co.z <= bottom + max(span * 0.008, (crest - bottom) * 0.35):
                underside.add(vert)

    top_height = max(v.co.z for v in leg)
    boundary = top_boundary
    if boundary is None:
        boundary = [v for v in leg if v.is_boundary and v.co.z >= top_height - band_size]
    top = min(boundary or [v for v in leg if v.co.z >= top_height - band_size],
              key=lambda v: back_cost[v] + (top_height - v.co.z) / band_size)
    heel_start = z_min + 0.04 * span
    heel_end = z_min + 0.12 * span
    rear_limit = min(0.0, min(projection[v][1] for v in foot) + band_size)
    rear_foot = [v for v in foot if projection[v][1] <= rear_limit]
    heel_verts = [v for v in rear_foot if heel_start <= v.co.z <= heel_end] or rear_foot
    if not heel_verts:
        return
    heel = min(heel_verts, key=lambda v: back_cost[v] + abs(v.co.z - (heel_start + heel_end) * 0.5) / band_size)
    heel_forward = projection[heel][1]
    # Restrict the approach to the back of the foot below the ankle.
    rear_side = {v for v in leg if v not in foot_set or projection[v][1] <= 0.0}
    other_boundary = set(top_boundary or ()) - {top}
    rear = _stocking_seam_path(top, heel, rear_side - other_boundary, back_cost, edges)
    if not rear and top != heel:
        return
    rear_vertices = {v for edge in rear for v in edge.verts}
    rear_heel = {v for v in foot if projection[v][1] <= heel_forward + sole_band_size and v.co.z <= heel.co.z}
    sole_allowed = ((underside | rear_heel) - rear_vertices - other_boundary) | {heel}
    # Find the frontmost connected underside. A broad toe band can stop a full row short.
    def neighbors(vert):
        return (edge.other_vert(vert) for edge in vert.link_edges
                if edge.link_faces and (edges is None or edge in edges))

    reachable = next(_connected_components([heel, *(v for v in foot if v in sole_allowed and v != heel)], neighbors))
    toe_candidates = [v for v in reachable if v in underside] or [heel]
    tip = max(projection[v][1] for v in toe_candidates)
    sole_tip = min((v for v in toe_candidates if projection[v][1] >= tip - 0.003 * span),
                   key=lambda v: sole_cost[v] + (v.co.z - z_min) / band_size)
    sole = _stocking_seam_path(heel, sole_tip, sole_allowed, sole_cost, edges)
    return top, list(reversed(rear)) + list(reversed(sole))


def _mark_stocking_seam(leg, z_min, span):
    trace = _trace_sock_seam(leg, z_min, span)
    for edge in trace[1] if trace else ():
        edge.seam = True


def _mark_metric_stocking_seams(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.index_update()
        for edge in bm.edges:
            edge.seam = False
        for island in _connected_components(list(bm.verts), _vertex_neighbors):
            z_min = min(v.co.z for v in island)
            span = max(v.co.z for v in island) - z_min
            if len(island) < 8 or span < 1e-6:
                continue
            # Pelvis meshes join left and right at the top. Detect the two lower legs first.
            lower = [v for v in island if v.co.z <= z_min + 0.50 * span]
            legs = [part for part in _connected_components(lower, _vertex_neighbors)
                    if len(part) >= 0.12 * len(lower) and min(v.co.z for v in part) <= z_min + 0.15 * span]
            if len(legs) < 2:
                _mark_stocking_seam(island, z_min, span)
                continue
            centers = [sum(v.co.x for v in part) / len(part) for part in legs]
            for vert in island:
                if vert.co.z > z_min + 0.50 * span:
                    index = min(range(len(legs)), key=lambda i: abs(vert.co.x - centers[i]))
                    legs[index].append(vert)
            for leg in legs:
                _mark_stocking_seam(leg, z_min, span)
        bm.edges.index_update()
        for edge in bm.edges:
            mesh.edges[edge.index].use_seam = edge.seam
    finally:
        bm.free()


def _align_stocking_uv(uv_points, rest_points, indices, scale=1.0):
    """Align increasing V with height, weighting repeated face corners."""
    count = len(indices)
    center_u = sum(uv_points[i][0] for i in indices) / count
    center_v = sum(uv_points[i][1] for i in indices) / count
    center_z = sum(rest_points[i][2] for i in indices) / count
    cov_u = sum((uv_points[i][0] - center_u) * (rest_points[i][2] - center_z) for i in indices)
    cov_v = sum((uv_points[i][1] - center_v) * (rest_points[i][2] - center_z) for i in indices)
    angle = math.atan2(cov_u, cov_v)
    cos_angle, sin_angle = scale * math.cos(angle), scale * math.sin(angle)
    return [(center_u + cos_angle * (u - center_u) - sin_angle * (v - center_v),
             center_v + sin_angle * (u - center_u) + cos_angle * (v - center_v)) for u, v in uv_points]


def _uv_double_area(uv_points, i, j, k):
    ax, ay = uv_points[i]
    bx, by = uv_points[j]
    cx, cy = uv_points[k]
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _relax_metric_stocking_uv(uv_points, rest_points, triangles):
    """Fit scale-locked metric triangles with 28 local-global ARAP iterations."""
    count = len(uv_points)
    weights = [{} for _ in uv_points]
    rest_triangles = []
    signed_area = sum(_uv_double_area(uv_points, *triangle) for triangle in triangles)
    orientation = 1.0 if signed_area >= 0.0 else -1.0
    for i, j, k in triangles:
        ax, ay, az = rest_points[i]
        bx, by, bz = rest_points[j]
        cx, cy, cz = rest_points[k]
        ex, ey, ez = bx - ax, by - ay, bz - az
        fx, fy, fz = cx - ax, cy - ay, cz - az
        length = math.hypot(ex, ey, ez)
        double_area = math.hypot(ey * fz - ez * fy, ez * fx - ex * fz, ex * fy - ey * fx)
        if length <= 1e-12 or double_area <= 1e-16:
            continue
        third_x = (ex * fx + ey * fy + ez * fz) / length
        third_y = orientation * double_area / length
        center_x, center_y = (length + third_x) / 3.0, third_y / 3.0
        centered = ((-center_x, -center_y), (length - center_x, -center_y),
                    (third_x - center_x, third_y - center_y))
        edges = []
        for u, v, dx, dy in ((i, j, -length, 0.0), (j, k, length - third_x, -third_y),
                             (k, i, third_x, third_y)):
            weight = max(1e-4, double_area / (2.0 * max(dx * dx + dy * dy, 1e-16)))
            weights[u][v] = weights[u].get(v, 0.0) + weight
            weights[v][u] = weights[v].get(u, 0.0) + weight
            edges.append((u, v, weight * dx, weight * dy))
        rest_triangles.append(((i, j, k), centered, edges))
    neighbors = [(i, tuple(row.items()), 1.0 / sum(row.values())) for i, row in enumerate(weights) if row]
    if not neighbors:
        return uv_points

    u, v = map(list, zip(*uv_points))
    center_u, center_v = sum(u) / count, sum(v) / count
    sweeps = (neighbors, neighbors[::-1])
    for _ in range(28):
        rhs_u, rhs_v = [0.0] * count, [0.0] * count
        for indices, centered, edges in rest_triangles:
            a = b = 0.0
            # The rest coordinates sum to zero, so q can be used without subtracting its centroid.
            for i, (x, y) in zip(indices, centered):
                a += u[i] * x + v[i] * y
                b += v[i] * x - u[i] * y
            norm = math.hypot(a, b)
            cosine, sine = (a / norm, b / norm) if norm > 1e-12 else (1.0, 0.0)
            for i, j, wx, wy in edges:
                du, dv = cosine * wx - sine * wy, sine * wx + cosine * wy
                rhs_u[i] += du
                rhs_v[i] += dv
                rhs_u[j] -= du
                rhs_v[j] -= dv

        # Several symmetric Gauss-Seidel sweeps propagate correction beyond individual rings.
        for _ in range(4):
            for sweep in sweeps:
                for i, row, inv_weight in sweep:
                    target_u, target_v = rhs_u[i], rhs_v[i]
                    for j, weight in row:
                        target_u += weight * u[j]
                        target_v += weight * v[j]
                    u[i] += 1.5 * (target_u * inv_weight - u[i])
                    v[i] += 1.5 * (target_v * inv_weight - v[i])
        shift_u, shift_v = center_u - sum(u) / count, center_v - sum(v) / count
        u = [value + shift_u for value in u]
        v = [value + shift_v for value in v]
    return list(zip(u, v))


def _metric_uv_coordinates(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        uv = bm.loops.layers.uv[materials.UV_MAP]

        def neighbors(face):
            for loop in face.loops:
                radial = loop.link_loop_radial_next
                if radial == loop:
                    continue
                a, b = loop[uv].uv, loop.link_loop_next[uv].uv
                c, d = radial[uv].uv, radial.link_loop_next[uv].uv
                if radial.vert != loop.vert:
                    c, d = d, c
                if (a - c).length_squared <= 1e-12 and (b - d).length_squared <= 1e-12:
                    yield radial.face

        bm.faces.index_update()
        coordinates = array('f', [0.0]) * (len(mesh.loops) * 2)
        for island in _connected_components(list(bm.faces), neighbors):
            split_vertices = {}
            uv_points, rest_points, triangles, corners = [], [], [], []
            for face in island:
                polygon = mesh.polygons[face.index]
                if tuple(loop.vert.index for loop in face.loops) != tuple(polygon.vertices):
                    raise RuntimeError("Stocking UV loop order changed")
                face_indices = []
                for loop, corner in zip(face.loops, polygon.loop_indices):
                    point = tuple(loop[uv].uv)
                    key = (loop.vert.index, point)
                    index = split_vertices.get(key)
                    if index is None:
                        index = split_vertices[key] = len(uv_points)
                        uv_points.append(point)
                        rest_points.append(tuple(loop.vert.co))
                    face_indices.append(index)
                    corners.append((corner, index))
                triangles.extend((face_indices[0], j, k) for j, k in zip(face_indices[1:], face_indices[2:]))

            area_3d = sum(face.calc_area() for face in island)
            area_uv = sum(abs(_uv_double_area(uv_points, *triangle)) for triangle in triangles) * 0.5
            if area_uv <= 1e-12:
                raise RuntimeError("Degenerate stocking UV island")
            scale = math.sqrt(area_3d / max(area_uv, 1e-8))
            indices = [index for _, index in corners]
            uv_points = _align_stocking_uv(uv_points, rest_points, indices, scale)
            uv_points = _relax_metric_stocking_uv(uv_points, rest_points, triangles)
            uv_points = _align_stocking_uv(uv_points, rest_points, indices)
            for corner, index in corners:
                coordinates[2 * corner], coordinates[2 * corner + 1] = uv_points[index]
        return coordinates
    finally:
        bm.free()


def _scale_baked_stocking_mesh(context, obj):
    transform = obj.matrix_world.to_3x3()
    scale = context.scene.unit_settings.scale_length or 1.0
    local_metric = obj.matrix_world.to_quaternion().inverted().to_matrix() @ transform
    mesh = obj.data.copy()
    mesh.transform((local_metric * scale).to_4x4())
    return mesh


def _unwrap_metric_stocking_uv(context, obj):
    view_objects = context.view_layer.objects
    selected = tuple(context.selected_objects)
    active = view_objects.active
    tool_settings = context.scene.tool_settings
    uv_sync = tool_settings.use_uv_select_sync
    temp_mesh = _scale_baked_stocking_mesh(context, obj)
    temp_obj = None
    try:
        _mark_metric_stocking_seams(temp_mesh)
        # Removing a UV layer can invalidate all cached layer references in 3.6.
        for _ in range(len(temp_mesh.uv_layers)):
            temp_mesh.uv_layers.remove(temp_mesh.uv_layers[-1])
        temp_mesh.uv_layers.active = temp_mesh.uv_layers.new(name=materials.UV_MAP, do_init=False)
        temp_obj = bpy.data.objects.new("RE Metric UV", temp_mesh)
        context.scene.collection.objects.link(temp_obj)
        context.view_layer.update()
        for other in selected:
            other.select_set(False)
        temp_obj.select_set(True)
        view_objects.active = temp_obj
        tool_settings.use_uv_select_sync = True
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.reveal()
        bpy.ops.mesh.select_all(action="SELECT")
        if "FINISHED" not in bpy.ops.uv.unwrap(method="ANGLE_BASED", correct_aspect=False, margin=0.02):
            raise RuntimeError("Angle-based unwrap cancelled")
        bpy.ops.object.mode_set(mode="OBJECT")
        return _metric_uv_coordinates(temp_mesh)
    finally:
        try:
            if temp_obj is not None:
                if temp_obj.mode == "EDIT":
                    bpy.ops.object.mode_set(mode="OBJECT")
                bpy.data.objects.remove(temp_obj, do_unlink=True)
            bpy.data.meshes.remove(temp_mesh)
        finally:
            tool_settings.use_uv_select_sync = uv_sync
            for other in selected:
                other.select_set(True)
            view_objects.active = active


def ensure_metric_stocking_uv(context, obj, force=False):
    """Write meter-scaled loop UVs while preserving the source UV layers and seams."""
    mesh = obj.data
    layers = mesh.uv_layers
    has_metric_uv = materials.UV_MAP in layers
    if not force and has_metric_uv and mesh.get(METRIC_UV_VERSION_KEY) == METRIC_UV_VERSION:
        return False
    restore_edit = context.mode == "EDIT_MESH"
    if restore_edit:
        bpy.ops.object.mode_set(mode="OBJECT")
    try:
        active_index = layers.active_index
        render_layer = next((layer.name for layer in layers if layer.active_render), None)
        coordinates = None
        if len(mesh.polygons) >= 16 and context.mode == "OBJECT":
            try:
                coordinates = _unwrap_metric_stocking_uv(context, obj)
            except (RuntimeError, TypeError, ValueError):
                pass
        relaxed = coordinates is not None
        if coordinates is None:
            if has_metric_uv and not force:
                return False
            coordinates = array('f', [0.0]) * (len(mesh.loops) * 2)
            source = layers.get("Stocking_UV") or layers.active
            if source is not None:
                if hasattr(source, "uv"):
                    source.uv.foreach_get("vector", coordinates)
                else:
                    source.data.foreach_get("uv", coordinates)
        layer = layers.get(materials.UV_MAP) or layers.new(name=materials.UV_MAP, do_init=False)
        if hasattr(layer, "uv"):
            layer.uv.foreach_set("vector", coordinates)
        else:
            layer.data.foreach_set("uv", coordinates)
        if render_layer is not None:
            layers[render_layer].active_render = True
        if len(layers) > 1:
            layers.active_index = active_index
        if relaxed or len(mesh.polygons) < 16:
            mesh[METRIC_UV_VERSION_KEY] = METRIC_UV_VERSION
        elif METRIC_UV_VERSION_KEY in mesh:
            del mesh[METRIC_UV_VERSION_KEY]
        mesh.update()
    finally:
        if restore_edit:
            bpy.ops.object.mode_set(mode="EDIT")
    return True


def _fishnet_leg_charts(bm):
    """Partition joined legs along the sagittal plane, keeping each source face intact."""
    islands = list(_connected_components(list(bm.verts), _vertex_neighbors))
    centers = [(min(v.co.x for v in island) + max(v.co.x for v in island)) * 0.5 for island in islands]
    mid_x = (min(centers) + max(centers)) * 0.5 if centers else 0.0
    for island, center in zip(islands, centers):
        faces = sorted({face for vert in island for face in vert.link_faces}, key=lambda face: face.index)
        if not faces:
            continue
        bottom = min(v.co.z for v in island)
        span = max(v.co.z for v in island) - bottom
        legs = None
        for fraction in (0.50, 0.40, 0.60, 0.30):
            lower = [v for v in island if v.co.z <= bottom + fraction * span]
            parts = [part for part in _connected_components(lower, _vertex_neighbors)
                     if len(part) >= max(4, 0.15 * len(lower))
                     and min(v.co.z for v in part) <= bottom + 0.22 * span]
            if span > 1e-6 and len(parts) == 2:
                legs = sorted(parts, key=lambda part: sum(v.co.x for v in part) / len(part))
                break
        # A missing strip below one thigh can leave only the other shin
        # connected to the pelvis. Look for paired cross-sections above the
        # break, requiring an open lower ring on each side of the midline.
        if legs is None and span > 1e-6 and len(islands) > 1:
            for fraction in (0.68, 0.72, 0.76, 0.80):
                level = bottom + fraction * span
                lower = [v for v in island if v.co.z <= level]
                parts = [part for part in _connected_components(lower, _vertex_neighbors)
                         if len(part) >= 16 and sum(v.is_boundary for v in part) >= 8
                         and max(v.co.z for v in part) - min(v.co.z for v in part) > 0.05 * span]
                if len(parts) == 2:
                    left, right = sorted(parts, key=lambda part: sum(v.co.x for v in part) / len(part))
                    if max(v.co.x for v in left) < mid_x < min(v.co.x for v in right):
                        legs = left, right
                        break
        if legs is None:
            yield faces, -1.0 if center > mid_x else 1.0
            continue
        left, right = (sum(v.co.x for v in part) / len(part) for part in legs)
        split = (left + right) * 0.5
        sides = {vert: side for side, part in enumerate(legs) for vert in part}
        halves = ([], [])
        for face in faces:
            votes = [sides[vert] for vert in face.verts if vert in sides]
            if votes and all(vote == votes[0] for vote in votes):
                side = votes[0]
            else:
                side = int(face.calc_center_median().x > split)
            halves[side].append(face)
        for half, sign in zip(halves, (1.0, -1.0)):
            for part in _connected_components(half, lambda face: (other for edge in face.edges
                                                                   for other in edge.link_faces)):
                yield part, sign


def _fishnet_centerline(verts, bottom, span):
    bands = {}
    for vert in verts:
        bands.setdefault(int((vert.co.z - bottom) / max(span * 0.035, 1e-8)), []).append(vert.co)
    profile = []
    height = 0.0
    for _, band in sorted(bands.items()):
        low_x, high_x = min(p.x for p in band), max(p.x for p in band)
        low_y, high_y = min(p.y for p in band), max(p.y for p in band)
        z = sum(p.z for p in band) / len(band)
        center = Vector(((low_x + high_x) * 0.5, (low_y + high_y) * 0.5))
        circumference = math.pi * max(1e-5, math.hypot(high_x - low_x, high_y - low_y) / math.sqrt(2.0))
        if profile:
            last_z, _, last_circumference, _ = profile[-1]
            height += (z - last_z) * 2.0 / (circumference + last_circumference)
        profile.append((z, center, circumference, height))
    levels = [row[0] for row in profile]

    def sample(z):
        upper = bisect_right(levels, z)
        if upper == 0 or upper == len(profile):
            level, center, circumference, height = profile[0 if upper == 0 else -1]
            return center, height + (z - level) / circumference
        lo, low_center, _, low_height = profile[upper - 1]
        hi, high_center, _, high_height = profile[upper]
        fraction = (z - lo) / (hi - lo)
        return low_center.lerp(high_center, fraction), low_height + fraction * (high_height - low_height)

    return sample


def _fishnet_chart_seam(verts, edges, boundary, bottom, span, radial):
    def border_neighbors(vert):
        return (edge.other_vert(vert) for edge in vert.link_edges if edge in boundary)

    border_verts = sorted({vert for edge in boundary for vert in edge.verts}, key=lambda vert: vert.index)
    rings = list(_connected_components(border_verts, border_neighbors))
    if not rings or span <= 1e-8:
        raise ValueError("Fishnet chart has no open cuff")
    rings.sort(key=lambda ring: sum(v.co.z for v in ring) / len(ring), reverse=True)
    top = max(v.co.z for v in verts)
    cuff = [v for v in rings[0] if v.co.z >= top - 0.07 * span] or rings[0]
    bottom_ring = next((ring for ring in reversed(rings[1:])
                        if max(v.co.z for v in ring) < bottom + 0.35 * span), None)
    rear_cost = {vert: 10.0 * (1.0 - radial[vert].normalized().y) for vert in verts}
    trace = None
    if bottom_ring is None:
        trace = _trace_sock_seam(verts, bottom, span, edges - boundary, cuff)
        if trace:
            start, path = trace
            if any(vert in border_verts and vert != start for edge in path for vert in edge.verts):
                trace = None
    if not trace:
        start = min(cuff, key=lambda vert: rear_cost[vert] + (top - vert.co.z) / span)
        if bottom_ring is not None:
            end = min(bottom_ring, key=rear_cost.get)
        else:
            sole = [vert for vert in verts if vert.co.z <= bottom + 0.045 * span and vert not in border_verts]
            if not sole:
                raise ValueError("Fishnet chart has no toe pole")
            end = min(sole, key=lambda vert: vert.co.y + 2.0 * (vert.co.z - bottom))
            for vert in verts:
                if vert.co.z < bottom + 0.12 * span:
                    blend = min(1.0, (vert.co.z - bottom) / (0.12 * span))
                    rear_cost[vert] = blend * rear_cost[vert] + 12.0 * blend * (1.0 - blend)
        allowed = (set(verts) - set(border_verts)) | {start, end}
        path = list(reversed(_stocking_seam_path(start, end, allowed, rear_cost, edges - boundary)))
    else:
        start, path = trace
    chain = [start]
    for edge in path:
        chain.append(edge.other_vert(chain[-1]))
    if len(chain) < 2:
        raise ValueError("Fishnet seam could not reach the foot")
    return chain, chain[-1] if bottom_ring is None else None


def _fishnet_chart_coordinates(faces, sign, loop_triangles):
    verts = sorted({vert for face in faces for vert in face.verts}, key=lambda vert: vert.index)
    local = {vert.index: index for index, vert in enumerate(verts)}
    points = [tuple(vert.co) for vert in verts]
    mesh_triangles = [triangle for face in faces for triangle in loop_triangles[face.index]]
    triangles = [tuple(local[index] for index in triangle.vertices) for triangle in mesh_triangles]
    bottom_index = min(range(len(points)), key=lambda index: points[index][2])
    bottom = points[bottom_index][2]
    span = max(point[2] for point in points) - bottom
    centerline = _fishnet_centerline(verts, bottom, span)
    samples = [centerline(vert.co.z) for vert in verts]
    radial = {vert: vert.co.xy - center for vert, (center, _) in zip(verts, samples)}
    initial_u = [(sign * math.atan2(-radial[vert].x, radial[vert].y) / math.tau) % 1.0 for vert in verts]
    initial_v = [height - samples[bottom_index][1] for _, height in samples]
    face_set = set(faces)
    edges = {edge for face in faces for edge in face.edges}
    boundary = {edge for edge in edges if sum(face in face_set for face in edge.link_faces) == 1}
    try:
        if len(faces) < 8:
            raise ValueError("Too few faces for conformal fishnet UVs")
        chain, pole = _fishnet_chart_seam(verts, edges, boundary, bottom, span, radial)
        anchor = pole or min((vert for edge in boundary for vert in edge.verts), key=lambda vert: vert.co.z)
        coordinates = solve_periodic_uv(points, triangles, [local[vert.index] for vert in chain],
                                        initial_u, initial_v, local[anchor.index],
                                        local[pole.index] if pole is not None else None)
    except (ArithmeticError, KeyError, ValueError):
        references = {}
        coordinates = []
        for triangle, indices in zip(mesh_triangles, triangles):
            reference = references.setdefault(triangle.polygon_index, initial_u[indices[0]])
            coordinates.append(tuple((initial_u[index] + round(reference - initial_u[index]), initial_v[index])
                                     for index in indices))
    return mesh_triangles, coordinates


def _unwrap_fishnet_stocking_uv(context, obj):
    temp_mesh = _scale_baked_stocking_mesh(context, obj)
    bm = bmesh.new()
    try:
        temp_mesh.calc_loop_triangles()
        loop_triangles = [[] for _ in temp_mesh.polygons]
        for triangle in temp_mesh.loop_triangles:
            loop_triangles[triangle.polygon_index].append(triangle)
        bm.from_mesh(temp_mesh)
        bm.verts.index_update()
        bm.faces.index_update()
        coordinates = array('f', [0.0]) * (len(temp_mesh.loops) * 2)
        counts = [0] * len(temp_mesh.loops)
        for faces, sign in _fishnet_leg_charts(bm):
            triangles, chart_uv = _fishnet_chart_coordinates(faces, sign, loop_triangles)
            for triangle, corners in zip(triangles, chart_uv):
                for corner, (angle, height) in zip(triangle.loops, corners):
                    count = counts[corner]
                    if count:
                        angle = (coordinates[2 * corner] * count + angle) / (count + 1)
                    coordinates[2 * corner], coordinates[2 * corner + 1] = angle, height
                    counts[corner] += 1
        return coordinates
    finally:
        bm.free()
        bpy.data.meshes.remove(temp_mesh)


def ensure_fishnet_stocking_uv(context, obj, force=False):
    """Write periodic fishnet UVs while preserving the active and render UV layers."""
    mesh = obj.data
    layers = mesh.uv_layers
    if not force and materials.FISHNET_UV_MAP in layers and mesh.get(FISHNET_UV_VERSION_KEY) == FISHNET_UV_VERSION:
        return False
    restore_edit = context.mode == "EDIT_MESH"
    if restore_edit:
        bpy.ops.object.mode_set(mode="OBJECT")
    try:
        active_index = layers.active_index
        render_layer = next((layer.name for layer in layers if layer.active_render), None)
        try:
            coordinates = _unwrap_fishnet_stocking_uv(context, obj)
        except (RuntimeError, TypeError, ValueError):
            coordinates = array('f', [0.0]) * (len(mesh.loops) * 2)
            source = layers.get(materials.UV_MAP) or layers.active
            if source is not None:
                if hasattr(source, "uv"):
                    source.uv.foreach_get("vector", coordinates)
                else:
                    source.data.foreach_get("uv", coordinates)
        layer = layers.get(materials.FISHNET_UV_MAP) or layers.new(name=materials.FISHNET_UV_MAP, do_init=False)
        if hasattr(layer, "uv"):
            layer.uv.foreach_set("vector", coordinates)
        else:
            layer.data.foreach_set("uv", coordinates)
        if render_layer is not None:
            layers[render_layer].active_render = True
        if len(layers) > 1:
            layers.active_index = active_index
        mesh[FISHNET_UV_VERSION_KEY] = FISHNET_UV_VERSION
        mesh.update()
    finally:
        if restore_edit:
            bpy.ops.object.mode_set(mode="EDIT")
    return True


def clear_object_split_normals(context, obj):
    mesh = obj.data
    if not getattr(mesh, "has_custom_normals", False):
        return False
    prev_active = context.view_layer.objects.active
    prev_selected = [o for o in context.selected_objects]
    prev_mode = context.mode
    if prev_mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for o in prev_selected:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj
    try:
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    finally:
        obj.select_set(False)
        for o in prev_selected:
            if o.name in bpy.data.objects:
                o.select_set(True)
        if prev_active and prev_active.name in bpy.data.objects:
            context.view_layer.objects.active = prev_active
    return True


def _find_mod_index(obj, mod):
    for idx, m in enumerate(obj.modifiers):
        if m == mod:
            return idx
    return -1


def _find_matching_body_corrective_smooth(obj):
    arm_mod = next((m for m in obj.modifiers if m.type == "ARMATURE" and m.object is not None), None)
    if arm_mod is None:
        return None
    for other in bpy.data.objects:
        if other == obj or other.type != "MESH":
            continue
        shares_arm = any(m.type == "ARMATURE" and m.object == arm_mod.object for m in other.modifiers)
        if not shares_arm:
            continue
        cs = next((m for m in other.modifiers if m.type == "CORRECTIVE_SMOOTH"), None)
        if cs is not None:
            return cs
    return None


def _ensure_mitten_cap_group(obj, regions=()):
    previous = obj.vertex_groups.get(MITTEN_CAP_VG)
    if regions:
        weights = [(index, weight) for region in regions for index, weight in region.vertices.items()]
    elif previous is None and obj.mode != "EDIT":
        # V2.3 stored the same falloff for stockings using global corrective smoothing.
        legacy = obj.vertex_groups.get("RE_CorrectiveSmooth")
        if legacy is None:
            return
        weights = [(vertex.index, group.weight) for vertex in obj.data.vertices for group in vertex.groups
                   if group.group == legacy.index]
    else:
        return
    if previous is not None:
        obj.vertex_groups.remove(previous)
    cap = obj.vertex_groups.new(name=MITTEN_CAP_VG)
    for index, weight in weights:
        cap.add([index], weight, "REPLACE")


def _pose_refit_source(context, obj):
    refit = obj.modifiers.get(POSE_REFIT_MOD)
    if refit is not None and refit.type == "SHRINKWRAP" and refit.target is not None:
        return refit.target
    source = bpy.data.objects.get(obj.get("re_silk_source_body", ""))
    if source is not None and source != obj and source.type == "MESH":
        return source
    return _matching_body(context, obj)


def _position_pose_refit(obj, refit):
    modifiers = obj.modifiers
    pre = get_pre_modifier(obj)
    if pre is not None and modifiers[0] != pre:
        modifiers.move(_find_mod_index(obj, pre), 0)
    drive = get_drive_modifier(obj)
    last_index = len(modifiers) - 1
    if drive is not None and modifiers[last_index] != drive:
        modifiers.move(_find_mod_index(obj, drive), last_index)

    last_deform = max((i for i, mod in enumerate(modifiers) if mod.type in {"ARMATURE", "CORRECTIVE_SMOOTH"}),
                      default=0 if pre is not None else -1)
    refit_index = _find_mod_index(obj, refit)
    destination = last_deform + (refit_index > last_deform)
    if refit_index != destination:
        modifiers.move(refit_index, destination)

    # Keep refit on the cage even if subdivision was previously placed before deformation.
    for mod in reversed(list(modifiers)[:destination]):
        if mod.type == "SUBSURF":
            modifiers.move(_find_mod_index(obj, mod), _find_mod_index(obj, refit))


def _add_pose_refit(obj, source, enabled):
    obj["re_silk_source_body"] = source.name
    mod = obj.modifiers.new(name=POSE_REFIT_MOD, type="SHRINKWRAP")
    mod.target = source
    mod.wrap_method = "NEAREST_SURFACEPOINT"
    mod.wrap_mode = "OUTSIDE_SURFACE"
    mod.offset = 0.0
    if MITTEN_CAP_VG in obj.vertex_groups:
        mod.vertex_group = MITTEN_CAP_VG
        mod.invert_vertex_group = True
    mod.show_viewport = mod.show_render = bool(enabled)
    _position_pose_refit(obj, mod)
    return mod


def setup_modifiers(obj, gn_pre, gn_drive, regions=(), source_obj=None, enable_pose_refit=True):
    if source_obj is None:
        source_obj = _pose_refit_source(bpy.context, obj)
    _ensure_mitten_cap_group(obj, regions)
    previous_gap = get_gn_input_value(get_drive_modifier(obj), STOCKING_GAP)
    previous_refit = obj.modifiers.get(POSE_REFIT_MOD)
    if previous_refit is not None:
        obj.modifiers.remove(previous_refit)
    for m in list(obj.modifiers):
        if m.type == "NODES":
            ng_name = m.node_group.name if m.node_group else ""
            if (
                ng_name.startswith(GN_PRE)
                or ng_name.startswith(GN_DRIVE)
                or m.name in (GN_PRE, GN_DRIVE)
                or ng_name.startswith("GN_丝袜")
            ):
                obj.modifiers.remove(m)

    cs_mod = next((m for m in obj.modifiers if m.type == "CORRECTIVE_SMOOTH"), None)
    if cs_mod is None:
        src_cs = _find_matching_body_corrective_smooth(obj)
        if src_cs is not None:
            cs_mod = obj.modifiers.new(name=src_cs.name, type="CORRECTIVE_SMOOTH")
            cs_mod.factor = src_cs.factor
            cs_mod.iterations = src_cs.iterations
            cs_mod.scale = src_cs.scale
            cs_mod.smooth_type = src_cs.smooth_type
            cs_mod.use_only_smooth = src_cs.use_only_smooth
            cs_mod.use_pin_boundary = src_cs.use_pin_boundary
            cs_mod.rest_source = src_cs.rest_source
            if src_cs.vertex_group and src_cs.vertex_group in obj.vertex_groups:
                cs_mod.vertex_group = src_cs.vertex_group
            cs_mod.invert_vertex_group = src_cs.invert_vertex_group
        elif "Joint_Smooth_Mask" in obj.vertex_groups:
            cs_mod = obj.modifiers.new(name="CorrectiveSmooth_Knee", type="CORRECTIVE_SMOOTH")
            cs_mod.factor = 0.55
            cs_mod.iterations = 8
            cs_mod.scale = 1.0
            cs_mod.smooth_type = "SIMPLE"
            cs_mod.use_only_smooth = True
            cs_mod.use_pin_boundary = False
            cs_mod.rest_source = "ORCO"
            cs_mod.vertex_group = "Joint_Smooth_Mask"

    if cs_mod is not None and regions and not cs_mod.vertex_group:
        # Preserve global smoothing away from the rebuilt toe and fade it in across the instep.
        mask = obj.vertex_groups.new(name='RE_CorrectiveSmooth')
        for region in regions:
            for index, weight in region.vertices.items():
                mask.add([index], weight, 'REPLACE')
        cs_mod.vertex_group = mask.name
        cs_mod.invert_vertex_group = True

    m_pre = obj.modifiers.new(name=GN_PRE, type="NODES")
    m_pre.node_group = gn_pre

    m_drive = obj.modifiers.new(name=GN_DRIVE, type="NODES")
    m_drive.node_group = gn_drive

    set_gn_input_value(m_drive, STOCKING_GAP, SHEER_GAP if previous_gap is None else previous_gap)

    idx_pre = _find_mod_index(obj, m_pre)
    if idx_pre > 0:
        obj.modifiers.move(idx_pre, 0)

    if cs_mod is not None:
        arm_indices = [i for i, m in enumerate(obj.modifiers) if m.type == "ARMATURE"]
        target_cs_idx = (arm_indices[-1] + 1) if arm_indices else 1
        idx_cs = _find_mod_index(obj, cs_mod)
        if idx_cs != -1:
            if idx_cs < target_cs_idx:
                target_cs_idx -= 1
            target_cs_idx = max(1, min(target_cs_idx, len(obj.modifiers) - 1))
            if idx_cs != target_cs_idx:
                obj.modifiers.move(idx_cs, target_cs_idx)

    if source_obj is not None and source_obj != obj and source_obj.type == "MESH":
        _add_pose_refit(obj, source_obj, enable_pose_refit)
    elif _armature(obj) is None:
        last_subdivision = max((i for i, m in enumerate(obj.modifiers)
                                if m.type == "SUBSURF" and m.show_viewport), default=-1)
        if last_subdivision >= 0:
            # For standalone static cages, record reference area after subdivision.
            obj.modifiers.move(0, last_subdivision)

    return m_pre, m_drive


def get_drive_modifier(obj):
    if obj is None or obj.type != "MESH":
        return None
    for m in obj.modifiers:
        if m.type == "NODES" and m.node_group and m.node_group.name.startswith(GN_DRIVE):
            return m
    return None


def get_pre_modifier(obj):
    if obj is None or obj.type != "MESH":
        return None
    for m in obj.modifiers:
        if m.type == "NODES" and m.node_group and m.node_group.name.startswith(GN_PRE):
            return m
    return None


def _get_shader_group_from_material(mat):
    if mat is None or mat.node_tree is None:
        return None
    for n in mat.node_tree.nodes:
        if n.bl_idname == "ShaderNodeGroup" and n.node_tree and n.node_tree.name.startswith(materials.SHADER_GROUP_PREFIX):
            return n
    return None


def get_stocking_shader_group_node(obj):
    if obj is None or obj.type != "MESH":
        return None
    return _get_shader_group_from_material(obj.active_material)


def sync_cuff_cut_to_material(obj, drive_mod, mat):
    """Keep physical cuff cut slightly above material Cuff Top Height % so the cuff band renders intact."""
    if drive_mod is None or mat is None:
        return None
    gnode = _get_shader_group_from_material(mat)
    if gnode is not None and materials.CUFF_TOP in gnode.inputs:
        mat_top = float(gnode.inputs[materials.CUFF_TOP].default_value)
        cut_val = min(1.0, mat_top + _CUFF_CUT_MARGIN)
        if set_gn_input_value(drive_mod, "袜口物理裁切高度 %", cut_val):
            obj.update_tag()
            return cut_val
    return None


def set_cuff_height_on_object(obj, cuff_top):
    mat = obj.active_material
    gnode = _get_shader_group_from_material(mat)
    if gnode is not None and materials.CUFF_TOP in gnode.inputs:
        gnode.inputs[materials.CUFF_TOP].default_value = cuff_top
    drive_mod = get_drive_modifier(obj)
    if drive_mod is not None:
        cut_val = min(1.0, cuff_top + _CUFF_CUT_MARGIN)
        if set_gn_input_value(drive_mod, "袜口物理裁切高度 %", cut_val):
            obj.update_tag()


def assign_material_to_object(obj, mat):
    tear_geometry.clear(obj)
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    obj.active_material_index = 0
    foot_cutout.sync_piping_material(obj)


def ensure_cycles_bounces(scene, engine_key):
    if engine_key == "CYCLES" and hasattr(scene, "cycles"):
        scene.cycles.transparent_max_bounces = max(16, scene.cycles.transparent_max_bounces)


def sync_object_shadow_visibility(obj, preset_id, engine_key):
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = preset_id == "FISHNET" or (
            engine_key == "CYCLES" and materials.uses_metric_uv(preset_id)
        )


def sync_object_spacing_for_preset(obj, preset_id):
    modifier = get_drive_modifier(obj)
    if modifier is None:
        return
    _ensure_mitten_cap_group(obj)
    _patch_drive_gap(modifier.node_group)
    if preset_id == "HEATMAP":
        return
    current = get_gn_input_value(modifier, STOCKING_GAP)
    defaults = (SHEER_GAP, FISHNET_GAP, *_LEGACY_GAPS)
    if current is not None and any(math.isclose(current, default, abs_tol=1e-8) for default in defaults):
        if set_gn_input_value(modifier, STOCKING_GAP, FISHNET_GAP if preset_id == "FISHNET" else SHEER_GAP):
            obj.update_tag()


def _unique_stocking_name(base_name):
    candidate = f"{base_name}_Stockings"
    if candidate not in bpy.data.objects:
        return candidate
    i = 1
    while f"{candidate}.{i:03d}" in bpy.data.objects:
        i += 1
    return f"{candidate}.{i:03d}"


def _link_same_collections(src_obj, dst_obj, context):
    linked = False
    for col in src_obj.users_collection:
        col.objects.link(dst_obj)
        linked = True
    if not linked:
        context.scene.collection.objects.link(dst_obj)


def _has_deformation(obj):
    return obj.data.shape_keys is not None or any(
        m.show_viewport and m.name not in (GN_PRE, GN_DRIVE) for m in obj.modifiers
    )


_DYNAMIC_MODIFIERS = {
    'ARMATURE', 'MESH_DEFORM', 'SURFACE_DEFORM', 'LATTICE', 'CURVE', 'HOOK',
    'SIMPLE_DEFORM', 'CAST', 'WAVE', 'DISPLACE', 'CLOTH', 'SOFT_BODY',
    'COLLISION', 'DYNAMIC_PAINT',
}
_TOPOLOGY_MODELING_MODIFIERS = {
    'MIRROR', 'SUBSURF', 'MULTIRES', 'SOLIDIFY', 'BEVEL', 'ARRAY', 'SKIN',
    'REMESH', 'SCREW', 'DECIMATE', 'BOOLEAN',
}


def _starts_dynamic_stack(modifier):
    if modifier.type in _DYNAMIC_MODIFIERS or modifier.name == POSE_REFIT_MOD:
        return True
    if modifier.type != 'NODES':
        return False
    names = (GN_PRE, GN_DRIVE)
    return (modifier.name.startswith(names)
            or bool(modifier.node_group and modifier.node_group.name.startswith(names)))


def _modeling_prefix(target):
    prefix = []
    for modifier in target.modifiers:
        if _starts_dynamic_stack(modifier):
            break
        prefix.append(modifier)
    if any(mod.show_viewport and mod.type in _TOPOLOGY_MODELING_MODIFIERS for mod in prefix):
        return prefix
    return []


@contextmanager
def _temporary_mesh_copy(context, obj):
    work = obj.copy()
    work.data = obj.data.copy()
    try:
        context.scene.collection.objects.link(work)
        yield work
    finally:
        mesh = work.data
        bpy.data.objects.remove(work, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def _materialize_modeling_prefix(context, target, prefix):
    """Apply the modeling stack to a private mesh before replacing the stocking cage."""
    with _temporary_mesh_copy(context, target) as work:
        for index, modifier in enumerate(list(work.modifiers)):
            if index >= len(prefix) or not modifier.show_viewport:
                work.modifiers.remove(modifier)
        with context.temp_override(object=work, active_object=work):
            for name in [modifier.name for modifier in work.modifiers]:
                if 'FINISHED' not in bpy.ops.object.modifier_apply(modifier=name):
                    raise RuntimeError(f'无法在丝袜网格上应用建模修改器：{name}')
        old_mesh = target.data
        target.data = work.data
        for modifier in prefix:
            target.modifiers.remove(modifier)
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)


def _matching_body(context, target):
    rig = _armature(target)
    if rig is None or not target.data.vertices:
        return None
    inverse = target.matrix_world.inverted_safe()
    verts = target.data.vertices
    bottom = min(v.co.z for v in verts)
    probes = [v.co for v in verts if v.co.z <= bottom + 0.08]
    probes = probes[::max(1, len(probes) // 32)]
    matches = []
    for other in context.view_layer.objects:
        if (other == target or other.type != 'MESH' or _armature(other) != rig
                or get_drive_modifier(other) is not None or len(other.data.vertices) < len(probes)):
            continue
        transform = inverse @ other.matrix_world
        coords, triangles, _ = _mesh_surface(other.data, transform)
        if not triangles:
            continue
        tree = BVHTree.FromPolygons(coords, triangles, all_triangles=True)
        distances = [tree.find_nearest(point)[3] for point in probes]
        mean_distance = sum(distances) / len(distances)
        if mean_distance <= 0.004:
            is_hidden = other.hide_viewport or other.hide_render or not other.visible_get(view_layer=context.view_layer)
            matches.append((is_hidden, mean_distance, other.name, other))
    return min(matches)[3] if matches else None


def _snapshot_foot_sources(context, target, source, nails, *, materialized=False, source_slots=None):
    """Capture the current pose before cutting or modifying the original stocking geometry."""
    inverse = target.matrix_world.inverted_safe()
    depsgraph = context.evaluated_depsgraph_get()
    snapshots = []
    items = [(source or target, source_slots)] + nails
    if source is not None:
        materials = _nail_materials(target.data)
        if materials:
            items.append((target, materials))
    for obj, materials in items:
        rest_transform = inverse @ obj.matrix_world
        rest, _, _ = _mesh_surface(obj.data, rest_transform, materials)
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        if mesh is None:
            continue
        try:
            coords, triangles, polygons = _mesh_surface(mesh, evaluated.matrix_world, materials)
            if materialized and not any(mod.show_viewport and _starts_dynamic_stack(mod) for mod in obj.modifiers):
                # The visible static skin is already in the wrap's rest frame.
                snapshots.append(([inverse @ point for point in coords], coords, triangles, polygons))
                continue
            if len(mesh.vertices) == len(rest) and len(mesh.polygons) == len(obj.data.polygons):
                snapshots.append((rest, coords, triangles, polygons))
                continue
        finally:
            evaluated.to_mesh_clear()

        # Carry rest coordinates through topology-changing source modifiers on a private copy.
        with _temporary_mesh_copy(context, obj) as work:
            attr = work.data.attributes.new('re_silk_source_position', 'FLOAT_VECTOR', 'POINT')
            attr_name = attr.name
            attr.data.foreach_set('vector', [value for point in rest for value in point])
            work.data.update()
            depsgraph.update()
            evaluated = work.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
            if mesh is not None:
                try:
                    rest_attr = mesh.attributes.get(attr_name)
                    if rest_attr is not None and rest_attr.domain == 'POINT':
                        coords, triangles, polygons = _mesh_surface(mesh, evaluated.matrix_world, materials)
                        rest = [v.vector.copy() for v in rest_attr.data]
                        snapshots.append((rest, coords, triangles, polygons))
                finally:
                    evaluated.to_mesh_clear()
    return snapshots


def _pull_back_displacement(delta, base_tangent, deformed_tangent, base_normal, deformed_normal):
    """Transfer a world-space displacement through the corresponding surface frames."""
    source = base_tangent - base_normal * base_tangent.dot(base_normal)
    target = deformed_tangent - deformed_normal * deformed_tangent.dot(deformed_normal)
    if min(source.length_squared, target.length_squared) < 1e-12:
        return delta
    scale = max(0.5, min(2.0, source.length / target.length))
    source.normalize()
    target.normalize()
    return (source * (delta.dot(target) * scale)
            + base_normal.cross(source) * delta.dot(deformed_normal.cross(target))
            + base_normal * delta.dot(deformed_normal))


def _fit_evaluated_feet(context, target, regions, snapshots):
    """Repair the current pose against the actual modifier output, including the cuff cut."""
    live_subdivision = any(mod.show_viewport and mod.type == 'SUBSURF' for mod in target.modifiers)
    fit_cage = live_subdivision and _armature(target) is None and any(region.coarse_collar for region in regions)
    if not fit_cage and any(mod.show_viewport and mod.type in {'MIRROR', 'SUBSURF'} for mod in target.modifiers):
        print('RE 丝袜: skipped evaluated foot writeback through Mirror or Subdivision')
        return

    active_gap = get_gn_input_value(get_drive_modifier(target), STOCKING_GAP)
    fit_clearance = _TOE_CLEARANCE
    if active_gap is not None and active_gap > 0.0:
        fit_clearance = min(_TOE_CLEARANCE, active_gap, max(0.00008, active_gap * 0.92))
    mesh = target.data
    count = len(mesh.vertices)
    transform = target.matrix_world.to_3x3()
    inverse = transform.inverted_safe()
    rest_coords = [transform @ v.co for v in mesh.vertices]
    rest_normal_matrix = inverse.transposed()
    rest_normals = [(rest_normal_matrix @ v.normal).normalized() for v in mesh.vertices]
    local_normals = [v.normal.copy() for v in mesh.vertices]
    links = {}
    mutable_weights = {i: w for region in regions for i, w in region.vertices.items()}
    mutable_ids = mutable_weights.keys()
    base_edges = set()
    neighbors = {i: [] for i in mutable_ids}
    for edge in mesh.edges:
        a, b = edge.vertices
        base_edges.add((min(a, b), max(a, b)))
        if a in mutable_ids or b in mutable_ids:
            length = (rest_coords[a] - rest_coords[b]).length_squared
            for i, j in ((a, b), (b, a)):
                if i in mutable_ids:
                    neighbors[i].append(j)
                    if length > links.get(i, (0.0, -1))[0]:
                        links[i] = length, j
    depsgraph = context.evaluated_depsgraph_get()
    feet = [(region, _obstacle_surface(region, snapshots), region.directions(transform)) for region in regions]
    if fit_cage:
        cage_coords, cage_faces, _ = _mesh_surface(mesh, Matrix.Identity(4))
        feet = [(region, obstacle, directions) for region, obstacle, directions in feet if region.coarse_collar]
        cage_patches = [[f for f in cage_faces if any(i in region.vertices for i in f)] for region, _, _ in feet]
        cage_trees = [BVHTree.FromPolygons(cage_coords, patch, all_triangles=True) for patch in cage_patches]

    def measure():
        mesh.update()
        depsgraph.update()
        evaluated = target.evaluated_get(depsgraph)
        deformed = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
        if deformed is None:
            return
        try:
            attr_eval = deformed.attributes.get(name)
            if attr_eval is None or attr_eval.domain != 'POINT' or attr_eval.data_type != attr_type:
                print('RE 丝袜: evaluated foot fit lost its reference data through the modifier stack')
                return
            if fit_cage:
                # A vector reference interpolates through Subdivision and is copied by Mirror.
                # Parent vertices are located on the cage patch in its original coordinates.
                anchors = [item.vector.copy() for item in attr_eval.data]
            else:
                indices = [item.value - 1 for item in attr_eval.data]
                reverse_indices = {j: i for i, j in enumerate(indices) if 0 <= j < count}
                if (len(reverse_indices) != len(indices) or not mutable_ids <= reverse_indices.keys()
                        or any((min(indices[a], indices[b]), max(indices[a], indices[b])) not in base_edges
                               for a, b in (edge.vertices for edge in deformed.edges))):
                    print('RE 丝袜: skipped evaluated foot writeback without unique base vertex correspondence')
                    return
            world = evaluated.matrix_world
            coords = [world @ v.co for v in deformed.vertices]
            reverse = world.to_3x3().determinant() < 0.
            faces = [tuple(reversed(t.vertices)) if reverse else tuple(t.vertices) for t in deformed.loop_triangles]
            normal_transform = evaluated.matrix_world.to_3x3().inverted_safe().transposed()
            outward = [(normal_transform @ v.normal).normalized() for v in deformed.vertices]
            correction = {}
            quality = []
            surface = BVHTree.FromPolygons(coords, faces, all_triangles=True)
            self_intersections = _self_intersection_count(surface, faces)
            for foot, (region, obstacle, directions) in enumerate(feet):
                if fit_cage:
                    mutable = {i: 1.0 for i, point in enumerate(anchors) if region.contains(point, region.axis(point))}
                    clearance = 0.00008
                else:
                    mutable = {i: max(0.65, region.vertices[j]) for i, j in enumerate(indices) if j in region.vertices}
                    clearance = fit_clearance
                changes, violations = _clearance_changes(
                    coords, faces, mutable, obstacle, directions, clearance, outward=outward, verify=True, tree=surface,
                )
                quality.append((violations, len(surface.overlap(obstacle[3])) if obstacle[3] else 0))
                if fit_cage:
                    for i, delta in changes.items():
                        _, _, face, _ = cage_trees[foot].find_nearest(anchors[i])
                        if face is None:
                            continue
                        depth = min(0.00055, delta.dot(outward[i]))
                        for j in cage_patches[foot][face]:
                            if j in region.vertices and depth > correction.get(j, Vector()).length:
                                correction[j] = (inverse @ rest_normals[j]) * depth
                    continue
                for i, delta in changes.items():
                    j = indices[i]
                    neighbor = links.get(j, (0.0, -1))[1]
                    k = reverse_indices.get(neighbor)
                    if k is not None:
                        deformed_normal = outward[i]
                        world_delta = _pull_back_displacement(delta, rest_coords[neighbor] - rest_coords[j],
                                                              coords[k] - coords[i], rest_normals[j],
                                                              deformed_normal)
                    else:
                        world_delta = delta
                    local_delta = inverse @ world_delta
                    # Smooth interpolation and falloff can otherwise take many
                    # iterations for the final few microns at a cap boundary.
                    if 0.0 < local_delta.length < 0.000012:
                        local_delta.length = 0.000012
                    if local_delta.length > 0.00055:
                        local_delta.length = 0.00055
                    if j not in correction or local_delta.length_squared > correction[j].length_squared:
                        correction[j] = local_delta
            return correction, quality, self_intersections
        finally:
            evaluated.to_mesh_clear()

    attr_type = 'FLOAT_VECTOR' if fit_cage else 'INT'
    attr = mesh.attributes.new('re_silk_fit_reference', attr_type, 'POINT')
    name = attr.name
    try:
        if fit_cage:
            attr.data.foreach_set('vector', [c for point in cage_coords for c in point])
        else:
            attr.data.foreach_set('value', list(range(1, count + 1)))
        state = measure()
        for _ in range(12 if fit_cage else 40):
            if state is None:
                return
            correction, quality, intersections = state
            if not correction or not any(violations for violations, _ in quality):
                break
            changes = _diffuse_outward(correction, neighbors, local_normals, mutable_weights, passes=2)
            previous = {i: mesh.vertices[i].co.copy() for i in changes}
            for factor in (1.0, 0.5, 0.25):
                for i, delta in changes.items():
                    mesh.vertices[i].co = previous[i] + delta * factor
                accepted = False
                try:
                    trial = measure()
                    accepted = (trial is not None and trial[2] <= intersections
                                and all(cv <= pv and ci <= pi for (cv, ci), (pv, pi) in zip(trial[1], quality)))
                    if accepted:
                        state = trial
                        break
                finally:
                    if not accepted:
                        for i, point in previous.items():
                            mesh.vertices[i].co = point
            else:
                break
        if state is not None and (unresolved := sum(n for n, _ in state[1])):
            print(f'RE 丝袜: {unresolved} unresolved evaluated foot clearance constraints')
    finally:
        mesh.attributes.remove(mesh.attributes[name])
        mesh.update()


def _bake_stocking_shape_keys(target):
    """Freeze the shape-key mix before editing stocking topology."""
    mix = target.shape_key_add(from_mix=True)
    coords = [0.0] * (3 * len(target.data.vertices))
    mix.data.foreach_get('co', coords)
    for key in reversed(list(target.data.shape_keys.key_blocks)):
        target.shape_key_remove(key)
    target.data.vertices.foreach_set('co', coords)
    target.data.update()


def _fit_signature(mesh, settings):
    return repr((len(mesh.vertices), len(mesh.edges), len(mesh.polygons), settings.auto_weld_seams,
                 settings.mitten_toe_wrap, settings.clear_split_normals, settings.auto_pose_refit,
                 METRIC_UV_VERSION, FISHNET_UV_VERSION, TOE_COORD_VERSION))


def _apply_pipeline_to_object(context, target, gn_pre, gn_drive, mat, settings, engine_key,
                              source_obj=None, *, source_slots=None):
    tear_geometry.clear(target)
    # Reapplying a material on the already fitted cage should not weld seams,
    # cap toes, unwrap UVs and fit against the body a second time.
    mesh = target.data
    drive = get_drive_modifier(target)
    if (source_obj is None and drive and get_pre_modifier(target)
            and mesh.get('re_silk_fit_signature') == _fit_signature(mesh, settings)
            and mesh.get(METRIC_UV_VERSION_KEY) == METRIC_UV_VERSION and materials.UV_MAP in mesh.uv_layers
            and mesh.get(FISHNET_UV_VERSION_KEY) == FISHNET_UV_VERSION and materials.FISHNET_UV_MAP in mesh.uv_layers
            and mesh.get(TOE_COORD_VERSION_KEY) == TOE_COORD_VERSION):
        previous = get_stocking_shader_group_node(target)
        top = previous.inputs.get(materials.CUFF_TOP) if previous else None
        assign_material_to_object(target, mat)
        if top is not None:
            set_cuff_height_on_object(target, top.default_value)
        else:
            sync_cuff_cut_to_material(target, drive, mat)
        sync_cutout(target, settings)
        sync_object_spacing_for_preset(target, settings.preset)
        sync_object_shadow_visibility(target, settings.preset, engine_key)
        ensure_cycles_bounces(context.scene, engine_key)
        tear_geometry.sync_from_material(target)
        return False, 0, 0, 0, False
    toe_web.restore(target)
    regions = []
    source_obj = source_obj or _pose_refit_source(context, target)
    nail_sources = list(_nearby_nails(target, source_obj)) if target.data.vertices else []
    prefix = _modeling_prefix(target) if settings.mitten_toe_wrap else []
    obstacles = []
    if settings.mitten_toe_wrap and not prefix and (source_obj is not None or _has_deformation(target)
                                                   or any(_has_deformation(obj) for obj, _ in nail_sources)):
        obstacles = _snapshot_foot_sources(context, target, source_obj, nail_sources, source_slots=source_slots)
    if settings.auto_weld_seams or settings.mitten_toe_wrap:
        if target.data.users > 1:
            target.data = target.data.copy()
        if target.data.shape_keys is not None:
            _bake_stocking_shape_keys(target)
    if prefix:
        _materialize_modeling_prefix(context, target, prefix)
        obstacles = _snapshot_foot_sources(context, target, source_obj, nail_sources,
                                           materialized=True, source_slots=source_slots)
    welded = 0
    if settings.auto_weld_seams:
        welded = weld_stocking_seams(target.data)
    wrapped_feet = 0
    filled_holes = 0
    if settings.mitten_toe_wrap:
        source_height = 0.0
        if prefix and source_obj is not None and obstacles and obstacles[0][0]:
            # A subdivided selection may have more vertices than the whole source cage.
            heights = [point.z for point in obstacles[0][0]]
            source_height = max(heights) - min(heights)
        wrapped_feet = wrap_toes_as_mitten(target, regions, nail_sources, source=source_obj, source_height=source_height)
    if wrapped_feet == 0:
        filled_holes = fill_foot_holes(target.data)

    uv_added = ensure_stocking_uv(target.data)
    topology_changed = bool(welded or wrapped_feet or filled_holes or prefix)
    ensure_metric_stocking_uv(context, target, force=topology_changed)
    ensure_fishnet_stocking_uv(context, target, force=topology_changed)
    if settings.clear_split_normals:
        clear_object_split_normals(context, target)

    _, m_drive = setup_modifiers(target, gn_pre, gn_drive, regions,
                                 source_obj=source_obj, enable_pose_refit=settings.auto_pose_refit)
    assign_material_to_object(target, mat)
    sync_object_spacing_for_preset(target, settings.preset)

    cuff_h, has_waist = compute_smart_cuff_height(target.data, "THIGH")
    if has_waist:
        set_cuff_height_on_object(target, cuff_h)
    else:
        sync_cuff_cut_to_material(target, m_drive, mat)

    if regions and obstacles:
        _fit_evaluated_feet(context, target, regions, obstacles)
    elif source_obj and settings.auto_pose_refit and not prefix and settings.mitten_toe_wrap:
        from .shell_fit import fit_copied_feet
        fit_copied_feet(context, target, source_obj)
    ensure_toe_coord_attribute(target, regions=regions, force=topology_changed)

    target.data['re_silk_fit_signature'] = _fit_signature(target.data, settings)
    tear_geometry.sync_from_material(target)
    sync_object_shadow_visibility(target, settings.preset, engine_key)
    ensure_cycles_bounces(context.scene, engine_key)
    return uv_added, welded, wrapped_feet, filled_holes, has_waist


def _on_toggle_open_toe_piping(self, context):
    obj = context.active_object if context else None
    if obj is None or obj.type != "MESH":
        return
    node = get_stocking_shader_group_node(obj)
    if node is None or materials.OPEN_TOE not in node.inputs:
        return
    opening = float(node.inputs[materials.OPEN_TOE].default_value)
    style = int(round(node.inputs[materials.OPEN_TOE_STYLE].default_value)) if materials.OPEN_TOE_STYLE in node.inputs else 0
    foot_cutout.sync_piping_modifier(obj, enabled=self.open_toe_piping, style=style, opening=opening)


def prepare_cutout(obj, opening, style, settings):
    """Change the shell before exposing its shader. A failed fit keeps the prior style."""
    was_open = bool(obj.get(toe_web.CLOSED))
    try:
        if opening > .005 and style >= 1:
            shifts = (settings.web_left, settings.web_right)
            source = _pose_refit_source(bpy.context, obj)
            toe_web.open_mesh(obj, source, shifts)
        else:
            toe_web.restore(obj)
        foot_cutout.ensure_foot_cutout_attributes(obj, active_style=style)
        if opening > .005:
            foot_cutout.refresh_hem_arc_for_style(obj, style, opening)
    except Exception:
        if not was_open and obj.get(toe_web.CLOSED):
            toe_web.restore(obj)
        raise


def sync_cutout(obj, settings):
    node = get_stocking_shader_group_node(obj)
    opening = node.inputs[materials.OPEN_TOE].default_value if node and materials.OPEN_TOE in node.inputs else 0.0
    style = round(node.inputs[materials.OPEN_TOE_STYLE].default_value) if node and materials.OPEN_TOE_STYLE in node.inputs else 0
    if not obj.get(toe_web.CLOSED) and opening <= .005 and not foot_cutout.get_piping_modifier(obj):
        return
    prepare_cutout(obj, opening, style, settings)
    foot_cutout.sync_piping_modifier(obj, enabled=settings.open_toe_piping, style=style, opening=opening)


class CyreneSilkSettings(PropertyGroup):
    web_left: FloatProperty(name="左脚趾缝微调", description="按前掌宽度微调，正值向拇趾，重新点击款式应用", subtype='FACTOR', default=0, min=-.025, max=.025, precision=3)
    web_right: FloatProperty(name="右脚趾缝微调", description="按前掌宽度微调，正值向拇趾，重新点击款式应用", subtype='FACTOR', default=0, min=-.025, max=.025, precision=3)

    preset: EnumProperty(
        name="丝袜预设",
        items=PRESET_ITEMS,
        default="BLACK_60D",
    )
    engine_mode: EnumProperty(
        name="材质引擎版本",
        items=[
            ("AUTO", "跟随当前渲染器", "自动匹配 EEVEE 或 Cycles 材质"),
            ("EEVEE", "强制 EEVEE", "使用透明混合模式与阴影防噪点"),
            ("CYCLES", "强制 Cycles", "使用阴影路径透射"),
        ],
        default="AUTO",
    )
    ui_fold_basic: BoolProperty(name="基础外观", default=True)
    ui_fold_surface: BoolProperty(name="质感与高光", default=False)
    ui_fold_cuff_toe: BoolProperty(name="袜口与脚尖", default=False)
    ui_fold_wet: BoolProperty(name="湿润水渍", default=False)
    ui_fold_tear: BoolProperty(name="破洞与抽丝", default=False)
    ui_fold_style: BoolProperty(name="款式与花纹", default=False)
    user_preset_name: EnumProperty(name="自定义预设", items=presets_io.user_preset_enum_items)
    auto_weld_seams: BoolProperty(
        name="自动焊接接缝（消方块/断层）",
        description="合并 MMD 网格未焊接的重叠顶点，消除大腿横向断缝和方形色块",
        default=True,
    )
    mitten_toe_wrap: BoolProperty(
        name="连指包裹脚趾（真实丝袜）",
        description="将分离的五根脚趾整体包裹为平滑连指袜尖，消除五指袜感与趾间穿模",
        default=True,
    )
    auto_pose_refit: BoolProperty(
        name="姿态自动回贴素体",
        description="在骨骼与矫正平滑之后、物理驱动之前将丝袜回贴至原素体，消除屈膝脚踝架空（自动屏蔽连指脚尖）",
        default=True,
    )
    fit_persistent_data: BoolProperty(
        name="校对序列复用 Cycles 数据",
        description="多帧校对期间临时启用持久数据，减少重复加载。显存紧张时可关闭并沿用场景设置",
        default=True,
    )
    clear_split_normals: BoolProperty(
        name="清除丝袜自定义拆分法线",
        description="清除 MMD .pmx 导入遗留的静态拆分法线，防止屈膝后侧面出现横向折线",
        default=True,
    )
    open_toe_piping: BoolProperty(
        name="3D 实体包边条 (GN)",
        description="开启露趾/夹趾时，沿边界自动生成贴肤 3D 扁椭圆实体锁边条；关闭则无缝回退为纯着色器硬边密拷锁边",
        default=True,
        update=_on_toggle_open_toe_piping,
    )
    auto_material_preview: BoolProperty(
        name="自动切到材质预览",
        description="若当前视口处于实体着色模式，自动切换为材质预览以显示半透明效果",
        default=False,
    )
    solid_on_open: BoolProperty(
        name="打开丝袜工程时使用实体视图",
        description="有 RE 丝袜材质时，将已保存的材质预览和渲染视图切回实体，避免打开时编译",
        default=True,
    )


class CYRENE_SILK_OT_upgrade(Operator):
    bl_idname = "cyrene_silk.upgrade_material"
    bl_label = "升级当前丝袜材质"
    bl_description = "仅更新当前材质及共用它的物体，替换旧的插件着色器组。手改节点请先备份"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return bool(obj and obj.type == 'MESH' and obj.active_material and not obj.active_material.library
                    and materials.uses_metric_uv(materials.get_preset_id_from_material(obj.active_material)))

    def execute(self, context):
        if not _upgrade_loaded_materials((context.active_object.active_material,)):
            self.report({'WARNING'}, "当前材质未替换，请检查版本或自定义连线")
            return {'CANCELLED'}
        return {'FINISHED'}


class CYRENE_SILK_OT_apply(Operator):
    bl_idname = "cyrene_silk.apply_oneclick"
    bl_label = "一键套用丝袜"
    bl_description = "编辑模式：分离选中腿部面并套用；物体模式：直接套用到选中的腿/脚模型（或复制外层保留素体）"
    bl_options = {"REGISTER", "UNDO"}

    force_duplicate: BoolProperty(
        name="复制外层保留原素体",
        default=False,
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if obj is not None and obj.type == "MESH":
            return True
        return any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        settings = context.scene.cyrene_silk
        mode = context.mode

        try:
            gn_pre, gn_drive = ensure_node_groups()
            engine_key = resolve_engine(context.scene, settings.engine_mode)
            mat = materials.ensure_material(settings.preset, engine_key)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        targets = []
        sources = {}
        source_slots = None
        if mode == "EDIT_MESH":
            src_obj = context.active_object
            if src_obj is None or src_obj.type != "MESH":
                self.report({"WARNING"}, "请先选中一个网格模型")
                return {"CANCELLED"}
            bm = bmesh.from_edit_mesh(src_obj.data)
            source_slots = {face.material_index for face in bm.faces if face.select}
            if not source_slots:
                self.report({"WARNING"}, "编辑模式下请先选中腿+脚网格面，或按 Tab 切回物体模式选中模型再点一键套用")
                return {"CANCELLED"}

            # In joined MMD meshes the original shoes and socks can share the
            # skin object. Fit only against the chosen skin slots and nails.
            source_slots.update(_nail_materials(src_obj.data))
            before_objs = set(bpy.data.objects)
            bpy.ops.mesh.duplicate()
            bpy.ops.mesh.separate(type="SELECTED")
            bpy.ops.object.mode_set(mode="OBJECT")

            new_objs = [o for o in bpy.data.objects if o not in before_objs and o.type == "MESH"]
            if not new_objs:
                self.report({"ERROR"}, "分离丝袜网格失败，未生成新物体")
                return {"CANCELLED"}

            target = new_objs[0]
            target.name = _unique_stocking_name(src_obj.name)
            for o in list(context.selected_objects):
                o.select_set(False)
            target.select_set(True)
            context.view_layer.objects.active = target
            targets.append(target)
            sources[target] = src_obj
        else:
            if mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")

            selected_meshes = [o for o in context.selected_objects if o.type == "MESH"]
            if not selected_meshes and context.active_object and context.active_object.type == "MESH":
                selected_meshes = [context.active_object]

            if not selected_meshes:
                self.report({"WARNING"}, "请先选中腿部或复制出的腿脚模型")
                return {"CANCELLED"}

            if self.force_duplicate:
                new_targets = []
                for src_obj in selected_meshes:
                    if get_drive_modifier(src_obj) is not None:
                        new_targets.append(src_obj)
                        continue
                    dup = src_obj.copy()
                    dup.data = src_obj.data.copy()
                    dup.name = _unique_stocking_name(src_obj.name)
                    _link_same_collections(src_obj, dup, context)
                    new_targets.append(dup)
                    sources[dup] = src_obj
                for o in list(context.selected_objects):
                    o.select_set(False)
                for t in new_targets:
                    t.select_set(True)
                context.view_layer.objects.active = new_targets[-1]
                targets = new_targets
            else:
                targets = selected_meshes

        total_welded = 0
        total_mitten = 0
        total_filled = 0
        uv_count = 0
        for target in targets:
            uv_added, welded, wrapped_feet, filled_holes, _ = _apply_pipeline_to_object(
                context, target, gn_pre, gn_drive, mat, settings, engine_key, sources.get(target),
                source_slots=source_slots,
            )
            if uv_added:
                uv_count += 1
            total_welded += welded
            total_mitten += wrapped_feet
            total_filled += filled_holes

        if (
            settings.auto_material_preview
            and context.space_data is not None
            and context.space_data.type == "VIEW_3D"
            and context.space_data.shading.type == "SOLID"
        ):
            context.space_data.shading.type = "MATERIAL"

        names = ", ".join(t.name for t in targets)
        extras = []
        if total_welded:
            extras.append(f"焊接 {total_welded} 重复点")
        if total_mitten:
            extras.append(f"连指包脚 {total_mitten} 只")
        if total_filled:
            extras.append(f"封补 {total_filled} 处脚趾洞口")
        if uv_count:
            extras.append("补全 Stocking_UV")
        extra_str = f"（{'，'.join(extras)}）" if extras else ""
        self.report({"INFO"}, f"已套用丝袜：{names} → {mat.name}{extra_str}")
        return {"FINISHED"}


class CYRENE_SILK_OT_rebuild_shell(Operator):
    bl_idname = "cyrene_silk.rebuild_shell"
    bl_label = "从原素体重建袜体"
    bl_description = "从独立皮肤网格重做连指包裹，复制当前材质。隐藏并保留旧袜体及其手绘遮罩、局部编辑"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (context.mode == "OBJECT" and obj and obj.type == "MESH"
                and bool(obj.get("re_silk_source_body")) and get_drive_modifier(obj) is not None)

    def execute(self, context):
        old = context.active_object
        source = _pose_refit_source(context, old)
        settings = context.scene.cyrene_silk
        if source is None or source == old or source.name not in context.view_layer.objects:
            self.report({"ERROR"}, "未找到关联素体，旧袜体已保留")
            return {"CANCELLED"}
        if len(source.data.materials) > 1:
            self.report({"WARNING"}, "合并模型请在原素体编辑模式选中皮肤面后重新分离，避免把鞋和衣物一起套入")
            return {"CANCELLED"}
        preset, engine = materials.identify_material(old.active_material)
        if not preset or not settings.mitten_toe_wrap:
            self.report({"WARNING"}, "请选择丝袜预设并开启连指包裹脚趾")
            return {"CANCELLED"}
        gn_pre, gn_drive = ensure_node_groups()
        new = source.copy()
        new.data = source.data.copy()
        new.name = _unique_stocking_name(source.name)
        _link_same_collections(old, new, context)
        new.hide_viewport = new.hide_render = False
        new.hide_set(False)
        mat = old.active_material.copy()
        try:
            context.view_layer.update()
            result = _apply_pipeline_to_object(context, new, gn_pre, gn_drive, mat, settings, engine, source)
            if not result[2]:
                raise ValueError("未识别到可包裹的分趾网格")
            prev = get_stocking_shader_group_node(old)
            if prev and materials.CUFF_TOP in prev.inputs:
                set_cuff_height_on_object(new, prev.inputs[materials.CUFF_TOP].default_value)
            sync_object_spacing_for_preset(new, preset)
            sync_object_shadow_visibility(new, preset, engine)
            sync_cutout(new, settings)
        except Exception as exc:
            mesh = new.data
            bpy.data.objects.remove(new, do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
            if not mat.users:
                bpy.data.materials.remove(mat)
            self.report({"ERROR"}, f"重建失败，保留旧袜体。{exc}")
            return {"CANCELLED"}
        for obj in context.selected_objects:
            obj.select_set(False)
        old.hide_set(True)
        old.hide_render = True
        new.select_set(True)
        context.view_layer.objects.active = new
        self.report({"INFO"}, f"已重建 {result[2]} 只袜尖，旧袜体已隐藏。手绘遮罩和局部编辑保留在旧物体上")
        return {"FINISHED"}


class CYRENE_SILK_OT_switch_preset(Operator):
    bl_idname = "cyrene_silk.switch_preset"
    bl_label = "切换丝袜预设"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(
        items=PRESET_ITEMS,
        default="BLACK_60D",
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH"

    def execute(self, context):
        settings = context.scene.cyrene_silk
        engine_key = resolve_engine(context.scene, settings.engine_mode)
        obj = context.active_object
        try:
            tear_geometry.clear(obj)
            if materials.uses_metric_uv(self.preset) or materials.UV_MAP not in obj.data.uv_layers:
                ensure_metric_stocking_uv(context, obj)
            if self.preset == "FISHNET" or materials.FISHNET_UV_MAP not in obj.data.uv_layers:
                ensure_fishnet_stocking_uv(context, obj)
            if materials.uses_metric_uv(self.preset):
                ensure_toe_coord_attribute(obj)
            mat = materials.ensure_material(self.preset, engine_key, current=obj.active_material)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        prev_gnode = get_stocking_shader_group_node(obj)
        prev_cuff = prev_gnode.inputs.get(materials.CUFF_TOP) if prev_gnode else None
        cuff_top = float(prev_cuff.default_value) if prev_cuff is not None else None

        assign_material_to_object(obj, mat)
        sync_cutout(obj, settings)
        settings.preset = self.preset
        if cuff_top is not None and self.preset != "HEATMAP":
            set_cuff_height_on_object(obj, cuff_top)
        else:
            sync_cuff_cut_to_material(obj, get_drive_modifier(obj), mat)
        sync_object_shadow_visibility(obj, self.preset, engine_key)
        sync_object_spacing_for_preset(obj, self.preset)
        tear_geometry.sync_from_material(obj)
        ensure_cycles_bounces(context.scene, engine_key)
        self.report({"INFO"}, f"已切换材质为：{mat.name}")
        return {"FINISHED"}


class CYRENE_SILK_OT_set_length(Operator):
    bl_idname = "cyrene_silk.set_length"
    bl_label = "切换丝袜长度"
    bl_description = "按模型实际裆部高度一键切换及膝袜、过膝大腿袜或连裤袜"
    bl_options = {"REGISTER", "UNDO"}

    length_mode: EnumProperty(
        items=[
            ("KNEE", "及膝袜", "小腿中上段"),
            ("THIGH", "过膝大腿袜", "大腿上段（自动避开裆部）"),
            ("PANTYHOSE", "连裤袜", "覆盖至腰胯顶部"),
        ],
        default="THIGH",
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and get_drive_modifier(obj) is not None

    def execute(self, context):
        obj = context.active_object
        cuff_h, _ = compute_smart_cuff_height(obj.data, self.length_mode)
        set_cuff_height_on_object(obj, cuff_h)
        tear_geometry.sync_from_material(obj)
        self.report({"INFO"}, f"已切换袜长（{self.length_mode}）：高度 {cuff_h:.3f}")
        return {"FINISHED"}


class CYRENE_SILK_OT_sync_engine(Operator):
    bl_idname = "cyrene_silk.sync_engine"
    bl_label = "同步当前渲染器材质"
    bl_description = "根据当前渲染引擎（EEVEE / Cycles）切换对应材质，Cycles 透明反弹次数至少为 16"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None and obj.type == "MESH"
            and materials.get_preset_id_from_material(obj.active_material) is not None
        )

    def execute(self, context):
        obj = context.active_object
        preset = materials.get_preset_id_from_material(obj.active_material)
        if preset is None:
            return {"CANCELLED"}
        engine_key = resolve_engine(context.scene, "AUTO")
        try:
            if materials.uses_metric_uv(preset):
                ensure_metric_stocking_uv(context, obj)
            if preset == "FISHNET" or materials.FISHNET_UV_MAP not in obj.data.uv_layers:
                ensure_fishnet_stocking_uv(context, obj)
            if materials.uses_metric_uv(preset):
                ensure_toe_coord_attribute(obj)
            mat = materials.ensure_material(preset, engine_key, current=obj.active_material)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        prev_gnode = get_stocking_shader_group_node(obj)
        prev_cuff = prev_gnode.inputs.get(materials.CUFF_TOP) if prev_gnode else None
        cuff_top = float(prev_cuff.default_value) if prev_cuff is not None else None
        assign_material_to_object(obj, mat)
        sync_cutout(obj, context.scene.cyrene_silk)
        if cuff_top is not None:
            set_cuff_height_on_object(obj, cuff_top)
        else:
            sync_cuff_cut_to_material(obj, get_drive_modifier(obj), mat)
        sync_object_shadow_visibility(obj, preset, engine_key)
        sync_object_spacing_for_preset(obj, preset)
        tear_geometry.sync_from_material(obj)
        ensure_cycles_bounces(context.scene, engine_key)
        self.report({"INFO"}, f"已同步为 {engine_key} 材质：{mat.name}")
        return {"FINISHED"}


class CYRENE_SILK_OT_set_denier(Operator):
    bl_idname = "cyrene_silk.set_denier"
    bl_label = "设置丹尼尔厚度"
    bl_options = {"REGISTER", "UNDO"}

    denier: FloatProperty(name="丹尼尔 (D)", default=60.0, min=5.0, max=200.0)

    @classmethod
    def poll(cls, context):
        gnode = get_stocking_shader_group_node(context.active_object)
        return gnode is not None and materials.DENIER in gnode.inputs

    def execute(self, context):
        gnode = get_stocking_shader_group_node(context.active_object)
        if gnode is None or materials.DENIER not in gnode.inputs:
            return {"CANCELLED"}
        gnode.inputs[materials.DENIER].default_value = self.denier
        foot_cutout.sync_piping_material(context.active_object)
        return {"FINISHED"}


class CYRENE_SILK_OT_set_oil_finish(Operator):
    bl_idname = "cyrene_silk.set_oil_finish"
    bl_label = "切换马油光泽档位"
    bl_description = "在 V2.3 柔光马油与 V2.4 双层清漆极光水油之间一键切换"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="马油档位",
        items=[
            ("SOFT", "柔光马油 (V2.3)", "V2.3 原版纵向各向异性柔光马油"),
            ("GLOSS", "极光水油 (双层清漆)", "开启纯白介电清漆水光油膜（高光带+膝踝碎亮斑）"),
        ],
        default="GLOSS",
    )

    @classmethod
    def poll(cls, context):
        gnode = get_stocking_shader_group_node(context.active_object)
        return gnode is not None and "油亮清漆强度" in gnode.inputs and "油光柔度" in gnode.inputs

    def execute(self, context):
        gnode = get_stocking_shader_group_node(context.active_object)
        if self.mode == "GLOSS":
            gnode.inputs["油亮清漆强度"].default_value = 0.82
            gnode.inputs["油光柔度"].default_value = 0.06
        else:
            gnode.inputs["油亮清漆强度"].default_value = 0.0
            gnode.inputs["油光柔度"].default_value = 0.38
        return {"FINISHED"}


class CYRENE_SILK_OT_set_fishnet_size(Operator):
    bl_idname = "cyrene_silk.set_fishnet_size"
    bl_label = "设置渔网网眼尺寸"
    bl_options = {"REGISTER", "UNDO"}

    size: EnumProperty(
        name="网眼尺寸",
        items=[(key, label, "") for key, (label, _, _) in materials.FISHNET_SIZE_PRESETS.items()],
        default="MEDIUM",
    )

    @classmethod
    def poll(cls, context):
        gnode = get_stocking_shader_group_node(context.active_object)
        return gnode is not None and all(
            name in gnode.inputs for name in (materials.FISHNET_DENSITY, materials.FISHNET_WIDTH)
        )

    def execute(self, context):
        gnode = get_stocking_shader_group_node(context.active_object)
        _, density, width = materials.FISHNET_SIZE_PRESETS[self.size]
        gnode.inputs[materials.FISHNET_DENSITY].default_value = density
        gnode.inputs[materials.FISHNET_WIDTH].default_value = width
        return {"FINISHED"}


class CYRENE_SILK_OT_apply_wet_preset(Operator):
    bl_idname = "cyrene_silk.apply_wet_preset"
    bl_label = "应用水渍预设"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(
        name="水渍预设",
        items=[(key, label, "") for key, (label, _) in materials.WET_SCENE_PRESETS.items()],
        default="WADE",
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        node = get_stocking_shader_group_node(obj)
        return node is not None and obj.active_material.library is None and materials.WET_STRENGTH in node.inputs

    def execute(self, context):
        obj = context.active_object
        node = get_stocking_shader_group_node(obj)
        _, params = materials.WET_SCENE_PRESETS[self.preset]
        # Reset only the values managed by wet presets. Keep the paint weight
        # and all unrelated material controls as authored.
        defaults = materials.get_factory_defaults(*materials.identify_material(obj.active_material))
        managed = {name for _, values in materials.WET_SCENE_PRESETS.values() for name in values}
        params = {name: params.get(name, defaults[name]) for name in managed if name in defaults}
        for name, value in params.items():
            socket = node.inputs.get(name)
            if socket is not None:
                socket.default_value = value
        return {"FINISHED"}


class CYRENE_SILK_OT_set_cuff_style(Operator):
    bl_idname = "cyrene_silk.set_cuff_style"
    bl_label = "设置袜口样式"
    bl_options = {"REGISTER", "UNDO"}

    style: IntProperty(name="袜口样式", default=0, min=0, max=2)

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        node = get_stocking_shader_group_node(obj)
        return node is not None and obj.active_material.library is None and materials.CUFF_STYLE in node.inputs

    def execute(self, context):
        node = get_stocking_shader_group_node(context.active_object)
        node.inputs[materials.CUFF_STYLE].default_value = float(self.style)
        return {"FINISHED"}


class CYRENE_SILK_OT_apply_tear_preset(Operator):
    bl_idname = "cyrene_silk.apply_tear_preset"
    bl_label = "应用战损预设"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(
        name="战损预设",
        items=[(key, label, "") for key, (label, _) in materials.TEAR_SCENE_PRESETS.items()] + [
            ("REFRESH", "更新几何切口", "按当前滑块值应用破口和毛丝")],
        default="LADDER",
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        node = get_stocking_shader_group_node(obj)
        return node is not None and obj.active_material.library is None and materials.TEAR_STRENGTH in node.inputs

    def execute(self, context):
        obj = context.active_object
        node = get_stocking_shader_group_node(obj)
        params = {} if self.preset == 'REFRESH' else materials.TEAR_SCENE_PRESETS[self.preset][1]
        for name, value in params.items():
            socket = node.inputs.get(name)
            if socket is not None:
                socket.default_value = value
        tear_geometry.sync_from_material(obj)
        return {"FINISHED"}


class CYRENE_SILK_OT_set_open_toe_preset(Operator):
    bl_idname = "cyrene_silk.set_open_toe_preset"
    bl_label = "设置露趾款式"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="露趾模式",
        items=[
            ("OFF", "闭趾", "关闭露趾"),
            ("SANDAL", "凉鞋露趾", "平滑 U 型跖骨斜切露趾"),
            ("THONG", "人字夹趾", "夹带穿过第二趾与中趾之间，连接足底"),
        ],
        default="SANDAL",
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        node = get_stocking_shader_group_node(obj)
        return node is not None and obj.active_material.library is None and materials.OPEN_TOE in node.inputs

    def execute(self, context):
        obj = context.active_object
        settings = context.scene.cyrene_silk
        opening, style = {
            "OFF": (0.0, 0.0),
            "SANDAL": (0.48, 0.0),
            "THONG": (0.50, 1.0),
        }[self.mode]
        try:
            tear_geometry.clear(obj)
            prepare_cutout(obj, opening, int(style), settings)
        except (ValueError, RuntimeError) as exc:
            tear_geometry.sync_from_material(obj)
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        # Do not change other stockings sharing a preset material.
        if any(other != obj and other.type == "MESH" and other.active_material == obj.active_material
               for other in bpy.data.objects):
            obj.active_material = obj.active_material.copy()
            obj.active_material.use_fake_user = False
        node = get_stocking_shader_group_node(obj)
        if obj.data.attributes.get(toe_web.SHOE):
            self.report({"WARNING"}, "模型鞋内缺少脚趾，已沿前掌开口估算中趾旁的夹带。关闭露趾可恢复。")
        node.inputs[materials.OPEN_TOE].default_value = opening
        if materials.OPEN_TOE_STYLE in node.inputs:
            node.inputs[materials.OPEN_TOE_STYLE].default_value = style
        foot_cutout.sync_piping_modifier(
            obj, enabled=settings.open_toe_piping, style=int(style), opening=opening,
        )
        tear_geometry.sync_from_material(obj)
        return {"FINISHED"}


class CYRENE_SILK_OT_toggle_pose_refit(Operator):
    bl_idname = "cyrene_silk.toggle_pose_refit"
    bl_label = "姿态自动回贴素体"
    bl_description = "切换当前丝袜在变形之后的素体回贴"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return get_drive_modifier(context.active_object) is not None

    def execute(self, context):
        obj = context.active_object
        refit = obj.modifiers.get(POSE_REFIT_MOD)
        if refit is not None:
            _position_pose_refit(obj, refit)
            refit.show_viewport = refit.show_render = not refit.show_viewport
        else:
            source = _pose_refit_source(context, obj)
            if source is None:
                self.report({"WARNING"}, "未找到可用于回贴的原素体")
                return {"CANCELLED"}
            preset = materials.get_preset_id_from_material(obj.active_material) or context.scene.cyrene_silk.preset
            sync_object_spacing_for_preset(obj, preset)
            _add_pose_refit(obj, source, True)
        return {"FINISHED"}


def _compositor_tree(scene):
    if hasattr(scene, "compositing_node_group"):
        return scene.compositing_node_group
    return scene.node_tree


def _insert_sparkle_glare(tree, group_output):
    output_type = "NodeGroupOutput" if group_output else "CompositorNodeComposite"
    outputs = [node for node in tree.nodes if node.bl_idname == output_type]
    output = next((node for node in outputs if getattr(node, "is_active_output", False)), None)
    if output is None:
        output = outputs[0] if outputs else tree.nodes.new(output_type)
    target = output.inputs.get("Image")
    if target is None and group_output:
        # An existing compositor group may use a custom name for its image output.
        target = next((socket for socket in output.inputs if socket.type == "RGBA"), None)
        if target is None:
            tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            target = output.inputs["Image"]

    if target.is_linked:
        source = target.links[0].from_socket
    else:
        layers = next((node for node in tree.nodes if node.bl_idname == "CompositorNodeRLayers"), None)
        if layers is None:
            layers = tree.nodes.new("CompositorNodeRLayers")
            layers.location = (output.location.x - 500, output.location.y)
        source = layers.outputs["Image"]

    glare = tree.nodes.new("CompositorNodeGlare")
    try:
        glare.name = _GLARE_NODE
        glare.label = "RE 丝袜星光辉光"
        glare.location = (output.location.x - 230, output.location.y)
        if group_output:
            for name, value in (("Type", "Bloom"), ("Quality", "Medium"), ("Threshold", 1.8),
                                ("Strength", 0.35), ("Size", 0.6), ("Smoothness", 0.1)):
                glare.inputs[name].default_value = value
        else:
            glare_types = glare.bl_rna.properties["glare_type"].enum_items
            glare.glare_type = "BLOOM" if any(item.identifier == "BLOOM" for item in glare_types) else "FOG_GLOW"
            glare.quality = "MEDIUM"
            glare.threshold = 1.8
            glare.size = 6
            glare.mix = 0.0
        tree.links.new(source, glare.inputs["Image"])
        tree.links.new(glare.outputs["Image"], target)
    except Exception:
        tree.nodes.remove(glare)
        if not target.is_linked:
            tree.links.new(source, target)
        raise
    return glare


class CYRENE_SILK_OT_setup_glare(Operator):
    bl_idname = "cyrene_silk.setup_glare"
    bl_label = "星光辉光 (EEVEE Next)"
    bl_description = "在当前场景合成器中启用或关闭珠光星点辉光"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        group_output = hasattr(scene, "compositing_node_group")
        if not group_output:
            scene.use_nodes = True
        tree = _compositor_tree(scene)
        if tree is None:
            tree = bpy.data.node_groups.new("RE_Silk_Compositor", "CompositorNodeTree")
            scene.compositing_node_group = tree

        glare = tree.nodes.get(_GLARE_NODE)
        if glare is None:
            glare = _insert_sparkle_glare(tree, group_output)
        else:
            glare.mute = not glare.mute

        if not glare.mute:
            scene.render.use_compositing = True
            for window in context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type != "VIEW_3D":
                        continue
                    for space in area.spaces:
                        if space.type == "VIEW_3D" and hasattr(space.shading, "use_compositor"):
                            space.shading.use_compositor = "ALWAYS"
        return {"FINISHED"}


class CYRENE_SILK_OT_sync_cuff(Operator):
    bl_idname = "cyrene_silk.sync_cuff"
    bl_label = "几何裁切对齐袜口"
    bl_description = "将几何节点袜口物理裁切高度自动对齐到材质袜口上方，保留完整罗纹边"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return get_drive_modifier(obj) is not None and get_stocking_shader_group_node(obj) is not None

    def execute(self, context):
        obj = context.active_object
        drive_mod = get_drive_modifier(obj)
        val = sync_cuff_cut_to_material(obj, drive_mod, obj.active_material)
        if val is None:
            return {"CANCELLED"}
        self.report({"INFO"}, f"已对齐物理裁切高度为 {val:.3f}")
        return {"FINISHED"}


class CYRENE_SILK_OT_make_unique_mat(Operator):
    bl_idname = "cyrene_silk.make_unique_mat"
    bl_label = "独立化当前材质"
    bl_description = "复制一份独立材质给当前角色使用，调厚度/颜色时不会影响其他角色"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and obj.active_material is not None

    def execute(self, context):
        obj = context.active_object
        current_mat = obj.active_material
        new_mat = current_mat.copy()
        new_mat.use_fake_user = True
        preset_id, engine_key = materials.identify_material(current_mat)
        if preset_id is not None:
            new_mat["re_silk_preset"] = preset_id
            new_mat["re_silk_engine"] = engine_key
        assign_material_to_object(obj, new_mat)
        tear_geometry.sync_from_material(obj)
        self.report({"INFO"}, f"已独立材质：{new_mat.name}")
        return {"FINISHED"}


class CYRENE_SILK_OT_clear_normals(Operator):
    bl_idname = "cyrene_silk.clear_normals"
    bl_label = "清除选中模型拆分法线"
    bl_description = "清除 MMD 导入模型（含底层素体与丝袜）遗留的自定义拆分法线，避免屈膝明暗折痕"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return any(o.type == "MESH" for o in context.selected_objects)

    def execute(self, context):
        count = 0
        for o in list(context.selected_objects):
            if o.type == "MESH" and clear_object_split_normals(context, o):
                count += 1
        self.report({"INFO"}, f"已清除 {count} 个网格的自定义拆分法线" if count else "选中网格没有自定义拆分法线")
        return {"FINISHED"}


class CYRENE_SILK_OT_remove(Operator):
    bl_idname = "cyrene_silk.remove_setup"
    bl_label = "移除丝袜修改器"
    bl_description = "从当前物体移除丝袜几何节点与回贴修改器并恢复阴影投射"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return get_drive_modifier(obj) is not None or get_pre_modifier(obj) is not None

    def execute(self, context):
        obj = context.active_object
        tear_geometry.clear(obj)
        toe_web.restore(obj)
        if obj.get(mmd_fit.TAG):
            mmd_fit.clear(obj[mmd_fit.TAG])
        removed = 0
        for m in list(obj.modifiers):
            if m.name in (POSE_REFIT_MOD, foot_cutout.PIPING_MOD_NAME) or (
                m.type == "NODES" and m.node_group and m.node_group.name.startswith((GN_PRE, GN_DRIVE, foot_cutout.PIPING_GN_NAME))
            ):
                obj.modifiers.remove(m)
                removed += 1
        if hasattr(obj, "visible_shadow"):
            obj.visible_shadow = True
        self.report({"INFO"}, f"已移除 {removed} 个丝袜修改器")
        return {"FINISHED"}


class CYRENE_SILK_PT_main(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "RE 丝袜"
    bl_label = "RE 丝袜预设 V2.4.1"

    def _draw_mask_tools(self, layout, context, channel, painting):
        brushes = layout.row(align=True)
        brushes.operator_context = "EXEC_DEFAULT"
        labels = ("涂抹", "擦干") if channel == "WET" else ("划破", "修补")
        for erase, label in zip((False, True), labels):
            brush = brushes.operator(
                "cyrene_silk.paint_mask", text=label,
                depress=mask_paint.is_painting_mask(context, channel, erase=erase),
            )
            brush.channel = channel
            brush.erase = erase
        edits = brushes.row(align=True)
        edits.enabled = mask_paint.has_mask_attribute(context.active_object, channel)
        edits.operator("cyrene_silk.smooth_mask", text="平滑").channel = channel
        edits.operator("cyrene_silk.clear_mask", text="清空").channel = channel
        if painting:
            layout.operator("cyrene_silk.finish_paint_mask", text="完成绘制", icon="CHECKMARK")

    def _draw_cuff_style(self, layout, node, names):
        mode = round(node.inputs[materials.CUFF_STYLE].default_value)
        buttons = layout.row(align=True)
        for index, label in enumerate(("经典罗纹", "无缝蕾丝", "学院条纹")):
            buttons.operator("cyrene_silk.set_cuff_style", text=label, depress=(mode == index)).style = index
        hidden = {materials.CUFF_STYLE}
        if mode != 1:
            hidden.add(materials.LACE_SCALLOPS)
        if mode != 2:
            hidden.update((materials.STRIPE_COUNT, materials.STRIPE_WIDTH, materials.STRIPE_COLOR))
        return tuple(name for name in names if name not in hidden)

    def draw(self, context):
        layout = self.layout
        settings = context.scene.cyrene_silk
        obj = context.active_object

        box = layout.box()
        box.label(text="一键套用", icon="MOD_CLOTH")
        col = box.column(align=True)
        col.prop(settings, "preset", text="预设")
        col.prop(settings, "engine_mode", text="版本")

        opts = box.column(align=True)
        opts.prop(settings, "auto_weld_seams")
        opts.prop(settings, "mitten_toe_wrap")
        opts.prop(settings, "auto_pose_refit")
        opts.prop(settings, "clear_split_normals")
        opts.prop(settings, "auto_material_preview")
        opts.prop(settings, "solid_on_open")

        if context.mode == "EDIT_MESH":
            btn_row = box.row()
            btn_row.scale_y = 1.6
            op = btn_row.operator("cyrene_silk.apply_oneclick", text="一键分离腿部并套丝袜", icon="PLAY")
            op.force_duplicate = False
        else:
            btn_row = box.row()
            btn_row.scale_y = 1.6
            op_direct = btn_row.operator("cyrene_silk.apply_oneclick", text="一键套到选中模型", icon="PLAY")
            op_direct.force_duplicate = False

            sub_row = box.row()
            sub_row.scale_y = 1.15
            op_dup = sub_row.operator("cyrene_silk.apply_oneclick", text="复制外层并套丝袜（保留素体）", icon="DUPLICATE")
            op_dup.force_duplicate = True

        if obj is None or obj.type != "MESH":
            box.label(text="请先选中腿部或复制出的腿脚模型", icon="INFO")
            footer = layout.row(align=True)
            footer.scale_y = 1.15
            uop = footer.operator("wm.url_open", text="作者主页", icon="URL")
            uop.url = AUTHOR_URL
            rop = footer.operator("wm.url_open", text="GitHub 仓库", icon="URL")
            rop.url = REPO_URL
            return

        drive_mod = get_drive_modifier(obj)
        if drive_mod and obj.get("re_silk_source_body") and context.mode == "OBJECT":
            box.operator("cyrene_silk.rebuild_shell", icon="FILE_REFRESH")
        gnode = get_stocking_shader_group_node(obj)
        cur_preset = materials.get_preset_id_from_material(obj.active_material)

        if drive_mod is not None or gnode is not None or cur_preset is not None:
            sw_box = layout.box()
            sw_box.label(text=f"当前物体：{obj.name}", icon="MESH_DATA")

            for start in range(0, len(PRESET_ITEMS), 3):
                row = sw_box.row(align=True)
                for pid, label, *_ in PRESET_ITEMS[start:start + 3]:
                    text = "热力图" if pid == "HEATMAP" else label
                    op = row.operator("cyrene_silk.switch_preset", text=text, depress=(cur_preset == pid))
                    op.preset = pid

            if drive_mod is not None:
                lrow = sw_box.row(align=True)
                for mode_id, label in (("KNEE", "及膝袜"), ("THIGH", "过膝大腿袜"), ("PANTYHOSE", "连裤袜")):
                    lop = lrow.operator("cyrene_silk.set_length", text=label)
                    lop.length_mode = mode_id
                refit = obj.modifiers.get(POSE_REFIT_MOD)
                refit_active = refit is not None and refit.show_viewport
                sw_box.operator("cyrene_silk.toggle_pose_refit", depress=refit_active,
                                text="关闭姿态回贴" if refit_active else "开启姿态回贴")
                if refit:
                    active = bool(obj.get(mmd_fit.TAG))
                    sw_box.operator("cyrene_silk.mmd_fit", depress=active,
                                    text="移除 MMD 动态贴合" if active else "MMD 动态贴合（先选鞋饰）")
                    if active:
                        sw_box.operator("cyrene_silk.bake_contacts")
                        sw_box.operator("cyrene_silk.fit_snapshot")
                        if context.scene.render.engine == 'CYCLES':
                            sw_box.prop(settings, "fit_persistent_data")
                        sw_box.operator("cyrene_silk.render_fit_sequence")

            row2 = sw_box.row(align=True)
            row2.operator("cyrene_silk.sync_engine", text="同步渲染器版本", icon="SCENE")
            row2.operator("cyrene_silk.make_unique_mat", text="独立化材质", icon="DUPLICATE")

            if gnode is not None and gnode.node_tree.get("re_silk_builder_ver") != materials.BUILDER_VERSION:
                sw_box.operator("cyrene_silk.upgrade_material", icon="FILE_REFRESH")
            if gnode is not None:
                mat_box = layout.box()
                mask_channels = {"wet": "WET", "tear": "TEAR"}
                for group_id, label, names, checks in materials.get_shader_slider_groups(gnode):
                    if not names:
                        continue
                    fold = "ui_fold_" + group_id
                    expanded = getattr(settings, fold)
                    header = mat_box.row()
                    header.prop(settings, fold, text=label, emboss=False,
                                icon="TRIA_DOWN" if expanded else "TRIA_RIGHT")
                    channel = mask_channels.get(group_id)
                    painting = channel is not None and mask_paint.is_painting_mask(context, channel)
                    if group_id in {"wet", "tear", "style"}:
                        active = painting or any(gnode.inputs[name].default_value > 1e-4 for name in checks)
                    else:
                        active = any(
                            gnode.inputs[name].is_linked or gnode.inputs[name].default_value > 0.0 for name in checks
                        )
                    if active:
                        indicator = header.row()
                        indicator.alignment = "RIGHT"
                        indicator.label(text="●")
                    if not expanded:
                        continue

                    if group_id == "basic":
                        if materials.FISHNET_DENSITY in names and materials.FISHNET_WIDTH in names:
                            quick_row = mat_box.row(align=True)
                            for size, (size_label, _, _) in materials.FISHNET_SIZE_PRESETS.items():
                                quick_row.operator("cyrene_silk.set_fishnet_size", text=size_label).size = size
                        elif materials.DENIER in names:
                            quick_row = mat_box.row(align=True)
                            for denier in (15, 25, 40, 60, 100):
                                quick_row.operator("cyrene_silk.set_denier", text=f"{denier}D").denier = float(denier)
                    elif group_id == "surface":
                        if "油亮清漆强度" in names and "油光柔度" in names:
                            oil_row = mat_box.row(align=True)
                            cur_coat = gnode.inputs["油亮清漆强度"].default_value
                            oil_row.operator("cyrene_silk.set_oil_finish", text="柔光马油 (V2.3)", depress=(cur_coat <= 0.15)).mode = "SOFT"
                            oil_row.operator("cyrene_silk.set_oil_finish", text="极光水油 (清漆)", depress=(cur_coat > 0.15)).mode = "GLOSS"
                    elif group_id == "cuff_toe":
                        if materials.CUFF_STYLE in names:
                            names = self._draw_cuff_style(mat_box, gnode, names)
                        if materials.OPEN_TOE in names:
                            toe_row = mat_box.row(align=True)
                            cur_open = gnode.inputs[materials.OPEN_TOE].default_value
                            cur_style = (
                                round(gnode.inputs[materials.OPEN_TOE_STYLE].default_value)
                                if materials.OPEN_TOE_STYLE in gnode.inputs else 0
                            )
                            for mode_id, mode_label, active_flag in (
                                ("OFF", "闭趾", cur_open <= 0.005),
                                ("SANDAL", "凉鞋露趾", cur_open > 0.005 and cur_style == 0),
                                ("THONG", "人字夹趾", cur_open > 0.005 and cur_style >= 1),
                            ):
                                toe_row.operator(
                                    "cyrene_silk.set_open_toe_preset", text=mode_label, depress=active_flag,
                                ).mode = mode_id
                            mat_box.prop(settings, "open_toe_piping")
                            if cur_style >= 1 and cur_open > .005:
                                row = mat_box.row(align=True)
                                row.prop(settings, "web_left")
                                row.prop(settings, "web_right")
                                mat_box.label(text="微调后重新点击款式应用")
                            # Mesh variants are changed through the operators above.
                            names = [n for n in names if n != materials.OPEN_TOE_STYLE and
                                     (cur_style == 0 or n != materials.OPEN_TOE)]
                    elif group_id == "wet":
                        presets = mat_box.row(align=True)
                        for key, (preset_label, _) in materials.WET_SCENE_PRESETS.items():
                            presets.operator("cyrene_silk.apply_wet_preset", text=preset_label).preset = key
                    elif group_id == "tear":
                        tpresets = mat_box.grid_flow(columns=2, even_columns=True, align=True)
                        for key, (preset_label, _) in materials.TEAR_SCENE_PRESETS.items():
                            tpresets.operator("cyrene_silk.apply_tear_preset", text=preset_label).preset = key
                        mat_box.operator("cyrene_silk.apply_tear_preset", text="更新几何切口", icon='FILE_REFRESH').preset = 'REFRESH'
                    if channel is not None:
                        self._draw_mask_tools(mat_box, context, channel, painting)

                    sliders = mat_box.column(align=True)
                    for name in names:
                        sliders.prop(gnode.inputs[name], "default_value", text=name)

            preset_box = layout.box()
            preset_box.operator_context = "INVOKE_DEFAULT"
            preset_box.label(text="参数重置与预设库")
            actions = preset_box.row(align=True)
            actions.operator("cyrene_silk.reset_material_params", text="重置参数")
            actions.operator("cyrene_silk.save_user_preset", text="保存")
            library = preset_box.row(align=True)
            library.prop(settings, "user_preset_name", text="")
            library.operator("cyrene_silk.load_user_preset", text="加载")
            library.operator("cyrene_silk.delete_user_preset", text="删除")
            exchange = preset_box.row(align=True)
            exchange.operator("cyrene_silk.import_user_preset", text="导入")
            exchange.operator("cyrene_silk.export_user_preset", text="导出")

            if cur_preset in ("PEARL_BLACK", "PEARL_FLESH"):
                glare_box = layout.box()
                tree = _compositor_tree(context.scene)
                glare = tree.nodes.get(_GLARE_NODE) if tree is not None else None
                active = glare is not None and not glare.mute
                action = "关闭" if active else "开启"
                glare_box.operator("cyrene_silk.setup_glare", text=f"{action}星光辉光 (EEVEE Next)", depress=active)
                if active:
                    if hasattr(context.scene, "compositing_node_group"):
                        glare_box.prop(glare.inputs["Threshold"], "default_value", text="辉光阈值")
                        glare_box.prop(glare.inputs["Strength"], "default_value", text="辉光强度")
                    else:
                        glare_box.prop(glare, "threshold", text="辉光阈值")
                        glare_box.prop(glare, "mix", text="辉光强度")

            if drive_mod is not None:
                gn_box = layout.box()
                gn_box.label(text="物理几何节点参数", icon="GEOMETRY_NODES")
                gcol = gn_box.column(align=True)
                for sock_name, label in GN_DRIVE_SLIDERS:
                    draw_gn_input_prop(gcol, drive_mod, sock_name, label)
                if gnode is not None:
                    gn_box.operator("cyrene_silk.sync_cuff", text="裁切高度对齐材质袜口", icon="ARROW_LEFTRIGHT")

        util_box = layout.box()
        util_box.label(text="素体辅助与清理", icon="TOOL_SETTINGS")
        ucol = util_box.column(align=True)
        ucol.operator("cyrene_silk.clear_normals", text="清除选中模型拆分法线（素体用）", icon="NORMALS_VERTEX_FACE")
        if drive_mod is not None or get_pre_modifier(obj) is not None:
            ucol.operator("cyrene_silk.remove_setup", text="移除当前物体丝袜修改器", icon="TRASH")
        elif mmd_fit.has_fit_data(obj):
            ucol.operator("cyrene_silk.mmd_fit", text="清理残留 MMD 动态贴合", icon="TRASH")

        footer = layout.row(align=True)
        footer.scale_y = 1.15
        uop = footer.operator("wm.url_open", text="作者主页", icon="URL")
        uop.url = AUTHOR_URL
        rop = footer.operator("wm.url_open", text="GitHub 仓库", icon="URL")
        rop.url = REPO_URL


CLASSES = (
    CyreneSilkSettings,
    CYRENE_SILK_OT_upgrade,
    CYRENE_SILK_OT_apply,
    CYRENE_SILK_OT_rebuild_shell,
    CYRENE_SILK_OT_switch_preset,
    CYRENE_SILK_OT_set_length,
    CYRENE_SILK_OT_sync_engine,
    CYRENE_SILK_OT_set_denier,
    CYRENE_SILK_OT_set_oil_finish,
    CYRENE_SILK_OT_set_fishnet_size,
    CYRENE_SILK_OT_apply_wet_preset,
    CYRENE_SILK_OT_set_cuff_style,
    CYRENE_SILK_OT_apply_tear_preset,
    CYRENE_SILK_OT_set_open_toe_preset,
    CYRENE_SILK_OT_toggle_pose_refit,
    mmd_fit.CYRENE_SILK_OT_mmd_fit,
    mmd_fit.CYRENE_SILK_OT_bake_contacts,
    mmd_fit.CYRENE_SILK_OT_fit_snapshot,
    mmd_fit.CYRENE_SILK_OT_render_fit_sequence,
    CYRENE_SILK_OT_setup_glare,
    CYRENE_SILK_OT_sync_cuff,
    CYRENE_SILK_OT_make_unique_mat,
    CYRENE_SILK_OT_clear_normals,
    CYRENE_SILK_OT_remove,
    *presets_io.CLASSES,
    CYRENE_SILK_PT_main,
)


@persistent
def _safe_open(_):
    scene = bpy.context.scene
    if not scene or not scene.cyrene_silk.solid_on_open:
        return
    if not any(materials.get_preset_id_from_material(m) for m in bpy.data.materials):
        return
    for screen in bpy.data.screens:
        if screen.library:
            continue
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'VIEW_3D' and space.shading.type in {'MATERIAL', 'RENDERED'}:
                    space.shading.type = 'SOLID'


def _upgrade_loaded_materials(targets):
    upgraded = set()
    for mat in targets:
        try:
            if materials.upgrade_material_shader(mat):
                upgraded.add(mat)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            print(f"RE 丝袜：无法升级材质 {mat.name}：{exc}")
    if not upgraded:
        return False
    # Piping and shader schemas evolve independently. A saved 2.9.0 shader
    # can still drive the old, unconstrained sweep.
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.library is not None or obj.data.library is not None:
            continue
        pipe = foot_cutout.get_piping_modifier(obj)
        old_pipe = (pipe and pipe.node_group and pipe.node_group.get("re_silk_pipe_ver")
                    and pipe.node_group.get("re_silk_pipe_ver") != foot_cutout.PIPING_GN_VERSION)
        presets = {materials.get_preset_id_from_material(slot.material)
                   for slot in obj.material_slots if slot.material in upgraded}
        if not presets:
            continue
        try:
            layers = obj.data.uv_layers
            if presets and materials.UV_MAP not in layers:
                ensure_metric_stocking_uv(bpy.context, obj)
            if presets and (materials.FISHNET_UV_MAP not in layers
                            or obj.data.get(FISHNET_UV_VERSION_KEY) == 1):
                ensure_fishnet_stocking_uv(bpy.context, obj)
            if presets:
                ensure_toe_coord_attribute(obj)
            if old_pipe:
                toe_web.upgrade_fit(obj)
            if (presets or old_pipe) and hasattr(bpy.context.scene, "cyrene_silk"):
                sync_cutout(obj, bpy.context.scene.cyrene_silk)
        except (RuntimeError, TypeError, ValueError) as exc:
            print(f"RE 丝袜：无法补全物体 {obj.name} 的丝袜坐标：{exc}")
    return True


def _upgrade_open_file():
    """Explicit batch migration for offline test tools only."""
    _upgrade_loaded_materials(list(bpy.data.materials))
    materials._purge_orphan_shader_groups()


@persistent
def _sync_tear_geometry(scene, depsgraph=None):
    # Also pick up animation that starts at zero density or strength.
    for obj in scene.objects:
        if obj.type != "MESH" or obj.mode != 'OBJECT' or obj.library:
            continue
        if not obj.get(tear_geometry.BASE_KEY):
            mat = obj.active_material
            if not (mat and mat.node_tree and mat.node_tree.animation_data and get_drive_modifier(obj)):
                continue
        try:
            tear_geometry.sync_from_material(obj, depsgraph)
        except Exception as exc:
            print("RE tear geometry update failed", obj.name, exc)


def register():
    mask_paint.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.cyrene_silk = PointerProperty(type=CyreneSilkSettings)
    bpy.app.handlers.load_post.append(_safe_open)
    bpy.app.handlers.frame_change_post.append(_sync_tear_geometry)


def unregister():
    if _safe_open in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_safe_open)
    if _sync_tear_geometry in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_sync_tear_geometry)
    if hasattr(bpy.types.Scene, "cyrene_silk"):
        del bpy.types.Scene.cyrene_silk
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    mask_paint.unregister()




