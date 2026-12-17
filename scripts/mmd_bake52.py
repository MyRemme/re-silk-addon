"""Bake Blender MMD Tools IK and Bullet to armature-space deformation matrices."""
import bpy,os,sys,json,time,hashlib
from pathlib import Path
from mathutils import Vector,Matrix
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pmx52_source import root,paths,np
sys.path.insert(0,str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/extensions/blender_org'))
import mmd_tools
mmd_tools.register()
out=root/'handoff_assets/renders/v24_rework/mmd52'
i=int(sys.argv[-1])
s=bpy.context.scene
s.render.fps=30
s.frame_start=1
s.frame_end=64
s.frame_set(1)
def log(*a):print('TEST',*a,flush=True)
log('import',paths[i])
assert bpy.ops.mmd_tools.import_model(filepath=str(paths[i]),types={'ARMATURE','PHYSICS'},scale=.1,rename_bones=False,fix_bone_order=False)=={'FINISHED'}
arm=next(o for o in s.objects if o.type=='ARMATURE')
b=arm.pose.bones
log('arm',len(b),arm.matrix_world,[j.name for j in b if 'ＩＫ' in j.name][:15])
bpy.context.view_layer.objects.active=arm
arm.select_set(True)
log('build',bpy.ops.mmd_tools.build_rig())
w=s.rigidbody_world
log('built',w.enabled,len(w.collection.objects),len(w.constraints.objects))
for k in ('左足ＩＫ','左つま先ＩＫ','左足首D','左足首','センター','左足先EX'):
 j=b[k];log(k,list(j.head),j.parent.name,[(c.type,c.mute) for c in j.constraints])
log('IK',[(j.name,c.subtarget,c.influence,c.mute) for j in b for c in j.constraints if c.type=='IK'])

from math import radians
ik=[c for j in b for c in j.constraints if c.type=='IK' and not c.mute and c.influence>.9]
assert len(ik)>=4 and w.enabled
w.point_cache.frame_start=1
w.point_cache.frame_end=s.frame_end
w.substeps_per_frame=6
w.solver_iterations=15
dynamic=[j for j in w.collection.objects if j.rigid_body and j.rigid_body.type=='ACTIVE' and not j.rigid_body.kinematic]
assert dynamic
# Local bone channels use the imported rest axes.
def move(k,v,rx=0,rz=0):
 j=b[k]
 axes=j.bone.matrix_local.to_3x3()
 j.location=axes.inverted()@Vector(v)
 j.rotation_mode='QUATERNION'
 j.rotation_quaternion=(axes.inverted()@Matrix.Rotation(radians(rz),3,'Z')@Matrix.Rotation(radians(rx),3,'X')@axes).to_quaternion()
 for ch in ('location','rotation_quaternion'): j.keyframe_insert(ch,frame=f)
for f,x,z,side,h,advance,rot,turn,curl in (
 (1,0,0,'',0,0,0,0,0),(7,0,0,'',0,0,0,0,0),(12,-.026,-.032,'左',.045,.038,7,4,3),
 (19,-.043,-.055,'左',.187,.165,-19,13,11),(25,-.02,-.04,'左',.105,.12,18,5,-6),
 (30,0,-.025,'',0,0,0,0,0),(35,.028,-.04,'右',.065,.04,10,-7,3),
 (41,.043,-.055,'右',.174,.16,-17,-12,10),(46,.023,-.038,'右',.082,.095,15,-6,-5),
 (50,0,-.025,'',0,0,0,0,0),(56,0,-.155,'',0,0,0,0,0),(64,0,0,'',0,0,0,0,0)):
 move('センター',(x,-.32*z,z))
 for d in '左右':
  active=d==side
  move(d+'足ＩＫ',(0,-advance,h) if active else (0,0,0),rot if active else 0,turn if active else 0)
  move(d+'つま先ＩＫ',(0,0,.002*curl if active else 0))
  move(d+'足先EX',(0,0,0),curl if active else 0)
names=[j.name for j in b]
inv=[j.bone.matrix_local.inverted_safe() for j in b]
matrices=[];records=[];xyz=[]
for frame in range(1,65):
 s.frame_set(frame)
 ctx=bpy.context.evaluated_depsgraph_get()
 pb=arm.evaluated_get(ctx).pose.bones
 matrices.append(np.array([pb[k].matrix@iv for k,iv in zip(names,inv)],dtype='f'))
 xyz.append(np.array([j.evaluated_get(ctx).matrix_world.translation for j in dynamic],dtype='f'))
 err=[(pb[d+'足首D'].head-pb[d+'足ＩＫ'].head).length*1000 for d in '左右']
 records.append(dict(frame=frame,ik_mm=err,ankles=[list(pb[d+'足首D'].head) for d in '左右'],physics_delta=float(np.linalg.norm(xyz[-1]-xyz[0],axis=1).max())))
 if frame%8==0:log(records[-1])
assert np.isfinite(matrices).all() and np.isfinite(xyz).all()
np.savez(out/f'rig{i}.npz',mat=matrices,names=names,xyz=xyz)
(out/f'rig{i}.json').write_text(json.dumps(dict(model=paths[i].name,sha256=hashlib.sha256(paths[i].read_bytes()).hexdigest(),ik=len(ik),bodies=len(w.collection.objects),active=len(dynamic),constraints=len(w.constraints.objects),frames=records),ensure_ascii=False),encoding='utf8')
log('BAKED',i,len(dynamic),max(max(r['ik_mm']) for r in records))
