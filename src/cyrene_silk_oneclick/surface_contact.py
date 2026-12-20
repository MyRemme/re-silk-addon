"""Evaluated surface contacts. Work on independent posed copies, never on rig controls."""
from collections import Counter
import numpy as np

try:
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
except ImportError:  # Allow pure-Python unit tests outside Blender.
    Vector = None
    BVHTree = None

CONTACT_INNER_RATIO = 0.12
CONTACT_OUTER_RATIO = 0.72
CONTACT_STEP_RATIO = 0.0018
CONTACT_MARGIN_RATIO = 0.0115
CONTACT_MAX_STEPS = 40


def field_radii(scale):
    """Return scale-proportional (inner, outer) smoothstep radii matching crossing()."""
    s = max(float(scale), 1e-4)
    return CONTACT_INNER_RATIO * s, CONTACT_OUTER_RATIO * s


def crossing_weights(distances, scale):
    """Smoothstep falloff weight in [0, 1] matching RE_Contact_Field MapRange."""
    inner, outer = field_radii(scale)
    u = np.clip((np.asarray(distances, dtype=np.float64) - inner) / max(outer - inner, 1e-6), 0.0, 1.0)
    return 1.0 - u * u * (3.0 - 2.0 * u)


def tree(p, t):
    if not len(t) or not len(p):
        return BVHTree.FromPolygons([], [], all_triangles=True)
    return BVHTree.FromPolygons(p.tolist(), t.tolist(), all_triangles=True)

def visible(d):
    # Explicitly clip the same 0.2mm transition as the shader.
    p,t,pipe,s=d['s'],d['st'],d['pipe'],d['sdf']
    cloth=t[~pipe[t].any(1)]
    use=s<.00020
    keep=cloth[use[cloth].all(1)]
    cross=cloth[use[cloth].any(1)&~use[cloth].all(1)]
    extra=[];edges=[];boundary=[]
    for face in cross:
        poly=[]
        for j,k in zip(face,face[[1,2,0]]):
            if use[j]:poly.append(j)
            if use[j]!=use[k]:
                poly.append(len(p)+len(extra))
                extra.append(p[j]+(p[k]-p[j])*((.00020-s[j])/(s[k]-s[j])))
                edges.append([j,k])
        for j in range(2,len(poly)):boundary.append([poly[0],poly[j-1],poly[j]])
    if extra:
        p=np.vstack((p,extra))
        keep=np.vstack((keep,boundary))
    return p,keep,t[pipe[t].all(1)],edges

def _project_cut_corrections(points, sdf, edges, delta):
    """Transfer motion of interpolated cut samples to their actual mesh edges."""
    indices = np.asarray(edges, dtype=np.int32)
    a, b = sdf[indices].T
    fraction = (.00020-a)/(b-a)
    weights = np.stack((1-fraction, fraction), axis=1)
    # Least-norm displacement of the two end points for one cut sample.
    # Average competing constraints on shared vertices instead of summing them.
    active = np.linalg.norm(delta, axis=1) > 1e-8
    ids, weights = indices[active], weights[active]
    if not len(ids):
        return
    steps = delta[active] / (weights**2).sum(axis=1, keepdims=True)
    unique, inverse, count = np.unique(ids.ravel(), return_inverse=True, return_counts=True)
    change = np.zeros((len(unique), 3), dtype=points.dtype)
    np.add.at(change, inverse, (steps[:, None, :]*weights[:, :, None]).reshape(-1, 3))
    points[unique] += change / count[:, None]


def classify(d):
    t=d['wt']
    if not len(t):
        empty=np.zeros((0,3),dtype=np.int32)
        return empty,empty
    nail=np.array(['nail' in str(s).lower() or '趾甲' in str(s) for s in d['wnames']])[d['wm']]
    return t[nail],t[~nail]

def crossing(d,stats):
    # Test opposite legs using their rest identities even when crossing the midline.
    p,t,r=d['b'],d['bt'],d['br']
    scale=max(float(np.ptp(r[:,2])),1e-4)
    ids=r[t,0].mean(1)>0
    low=r[t,2].min(1)<r[:,2].min()+.32*scale
    best_offset=0.0
    for sign in (1,-1):
        a=ids if sign==1 else ~ids
        foot=t[a&low]
        other=t[~a]
        if not len(foot) or not len(other):continue
        seed=p[np.unique(foot)]
        other=other[((p[other].max(1)>seed.min(0)-.036)&(p[other].min(1)<seed.max(0)+.036)).all(1)]
        if not len(other):continue
        hits=tree(p,foot).overlap(tree(p,other))
        if not hits:continue
        q=p[foot[[j for j,k in hits]]].mean(1)
        center=q.mean(0)
        stats['leg_pairs']+=len(hits)
        # Contact normal from the supporting leg toward the elevated knee.
        knee_mask=(r[:,0]*sign>0)&(np.abs(r[:,2]-r[:,2].min()-scale*.61)<.035*scale)
        knee=p[knee_mask].mean(0) if knee_mask.any() else center+np.array([0.,-1.,0.],dtype='f')
        direction=knee-center
        direction[2]=0
        direction[0]*=.18
        direction/=max(.00001,np.linalg.norm(direction))

        orig=d['b'].copy()
        # Broad, scale-proportional smoothstep falloff avoids local above-knee dents.
        v=orig-center
        side=np.where(d['br'][:,0]*sign>0,1.,-1.)
        weight=crossing_weights(np.linalg.norm(v,axis=1),scale)
        field=(direction[None,:]*(weight*side)[:,None]).astype('f')
        offset=0.0
        for step in range(1,CONTACT_MAX_STEPS+1):
            offset=step*CONTACT_STEP_RATIO*scale
            d['b'][:]=orig+offset*field
            other_t=tree(p,other)
            if not tree(p,foot).overlap(other_t):
                offset+=CONTACT_MARGIN_RATIO*scale
                d['b'][:]=orig+offset*field
                break
        if offset>best_offset:
            best_offset=offset
            stats['center']=center.tolist()
            stats['delta']=(direction*sign*offset).tolist()
        stats['response_mm']=max(stats['response_mm'],round(float(offset*1000),3))

FIELD='RE_Contact_Field'
def add_field(obj,source):
    """Put contact response before nearest-surface searches, after skeletal deformation."""
    import bpy
    from . import POSE_REFIT_MOD
    if obj.modifiers.get(FIELD):return
    zs=[v.co.z for v in source.data.vertices]
    body_scale=max((max(zs)-min(zs)) if zs else 1.0,1e-4)
    inner_r,outer_r=field_radii(body_scale)
    g=obj.vertex_groups.new(name=FIELD)
    mx=source.matrix_world.inverted_safe()@obj.matrix_world
    g.add([v.index for v in obj.data.vertices if (mx@v.co).x>0],1.,'REPLACE')
    ng=bpy.data.node_groups.new(FIELD,'GeometryNodeTree')
    ng['re_mmd_fit']=1
    ng['re_contact_scale']=float(body_scale)
    for side in ('INPUT','OUTPUT'):
        if bpy.app.version<(4,0,0):
            (ng.inputs if side=='INPUT' else ng.outputs).new('NodeSocketGeometry','Geometry')
        else:ng.interface.new_socket(name='Geometry',in_out=side,socket_type='NodeSocketGeometry')
    def node(kind,x,y):
        n=ng.nodes.new(kind);n.location=(x,y);return n
    link=ng.links.new
    pt=node('GeometryNodeInputPosition',-980,0)
    dist=node('ShaderNodeVectorMath',-780,0)
    dist.name='Center';dist.operation='DISTANCE'
    link(pt.outputs[0],dist.inputs[0])
    scale=node('ShaderNodeMapRange',-540,0)
    scale.name='Falloff'
    scale.interpolation_type='SMOOTHSTEP'
    scale.inputs[1].default_value=inner_r
    scale.inputs[2].default_value=outer_r
    scale.inputs[3].default_value=1.
    scale.inputs[4].default_value=0.
    link(dist.outputs['Value'],scale.inputs[0])
    tag=node('GeometryNodeInputNamedAttribute',-780,-300)
    tag.data_type='FLOAT'
    tag.inputs['Name'].default_value=g.name
    signed=node('ShaderNodeMath',-520,-320)
    signed.operation='MULTIPLY_ADD'
    link(next(s for s in tag.outputs if s.enabled and s.name=='Attribute'),signed.inputs[0])
    signed.inputs[1].default_value=2.
    signed.inputs[2].default_value=-1.
    mul=node('ShaderNodeMath',-270,-150);mul.operation='MULTIPLY'
    link(scale.outputs[0],mul.inputs[0]);link(signed.outputs[0],mul.inputs[1])
    offset=node('ShaderNodeVectorMath',-60,-130);offset.name='Response';offset.operation='SCALE'
    offset.inputs[0].default_value=(0,0,0)
    link(mul.outputs[0],offset.inputs['Scale'])
    setpos=node('GeometryNodeSetPosition',200,200)
    link(node('NodeGroupInput',-60,220).outputs[0],setpos.inputs[0])
    link(offset.outputs[0],setpos.inputs['Offset'])
    link(setpos.outputs[0],node('NodeGroupOutput',460,200).inputs[0])
    mod=obj.modifiers.new(FIELD,'NODES')
    mod.node_group=ng
    dest=next((j for j,m in enumerate(obj.modifiers) if m.name in (POSE_REFIT_MOD,'RE_MMD_Lining','RE_MMD_Shoe')),len(obj.modifiers)-1)
    if dest!=len(obj.modifiers)-1:
        if hasattr(obj.modifiers,'move'):obj.modifiers.move(len(obj.modifiers)-1,dest)
        else:
            with bpy.context.temp_override(object=obj,active_object=obj):bpy.ops.object.modifier_move_to_index(modifier=mod.name,index=dest)

def set_response(items,center,delta,frame=None):
    for obj in items:
        ng=obj.modifiers[FIELD].node_group
        for socket,vec in [(ng.nodes['Center'].inputs[1],center),(ng.nodes['Response'].inputs[0],delta)]:
            if tuple(socket.default_value)!=tuple(vec):socket.default_value=vec
            if frame is not None:socket.keyframe_insert('default_value',frame=frame)
def response(items,frame=None,measure=False):
    import bpy
    skin=items[0]
    if not measure:set_response(items,(0,0,0),(0,0,0))
    ctx=bpy.context.evaluated_depsgraph_get()
    mesh=skin.evaluated_get(ctx).data
    p=np.empty((len(mesh.vertices),3),'f');mesh.vertices.foreach_get('co',p.ravel())
    if len(p)!=len(skin.data.vertices):raise ValueError('需要保留腿部顶点顺序')
    r=np.empty_like(p);skin.data.vertices.foreach_get('co',r.ravel())
    mesh.calc_loop_triangles()
    t=np.empty((len(mesh.loop_triangles),3),'i')
    mesh.loop_triangles.foreach_get('vertices',t.ravel())
    d=dict(b=p,bt=t,br=r)
    stats=dict(leg_pairs=0,response_mm=0)
    crossing(d,stats)
    center=stats.pop('center',(0,0,0))
    delta=stats.pop('delta',(0,0,0))
    if measure:return center,delta
    if frame is not None or stats['leg_pairs']:
        set_response(items,center,delta,frame)
        bpy.context.view_layer.update()
    return stats

def subset_tree(p,t):
    ids,inv=np.unique(t.ravel(),return_inverse=True)
    return tree(p[ids],inv.reshape((-1,3)))

def move_clear(p,t,impacts,obstacles,margin,cap,limit=14):
    """Resolve local garment/skin contact, retaining surrounding sewn edges."""
    orig=p.copy()
    peak=0.
    for step in range(limit):
        if not len(impacts):break
        sel=np.unique(t[impacts])
        normals={}
        for j in sel:
            x=Vector(p[j])
            a,n,idx,dist=obstacles.find_nearest(x)
            if a is None:continue
            signed=n.dot(x-a)
            if signed < -cap*1.8:continue
            normals[j]=n*min(max(margin-signed,margin*.18),cap*.55)
        if not normals:break
        changed=np.fromiter(normals.keys(),np.int32)
        # Fade the correction through adjacent vertices to avoid a needle-like protrusion.
        affected=np.zeros(len(p),dtype=bool);affected[changed]=True
        zone=affected[t].any(1)
        near=t[zone]
        offsets=np.zeros_like(p)
        offsets[changed]=np.array(list(normals.values()))
        extra=np.zeros_like(p)
        np.add.at(extra,near.ravel(),np.repeat(offsets[near].sum(1),3,axis=0))
        ids=np.unique(near);ids=ids[~affected[ids]]
        counts=np.bincount(near[affected[near].sum(1)>0].ravel(),minlength=len(p))
        offsets[ids]=extra[ids]*.22/np.maximum(counts[ids,None],1)
        active=np.unique(near)
        delta=p[active]+offsets[active]-orig[active]
        ratio=np.maximum(1.,np.linalg.norm(delta,axis=1)/cap)
        p[active]=orig[active]+delta/ratio[:,None]
        peak=max(peak,float(np.linalg.norm(p[active]-orig[active],axis=1).max()))
        affected[active]=True
        ix=np.where(affected[t].any(1))[0]
        pairs=obstacles.overlap(subset_tree(p,t[ix]))
        impacts=ix[[k for j,k in pairs]]
    return round(peak*1000,4)

def clear_inset_nails(p, faces, original, skin, nail, hits):
    """Resolve ambiguous nearest normals where a nail cuts into its toe.

    Cast back from outside along the undeformed shell's smoothed normals.
    Keep the outermost hit on either surface, then recheck adjacent faces.
    """
    a,b,c = original[faces].transpose(1,0,2)
    normals = np.zeros_like(original)
    np.add.at(normals, faces.ravel(), np.cross(b-a,c-a).repeat(3,axis=0))
    for _ in range(4):
        normals /= np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-12)
        sums = normals[faces].sum(1)
        normals.fill(0)
        np.add.at(normals, faces.ravel(), sums.repeat(3,axis=0))
    normals /= np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-12)
    region = np.zeros(len(p),bool)
    region[faces[[j for _,j in hits]]] = True
    for _ in range(2):
        region[faces[region[faces].any(1)]] = True
    p[region] = original[region]
    distance = np.zeros(len(p))
    ids = np.flatnonzero(region)
    cap = .008
    for _ in range(12):
        for j in ids:
            n = Vector(normals[j])
            if n.length_squared < .5:
                continue
            start = Vector(original[j]) + cap*n
            target = distance[j] + .00035
            for obstacle in (skin,nail):
                hit,_,_,length = obstacle.ray_cast(start,-n,cap+.001)
                if hit is not None:
                    target = max(target,cap-length+.00065)
            distance[j] = min(target,cap)
        p[ids] = original[ids] + normals[ids]*distance[ids,None]
        shell = tree(p,faces)
        hits = skin.overlap(shell) + nail.overlap(shell)
        if not hits:
            break
        ids = np.unique(faces[[j for _,j in hits]])
    return round(float(distance.max())*1000,4)

def surface_pass(d):
    p,t,h,edge=visible(d)
    skin=tree(d['b'],d['bt'])
    nails,shoes=classify(d)
    feet=tree(d['w'],shoes)
    nail=tree(d['w'],nails) if len(nails) else None
    clothes=tree(d['c'],d['ct'])
    base=skin.overlap(clothes)
    covered={j for k,j in base}
    summary={'shoe_skin':len(feet.overlap(skin)),'nail_skin':len(nail.overlap(skin)) if nail else 0,
             'base':len(covered),'contact':[],'adjust_mm':0.}
    adjusted=set()
    for ix,faces in enumerate((t,h)):
        if not len(faces):continue
        shell=tree(p,faces)
        bs=skin.overlap(shell)
        ns=nail.overlap(shell) if nail else []
        if bs or ns:
            original = p.copy() if nail and not len(h) and not edge else None
            summary['pre_skin']=len(bs)
            for collisions,obstacle in [(bs,skin),(ns,nail)]:
                if not collisions:continue
                shift=move_clear(p,faces,[k for j,k in collisions],obstacle,.00048,.0035,12)
                summary['adjust_mm']=max(summary['adjust_mm'],shift)
            for _ in range(4):
                # A nail can be inset in skin; use the outside of both envelopes.
                pairs=skin.overlap(tree(p,faces))
                if not pairs:break
                shift=move_clear(p,faces,[k for j,k in pairs],skin,.00060,.002,8)
                summary['adjust_mm']=max(summary['adjust_mm'],shift)
            solved_cut = p[len(d['s']):] if ix == 0 and edge else None
            d['s'][:]=p[:len(d['s'])]
            p,t,h,edge=visible(d)
            shell=tree(p,faces)
            bs=skin.overlap(shell)
            ns=nail.overlap(shell) if nail else []
            if solved_cut is not None and (bs or ns):
                # Re-clipping discards temporary vertices. Accept a transfer
                # only if the rebuilt surface actually has fewer contacts.
                n = len(d['s'])
                delta = solved_cut - p[n:]
                _project_cut_corrections(d['s'], d['sdf'], edge, delta)
                candidate = visible(d)[0]
                trial = tree(candidate, faces)
                skin_hits = skin.overlap(trial)
                nail_hits = nail.overlap(trial) if nail else []
                if (len(skin_hits) <= len(bs) and len(nail_hits) <= len(ns)
                        and len(skin_hits)+len(nail_hits) < len(bs)+len(ns)):
                    shift = np.linalg.norm(candidate[:n]-p[:n], axis=1).max()
                    summary['cut_mm'] = round(float(shift)*1000, 4)
                    p, shell, bs, ns = candidate, trial, skin_hits, nail_hits
                else:
                    d['s'][:] = p[:n]
            if original is not None and (bs or ns):
                shift = clear_inset_nails(p,faces,original,skin,nail,bs+ns)
                summary['adjust_mm'] = max(summary['adjust_mm'],shift)
                shell = tree(p,faces)
                bs,ns = skin.overlap(shell),nail.overlap(shell)
        ws=feet.overlap(shell)
        if ws or summary['shoe_skin']:
            both=tree(np.vstack((d['b'],p)),np.vstack((d['bt'],faces+len(d['b']))))
            hits=both.overlap(feet)
            summary['shoe_mm']=move_clear(d['w'],shoes,[k for j,k in hits],both,.0015,.014,24)
            feet=tree(d['w'],shoes)
            summary['shoe_skin']=len(feet.overlap(skin))
            ws=feet.overlap(shell)
        ch={j for k,j in shell.overlap(clothes)}
        summary['contact'].append([len(bs),len(ws),len(ns),len(ch-covered),len(ch)])
        adjusted.update(ch-covered)
    summary['extra_before']=len(adjusted)
    summary['extra_parts']=dict(Counter(str(d['cnames'][d['cm'][j]]) for j in adjusted))
    if adjusted:
        # The original baseline is retained for every iteration. Never
        # reclassify a newly introduced skin penetration as an existing one.
        cloth=d['c'];ct=d['ct']
        obstacles=tree(p,np.vstack((t,h)))
        orig=cloth.copy()
        scope=np.zeros(len(cloth),bool)
        extra=adjusted
        for repeat in range(10):
            if not extra:break
            ids=np.unique(ct[list(extra)])
            scope[ids]=True
            for j in ids:
                co=Vector(cloth[j])
                a,n,f,dist=obstacles.find_nearest(co)
                dot=(co-a).dot(n)
                if dot<-.016:continue
                delta=co+n*min(.003,max(.00055,.00095-dot))-Vector(orig[j])
                if delta.length>.012:delta.length=.012
                cloth[j]=Vector(orig[j])+delta
            ix=np.where(scope[ct].any(1))[0]
            extra={int(ix[j]) for k,j in obstacles.overlap(subset_tree(cloth,ct[ix]))}-covered
        summary['cloth_mm']=round(float(np.linalg.norm(cloth-orig,axis=1).max())*1000,3)
        garment=tree(cloth,ct)
        after={j for k,j in skin.overlap(garment)}
        summary['new_skin']=len(after-covered)
        summary['base_after']=len(after)
        for entry,faces in zip(summary['contact'],(t,h)):
            ch={j for k,j in tree(p,faces).overlap(garment)}
            entry[3:]=[len(ch-after),len(ch)]
    if adjusted and any(row[3] for row in summary['contact']):
        # A triangle which has just separated from skin can still touch the
        # textile. Re-test against the updated skin baseline as well.
        for _ in range(6):
            pending={j for k,j in obstacles.overlap(garment)}-after
            if not pending:break
            # Moving a whole ring at a garment seam can push a neighbouring
            # panel into the leg. Only lift vertices still below the clearance.
            saved=cloth.copy()
            lifts={}
            for j in np.unique(ct[list(pending)]):
                point=Vector(cloth[j])
                a,n,_,_=obstacles.find_nearest(point)
                gap=(point-a).dot(n)
                if gap>-.016:lifts[j]=(n,min(.003,.00045-gap))
            # A wide triangle may intersect through its interior even when
            # all three corners clear the shell. Lift that face as a unit.
            for face in ct[list(pending)]:
                if all(j in lifts and lifts[j][1]<=0 for j in face):
                    for j in face:lifts[j]=(lifts[j][0],.00055)
            for j,(n,lift) in lifts.items():
                if lift<=0:continue
                delta=Vector(cloth[j])+n*lift-Vector(orig[j])
                if delta.length>.012:delta.length=.012
                cloth[j]=Vector(orig[j])+delta
            candidate=tree(cloth,ct)
            baseline={j for _,j in skin.overlap(candidate)}
            remaining={j for _,j in obstacles.overlap(candidate)}-baseline
            if baseline-covered or len(remaining)>=len(pending):
                cloth[:]=saved
                break
            garment,after=candidate,baseline
        summary['cloth_mm']=round(float(np.linalg.norm(cloth-orig,axis=1).max())*1000,3)
        summary['new_skin']=len(after-covered)
        summary['base_after']=len(after)
        for entry,faces in zip(summary['contact'],(t,h)):
            ch={j for k,j in tree(p,faces).overlap(garment)}
            entry[3:]=[len(ch-after),len(ch)]
    if 'shoe_mm' in summary:
        for entry,faces in zip(summary['contact'],(t,h)):
            entry[1]=len(feet.overlap(tree(p,faces)))
    summary['ok']=not summary['shoe_skin'] and not summary.get('new_skin',0) and not any(any(x[:4]) for x in summary['contact'])
    return summary


def values(mesh,name,field,n=1):
    result=np.empty((len(mesh.vertices),n),'f')
    mesh.attributes[name].data.foreach_get(field,result.ravel())
    return result if n>1 else result[:,0]


def _normalize_group(items):
    if items is None:
        return []
    if hasattr(items, 'data'):
        return [items]
    return [ob for ob in items if ob is not None]


def _extract_mesh_group(group, ctx, ref_inv, need_rest=False):
    verts_list, tris_list, mat_ids, mat_names, slices, inv_mats = [], [], [], [], [], []
    v_offset = 0
    m_offset = 0
    rest_list = []
    for ob in group:
        ev = ob.evaluated_get(ctx)
        mesh = ev.data
        n_v = len(mesh.vertices)
        v = np.empty((n_v, 3), 'f')
        if n_v:
            mesh.vertices.foreach_get('co', v.ravel())
        mat = ref_inv @ ob.matrix_world
        if not np.allclose(np.asarray(mat), np.eye(4), atol=1e-7):
            m_arr = np.asarray(mat)
            if n_v:
                v = (v @ m_arr[:3, :3].T + m_arr[:3, 3]).astype('f')
            inv_mats.append(np.asarray(mat.inverted_safe()))
        else:
            inv_mats.append(None)
        mesh.calc_loop_triangles()
        n_t = len(mesh.loop_triangles)
        t = np.empty((n_t, 3), 'i')
        if n_t:
            mesh.loop_triangles.foreach_get('vertices', t.ravel())
            t += v_offset
        # Blender's per-triangle material accessor resolves the owning face
        # repeatedly. Read the face layer once, including n-gons and quads.
        mid = np.empty(n_t, 'i')
        if n_t and len(mesh.materials) > 1:
            materials = np.empty(len(mesh.polygons), 'i')
            mesh.polygons.foreach_get('material_index', materials)
            if n_t == len(materials):
                mid = materials
            else:
                mesh.loop_triangles.foreach_get('polygon_index', mid)
                mid = materials[mid]
            mid += m_offset
        else:
            mid.fill(m_offset)
        names = [m.name if m else '' for m in mesh.materials] or ['']
        verts_list.append(v)
        tris_list.append(t)
        mat_ids.append(mid)
        mat_names.extend(names)
        slices.append((v_offset, v_offset + n_v))
        if need_rest and mesh.attributes.get('RE_RestXYZ'):
            rest_list.append(values(mesh, 'RE_RestXYZ', 'vector', 3))
        v_offset += n_v
        m_offset += len(names)
    if verts_list:
        all_v = np.vstack(verts_list)
        all_t = np.vstack(tris_list) if any(len(x) for x in tris_list) else np.zeros((0, 3), 'i')
        all_m = np.concatenate(mat_ids) if any(len(x) for x in mat_ids) else np.zeros(0, 'i')
    else:
        all_v = np.zeros((0, 3), 'f')
        all_t = np.zeros((0, 3), 'i')
        all_m = np.zeros(0, 'i')
        mat_names = ['']
    all_r = np.vstack(rest_list) if len(rest_list) == len(group) and rest_list else None
    return all_v, all_t, all_m, np.asarray(mat_names), slices, inv_mats, all_r


def extract(mode, o, body, rest=None, outer=None, opening=0.48, *, transforms=None):
    import bpy
    d = {}
    ctx = bpy.context.evaluated_depsgraph_get()
    ref_inv = body.matrix_world.inverted_safe()
    for k, ob in zip('sb', (o, body)):
        mesh = ob.evaluated_get(ctx).data
        v = np.empty((len(mesh.vertices), 3), 'f')
        mesh.vertices.foreach_get('co', v.ravel())
        mesh.calc_loop_triangles()
        t = np.empty((len(mesh.loop_triangles), 3), 'i')
        mesh.loop_triangles.foreach_get('vertices', t.ravel())
        d[k] = v
        d[k + 't'] = t
        if mesh.attributes.get('RE_RestXYZ'):
            d[k + 'r'] = values(mesh, 'RE_RestXYZ', 'vector', 3)
        if k == 's':
            has_hem = mesh.attributes.get('RE_Hem_Data') is not None
            has_sdf = mesh.attributes.get('RE_Cutout_SDF') is not None
            if mode == 'THONG':
                d['pipe'] = values(mesh, 'RE_Hem_Data', 'vector', 3)[:, 1] > .25 if has_hem else np.zeros(len(v), bool)
                d['sdf'] = values(mesh, 'RE_Cutout_SDF', 'color', 4)[:, 1] if has_sdf else np.full(len(v), -1., 'f')
            elif mode == 'SANDAL':
                shift = (float(opening) - 0.48) * 0.11
                d['pipe'] = values(mesh, 'RE_Hem_Data', 'vector', 3)[:, 1] > .25 if has_hem else np.zeros(len(v), bool)
                d['sdf'] = (values(mesh, 'RE_Cutout_SDF', 'color', 4)[:, 0] + shift) if has_sdf else np.full(len(v), -1., 'f')
            else:
                d['pipe'] = np.zeros(len(v), bool)
                d['sdf'] = np.full(len(v), -1., 'f')
            if mesh.attributes.get('stocking_h') is not None:
                d['height'] = values(mesh, 'stocking_h', 'value')
            if mesh.attributes.get('knee_stretch') is not None:
                d['strain'] = values(mesh, 'knee_stretch', 'value')
    shoes = _normalize_group(rest)
    garments = _normalize_group(outer)
    for k, group, need_rest in (('w', shoes, True), ('c', garments, False)):
        v, t, mid, names, slices, inverses, r_arr = _extract_mesh_group(group, ctx, ref_inv, need_rest=need_rest)
        if transforms is not None:
            transforms[k] = (slices, inverses)
        d[k] = v
        d[k + 't'] = t
        d[k + 'm'] = mid
        d[k + 'names'] = names
        if r_arr is not None:
            d[k + 'r'] = r_arr
    return d


class FrameFit:
    """Evaluated mesh copies for a render or a still. The armature and action are read-only."""
    def __init__(self, sock, body, shoe=None, garment=None, *, render_only=False):
        import bpy
        self.sock = sock
        self.body = body
        self.shoes = _normalize_group(shoe)
        self.garments = _normalize_group(garment)
        self.objects = (sock, body, *self.shoes, *self.garments)
        self.hides = [ob.hide_render for ob in self.objects]
        # Track all participants so a keyed reveal invalidates the session.
        # Hidden helpers can still be intentional obstacles in a manual snapshot.
        self._render_only = render_only
        if render_only:
            self.shoes = [ob for ob in self.shoes if not ob.hide_render]
            self.garments = [ob for ob in self.garments if not ob.hide_render]
        self._active = True
        self.copies = {}
        self._copy_entries = []

        def _make_copy(key, ob, group_key, idx):
            copy = bpy.data.objects.new('RE_Fit_' + ob.name, bpy.data.meshes.new('Fitted'))
            self.copies[key] = copy
            bpy.context.scene.collection.objects.link(copy)
            self._copy_entries.append((key, ob, group_key, idx))
            copy.hide_render = ob.hide_render
            ob.hide_render = True

        try:
            _make_copy('s', sock, 's', 0)
            for group_key, group in (('w', self.shoes), ('c', self.garments)):
                for idx, ob in enumerate(group):
                    if group_key == 'w' and ob.hide_render:
                        continue
                    key = group_key if len(group) == 1 else f'{group_key}_{idx}'
                    _make_copy(key, ob, group_key, idx)
        except Exception:
            self.close()
            raise

    def release_frame(self):
        """Restore sources before the next frame evaluates animated visibility."""
        if self._active:
            for ob, hide in zip(self.objects, self.hides):
                if ob.hide_render != hide:
                    ob.hide_render = hide
            self._active = False

    def resume_frame(self):
        """Reuse object IDs only while the same render participants are active."""
        if self.hides != [ob.hide_render for ob in self.objects]:
            return False
        self._active = True
        for _, ob, _, _ in self._copy_entries:
            ob.hide_render = True
        return True

    def prepare(self, mode, opening=0.48):
        import bpy
        ctx = bpy.context.evaluated_depsgraph_get()
        ref_inv = self.body.matrix_world.inverted_safe()
        transforms = {}
        d = extract(mode, self.sock, self.body, self.shoes, self.garments,
                    opening=opening, transforms=transforms)
        sock_mat = ref_inv @ self.sock.matrix_world
        sock_inv = None
        if not np.allclose(np.asarray(sock_mat), np.eye(4), atol=1e-7):
            m_arr = np.asarray(sock_mat)
            d['s'][:] = d['s'] @ m_arr[:3, :3].T + m_arr[:3, 3]
            sock_inv = np.asarray(sock_mat.inverted_safe())
        for key in 'sbwc':
            if not np.isfinite(d[key]).all():
                raise ValueError('网格坐标无效，请检查当前帧的骨架和修改器')
        summary = surface_pass(d)
        for key, ob, group_key, idx in self._copy_entries:
            copy = self.copies[key]
            copy.matrix_world = ob.matrix_world
            old = copy.data
            # Reuse this frame's evaluated mesh. Requesting all original layers
            # forces a second modifier evaluation, including subdivision.
            evaluated = ob.evaluated_get(ctx)
            # Static snapshots can later be edited. Retain all their original
            # layers, including weights unused by the evaluated render mesh.
            copy.data = bpy.data.meshes.new_from_object(evaluated,
                preserve_all_data_layers=not self._render_only, depsgraph=ctx)
            if not old.users:
                bpy.data.meshes.remove(old)
            if group_key == 's':
                positions = d['s']
                inv = sock_inv
            else:
                slices, inverses = transforms[group_key]
                lo, hi = slices[idx]
                positions = d[group_key][lo:hi]
                inv = inverses[idx]
            if inv is not None and len(positions):
                positions = (positions @ inv[:3, :3].T + inv[:3, 3]).astype('f')
            if len(positions):
                if not np.isfinite(positions).all():
                    raise ValueError(f'{ob.name} 校对后出现无效坐标')
                copy.data.vertices.foreach_set('co', positions.ravel())
            copy.data.update()
        return d, summary

    def close(self):
        import bpy
        for copy in self.copies.values():
            mesh = copy.data
            bpy.data.objects.remove(copy, do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        self.copies.clear()
        self._copy_entries.clear()
        self.release_frame()

