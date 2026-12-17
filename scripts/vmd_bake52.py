"""Blender 5.2 MMD Tools full dance, Bullet clothing and IK capture."""
import sys,os,json,hashlib,math
from pathlib import Path
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pmx52_source import paths,root,pmx
sys.path.insert(0,str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/extensions/blender_org'))
import mmd_tools
mmd_tools.register()
i=int(sys.argv[-1])
out=root/'handoff_assets/renders/v24_rework/dance52'
if os.environ.get('RE_ORIGINAL_VMD')=='1':
 out=out/'original'
 out.mkdir(exist_ok=True)
assert '--clearance' not in sys.argv
vmd=next(Path('D:/工程文件/Blender/10-6').rglob('大长腿小蛮腰.vmd'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def log(*a):print('DANCE',*a,flush=True)
s=bpy.context.scene
s.render.fps=30
s.frame_start=1
s.frame_end=247
s.frame_set(1)
assert not (out/f'rig{i}.npz').exists()
log('PMX',i,sha(paths[i]),sha(vmd))
assert bpy.ops.mmd_tools.import_model(filepath=str(paths[i]),types={'ARMATURE','PHYSICS'},scale=.1,rename_bones=False,fix_bone_order=False)=={'FINISHED'}
arm=next(o for o in s.objects if o.type=='ARMATURE')
b=arm.pose.bones
for j in bpy.context.selected_objects:j.select_set(False)
bpy.context.view_layer.objects.active=arm
arm.select_set(True)
assert bpy.ops.mmd_tools.import_vmd(filepath=str(vmd),scale=.1,margin=20,bone_mapper='PMX',update_scene_settings=False)=={'FINISHED'}
action=arm.animation_data.action
log('ACTION',action.name,action.frame_range[:])
s.frame_set(1)
bpy.context.view_layer.objects.active=arm
assert bpy.ops.mmd_tools.build_rig()=={'FINISHED'}
w=s.rigidbody_world
w.point_cache.frame_start=1
w.point_cache.frame_end=s.frame_end
w.substeps_per_frame=6
w.solver_iterations=15
dynamic=[j for j in w.collection.objects if j.rigid_body and j.rigid_body.type=='ACTIVE' and not j.rigid_body.kinematic]
assert w.enabled and len(w.collection.objects)==len(pmx.load(str(paths[i])).rigids) and len(dynamic)>0
names=[j.name for j in b]
inv=[j.bone.matrix_local.inverted_safe() for j in b]
mats=[];records=[];xyz=[]
log('WORLD',len(dynamic),len(w.constraints.objects))
for f in range(1,s.frame_end+1):
 s.frame_set(f)
 ctx=bpy.context.evaluated_depsgraph_get()
 pb=arm.evaluated_get(ctx).pose.bones
 pos=np.array([j.evaluated_get(ctx).matrix_world.translation for j in dynamic],dtype='f')
 assert np.isfinite(pos).all() and np.abs(pos).max()<25,(f,np.abs(pos).max())
 if f==16:log('WARM',np.max(np.abs(pos)))
 if f<21:continue
 active=[c.subtarget for j in pb for c in j.constraints if c.type=='IK' and not c.mute and c.influence>.9]
 assert all(d+suffix in active for d in '左右' for suffix in ('足ＩＫ','つま先ＩＫ')),(f,active)
 mat=np.array([pb[k].matrix@iv for k,iv in zip(names,inv)],dtype='f')
 assert np.isfinite(mat).all()
 xyz.append(pos);mats.append(mat)
 err=[(pb[d+'足首D'].head-pb[d+'足ＩＫ'].head).length*1000 for d in '左右']
 knees=[math.degrees((pb[d+'ひざD'].head-pb[d+'足D'].head).angle(pb[d+'足首D'].head-pb[d+'ひざD'].head)) for d in '左右']
 records.append(dict(frame=f-20,vmd=f-21,ik_mm=err,angles=knees,ankles=[list(pb[d+'足首D'].head) for d in '左右'],physics_delta=float(np.linalg.norm(pos-xyz[0],axis=1).max())))
 if len(records)%20==0:log(len(records),err,knees)
meta=dict(clearance=None,model=paths[i].name,sha256=sha(paths[i]),motion=vmd.name,vmd_sha=sha(vmd),ik=4,bodies=len(w.collection.objects),active=len(dynamic),constraints=len(w.constraints.objects),frames=records,version=bpy.app.version,clothing=[j.name for j in dynamic])
(out/f'rig{i}.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf8')
np.savez(out/f'rig{i}.npz',mat=mats,names=names,xyz=xyz)
log('DONE',i,len(records),np.max([d['angles'] for d in records]),np.max([d['ik_mm'] for d in records]))
# Bullet constraint objects must be released before the bodies they reference.
w.enabled=False
constraints=list(w.constraints.objects)
bpy.data.batch_remove(ids=constraints)
log('RELEASED',len(constraints))
