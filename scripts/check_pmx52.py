"""Read PMX in memory with MMD Tools for offline deformation and Cycles tests.

Blender 5.2.2 -b --factory-startup --disable-autoexec --offline-mode -t 2
  --python-exit-code 1 -P scripts/check_pmx52.py -- RUN INDEX render PACKAGE [effect ...]
RUN and PACKAGE are separate subdirectories of pmx_fix52. Use a fresh RUN.
For MMD run scripts/mmd_bake52.py -- INDEX first. Use the mmd52 folder
for RUN and PACKAGE. Stages: mmd PACKAGE fit (all samples), mmd_render
PACKAGE fit (Cycles GPU), mmd_skin PACKAGE (independent skin audit).
"""
import bpy,bmesh,sys,time,json,hashlib,os
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pmx52_source import base,root,paths,read,np
sys.path.insert(0,str(root/'scripts'))
import check_web as qa
args=sys.argv[sys.argv.index('--')+1:]
run,index,stage=args[:3]
original=os.getenv('RE_ORIGINAL_VMD')=='1'
replaced=original and int(index) in (1,2)
i=int(index)
skin_check=stage=='mmd_skin'
compat=stage=='compat'
if compat:stage='dance'
dance=stage in ('dance','dance_render','dance_scene')
motion=dance or stage in ('mmd','mmd_render','mmd_skin')
if motion:
    base=base.parent/('dance52' if dance else 'mmd52')
    stage='render' if stage in ('mmd_render','dance_render') else 'check'
    if dance:
        from dance52 import Dance
        if original:base=base/'original'
        clip=Dance(base if original or 'original' in args[4:] else base/'clearance',i,[k for k in args[4:] if k!='original'])
        clip.original=original
        if original:assert not clip.info.get('clearance')
    else:
        from motion_audit52 import Motion
        clip=Motion(base,i,args[4:])
out=base/run
out.mkdir(exist_ok=True)
if stage=='render' and (out/'images.jsonl').exists():
    # A queued model may already be assigned to another worker. Never mix
    # frames from two renders or overwrite a worker's material audit.
    raise SystemExit('Render batch already started: '+str(out))
package=args[3]
assert package.isidentifier()
print('PACKAGE', package, flush=True)
os.environ['RE_SILK_PACKAGE_DIR']=str(base/package)
assert bpy.app.background and (bpy.app.version[:2]==(5,2) or compat and bpy.app.version>=(3,6,0)) and not bpy.data.filepath
assert 'RE_SILK_PACKAGE_DIR' in os.environ
archive = qa.package_path()
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
a = qa.install(out)
m, ops = a.materials, bpy.ops.cyrene_silk
assert m.BUILDER_VERSION=='2.16.0', 'obsolete preset batch'
styles=ops.set_open_toe_preset.get_rna_type().properties['mode'].enum_items
assert {e.identifier for e in styles}=={'OFF','SANDAL','THONG'}
s = bpy.context.scene
print('PREFLIGHT', bpy.app.version_string, s.name, s.render.engine, s.camera, s.world,
      list(s.objects.keys()), list(s.collection.children.keys()), list(bpy.context.preferences.addons.keys()), flush=True)
for ob in s.objects:
    ob.hide_render = True
    ob.select_set(False)
s.render.engine = 'CYCLES'
s.render.resolution_percentage = 100
s.render.image_settings.file_format = 'PNG'
s.render.image_settings.color_mode = 'RGB'
s.render.image_settings.color_depth = '8'
s.render.use_persistent_data = True
s.cycles.use_denoising = True
s.cycles.use_adaptive_sampling = True
s.cycles.adaptive_threshold = .024
s.cycles.max_bounces = 4
s.cycles.diffuse_bounces = 1
s.cycles.glossy_bounces = 2
s.cycles.transparent_max_bounces = 14
s.cycles.seed = 71
if bpy.app.version >= (4,0,0):
    s.view_settings.view_transform = 'AgX'
    s.view_settings.look = 'AgX - Medium High Contrast'
s.view_settings.exposure = 0
s.view_settings.gamma = 1
from cycles_gpu52 import configure
api=configure(s) if stage not in ('check','quick') else 'geometry'
if bpy.app.version<(5,0,0):s.world.use_nodes=True
s.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.23,.25,.29,1)
s.world.node_tree.nodes['Background'].inputs['Strength'].default_value = .78
st = s.cyrene_silk
st.auto_material_preview = False
st.engine_mode = 'CYCLES'
st.mitten_toe_wrap = True
st.preset = 'BLACK_60D'

path=paths[i]
model,p,t,ids=read(path)
modelhash=hashlib.sha256(path.read_bytes()).hexdigest()
print('MODEL',i,path,modelhash,flush=True)
leg=0 if replaced else [2,25,25,38,34][i]
assert model.materials[leg].name in ('腿','Down_Skin','Body')
uv=np.asarray([v.uv for v in model.vertices],dtype=np.float32)
uv[:,1]=1-uv[:,1]
def add(name, data):
    ob = bpy.data.objects.new(name,data)
    s.collection.objects.link(ob)
    return ob


def solid(name, rgb, roughness):
    mat = bpy.data.materials.new(name)
    if bpy.app.version<(5,0,0):mat.use_nodes=True
    node = mat.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = (*rgb,1)
    node.inputs['Roughness'].default_value = roughness
    return mat



def make(name,tri):
    used,remap=np.unique(tri.ravel(),return_inverse=True)
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(p[used].tolist(),[],remap.reshape(-1,3).tolist())
    mesh.update()
    mesh.uv_layers.new(name='PMX').data.foreach_set('uv',uv[tri.ravel()].ravel())
    mesh.polygons.foreach_set('use_smooth',np.ones(len(tri),dtype=bool))
    return add(name,mesh)

def pmx_materials():
    if stage in ('check','quick'):
        return [bpy.data.materials.new(m.name) for m in model.materials]
    # Use MMD Tools' actual PMX material nodes, including texture alpha, toon,
    # sphere maps and shininess. Discard only its temporary geometry.
    ext_dir = os.environ.get('RE_MMD_TOOLS_DIR') or bpy.utils.user_resource('EXTENSIONS', path='blender_org')
    if not ext_dir or not (Path(ext_dir) / 'mmd_tools').is_dir():
        ext_dir = str(Path(os.environ['APPDATA']) / 'Blender Foundation/Blender/5.2/extensions/blender_org')
    ext_root = Path(ext_dir).parent
    for wheel_sp in sorted((ext_root / '.local' / 'lib').glob('python*/site-packages')):
        if str(wheel_sp) not in sys.path:
            sys.path.insert(0, str(wheel_sp))
    wheels_dir = Path(ext_dir) / 'mmd_tools' / 'wheels'
    if wheels_dir.is_dir():
        import importlib.util, zipfile
        if importlib.util.find_spec('opencc') is None:
            unpacked = out / '_mmd_wheels'
            unpacked.mkdir(exist_ok=True)
            for whl in sorted(wheels_dir.glob('*.whl')):
                with zipfile.ZipFile(whl) as zf:
                    zf.extractall(unpacked)
            if str(unpacked) not in sys.path:
                sys.path.insert(0, str(unpacked))
    sys.path.insert(0, str(ext_dir))
    import mmd_tools
    mmd_tools.register()
    before=set(bpy.data.objects)
    result=bpy.ops.mmd_tools.import_model(filepath=str(path),types={'MESH'},scale=.1,
        clean_model=False,remove_doubles=False,fix_bone_order=False,rename_bones=False)
    assert result=={'FINISHED'}
    # Factory-startup sessions do not inherit the MMD Tools preferences.
    shared=Path(mmd_tools.__file__).parent/'externals/MikuMikuDance'
    for image in bpy.data.images:
        missing=Path(bpy.path.abspath(image.filepath))
        if missing.name.lower().startswith('toon') and not missing.is_file() and (shared/missing.name).is_file():
            image.filepath=str(shared/missing.name)
            image.reload()
    added=set(bpy.data.objects)-before
    mesh=next(ob for ob in added if ob.type=='MESH' and len(ob.data.materials)==len(model.materials))
    slots=list(mesh.data.materials)
    audit=[]
    for idx,(src,mat) in enumerate(zip(model.materials,slots)):
        assert mat.mmd_material.name_j==src.name,(idx,src.name,mat.name)
        filename=None
        if src.texture>=0:
            f=Path(model.textures[src.texture].path).resolve()
            filename=str(f.relative_to(path.parent))
            if not f.is_file():
                print('MISSING',src.name,f,flush=True)
                assert src.name=='Fur_Ear' and f.name=='Tail_EX.png'
            else:
                assert any(node.type=='TEX_IMAGE' and node.image and
                    Path(bpy.path.abspath(node.image.filepath)).resolve()==f for node in mat.node_tree.nodes),(idx,f)
        audit.append(dict(slot=idx,name=src.name,texture=filename,alpha=src.diffuse[3]))
    (out/'pmx_materials.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),'utf8')
    for ob in added:bpy.data.objects.remove(ob,do_unlink=True)
    print('PMX DEFAULT MATERIALS',len(slots),flush=True)
    return slots

mats=pmx_materials()
cut=1.006 if replaced else [1.047,1.096,1.096,1.092,1.092][i]
selected=(ids==leg)&(p[t,2].max(1)<cut)
if i==0:
    # Exclude the disconnected shoe soles sharing the leg material.
    vertices,inv=np.unique(p.round(5),axis=0,return_inverse=True)
    edges={}
    for tri in inv[t[selected]]:
        for k in tri:edges.setdefault(k,set()).update(tri)
    todo=[v for v in edges if vertices[v,2]>.45]
    seen=set(todo)
    for k in todo:
        new=edges[k]-seen
        todo.extend(new)
        seen.update(new)
    selected &= np.isin(inv[t[:,0]],list(seen))
body=make('PMX_Legs',t[selected])
# Keep original PMX skin weights. The Rig uses deform parents only, with IK
# disabled so that we can sample controlled, repeatable rotations.
from mathutils import Matrix
bind={}
for v in model.vertices:
    b=v.weight
    ws=[1.] if b.type==0 else list(b.weights)
    if len(ws)==1 and len(b.bones)==2: ws.append(1-ws[0])
    group={}
    for idx,val in zip(b.bones,ws):
        if idx>=0 and val>0:group[idx]=group.get(idx,0)+val
    bind[len(bind)]=group
used_bones=set()
if dance:
    used_bones={k for j in bind.values() for k in j}
for ix in np.unique(t[(p[t,2].min(1)<.34 if motion else selected) | np.isin(ids,[j for j,mat in enumerate(model.materials) if mat.name=='Down_Nail'])]):
    used_bones.update(bind[ix])
for idx in list(used_bones):
    while idx>=0:
        idx=model.bones[idx].parent
        if idx in used_bones:break
        if idx>=0:used_bones.add(idx)
rig=add('PMX_Rest_Rig',bpy.data.armatures.new('PMX'))
bpy.context.view_layer.objects.active=rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
bones={}
for idx in sorted(used_bones):
    b=model.bones[idx]
    edit=rig.data.edit_bones.new(b.name)
    edit.head=Vector((b.location[0],b.location[2],b.location[1]))*.1
    edit.tail=edit.head+Vector((0,0,.04))
    bones[idx]=edit
for idx,b in bones.items():
    if not motion and model.bones[idx].parent in bones:b.parent=bones[model.bones[idx].parent]
bpy.ops.object.mode_set(mode='OBJECT')
rig.select_set(False)
def skin_object(obj,tri):
    groups={idx:obj.vertex_groups.new(name=model.bones[idx].name) for idx in sorted(used_bones)}
    buckets={}
    for j,ix in enumerate(np.unique(tri)):
        for idx,value in bind[ix].items():
            if idx in groups:buckets.setdefault((idx,min(value,1.)),[]).append(j)
    for (idx,weight),vertices in buckets.items():groups[idx].add(vertices,weight,'REPLACE')
    mod=obj.modifiers.new('PMX skin','ARMATURE')
    mod.object=rig
skin_object(body,t[selected])
def pose(angle,toe,frame):
    for b in rig.pose.bones:
        b.matrix_basis=Matrix.Identity(4)
    for side in ('左','右'):
        for key,deg in (('足首D',angle),('足先EX',toe)):
            bone=rig.pose.bones.get(side+key)
            assert bone is not None
            bone.rotation_mode='XYZ'
            bone.rotation_euler[0]=np.radians(deg)
            bone.keyframe_insert('rotation_euler',frame=frame)
    s.frame_set(frame)
    bpy.context.view_layer.update()

bm=bmesh.new()
bm.from_mesh(body.data)
bmesh.ops.remove_doubles(bm,verts=bm.verts[:],dist=.00001)
bm.to_mesh(body.data)
bm.free()
body.data.update()
body.data.calc_loop_triangles()
before=qa.points(body.data)
print('LEGS',model.materials[leg].name,len(before),len(body.data.polygons),flush=True)
body.data.materials.append(mats[leg])
if True:
    secondary=[(24,25,26,27,40),(14,16,17,18,28),(14,16,17,18,28),(17,19,24,25,26,28,29,32,37,40),(19,23,24,25,27,28,30,31,41)][i]
    layer=np.isin(ids,secondary) | ((p[t,2].min(1)>.265)&(ids!=leg))
    if motion:
        # PMX clothing can reach the floor. Keep complete shoes and nails only.
        shoe_ids=[(2,),(19,22),(19,22),(35,36,39),(32,33,35)][i]
        layer=~np.isin(ids,shoe_ids)
        layer|=(p[t,2].min(1)>.52)
        if i==0:layer|=(p[t,2].min(1)>.28)
    if i==4:
        # Gold pendants attached to the skirt share the shoe metal material.
        layer |= (ids==32)&(np.abs(p[t,0]).min(1)>.25)
    if replaced:
        # One original body, visible costume, nails, shoe and ankle hardware.
        # Do not stack PMX alternate stockings over the two test presets.
        toes=(ids==3)&(p[t,2].max(1)<.3)
        layer=np.isin(ids,[0,3,4,9,13,14,15,16,17,18,19,20,21,22,23,24,27,28,29,
                           30,31,32,33,34,35,36,37,38,40,41,52,53,58,59])&~toes
        layer|=ids>=62
        active=layer | np.isin(ids,[12,51,42]) | toes
    else:active=np.ones(len(t),bool)
    def part(mask,name):
        obj=make(name,t[mask])
        for mat in mats:obj.data.materials.append(mat)
        obj.data.polygons.foreach_set('material_index',ids[mask].astype(np.int32))
        obj.data.update()
        return obj
    foot_parts=active&~selected&~layer
    rest=part(foot_parts,'PMX_Shoes')
    skin_object(rest,t[foot_parts])
    if stage!='check' or dance:
        outer=part(~selected&layer,'PMX_Outer')
        if dance:skin_object(outer,t[~selected&layer])
        assert outer.data.materials[leg]==body.data.materials[0]==mats[leg]
        assert len(rest.data.polygons)+len(outer.data.polygons)+selected.sum()==active.sum()
body.select_set(True)
bpy.context.view_layer.objects.active=body
if skin_check:
    o=None
else:
    assert ops.apply_oneclick(force_duplicate=True)=={'FINISHED'}
    o=bpy.context.object
    assert o!=body
if dance:clip.outer=outer
if dance:clip.replaced=replaced
if dance:clip.subset=(model,p,t,ids,selected,layer,bind,skin_object,part,rest,out)
if original:
    # Assign the original side in bind space. Topology can split at trim joins.
    for ob in (body,rest):
        attr=ob.data.attributes.new('RE_RestXYZ','FLOAT_VECTOR','POINT')
        attr.data.foreach_set('vector',qa.points(ob.data).astype('f').ravel())
    # Keep the PMX's alternate heel in the test even where its alpha is zero.
    if replaced:
        for sign, d in ((1, '左'), (-1, '右')):
            vs = [v.index for v in rest.data.vertices if v.co.x * sign > 0 and
                  any('高跟鞋' in rest.vertex_groups[g.group].name for g in v.groups)]
            if vs:
                for g in rest.vertex_groups:
                    if '高跟鞋' in g.name:
                        g.remove(vs)
                rest.vertex_groups[d + '足首D'].add(vs, 1., 'REPLACE')
if motion:clip.bind(rig,rest,modelhash,model,ids[foot_parts],o,body,a)
if o:print('STACK',[(md.name,md.type) for md in o.modifiers],flush=True)
def evaluated():
    bpy.context.view_layer.update()
    return o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
def surface(ob):
    mesh=ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    mesh.calc_loop_triangles()
    q=qa.points(mesh)
    tr=np.empty((len(mesh.loop_triangles),3),np.int32)
    mesh.loop_triangles.foreach_get('vertices',tr.ravel())
    return q,tr

def verify_insert(mesh,q,tr,sdf,pipe):
    # A visible bridge must have shared edges across both seams. A point
    # connection or a cord over bare skin cannot satisfy this test.
    tag=np.empty_like(q)
    mesh.attributes[a.toe_web.SHOE].data.foreach_get("vector",tag.ravel())
    mask=(sdf<-.00005)&~pipe
    core=tr[mask[tr].all(1)]
    mark=tag[:,0]
    counts=[]
    for sign in (1,-1):
        subset=core[sign*(clip.insert_x if dance else q[:,0])[core[:,0]]>0]
        strip=(mark[subset]>.5)&(mark[subset]<1.5)
        band=subset[strip.all(1)]
        assert len(band)>100
        edges={}
        for tri in band:
            u,v,w=map(int,tri)
            for l,r in ((u,v),(v,w),(w,u)):
                edges[min(l,r),max(l,r)]=True
        touch=[]
        for tri in subset[strip.any(1)&~strip.all(1)]:
            u,v,w=map(int,tri)
            for l,r in ((u,v),(v,w),(w,u)):
                if (min(l,r),max(l,r)) in edges:touch.append(q[[l,r]].mean(0))
        counts.append((len(touch),round(float(np.max(np.linalg.norm(np.array(touch)[:,None,:]-np.array(touch)[None,:,:],axis=2)) if dance else np.ptp(np.array(touch)[:,2]))*1000,2) if touch else 0))
    print('BRIDGE EDGES AND SPAN',counts,flush=True)
    return counts

def inspect(mode,frame):
    from mathutils.bvhtree import BVHTree
    bp,bt=surface(body)
    mesh=evaluated()
    if original and getattr(clip,'capture',False):
        return clip.capture_pose(mode,frame,o,body,rest,outer,out)
    q,tr=surface(o)
    assert np.isfinite(q).all() and len(q) and (dance or q[:,2].max()>.7)
    tree=BVHTree.FromPolygons(bp.tolist(),bt.tolist(),all_triangles=True)
    mask=np.ones(len(q),bool)
    pipe=np.zeros(len(q),bool)
    boundary=[]
    if mode!='OFF':
        cols=np.empty((len(q),4),np.float32)
        hem=np.empty_like(q)
        mesh.attributes['RE_Hem_Data'].data.foreach_get('vector',hem.ravel())
        mesh.attributes['RE_Cutout_SDF'].data.foreach_get('color',cols.ravel())
        pipe=hem[:,1]>.25
        assert pipe.any() and (dance or ((pipe & (q[:,0]>0)).any() and (pipe & (q[:,0]<0)).any()))
        sdf=cols[:,['SANDAL','THONG'].index(mode)]
        mask=(sdf<.00020)|pipe
        # Clip the boundary triangles at the outer edge of shader opacity.
        mixed=tr[~pipe[tr].any(1)&mask[tr].any(1)&~mask[tr].all(1)]
        extra=[]
        for face in mixed:
            poly=[]
            for j,k in zip(face,face[[1,2,0]]):
                if mask[j]:poly.append(j)
                if mask[j]!=mask[k]:
                    poly.append(len(q)+len(extra))
                    extra.append(q[j]+(q[k]-q[j])*((.00020-sdf[j])/(sdf[k]-sdf[j])))
            for k in range(2,len(poly)):
                boundary.append([poly[0],poly[k-1],poly[k]])
    hit=[]
    for group in (mask&~pipe,pipe):
        faces=tr[group[tr].all(1)]
        pts=q
        if boundary and not hit:
            faces=np.concatenate([faces,boundary])
            pts=np.vstack([q,extra])
        if not len(faces):
            hit.append([0,0]);continue
        if motion:pairs=clip.test(tree,pts,faces,mode,frame,len(hit),bp,bt)
        else:pairs=tree.overlap(BVHTree.FromPolygons(pts.tolist(),faces.tolist(),all_triangles=True))
        hit.append([sum(sign*bp[bt[a,0],0]>0 for a,b in pairs) for sign in (1,-1)])
        if pairs and (not motion or len(hit)==1):
            ia,ib=pairs[0]
            print('CROSS (mm)',np.round(pts[faces[ib]]*1000,3).tolist(),np.round(bp[bt[ia]]*1000,3).tolist(),flush=True)
    row=dict(mode=mode,frame=frame,faces=len(tr),hits=np.array(hit).tolist(),hem=[int((pipe&(q[:,0]*side>0)).sum()) for side in (1,-1)],foot_min=round(float(bp[:,2].min()),5))
    if dance:
        clip.knee(mesh,q,tr,pipe,row)
    if dance:
        clip.finish(row,q,tr,mask,pipe,mesh)
        if compat and original and any(part['extra'] for part in row['clothes']):
            # The live modifier stack can add garment contacts. Check the
            # exact pose with the same solver used by the sequence operator.
            from contextlib import closing
            from cyrene_silk_oneclick.surface_contact import FrameFit
            with closing(FrameFit(o, body, rest, outer)) as fit:
                _, fitted = fit.prepare(*a.mmd_fit._cutout_state(o))
            row['fitted'] = fitted
            print('GARMENT FIT', mode, frame, fitted, flush=True)
    if dance and mode=='THONG' and o.data.attributes.get(a.toe_web.SHOE):
        # Keep a second evaluated view of the same deform stack before the
        # GN piping operation splits the visible boundary and drops seam IDs.
        if not hasattr(clip,'seam'):
            clip.seam=o.copy()
            clip.seam.hide_render=True
            s.collection.objects.link(clip.seam)
            for md in clip.seam.modifiers:
                if md.type=='NODES':md.show_viewport=False
            bpy.context.view_layer.update()
        assert clip.seam.data==o.data
        insert=clip.seam.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        iq,it=surface(clip.seam)
        cut=np.empty((len(iq),4),np.float32)
        insert.attributes['RE_Cutout_SDF'].data.foreach_get('color',cut.ravel())
        row['attachment']=verify_insert(insert,iq,it,cut[:,1],np.zeros(len(iq),bool))
    elif dance and hasattr(clip,'seam'):
        bpy.data.objects.remove(clip.seam,do_unlink=True)
        del clip.seam
    elif mode=='THONG' and o.data.attributes.get(a.toe_web.SHOE):
        # Check seam connectivity on the weighted insert before procedural
        # piping filters attributes. Test final posed collisions above.
        disabled=[md for md in o.modifiers if md.type=='NODES' and md.show_viewport]
        try:
            for md in disabled:md.show_viewport=False
            insert=evaluated()
            iq,it=surface(o)
            cut=np.empty((len(iq),4),np.float32)
            insert.attributes['RE_Cutout_SDF'].data.foreach_get('color',cut.ravel())
            row['attachment']=verify_insert(insert,iq,it,cut[:,1],np.zeros(len(iq),bool))
        finally:
            for md in disabled:md.show_viewport=True
            bpy.context.view_layer.update()
    if motion and not dance:clip.finish(row,q,tr,mask,pipe,mesh)
    print('POSE',row,flush=True)
    return row

samples=[(0,0,1),(-12,0,5),(-22,0,9),(10,0,14),(0,12,19),(0,0,24)]
if skin_check:
    clip.skin_audit(out,surface,before,a)
elif motion and stage=='check':
    clip.run(ops,o,m,a,inspect,out)
    if compat:
        rows=json.loads((out/'frames.json').read_text('utf8'))
        for row in rows:
            assert not sum(map(sum,row['hits'])),row
            assert not sum(c['pairs'] for c in row['contact']),row
            assert not sum(v for k,v in row['skin_parts'].items() if 'Nail' not in k)
            assert all(k['stretch'] for k in row['knees'])
            if original and any(part['extra'] for part in row['clothes']):
                assert row['fitted']['ok'], row
        clip.pose(0)
        if original:
            # Exercise the user-facing operators on the isolated replay, never on the user's rig.
            s.frame_start=1
            s.frame_end=2
            assert ops.bake_contacts()=={'FINISHED'}
            assert not rig.animation_data
            outer.select_set(True)
            assert ops.fit_snapshot()=={'FINISHED'}
            assert any(ob.name.startswith('RE_Fit_') for ob in s.objects)
            outer.select_set(False)
        assert ops.set_open_toe_preset(mode='SANDAL')=={'FINISHED'}
        assert ops.set_open_toe_preset(mode='OFF')=={'FINISHED'}
        assert ops.mmd_fit()=={'FINISHED'}
        assert not any(x.get(a.mmd_fit.TAG) for x in (body,rest,o))
        assert not any(md.name in a.mmd_fit.FIT_NAMES for x in (body,rest,o) for md in x.modifiers)
        print('PASS COMPAT',bpy.app.version,len(rows),flush=True)
elif not motion and stage in ('render','check','quick'):
    data=[]
    if stage=='quick':samples=samples[:1]
    for mode in ('OFF','THONG','SANDAL','OFF'):
        pose(0,0,1)
        a.get_stocking_shader_group_node(o).inputs[m.DENIER].default_value={'SANDAL':30}.get(mode,60)
        if mode!='OFF' or data:
            result=ops.set_open_toe_preset(mode=mode)
            print('STYLE',mode,result,list(o.data.get(a.toe_web.LANDMARKS,[])),flush=True)
            assert result=={'FINISHED'}
        for sample in samples if mode!='OFF' or not data else samples[:1]:
            pose(*sample)
            data.append(inspect(mode,sample[2]))
    assert len(data)==(4 if stage=="quick" else 19) and np.array_equal(qa.points(body.data),before)
    (out/'poses.json').write_text(json.dumps(data,indent=1))
    for row in data:
        assert row['hits']==[[0,0],[0,0]],row
        if i in (1,2) and row['mode']=='THONG':
            assert all(n>1 and dz>12 for n,dz in row['attachment']),row
    assert data[-1]==data[0]
    print('CHECK END',i,flush=True)
if stage not in ('check','quick'):
    def local_wetness(wet):
        layer=o.data.attributes.get(m.WET_MASK_ATTR)
        if wet not in ('SPLASH','SWEAT') and not layer:return 0
        layer=a.mask_paint.ensure_mask_attribute(o.data,m.WET_MASK_ATTR)
        points=qa.points(o.data)
        spots={'SPLASH':[(.135,.036,.43,.037,.037,.062),(.161,.069,.462,.024,.026,.04),(-.10,.054,.34,.032,.031,.052)],
               'SWEAT':[(.108,.091,.663,.05,.031,.064),(-.106,.086,.664,.048,.035,.05)]}
        paint=np.zeros(len(points),dtype='f')
        for x,y,z,w,d,h in spots.get(wet,[]):
            r2=(((points-(x,y,z))/(w,d,h))**2).sum(axis=1)
            paint=np.maximum(paint,np.exp(-r2*.78))
        layer.data.foreach_set('color',np.column_stack([paint,paint,paint,np.ones(len(points))]).astype('f').ravel())
        o.data.update()
        return int((paint>.1).sum())

    def setup(preset='BLACK_60D', wet='CLEAR', tear='CLEAR', cuff=0, toe='OFF', pipe=False,
              overrides=None, bare=False):
        if o.get(a.toe_web.CLOSED) or st.open_toe_piping:
            assert ops.set_open_toe_preset(mode='OFF')=={'FINISHED'}
        o.hide_render = False
        painted = local_wetness(wet)
        assert ops.switch_preset(preset=preset) == {'FINISHED'}
        node = a.get_stocking_shader_group_node(o)
        target = m.get_factory_defaults(preset,'CYCLES')
        assert target
        for k,v in target.items():
            node.inputs[k].default_value = v
        a.set_cuff_height_on_object(o,target[m.CUFF_TOP])
        values = {getattr(m,k,k):v for k,v in (overrides or {}).items()}
        for k in (m.DENIER,m.COLOR):
            if k in values:
                target[k] = values[k]
                node.inputs[k].default_value = values[k]
        if m.DENIER in target:
            assert abs(node.inputs[m.DENIER].default_value-target[m.DENIER]) < 1e-5
        st.open_toe_piping = pipe
        if toe != 'OFF':
            assert ops.set_open_toe_preset(mode=toe) == {'FINISHED'}
            target[m.OPEN_TOE], target[m.OPEN_TOE_STYLE] = {'THONG':(.5,1),'SANDAL':(.48,0)}[toe]
        assert ops.set_cuff_style(style=cuff) == {'FINISHED'}
        target[m.CUFF_STYLE] = cuff
        if wet != 'CLEAR':
            assert ops.apply_wet_preset(preset=wet) == {'FINISHED'}
            target.update(m.WET_SCENE_PRESETS[wet][1])
        if tear != 'CLEAR':
            assert ops.apply_tear_preset(preset=tear) == {'FINISHED'}
            target.update(m.TEAR_SCENE_PRESETS[tear][1])
        node = a.get_stocking_shader_group_node(o)
        for k,v in values.items():
            node.inputs[k].default_value = v
        target.update(values)
        bpy.context.view_layer.update()
        assert m.identify_material(o.active_material) == (preset,'CYCLES')
        inputs = {}
        for k,v in target.items():
            read = node.inputs[k].default_value
            inputs[k] = tuple(read) if hasattr(read,'__len__') else read
            assert np.allclose(inputs[k],v,atol=1e-5), (k,inputs[k],v)

        return dict(model_id=i,source_sha256=modelhash,preset=preset,inputs=inputs,denier=inputs.get(m.DENIER),
                    mask_vertices=painted,wet=wet,tear=tear,cuff=cuff,toe=toe,pipe=pipe,
                    shoe_last=bool(o.data.attributes.get(a.toe_web.SHOE)),schema=m.BUILDER_VERSION)

    recipes = {
        'velvet':dict(preset='WHITE_60D'),
        'matte':dict(preset='MATTE_FLESH'),
        'knit':dict(),
        'sheer':dict(preset='WHITE_15D'),
        'oil':dict(preset='OIL_BLACK'),
        'purple':dict(preset='OIL_BLACK',overrides={'COLOR':(.11,.01,.24,1),'DENIER':34,'油亮清漆强度':.42,'油光柔度':.16}),
        'honey':dict(preset='OIL_FLESH'),
        'pearl':dict(preset='PEARL_BLACK'),
        'champagne':dict(preset='PEARL_FLESH'),
        'net':dict(preset='FISHNET'),
        'ombre':dict(overrides={'OMBRE_STRENGTH':1.,'OMBRE_COLOR':(.205,.061,.265,1),'OMBRE_DENIER_SCALE':1.25}),
        'lace':dict(cuff=1),
        'stripe':dict(cuff=2),
        'double':dict(cuff=2,overrides={'STRIPE_COUNT':2}),
        'seam':dict(overrides={'DENIER':32,'BACK_SEAM_STRENGTH':.98}),
        'cuban':dict(overrides={'DENIER':32,'BACK_SEAM_STRENGTH':.98,'CUBAN_HEEL':.96}),
        'wade':dict(preset='WHITE_60D',wet='WADE',overrides={'WET_WADE_HEIGHT':.34}),
        'rain':dict(wet='RAIN'),
        'splash':dict(preset='BLACK_60D',wet='SPLASH',overrides={'WET_RAIN_DENSITY':0.,'WET_TRANSLUCENCY':.70}),
        'sweat':dict(preset='WHITE_60D',wet='SWEAT',overrides={'WET_RAIN_DENSITY':0.,'WET_GLOSS':.44,'WET_STAIN_AMOUNT':.78}),
        'snag':dict(tear='SNAG'),
        'ladder':dict(tear='LADDER'),
        'rip':dict(tear='RIP'),
        'sandal':dict(toe='SANDAL',pipe=True,overrides={'DENIER':30}),
        'thong':dict(toe='THONG',pipe=True),
        'blackwet':dict(wet='WADE',overrides={'WET_WADE_HEIGHT':.34}),
        'oil34':dict(preset='OIL_BLACK',overrides={'DENIER':34,'油亮清漆强度':.42,'油光柔度':.16}),
    }

    groups='thong sandal lace stripe double ombre seam cuban wade blackwet rain splash sweat snag ladder rip purple oil34 velvet matte'.split()
    gray=False
    cam = add('Catalogue',bpy.data.cameras.new('Ortho'))
    s.camera = cam
    cam.data.type = 'ORTHO'
    cam.data.clip_start = .001
    lights = []


    def lamp(name, kind, energy, offset, width, height=0, color=(1,1,1)):
        ob = add(name,bpy.data.lights.new(name,kind))
        data = ob.data
        data.energy = energy
        data.color = color
        if kind == 'SUN':
            data.angle = width
        else:
            data.shape = 'ELLIPSE'
            data.size, data.size_y = width, height
        lights.append((ob,Vector(offset)))


    reference_lights = dance and original
    if reference_lights:
        ref=root/'handoff_assets/test_scene/Cyrene_Silk_V32_SmoothNormals_EEVEE_v5.2_LTS.blend'
        with bpy.data.libraries.load(str(ref),link=False) as (lib,loaded):
            loaded.objects=['Key_Light','Fill_Light','Rim_Light']
            loaded.worlds=['StudioWorld']
        s.world=loaded.worlds[0]
        s.view_settings.look='AgX - Punchy'
        s.view_settings.exposure=-.1
        for ob in loaded.objects:
            assert ob.type=='LIGHT' and ob.data.type=='AREA' and not ob.hide_render
            s.collection.objects.link(ob)
            lights.append((ob,None))
        assert [ob.data.energy for ob,_ in lights]==[58,18,46]
        print('THREE POINT',ref,[(ob.name,ob.data.energy,ob.data.size) for ob,_ in lights],flush=True)
    else:
        lamp('Daylight','SUN',1.85 if gray else .48,(-.70,.80,1),.55)
    if not gray and not reference_lights:
        lamp('Key','AREA',22,(-.54,.61,.29),.38,1.12,(1,.961,.926))
        lamp('Panel','AREA',15,(.5,-.32,.16),.29,1.12,(.84,.92,1))

    floor_height = float(p[:,2].min())-.0002
    bpy.ops.mesh.primitive_plane_add(size=64,location=(0,0,floor_height))
    ground = bpy.context.object
    if reference_lights:
        ground.hide_render=True
    ground.data.materials.append(solid('Studio seamless',(.38,.415,.47),.85))
    ground.select_set(False)
    o.select_set(True)
    bpy.context.view_layer.objects.active = o

    views={
        'front': ((0,.025,.50),(0,-1,.055),1.138,1.72),
        'side': ((.114,.043,.50),(1,0,.055),1.138,1.72),
        'back': ((0,.025,.50),(0,1,.055),1.138,1.72),
        'detail': (([.113,.124,.124,.124,.124][i],.076,.394),(.26,-1,.09),.015,.18),
        'toe': ((.12,.014,.081),(.24,-1,.99),.248,.55),
    }
    def shot(tag, view, size, samples, params, lighting='studio'):
        center, direction, span, distance = views[view]
        aim, axis = Vector(center),Vector(direction).normalized()
        cam.location = aim + axis * distance
        cam.rotation_euler = axis.to_track_quat('Z','Y').to_euler()
        cam.data.ortho_scale = span
        right = Vector((-direction[1],direction[0],0)).normalized()
        toward = Vector((direction[0],direction[1],0)).normalized()
        rig = []
        for ob,offset in lights:
            if reference_lights:
                lighting='test_scene_three_point'
                rig.append((ob.name,tuple(ob.location),tuple(ob.rotation_euler),ob.data.energy,
                            ob.data.size,tuple(ob.data.color)))
                continue
            x,y,z = offset
            delta = x*right + y*toward + Vector((0,0,z))
            ob.location = Vector((0,.03,.48))+delta
            ob.rotation_euler = (-delta).to_track_quat('-Z','Y').to_euler()
            if ob.name == 'Key':
                ob.data.size = {'strip':.095,'wide':.74}.get(lighting,.38)
            rig.append((ob.name,tuple(ob.location),tuple(ob.rotation_euler),ob.data.energy,
                        ob.data.size if ob.data.type=='AREA' else ob.data.angle))
        s.render.resolution_x, s.render.resolution_y = size
        s.cycles.samples = samples
        bpy.context.view_layer.update()
        path = out / (tag+'.png')
        from cyrene_silk_oneclick.cycles_gpu52 import check_device
        assert s.render.engine == 'CYCLES' and api == 'CUDA'
        check_device(s, api)
        assert not any(d.use and d.type=='CPU' for d in bpy.context.preferences.addons['cycles'].preferences.devices)
        assert not path.exists()
        s.render.filepath = str(path)
        start = time.monotonic()
        assert bpy.ops.render.render(write_still=True) == {'FINISHED'} and path.is_file()
        rec = dict(file=path.name, version=bpy.app.version, engine=s.render.engine, device=api,
                   package=digest, module=a.__file__, frame=s.frame_current, target=str(paths[i].relative_to(root)),
                   view=view, camera=[list(row) for row in cam.matrix_world], span=span, distance=distance,
                   lighting=lighting, rig=rig, transform=s.view_settings.view_transform,look=s.view_settings.look,
                   exposure=s.view_settings.exposure, gamma=s.view_settings.gamma, samples=samples,
                   dimensions=size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), **params)
        with (out/'images.jsonl').open('a',encoding='utf8') as stream:
            print(json.dumps(rec,ensure_ascii=False),file=stream)
        print('SHOT',tag,round(time.monotonic()-start,2),flush=True)



    outer.hide_render=True
    if dance:clip.inspect=inspect
    if dance:clip.scene(s,outer,cam,lights,a,st,body,rest,out)
    if motion:
        clip.render(setup,recipes,shot,views,ground,ops)
        print('RENDER DONE',flush=True)

    # Use the original heel and shoe layers for the three orthographic views.
    # Foot details also have a shoe-off diagnostic image when the shoe covers the insert.
    x=[.108,.118,.118,.116,.116][i]
    z=[.869,.904,.904,.89,.89][i]
    views.update({
     'cuff':((x,.026,z),(.23,-1,.08),.185,.44),
     'seam':((x,.11,.457),(.04,1,.05),.080,.30),
     'cuban':((x,.102,.143),(.47,1,.18),.231,.46),
     'ombre':((x,.045,.476),(.21,-1,.08),.451,.7),
     'wade':((x,.075,.36),(.32,-1,.07),.173,.37),
     'water':((x,.070,.248),(.22,-1,.07),.165,.37),
     'splash':((x,.051,.435),(.53,-1,.06),.188,.38),
     'sweat':((x,.067,.661),(.16,1,.06),.202,.44),
     'rain':((x,.062,.404),(.42,-1,.12),.084,.32),
     'sheen':((x,.046,.52),(.72,-1,.06),.242,.39),
     'foot':((.119,.014,.078),(.24,-.77,1),.228,.46),
     'bridge':((.12,-.013,.047),(.08,-.69,1),.164,.39),
     'flex':((.119,.051,.153),(.87,-.72,.63),.335,.53),
    })
    def pixels(tag):
        im=bpy.data.images.load(str(out/(tag+'.png')),check_existing=False)
        buf=np.empty(4*im.size[0]*im.size[1],np.float32)
        im.pixels.foreach_get(buf)
        pic=buf.reshape(im.size[1],im.size[0],4)[:,:,:3].mean(2)
        bpy.data.images.remove(im)
        return pic
    def damaged(label):
        # Find the strongest actual changed patch on the rendered garment, then
        # shoot a dedicated closeup with the same orthographic axis.
        scores=[]
        for side in ('front','back','side'):
            d=np.abs(pixels(label+'_'+side)-pixels('knit_'+side))
            h,w=d.shape
            R={'ladder':14,'snag':6,'rip':18}[label]
            score=np.zeros_like(d)
            for off in range(-R,R+1):
                score+=np.roll(d,off,axis=0 if label!='snag' else 1)
            score[:int(.27*h),:]=0
            score[int(.777*h):,:]=0
            score[:,:int(.17*w)]=score[:,int(.83*w):]=0
            yy,xx=np.unravel_index(score.argmax(),d.shape)
            scores.append((score[yy,xx],side,xx,yy))
        _,view,xx,yy=max(scores)
        center,axis,span,distance=views[view]
        rot=Vector(axis).to_track_quat('Z','Y')
        aim=Vector(center)+rot@Vector(((xx+.5-w*.5)*span/h,(yy+.5-h*.5)*span/h,0))
        views[label]=(tuple(aim),axis,dict(snag=.075,ladder=.216,rip=.267)[label],distance)
        return label

    modes={'lace':'cuff','stripe':'cuff','double':'cuff','blackwet':'wade','wade':'wade',
           'purple':'sheen','oil34':'sheen','velvet':'detail','matte':'detail',
           'sandal':'foot','thong':'bridge'}
    choices=[] if motion else args[4:] or groups
    if any(name in choices for name in ['ladder','snag','rip']):choices=['knit']+choices
    if not motion:pose(0,0,1)
    for name in choices:
        params=setup(**recipes[name])
        params['name']=name
        print('RECIPE',name,params['denier'],params['shoe_last'],flush=True)
        for angle in ('front','side','back'):
            shot(name+'_'+angle,angle,(448,896),12,params)
        if name=='knit':continue
        macro=modes.get(name,name)
        if name in ('rip','snag','ladder'):macro=damaged(name)
        if name=='thong' and i in (1,2):
            rest.hide_render=True
            views['bridge']=((.12,-.006,.05),(.6,-1,.52),.18,.36)
        shot(name+'_detail',macro,(640,640),18,params)
        rest.hide_render=False
        if name=='thong':
            pose(-22,0,9)
            rest.hide_render=False
            shot(name+'_flex','flex',(576,576),14,params)
            rest.hide_render=False
            pose(0,0,1)
    print('RENDER END',i,flush=True)
