"""Reversible, local cuts in the rest cage. No Boolean or scene operators."""
import math
import random

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import materials as m

BASE_KEY = "re_silk_tear_base_mesh"
SIGNATURE_KEY = "re_silk_tear_geometry_signature"
FIBER_KEY = "re_silk_tear_fibers"
VERSION = 4
START = m.TEAR_START


def base_mesh(obj):
    base = obj.get(BASE_KEY)
    return bpy.data.meshes.get(base) if isinstance(base, str) else base


def _replace(obj, mesh):
    old = obj.data
    obj.data = mesh
    if mesh.get(FIBER_KEY):
        obj['RE_Tear_Geometry'] = 1.0
    else:
        obj.pop('RE_Tear_Geometry', None)
    if old.users == 0 and old.get(FIBER_KEY):
        bpy.data.meshes.remove(old)


def clear(obj):
    base = base_mesh(obj)
    if not base:
        return False
    _replace(obj, base)
    obj.pop(BASE_KEY, None)
    obj.pop(SIGNATURE_KEY, None)
    return True


def _anchors(mesh, bm, seed, count, cuff, scale_z):
    # Sample without enumerating every face in Python. Stay in the leg band,
    # away from existing boundary loops and the physical cuff cut.
    points = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get('co', points.ravel())
    z = points[:, 2]
    height = float(np.ptp(z))
    span = min(height * min(.95, cuff), .99 / max(scale_z, 1e-6))
    if span < 1e-6:
        return
    h = (z - z.min()) / span
    ids = np.flatnonzero((h > .24) & (h < .80))
    rng = random.Random(seed)
    bm.verts.ensure_lookup_table()
    chosen = []
    # Alternate rear and front courses. Keep the same anchors as tears grow.
    for i in range(count):
        for attempt in range(120 if len(ids) else 0):
            v = bm.verts[int(ids[rng.randrange(len(ids))])]
            if not v.is_manifold or abs(v.normal.z) > .62:
                continue
            if attempt < 80 and v.normal.y * (-1 if i % 2 else 1) < .83:
                continue
            if any(not e.other_vert(v).is_manifold for e in v.link_edges):
                continue
            if any((v.co - co).length < span * .115 for co in chosen):
                continue
            chosen.append(v.co.copy())
            yield v, span
            break


def _cut(bm, origin, normal, x, y, rx, ry, phase):
    """Follow connected inside vertices only. Clip each crossing triangle
    on its original edges so loop UVs on opposite sides of a seam stay split.
    """
    center = origin.co.copy()

    def field(co):
        delta = co - center
        u, v = delta.dot(x) / rx, delta.dot(y) / ry
        angle = math.atan2(v, u)
        radius = (1 + .11 * math.sin(3*angle + phase) + .052 * math.sin(7*angle - phase)
                  + .018 * math.sin(15*angle + phase))
        return max(math.hypot(u, v) - radius, abs(delta.dot(normal)) / (.48*rx) - 1.)

    inside = {origin}
    queue = [origin]
    faces = set()
    for vert in queue:
        if not vert.is_manifold or vert.normal.dot(normal) < .38:
            return []
        faces.update(vert.link_faces)
        for edge in vert.link_edges:
            other = edge.other_vert(vert)
            if other not in inside and field(other.co) < 0:
                inside.add(other)
                queue.append(other)
    quads = [f for f in faces if len(f.verts) > 3]
    if quads:
        bmesh.ops.triangulate(bm, faces=quads)
    crossings = []
    for v in queue:
        for edge in v.link_edges:
            other = edge.other_vert(v)
            if other not in inside:
                crossings.append((edge, v, other, tuple(edge.link_faces)))
    segments = {}
    for edge, a, b, adjacent in crossings:
        lo, hi = .001, .999
        for _ in range(9):
            t = (lo + hi) * .5
            if field(a.co.lerp(b.co, t)) < 0:
                lo = t
            else:
                hi = t
        _, point = bmesh.utils.edge_split(edge, a, (lo + hi) * .5)
        for face in adjacent:
            segments.setdefault(face, []).append(point)
    rim = []
    for face, (a, b) in segments.items():
        bmesh.utils.face_split(face, a, b)
        rim.append((a, b))
    bmesh.ops.delete(bm, geom=queue, context='VERTS')
    # Relax only the cut lip. Bound the displacement by the shorter adjacent
    # edge so very short clipped triangles do not collapse into one another.
    adjacent = {}
    for a, b in rim:
        adjacent.setdefault(a, []).append(b)
        adjacent.setdefault(b, []).append(a)
    for _ in range(2):
        moves = {}
        for v, neighbors in adjacent.items():
            if len(neighbors) != 2:
                continue
            a, b = (other.co - v.co for other in neighbors)
            moves[v] = (a.normalized() + b.normalized()) * (.17 * min(a.length, b.length))
        for v, delta in moves.items():
            v.co += delta
    return rim


def _strand(bm, slot, start, end, path, radius, taper):
    """Build a continuous tapered tube. Carry deformation weights from both lips."""
    previous = None
    axis = (path[-1] - path[0]).normalized()
    side = axis.orthogonal().normalized()
    for i, point in enumerate(path):
        t = i / (len(path) - 1)
        tangent = (path[min(i+1, len(path)-1)] - path[max(i-1, 0)]).normalized()
        up = tangent.cross(side).normalized()
        side = up.cross(tangent).normalized()
        ring = []
        for offset in (side, up, -side, -up):
            co = point + offset * (radius * (1 - taper*t))
            vert = bm.verts.new(co, start if t < .5 else end)
            deform = bm.verts.layers.deform.active
            if deform and start != end and 0 < t < 1:
                left, right = start[deform], end[deform]
                for key in set(left.keys()) | set(right.keys()):
                    vert[deform][key] = left.get(key, 0.)*(1-t) + right.get(key, 0.)*t
            ring.append(vert)
        if previous:
            for j in range(4):
                face = bm.faces.new((previous[j-1], previous[j], ring[j], ring[j-1]))
                face.material_index = slot
                face.smooth = True
        previous = ring


def _fray(bm, slot, rim, normal, x, y, span, bridges, length, rng, surface, roll, growth):
    points = list(dict.fromkeys(v for pair in rim for v in pair))
    points.sort(key=lambda v: (v.co.dot(x), v.co.dot(y)))
    # Random streams belong to courses, never to the changing edge count.
    phase = rng.random() * math.tau
    width = (points[-1].co - points[0].co).dot(x)
    if width <= 1e-8:
        return
    low, high = min(v.co.dot(y) for v in points), max(v.co.dot(y) for v in points)
    if high-low <= 1e-8:
        return
    # Intersect a course with the lip, interpolating position even as its
    # supporting edge changes. Use the closer vertex for armature weights.
    def lip(fraction, side):
        level = low + fraction*(high-low)
        hits = []
        for a, b in rim:
            u, v = a.co.dot(y), b.co.dot(y)
            if min(u, v) <= level < max(u, v):
                t = (level-u)/(v-u)
                p = a.co.lerp(b.co, t)
                hits.append((side*p.dot(x), p, a if t < .5 else b))
        if not hits:
            v = min(points, key=lambda p: abs(p.co.dot(y)-level))
            return v.co.copy(), v
        return max(hits, key=lambda item: item[0])[1:]

    for a, b in rim:
        u = ((a.co+b.co)*.5-points[0].co).dot(x)/width
        curl = .46 + .32*math.sin(13*u+phase) + .20*math.cos(27*u-phase)
        if roll <= .001 or curl < .16 or (a.co-b.co).length < span*.00022:
            continue
        radius = min(width*.018, span*.00063)*curl*roll
        mid = a.co.lerp(b.co, .5) + normal*radius*.75
        _strand(bm, slot, a, b, (a.co, mid, b.co), radius, .12)

    count = round(bridges*5)
    for i in range(count):
        level = (i+rng.uniform(.68, 1.32))/(count+1)
        start, a = lip(level, -1)
        end, b = lip(level + rng.uniform(-.064, .064), 1)
        distance = (start-end).length
        # Follow the intact leg surface. A chord between two lips would pass
        # through the backing, especially at the narrowest part of a calf.
        sag = distance*rng.uniform(.018, .155)*(1.25-.55*growth)
        curl = rng.uniform(-.042, .042)*distance
        radius = span*rng.uniform(.00016, .00036)
        if distance < 1e-8:
            continue
        path = [start]
        for j in range(1, 12):
            t = j/12
            arc = 4*t*(1-t)
            p = start.lerp(end, t) + y*(arc*(curl*math.sin(t*math.tau)-sag))
            hit, n, _, _ = surface.ray_cast(p + normal*distance*.5, -normal, distance)
            if hit is not None and n.dot(normal) > .3:
                p = hit + n*(span*.0014*arc)
            path.append(p)
        path.append(end)
        _strand(bm, slot, a, b, path, radius, .30)
    for i in range(18):
        t = (i//2 + rng.uniform(.12, .88))/9
        start, a = lip(t, 1 if i%2 else -1)
        direction = 1 if t > .5 else -1
        reach = min(width*.42, span*rng.uniform(.002, .009)*(1+length*1.45))
        delta = (y*direction + x*rng.uniform(-.60, .60) + normal*.18)*reach
        kink = x*rng.uniform(-.23, .23)*reach
        path = [start + delta*s + kink*math.sin(s*5.) + normal*(reach*.13*s*s)
                for s in (0., .18, .38, .56, .74, .89, 1.)]
        _strand(bm, slot, a, a, path, span*rng.uniform(.00012, .00029), .86)
        if i%5 == 0:
            fork = (path[2], path[3] - kink*.35, path[4] + x*reach*.17)
            _strand(bm, slot, a, a, fork, span*.00012, .84)


def _fiber_material(material):
    light = material.get('re_silk_preset', '') in {'WHITE_15D', 'WHITE_60D', 'MATTE_FLESH', 'PEARL_FLESH', 'OIL_FLESH'}
    name = 'RE · 断纱 V4 ' + ('浅' if light else '深')
    mat = bpy.data.materials.get(name)
    if not mat:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs['Base Color'].default_value = (.63, .49, .39, 1) if light else (.042, .023, .018, 1)
        bsdf.inputs['Roughness'].default_value = .47
        sheen = bsdf.inputs.get('Sheen Weight') or bsdf.inputs.get('Sheen')
        if sheen is not None:
            sheen.default_value = .18
    return mat


def apply(obj, *, strength, density, size, bridges, run_length, progress, seed, cuff=.8, roll=.65):
    if obj.type != 'MESH' or obj.mode != 'OBJECT' or obj.library or obj.data.library:
        return False
    if strength <= .001 or density <= .001:
        return clear(obj)
    base = base_mesh(obj) or obj.data
    signature = repr((VERSION, *(round(v, 5) for v in (strength, density, size, bridges,
                                                      run_length, progress, seed, cuff, roll))))
    if obj.get(SIGNATURE_KEY) == signature and obj.get(BASE_KEY):
        return False
    if progress <= START:
        _replace(obj, base)
        obj[BASE_KEY] = base
        obj[SIGNATURE_KEY] = signature
        return True
    if not base.vertices or base.shape_keys:
        return False
    seed = round(seed)*1009 + 73
    capacity = math.ceil(2 + 7*density)
    timing = (progress-START)/(1.-START)
    count = min(capacity, 1 + int(timing*(capacity-1)/.72))
    bm = bmesh.new()
    try:
        bm.from_mesh(base)
        bm.normal_update()
        surface = BVHTree.FromBMesh(bm) if round(bridges*5) else None
        anchors = list(_anchors(base, bm, seed, count, cuff, obj.matrix_world.col[2].xyz.length))
        cuts = []
        if size > .35 and anchors:
            locations = {tuple(v.co): span for v, span in anchors}
            # Only refine the immediate neighborhood. Subdivision invalidates
            # BMesh handles on some versions, so recover centers by position.
            patch = {v for origin, _ in anchors for face in origin.link_faces for v in face.verts}
            local = {edge for v in patch for face in v.link_faces for edge in face.edges}
            bmesh.ops.subdivide_edges(bm, edges=sorted(local, key=lambda e: e.index), cuts=4,
                                      use_grid_fill=True, smooth=0.)
            bm.normal_update()
            vertices = {tuple(v.co): v for v in bm.verts}
            anchors = [(vertices[pos], span) for pos, span in locations.items() if pos in vertices]
        for i, (origin, span) in enumerate(anchors):
            if not origin.is_valid:
                continue
            rng = random.Random(seed + i*571)
            # Later tears begin as pinholes instead of appearing at the size
            # of the first tear. Evaluate from absolute time for scrubbing.
            onset = .72*i/(capacity-1)
            growth = max(0., min(1., (timing-onset)/(1.-onset)))
            scale = (.095 + .905*growth**.76) * math.sqrt(strength)
            normal = origin.normal.copy()
            x = Vector((0, 0, 1)).cross(normal).normalized()
            y = normal.cross(x)
            x = (x + y*rng.uniform(-.24, .24)).normalized()
            y = normal.cross(x)
            rx = span * (.005 + .023*min(size, 1.5)) * scale * rng.uniform(.85, 1.18)
            ry = span * (.001 + .014*min(size, 1.5)) * scale * rng.uniform(.72, 1.18)
            rim = _cut(bm, origin, normal, x, y, rx, ry, rng.random()*math.tau)
            if rim:
                cuts.append((rim, normal, x, y, span*scale, rng, growth))
        if not cuts:
            _replace(obj, base)
            obj[BASE_KEY] = base
            obj[SIGNATURE_KEY] = signature
            return True
        slot = len(base.materials)
        for rim, normal, x, y, span, rng, growth in cuts:
            _fray(bm, slot, rim, normal, x, y, span, bridges, run_length, rng, surface, roll, growth)
        # Exclude loose yarns from the skin shrinkwrap just like the toe cap.
        # The armature continues to use weights interpolated from the rim.
        cap = obj.vertex_groups.get('RE_Mitten_Cap')
        deform = bm.verts.layers.deform.active
        if cap and deform:
            for vertex in {v for f in bm.faces if f.material_index == slot for v in f.verts}:
                vertex[deform][cap.index] = 1.
        work = base.copy()
        work.use_fake_user = False
        try:
            work.materials.append(_fiber_material(base.materials[0]))
            bm.to_mesh(work)
            work.update()
            work[FIBER_KEY] = len(cuts)
        except Exception:
            bpy.data.meshes.remove(work)
            raise
    finally:
        bm.free()
    obj[BASE_KEY] = base
    _replace(obj, work)
    obj[SIGNATURE_KEY] = signature
    return True


def sync_from_material(obj, depsgraph=None):
    material = obj.data.materials[0] if obj.data.materials else None
    if material and depsgraph:
        material = material.evaluated_get(depsgraph)
    if not material or not material.node_tree:
        return clear(obj)
    node = next((n for n in material.node_tree.nodes if n.type == 'GROUP' and m.TEAR_STRENGTH in n.inputs), None)
    if not node:
        return clear(obj)

    def value(name, default=0.):
        socket = node.inputs.get(name)
        return socket.default_value if socket else default

    return apply(obj, strength=value(m.TEAR_STRENGTH), density=value(m.TEAR_DENSITY),
                 size=value(m.TEAR_SIZE, .85), bridges=value(m.TEAR_BRIDGES, .5),
                 run_length=value(m.TEAR_RUN_LENGTH, .6), progress=value(m.TEAR_PROGRESS, 1.),
                 seed=value(m.TEAR_SEED), cuff=value(m.CUFF_TOP, .8), roll=value(m.TEAR_RIM_THICK, .65))

