"""Reversible, skin-weighted forefoot for cutouts that need a real interdigital surface."""

import json
from array import array
from statistics import median

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

FIT = "RE_Web_Fit"
CLOSED = "re_silk_closed_mesh"
LANDMARKS = "re_silk_webs"
ORIGINAL = "RE_Original_Index"
MASKS = ("RE_Wet_Mask", "RE_Tear_Mask")
_BASE = ".re_web_base_"
_CACHE = "re_silk_brush_v1_"
_BYTE_CACHE = "re_silk_brush_srgb_"
_FIT_RATIO = .0031

def _fit_ratio(obj):
    # Older shrinkwrap normals need additional clearance at MMD toe creases.
    if bpy.app.version < (4, 4, 0) and obj.get('re_silk_mmd_owner'):
        return .0069
    return _FIT_RATIO


class NoWeb(ValueError):
    pass


def _feet(bm):
    low = min(v.co.z for v in bm.verts)
    h = max(v.co.z for v in bm.verts) - low
    limit = low + .145 * h
    left = {v for v in bm.verts if v.co.z < limit}
    while left:
        part = [left.pop()]
        for v in part:
            for e in v.link_edges:
                w = e.other_vert(v)
                if w in left:
                    left.remove(w)
                    part.append(w)
        ankle = [v.co for v in part if v.co.z > limit - .04 * h]
        if not ankle or min(v.co.z for v in part) > low + .06 * h:
            continue
        origin = sum(ankle, Vector()) / len(ankle)
        away = [(v.co - origin).xy for v in part]
        reach = max(d.length for d in away)
        front = [d for d in away if d.length > .78 * reach]
        if not front:
            continue
        axis = sum(front, Vector((0, 0))) / len(front)
        if axis.length < reach * .45:
            continue
        forward = axis.normalized().to_3d()
        side = Vector((-forward.y, forward.x, 0))
        if origin.x * side.x > 0:
            side.negate()
        yield part, origin, forward, side


def _measure(points, triangles, origin, forward, side, shift):
    # Cast across the toes, counting entry/exit surfaces. The silhouette alone
    # cannot distinguish a short toe from a channel behind the tip.
    local = [Vector(((p-origin).dot(forward), (p-origin).dot(side), p.z)) for p in points]
    tip = max(p.x for p in local)
    front = [p for p in local if p.x > .64 * tip]
    inner = max(p.y for p in front)
    width = inner - min(p.y for p in front)
    if width <= 0:
        raise NoWeb("前掌宽度无效")
    tree = BVHTree.FromPolygons(local, triangles, all_triangles=True)
    direction = Vector((0, -1, 0))
    step = width * .012
    hits = []
    for i in range(58):
        a = tip * .51 + step * i
        if a >= tip * .96:
            break
        slab = [p.z for p in front if abs(p.x-a) < .065 * width]
        if len(slab) < 4:
            continue
        z0, z1 = min(slab), max(slab)
        gaps = []
        for f in (.34, .43, .52, .61, .70):
            z = z0 + f * (z1-z0)
            cursor = Vector((a, inner + width * .2, z))
            walls = []
            for _ in range(10):
                loc, normal, _, _ = tree.ray_cast(cursor, direction, width * 1.5)
                if loc is None:
                    break
                walls.append((loc.y, normal.y))
                cursor = loc + direction * (width * .0001)
            # Require the medial toe and two separate lesser toes. A single
            # visible valley could be the old gap next to the big toe.
            if len(walls) < 6:
                continue
            (start,_),(inner_wall,_),(second,_),(u,nu),(v,nv),(end,_) = walls[:6]
            center = (u + v)*.5
            if (.14 < (start-inner_wall)/width < .48
                    and .065 < (second-u)/width < .30
                    and .39 < (inner-center)/width < .61
                    and .0006 < (u-v)/width < .18 and v-end > width*.042
                    and nu*nv < -.015):
                gaps.append((center,z,u-v))
        if len(gaps) >= 2:
            hits.append((i, a, median(g[0] for g in gaps), median(g[1] for g in gaps)))
        if len(hits) >= 3:
            if hits[-1][0]-hits[-3][0] <= 3:
                break
            hits.pop(0)
    if len(hits) < 3:
        raise NoWeb("未找到第二趾与中趾之间的连续通道，保留原款式。请检查分趾素体")
    a = hits[0][1]
    m = median(g[2] for g in hits) + shift * width
    z = median(g[3] for g in hits)
    return a, m, z, width, tip


def _ring(edges):
    links = {}
    for e in edges:
        for v in e.verts:
            links.setdefault(v, []).append(e.other_vert(v))
    if len(links) < 6 or any(len(a) != 2 for a in links.values()):
        raise NoWeb("前掌截面不完整，无法安全拼接")
    seq = [next(iter(links))]
    while True:
        a, b = links[seq[-1]]
        nxt = b if len(seq) > 1 and a == seq[-2] else a
        if nxt == seq[0]:
            break
        seq.append(nxt)
    if len(seq) != len(links):
        raise NoWeb("前掌存在多重截面，请检查独立饰件")
    return seq


def _cut(bm, part, origin, axis, distance, keep_front):
    verts = set(part)
    faces = {f for v in verts for f in v.link_faces}
    edges = {e for f in faces for e in f.edges}
    geom = list({v for e in edges for v in e.verts}) + list(edges) + list(faces)
    result = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-7, plane_co=origin+axis*distance,
                                    plane_no=axis, clear_inner=keep_front, clear_outer=not keep_front)
    boundary = [e for e in result["geom_cut"] if isinstance(e, bmesh.types.BMEdge)
                and e.is_valid and e.is_boundary]
    return _ring(boundary)


def _stitch(bm, tail, toe, axis):
    # Use the two actual loops, allowing different sampling densities.
    def align(loop):
        center = sum((v.co for v in loop), Vector()) / len(loop)
        if (loop[0].co-center).cross(loop[1].co-center).dot(axis) < 0:
            loop.reverse()
    align(tail)
    align(toe)
    first = min(range(len(toe)), key=lambda i: (toe[i].co-tail[0].co).length_squared)
    toe = toe[first:] + toe[:first]
    i = j = 0
    faces = []
    while i < len(tail) or j < len(toe):
        a, b = tail[i % len(tail)], toe[j % len(toe)]
        c, d = tail[(i+1) % len(tail)], toe[(j+1) % len(toe)]
        if j == len(toe) or (i < len(tail) and (c.co-b.co).length < (a.co-d.co).length):
            faces.append(bm.faces.new((a,c,b)))
            i += 1
        else:
            faces.append(bm.faces.new((a,d,b)))
            j += 1
    return faces


SHOE = 'RE_Shoe_Strap'


def _shoe_opening(bm, part, origin, axis, side, shift):
    """Only a truncated, open high-heel upper can use this last. Never guess on a closed foot."""
    rim = {v for v in part if v.is_boundary}
    if len(rim)<12 or len(rim) < len(part)*.08:
        return
    floor = min(v.co.z for v in part)
    front = max(part,key=lambda v:(v.co-origin).dot(axis))
    reach = (front.co-origin).dot(axis)
    wide = [(v.co-origin).dot(side) for v in part]
    width = max(wide)-min(wide)
    if width <= 0 or not .6*width < reach < 1.95*width:
        return
    edge = max(rim,key=lambda v:(v.co-origin).dot(axis))
    if ((front.co-edge.co).dot(axis) > .045*width or edge.co.z < floor+.28*width
            or max(v.co.z for v in rim)-floor < 1.1*width):
        return
    # An interior longitudinal boundary on the underside is required too.
    if not any(v.co.z < floor+.09*width and (v.co-origin).dot(axis)<reach-.25*width for v in rim):
        return
    mid = (max(wide)+min(wide))*.5 + (-.045+shift)*width
    upper = [e for v in rim for e in v.link_edges if e.is_boundary and
             all(u in rim and (u.co-origin).dot(axis)>reach-.22*width for u in e.verts)]
    def lateral(v):
        return (v.co-origin).dot(side)-mid
    candidates = [e for e in upper if lateral(e.verts[0])*lateral(e.verts[1])<=0]
    if not candidates:
        return
    seam = max(candidates,key=lambda e:sum((v.co-origin).dot(axis) for v in e.verts))
    u,v=sorted(seam.verts,key=lateral)
    if abs(lateral(u)-lateral(v))<.045*width:
        return
    # Split the actual border and interpolate the deform groups at both ends.
    # Re-triangulate before refining so a concave ngon cannot bridge the mask.
    upper_face=seam.link_faces[0]
    mask = bm.verts.layers.float_vector.get(SHOE) or bm.verts.layers.float_vector.new(SHOE)
    original=bm.verts.layers.int[ORIGINAL]
    row=[u]
    for n in range(12,1,-1):
        segment=bm.edges.get((row[-1],v))
        _,q=bmesh.utils.edge_split(segment,row[-1],1/n)
        q[original]=-1
        row.append(q)
    row.append(v)
    if len(row)!=13:
        raise NoWeb("鞋内夹带边界不完整")
    center=(u.co+v.co)*.5
    c=(center-origin).dot(side)
    start=(center-origin).dot(axis)
    z0=floor+.072*width
    # Find a second transverse edge on the plantar cut. Without two real
    # anchors a ribbon would end in free space below the missing forefoot.
    def plantar(v):
        d=v.co-origin
        return (v.co.z < floor+width*.12 and
                reach-width*.76 < d.dot(axis) < reach-width*.25)

    candidates={e for v in rim if plantar(v) for e in v.link_edges if e.is_boundary
                and all(plantar(q) for q in e.verts)
                and abs((e.verts[1].co-e.verts[0].co).dot(side))>.11*width}
    if not candidates:
        raise NoWeb("鞋内前掌缺少可连接的足底边界，保留原款式")
    target=c
    sole=min(candidates,key=lambda e:abs(((e.verts[0].co+e.verts[1].co)*.5-origin).dot(side)-target))
    lower_face=sole.link_faces[0]
    a,b=sorted(sole.verts,key=lateral)
    span=(b.co-a.co).dot(side)
    half=min(.045*width/span,.4)
    mid=max(half+.025,min(1-half-.025,(target-(a.co-origin).dot(side))/span))
    _,last=bmesh.utils.edge_split(sole,a,mid+half)
    _,first=bmesh.utils.edge_split(bm.edges.get((a,last)),a,(mid-half)/(mid+half))
    bottom=[first]
    for n in range(12,1,-1):
        _,q=bmesh.utils.edge_split(bm.edges.get((bottom[-1],last)),bottom[-1],1/n)
        bottom.append(q)
    bottom.append(last)
    for j,q in enumerate(bottom):
        q[original]=-1
        dist=(abs(j-6)/6-.56)*.045*width
        q[mask]=(1.,dist,dist)
    # Tessellate the skin side of both seams explicitly. The signed distance
    # needs samples inside a narrow strip, including on coarse shoe meshes.
    bmesh.ops.triangulate(bm,faces=[upper_face,lower_face])
    def vertex(pos,near,d1,d2):
        q=bm.verts.new(pos,near)
        deform=bm.verts.layers.deform.active
        if deform is not None:
            for idx,weight in near[deform].items():
                q[deform][idx]=weight
        q[original]=-1
        q[mask]=(1.,d1*width,d2*width)
        return q
    faces=[]
    def join(prev,cur):
        for a,b,d,e in zip(prev,prev[1:],cur,cur[1:]):
            faces.append(bm.faces.new((a,b,e,d)))
    for j,q in enumerate(row):
        sdf=(abs(j-6)/6-.55)*.10*width
        q[mask]=(1.,sdf,sdf)
    anchors=list(row)
    # Follow one continuous strip from the dorsal edge to the plantar
    # edge, going around the virtual forefoot. Never leave a free end.
    for k in range(1,49):
        t=k/48
        cur=[]
        for j,near in enumerate(anchors):
            h=(j-6)/6
            end=bottom[j].co
            x=reach+width*.36
            ctrl=origin+axis*x+side*(c+width*.037*h)
            ctrl.z=z0+width*.19
            low=ctrl-axis*(width*.078)
            low.z=floor-width*.052
            pt=(near.co*(1-t)**3+ctrl*(3*t*(1-t)**2)+low*(3*t*t*(1-t))+end*t**3)
            d=(abs(h)-.62)*.045
            cur.append(bottom[j] if k==48 else vertex(pt,near,d,d))
        join(row,cur)
        row=cur
    for face in faces:
        face.smooth=True
        for layer in bm.loops.layers.uv.values():
            for loop in face.loops:
                q=loop.vert.co-center
                loop[layer].uv=(q.dot(side)+q.z*.4,q.dot(axis))
    bmesh.ops.recalc_face_normals(bm,faces=faces)
    return [*origin,*axis,*side,start,c,z0,width,reach+.40*width]


def _graft(bm, part, origin, axis, side, obj, source, coords, shift):
    reach = max((v.co-origin).dot(axis) for v in part)
    floor = min(v.co.z for v in part)
    indices = {i for i,p in enumerate(coords) if (p-origin).dot(axis) > reach*.19
               and abs((p-origin).dot(side)) < reach*.52 and floor-reach*.2 < p.z < floor+reach*.84}
    triangles = [tuple(t.vertices) for t in source.data.loop_triangles if all(i in indices for i in t.vertices)]
    if not triangles:
        raise NoWeb("找不到与袜体匹配的脚趾素体")
    ids = sorted({i for tri in triangles for i in tri})
    mapping = {i:k for k,i in enumerate(ids)}
    try:
        a, m, z, w, tip = _measure([coords[i] for i in ids],
                                    [tuple(mapping[i] for i in tri) for tri in triangles],
                                    origin, axis, side, shift)
    except NoWeb:
        frame = _shoe_opening(bm, part, origin, axis, side, shift)
        if frame:
            return frame
        raise
    if abs(tip-reach) > .17*reach:
        raise NoWeb("袜尖与素体位置不匹配")
    deform = bm.verts.layers.deform.verify()
    original = bm.verts.layers.int[ORIGINAL]
    names = {g.name:g.index for g in obj.vertex_groups}
    groups = {g.index:names[g.name] for g in source.vertex_groups if g.name in names}
    nearest = KDTree(len(part))
    for i,v in enumerate(part):
        nearest.insert(v.co,i)
    nearest.balance()
    # If the source toes are already present on the copied mesh, keep the
    # weighted instep intact. Cutting and stitching it again can fold a thin
    # triangle over the seam after the armature deforms.
    distal = [i for i in ids if (coords[i]-origin).dot(axis) > a-.5*w]
    if distal and all(nearest.find(coords[i])[2] < w*.014 for i in distal):
        return [*origin,*axis,*side,a,m,z,w,tip]
    patch = {}
    for i in ids:
        near = part[nearest.find(coords[i])[1]]
        v = bm.verts.new(coords[i], near)
        v[original] = -1
        weights = v[deform]
        matched = [g for g in source.data.vertices[i].groups if g.group in groups]
        if matched:
            weights.clear()
            for g in matched:
                weights[groups[g.group]] = g.weight
        for name in ("RE_Mitten_Cap","RE_CorrectiveSmooth"):
            if name in names and names[name] in weights:
                del weights[names[name]]
        patch[i] = v
    for poly in source.data.polygons:
        if all(i in patch for i in poly.vertices):
            bm.faces.new([patch[i] for i in poly.vertices])
    eps = w * .00005
    bmesh.ops.remove_doubles(bm, verts=list(patch.values()), dist=eps)
    # Strip only the isolated source patch. Never bisect the other foot or torso.
    fore = [v for v in patch.values() if v.is_valid]
    split = a - .39*w
    toe = _cut(bm,fore,origin,axis,split,True)
    tail = _cut(bm,part,origin,axis,split-.09*w,False)
    bridge = _stitch(bm,tail,toe,axis)
    new_faces = set(bridge)
    pending = list(toe)
    seen = set(tail) | set(toe)
    for v in pending:
        new_faces.update(v.link_faces)
        for e in v.link_edges:
            u = e.other_vert(v)
            if u not in seen:
                pending.append(u)
                seen.add(u)
    if not all(e.is_manifold for f in bridge for e in f.edges):
        raise NoWeb("前掌拼接边界未封合")
    for f in new_faces:
        f.smooth = True
        for layer in bm.loops.layers.uv.values():
            for l in f.loops:
                p = l.vert.co-origin
                l[layer].uv = (p.dot(side), p.dot(axis))
    return [*origin,*axis,*side,a,m,z,w,tip]


def _refine(bm, frames):
    local_edges = set()
    for frame in frames:
        origin, axis, side = (Vector(frame[i:i+3]) for i in (0,3,6))
        w = frame[12]
        floor = frame[11] - w*.19
        # Increase sampling before evaluating a narrow band on a coarse sole.
        # Only the temporary variant is refined. Keep the original vertex map intact.
        local_edges.update(e for e in bm.edges if e.calc_length() > w*.042 and
                       all(v.co.z < floor + 1.3*w and abs((v.co-origin).dot(side)) < w*.70
                           and (v.co-origin).dot(axis) > -.7*w for v in e.verts))
    if local_edges:
        result = bmesh.ops.subdivide_edges(bm, edges=list(local_edges), cuts=2, use_grid_fill=True)
        for elem in result["geom_inner"] + result["geom_split"]:
            if isinstance(elem, bmesh.types.BMVert) and elem.is_valid:
                elem[bm.verts.layers.int[ORIGINAL]] = -1


def _refine_shoe(bm, frames, mask):
    # Fill both sides of a shoe opening with smoothly sampled SDFs. Keep
    # control of the attachment rows rather than blending an unmarked
    # vertex's zero mask into the true metric distances.
    original = bm.verts.layers.int[ORIGINAL]
    for frame in frames:
        origin, axis, side = (Vector(frame[i:i+3]) for i in (0,3,6))
        start, center, z0, width, _ = frame[9:]
        def local(v):
            rel = v.co-origin
            return (rel.dot(axis)-start)/width, (rel.dot(side)-center)/width, (v.co.z-z0)/width
        patch = {v for v in bm.verts if abs(local(v)[1]) < .83 and
                 local(v)[0] > -1.48 and local(v)[2] < 1.64}
        anchored = {v for v in patch if abs(v[mask].x-1.)<1e-5}
        seam = [v for v in patch & anchored if any(e.other_vert(v) not in anchored for e in v.link_edges)]
        if not seam:
            raise NoWeb("夹带接缝不完整")
        bottom = min(seam,key=lambda v:v.co.z)
        bx, by, bz = local(bottom)
        lower = [v for v in seam if abs(local(v)[2]-bz) < .06]
        by = sum(local(v)[1] for v in lower)/len(lower)
        edges = [e for e in bm.edges if all(v in patch for v in e.verts)
                 and not all(v in anchored for v in e.verts) and e.calc_length() > width*.026]
        result = bmesh.ops.subdivide_edges(bm, edges=edges, cuts=5, use_grid_fill=True)
        # Edge subdivision invalidates cached BMesh element wrappers.
        for elem in result["geom_inner"] + result["geom_split"]:
            if isinstance(elem,bmesh.types.BMVert) and elem.is_valid:
                elem[original]=-1
        for v in bm.verts:
            x,y,z = local(v)
            if x < -1.4 or z > 1.54 or abs(y) >= .83 or abs(v[mask].x-1.)<1e-5:
                continue
            # Dorsal strap broadens into the ankle panel. The plantar
            # attachment blends back to the heel cup below the instep.
            plantar = min(1., max(0.,(.32-z)/.21))
            lateral = y - by*plantar
            half = (.052+.265*max(0.,-x)**1.45)*(1-plantar) + (.037+.13*max(0.,bx-x))*plantar
            # Turn continuously into the ankle before the high-heel
            # opening. A hard height cutoff leaves a sawtooth at the join.
            half += .58 * max(0., z-.49)**1.35
            d = width*min(abs(lateral)-half, x+1.1+.45*y*y, .99-z+.18*y*y)
            v[mask]=(2.,d,d)


def _limit_fold_displacement(obj):
    # The bundled GN drive adds up to 1.6 mm of compression relief on top
    # of the garment gap. At the web this exceeds the clearance of both toes.
    from . import get_drive_modifier
    drive = get_drive_modifier(obj)
    if not drive:
        return
    tree = drive.node_group
    if tree.nodes.get("RE_Web_Folds"):
        return
    add = tree.nodes.get("Math.005")
    if not add or add.type != 'MATH' or add.operation != 'ADD':
        return
    target = next((s for s in add.inputs if s.links and s.links[0].from_node.name == "Math.004"), None)
    if not target:
        return
    relief = target.links[0].from_socket
    fit = tree.nodes.new("GeometryNodeInputNamedAttribute")
    fit.data_type = 'FLOAT'
    fit.inputs["Name"].default_value = FIT
    sub = tree.nodes.new("ShaderNodeMath")
    sub.operation = 'SUBTRACT'
    sub.inputs[0].default_value = 1.0
    mul = tree.nodes.new("ShaderNodeMath")
    mul.operation = 'MULTIPLY'
    for i,node in enumerate((fit,sub,mul)):
        node.location = add.location + Vector((-600+180*i, -420))
    tree.links.new(next(s for s in fit.outputs if s.type=='VALUE'),sub.inputs[1])
    tree.links.new(sub.outputs[0],mul.inputs[0])
    tree.links.new(relief,mul.inputs[1])
    tree.links.new(mul.outputs[0],target)
    mul.name = "RE_Web_Folds"


def upgrade_fit(obj):
    """Only adjust the old factory offset, leaving user-tuned offsets alone."""
    mod = obj.modifiers.get(FIT)
    frames = obj.data.get(LANDMARKS)
    if mod and mod.type == 'SHRINKWRAP' and frames:
        width = min(list(frames)[12::14])
        if abs(mod.offset - width * .0035) < 1e-8:
            mod.offset = width * _fit_ratio(obj)


def clear_brush(obj, name):
    _clear_delta(obj, name)
    # A cleared layer must not reappear as a set of black overrides when
    # switching back to a newly painted closed shell.
    base = obj.data.attributes.get(_BASE + name)
    if base is not None:
        from .mask_paint import _reset_colors
        _reset_colors(base)


def _clear_delta(obj, name):
    for key in (_CACHE + name, _BYTE_CACHE + name):
        if key in obj:
            del obj[key]


def _color_field(layer):
    # BYTE_COLOR is already encoded. A trip through the file's scene-linear
    # working space can change individual bytes, even for an unedited mask.
    if layer.data_type == 'BYTE_COLOR' and len(layer.data) and hasattr(layer.data[0], 'color_srgb'):
        return 'color_srgb'
    return 'color'


def _transient(mesh):
    # Never rely on generated vertex indices: BMesh subdivision order may vary.
    return [(i, tuple(round(float(x), 7) for x in mesh.vertices[i].co))
            for i, ix in enumerate(mesh.attributes[ORIGINAL].data) if ix.value < 0]


def _replay_brush(obj, mesh):
    from .mask_paint import ensure_mask_attribute
    points = None
    for name in MASKS:
        src = mesh.attributes.get(name)
        encoded = obj.get(_BYTE_CACHE + name)
        raw = encoded or obj.get(_CACHE + name)
        if src is None and not raw:
            continue
        if src is None:
            src = ensure_mask_attribute(mesh, name)
        # Snapshot inherited colours; only edits should override future closed-shell paint.
        colors = array('f', [0.0]) * (4 * len(src.data))
        field = _color_field(src)
        src.data.foreach_get(field, colors)
        base = mesh.attributes.new(_BASE + name, src.data_type, 'POINT')
        base.data.foreach_set(field, colors)
        if raw:
            delta = {tuple(xyz): rgba for xyz, rgba in json.loads(raw)}
            points = points if points is not None else _transient(mesh)
            layer = mesh.attributes[name]
            for i, xyz in points:
                if xyz in delta:
                    # Existing v1 deltas contain scene-linear values.
                    setattr(layer.data[i], 'color_srgb' if encoded else 'color', delta[xyz])


def _stash_brush(obj, mesh):
    points = None
    for name in MASKS:
        layer = mesh.attributes.get(name)
        if layer is None:
            continue
        base = mesh.attributes.get(_BASE + name)
        points = points if points is not None else _transient(mesh)
        field = _color_field(layer)
        delta = []
        for i, xyz in points:
            old = tuple(getattr(base.data[i], field)) if base else (0., 0., 0., 1.)
            color = tuple(getattr(layer.data[i], field))
            if color != old:
                delta.append((xyz, color))
        _clear_delta(obj, name)
        if delta:
            prefix = _BYTE_CACHE if field == 'color_srgb' else _CACHE
            obj[prefix + name] = json.dumps(delta, separators=(',', ':'))


def open_mesh(obj, source, shifts, *, probe=False):
    closed = obj.get(CLOSED) if probe else None
    original = closed or obj.data
    if not probe and obj.get(CLOSED) and (
            obj.data.get("re_silk_web_pair") != 23 or
            (obj.data.attributes.get(SHOE) and tuple(obj.data.get("re_silk_shifts", ())) != shifts)):
        # Validate before replacing geometry stored by a previous build.
        open_mesh(obj, source, shifts, probe=True)
        restore(obj)
        original = obj.data
    if not probe and obj.get(CLOSED):
        prev = obj.data.get("re_silk_shifts", (0, 0))
        frames = list(obj.data[LANDMARKS])
        for i in range(0,len(frames),14):
            side = int(frames[i] < 0)
            frames[i+10] += (shifts[side]-prev[side])*frames[i+12]
        if tuple(prev) != shifts:
            obj.data[LANDMARKS] = frames
            obj.data["re_silk_shifts"] = list(shifts)
            obj.data["re_silk_toe_coord_version"] = -1
        return
    if obj.mode != 'OBJECT' or original.shape_keys:
        raise NoWeb("请在物体模式使用已生成的独立袜体")
    if original.attributes.get(SHOE) or (not closed and obj.vertex_groups.get(SHOE)):
        raise NoWeb("检测到同名鞋内夹带数据，请先检查袜体副本")
    if not closed and (obj.modifiers.get(FIT) or obj.vertex_groups.get(FIT) or original.attributes.get(ORIGINAL)):
        raise NoWeb("检测到同名的夹趾数据，请先检查袜体副本")
    if not source or source == obj or source.type != 'MESH':
        raise NoWeb("找不到分趾素体，请先关联源模型")
    transform = obj.matrix_world.inverted_safe() @ source.matrix_world
    coords = [transform @ v.co for v in source.data.vertices]
    bm = bmesh.new()
    try:
        bm.from_mesh(original)
        bm.verts.layers.deform.verify()
        layer = bm.verts.layers.int.new(ORIGINAL)
        bm.verts.layers.float_vector.new(SHOE)
        for v in bm.verts:
            v[layer] = v.index
        frames = []
        shoe_mask = bm.verts.layers.float_vector[SHOE]
        for part, origin, axis, side in list(_feet(bm)):
            frames.append(_graft(bm,part,origin,axis,side,obj,source,coords,shifts[origin.x < 0]))
        if not frames:
            raise NoWeb("没有可识别的前掌，保留原款式")
        if probe:
            return
        shoe = any(v[shoe_mask].x > .5 for v in bm.verts)
        if not shoe:
            bm.verts.layers.float_vector.remove(shoe_mask)
            _refine(bm, frames)
        else:
            _refine_shoe(bm, frames, shoe_mask)
        bm.normal_update()
        alt = obj.data.copy()
        bm.to_mesh(alt)
        alt.update()
        _replay_brush(obj, alt)
        alt["re_silk_shifts"] = list(shifts)
        alt["re_silk_web_pair"] = 23
        alt[LANDMARKS] = [x for frame in frames for x in frame]
        alt["re_silk_toe_coord_version"] = -1
        obj[CLOSED] = obj.data
        obj.data = alt
        if len(alt.vertices) >= 35000:
            saved_sub = {}
            for md in obj.modifiers:
                if md.type == 'SUBSURF' and (md.levels > 1 or md.render_levels > 1):
                    saved_sub[md.name] = [int(md.levels), int(md.render_levels)]
                    md.levels = min(md.levels, 1)
                    md.render_levels = min(md.render_levels, 1)
            if saved_sub:
                alt['re_silk_subsurf_prev'] = json.dumps(saved_sub)
        # Final clearance is evaluated after the strain / displacement stack.
        if shoe:
            from . import POSE_REFIT_MOD
            refit=obj.modifiers.get(POSE_REFIT_MOD)
            if refit:
                alt['re_silk_refit_prev'] = refit.vertex_group
                alt['re_silk_refit_invert'] = int(refit.invert_vertex_group)
                mask=obj.vertex_groups.new(name=SHOE)
                mask.add([j for j,v in enumerate(alt.attributes[SHOE].data) if .5<v.vector.x<1.5],1.,'REPLACE')
                refit.vertex_group=mask.name
                refit.invert_vertex_group=True
            return
        group = obj.vertex_groups.new(name=FIT)
        weight_bins = {}
        for v in alt.vertices:
            f = min(frames, key=lambda f: abs(f[0]-v.co.x))
            weight = min(1., max(0., (f[11]+2.2*f[12]-v.co.z)/(.6*f[12])))
            if weight > 0:
                weight_bins.setdefault(round(weight,2), []).append(v.index)
        for weight,indices in weight_bins.items():
            group.add(indices,weight,'REPLACE')
        _limit_fold_displacement(obj)
        mod = obj.modifiers.new(FIT, 'SHRINKWRAP')
        mod.target = source
        mod.vertex_group = group.name
        mod.wrap_method = 'NEAREST_SURFACEPOINT'
        mod.wrap_mode = 'ABOVE_SURFACE'
        # Keep the fitted cloth on its own wall when the toes flex inward.
        mod.offset = min(f[12] for f in frames) * _fit_ratio(obj)
    finally:
        bm.free()


def fit_web(points, edges, frames, thong):
    """Shape both faces of the strap around a measured, skin-weighted toe web."""
    from .foot_cutout import _smoothstep, _smin
    for j in range(0, len(frames), 14):
        f = frames[j:j+14]
        origin, axis, side = Vector(f[:3]), Vector(f[3:6]), Vector(f[6:9])
        base, center, z, width, tip = f[9:]
        region = {}
        for i,p in enumerate(points):
            d = p - origin
            x, y = (d.dot(axis)-base)/width, (d.dot(side)-center)/width
            if x > -2.7 and abs(y) < .9 and abs(p.z-z) < width * 2.0:
                region[i] = (x,y,(p.z-z)/width)
        # Estimate the plantar slope from the model, including high-heel rest poses.
        bins = {}
        for x,y,h in region.values():
            k = round(x*12)
            bins[k] = min(h,bins.get(k,h))
        for i,(x,y,h) in region.items():
            above = h - bins[round(x*12)]
            back = _smoothstep(-1.95, -1.34, x)
            plantar = 1.0 - _smoothstep(.11,.42,above)
            mix = max(_smoothstep(-1.24,-.55,x), plantar * back)
            if mix == 0:
                continue
            t = max(0.0, -x)
            # Let the upper panel broaden towards the instep. The sole follows
            # a much narrower path and flares only as it reaches the heel.
            dorsal = _smoothstep(.18, .39, above)
            half = .031 + (.017 + .25*dorsal) * (t**1.24)
            half += .038 * _smoothstep(1.12, 1.74, t)
            lateral = y + (center/width)*min(1.0,t*.67)
            throat = 1.0 - _smoothstep(.10,.22,abs(h+.06))
            strap = max(abs(lateral)-half-.007*throat, x-.043-.031*throat)
            if x < -.8:
                cup = x+1.58 + .85*lateral*lateral
                strap = _smin(strap, cup, .24)
            thong[i] = thong[i]*(1-mix) + width*strap*mix


def restore(obj):
    original = obj.get(CLOSED)
    if not original:
        return
    alt = obj.data
    if obj.mode != "OBJECT" or not alt.get(LANDMARKS) or not alt.attributes.get(ORIGINAL):
        raise NoWeb("请回到物体模式并检查夹趾网格")
    if original.users > 1:
        original = original.copy()
    _stash_brush(obj, alt)
    indices = alt.attributes[ORIGINAL].data
    for name in MASKS:
        src = alt.attributes.get(name)
        if src is None:
            continue
        dst = original.attributes.get(name) or original.attributes.new(name, src.data_type, 'POINT')
        field = _color_field(src) if src.data_type == dst.data_type else 'color'
        for i, index in enumerate(indices):
            if (0 <= index.value < len(dst.data) and
                    (original.vertices[index.value].co-alt.vertices[i].co).length_squared < 1e-14):
                setattr(dst.data[index.value], field, getattr(src.data[i], field))
    mat = obj.active_material
    if obj.modifiers.get(FIT):
        obj.modifiers.remove(obj.modifiers[FIT])
    if 're_silk_refit_prev' in alt:
        from . import POSE_REFIT_MOD
        refit=obj.modifiers.get(POSE_REFIT_MOD)
        if refit and refit.vertex_group==SHOE:
            refit.vertex_group=alt['re_silk_refit_prev']
            refit.invert_vertex_group=bool(alt['re_silk_refit_invert'])
    if 're_silk_subsurf_prev' in alt:
        try:
            saved_sub = json.loads(str(alt['re_silk_subsurf_prev']))
        except Exception:
            saved_sub = {}
        for mname, lvls in saved_sub.items():
            md = obj.modifiers.get(mname)
            if md and md.type == 'SUBSURF' and len(lvls) == 2:
                md.levels, md.render_levels = int(lvls[0]), int(lvls[1])
    obj.data = original
    del obj[CLOSED]
    if mat and obj.active_material != mat:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    if not alt.users and not alt.use_fake_user:
        bpy.data.meshes.remove(alt)


