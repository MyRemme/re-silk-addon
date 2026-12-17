"""Correct residual ankle and shoe-seam crossings on a driven, editable shell."""
from collections import defaultdict

from mathutils import Vector
from mathutils.bvhtree import BVHTree


def fit_copied_feet(context, obj, source):
    from . import POSE_REFIT_MOD, _mesh_surface
    mesh = obj.data
    if not mesh.vertices or source == obj or mesh.shape_keys:
        return
    fit = obj.modifiers.get(POSE_REFIT_MOD)
    if not fit or fit.vertex_group or not fit.show_viewport:
        return
    ctx = context.evaluated_depsgraph_get()
    ref = source.evaluated_get(ctx)
    transform = obj.matrix_world.inverted_safe() @ ref.matrix_world
    p, t, _ = _mesh_surface(ref.data, transform)
    if not t:
        return
    bottom = min(v.co.z for v in mesh.vertices)
    limit = bottom + min(.26, .26 * (max(v.co.z for v in mesh.vertices)-bottom))
    region = {v.index for v in mesh.vertices if v.co.z <= limit}
    faces = [face for face in t if min(p[i].z for i in face) < limit]
    if not faces:
        return
    skin = BVHTree.FromPolygons(p, faces, all_triangles=True)
    tag = mesh.attributes.new('RE_Fit_Source_Index','INT','POINT')
    name = tag.name
    tag.data.foreach_set('value', list(range(1,len(mesh.vertices)+1)))
    group = None
    original = {}
    committed = False
    try:
        neighbors = defaultdict(set)
        for e in mesh.edges:
            a,b = e.vertices
            if a in region and b in region:
                neighbors[a].add(b)
                neighbors[b].add(a)
        for step in range(17):
            mesh.update()
            ctx.update()
            live = obj.evaluated_get(ctx)
            data = live.data
            ids = data.attributes.get(name)
            if not ids or ids.domain!='POINT':
                return
            remap = [item.value - 1 for item in ids.data]
            if len(set(remap))!=len(remap) or min(remap,default=-1)<0 or max(remap)>=len(mesh.vertices):
                return
            q = [v.co.copy() for v in data.vertices]
            data.calc_loop_triangles()
            tri = [tuple(f.vertices) for f in data.loop_triangles if all(remap[j] in region for j in f.vertices)]
            if not tri:
                return
            contacts = skin.overlap(BVHTree.FromPolygons(q,tri,all_triangles=True))
            if not contacts:
                committed = True
                break
            if step==16:
                break
            if group is None:
                group = obj.vertex_groups.new(name='RE_Seam_Clearance')
                fit.vertex_group = group.name
                fit.invert_vertex_group = True
            normals = defaultdict(Vector)
            for a,b in contacts:
                u,v,w = (q[j] for j in tri[b])
                n = (v-u).cross(w-u).normalized()
                u,v,w = (p[j] for j in faces[a])
                sn = (v-u).cross(w-u).normalized()
                delta = n if sn.dot(n)<-.3 else n.lerp(sn,.3).normalized()
                for j in tri[b]:
                    normals[remap[j]] += delta
            shifts = {j:n.normalized()*.00018 for j,n in normals.items()}
            for j in {k for r in normals for k in neighbors[r]} - normals.keys():
                near = neighbors[j] & normals.keys()
                shifts[j] = sum((shifts[k] for k in near), Vector()) * (.19/len(near))
            group.add(list(shifts),1.,'REPLACE')
            for j,delta in shifts.items():
                v = mesh.vertices[j]
                original.setdefault(j,v.co.copy())
                v.co += delta
                if (v.co-original[j]).length > .001:
                    return
    finally:
        if group and not committed:
            for j,co in original.items():
                mesh.vertices[j].co = co
            fit.vertex_group = ''
            fit.invert_vertex_group = False
            obj.vertex_groups.remove(group)
            print('RE: foot correction rolled back, inspect shoe boundaries')
        elif group:
            print('RE: resolved foot contacts',len(original),'vertices',step,'steps')
        mesh.attributes.remove(mesh.attributes[name])
        mesh.update()
