"""Optional, reversible clearance for a skinned lower body and separate footwear."""
import bpy
import math
import uuid
from mathutils.bvhtree import BVHTree

KNEE='RE_MMD_Knee'
SHOE='RE_MMD_Shoe'
HIP='RE_MMD_Thigh'
ANKLE='RE_MMD_Ankle'
EXTRA=(SHOE+'_Refine',SHOE+'_Finish')
FIT_NAMES=('RE_Contact_Field',*EXTRA,ANKLE,KNEE,KNEE+'左',KNEE+'右',HIP,SHOE,'RE_MMD_Lining')

TAG='re_silk_mmd_owner'

_KNEE_CHAINS = {
    '左': (
        ('左足D', '左ひざD', '左足首D'),
        ('左足', '左ひざ', '左足首'),
        ('thigh.L', 'shin.L', 'foot.L'),
        ('DEF-thigh.L', 'DEF-shin.L', 'DEF-foot.L'),
        ('LeftUpLeg', 'LeftLeg', 'LeftFoot'),
        ('J_Bip_L_UpperLeg', 'J_Bip_L_LowerLeg', 'J_Bip_L_Foot'),
        ('mixamorig:LeftUpLeg', 'mixamorig:LeftLeg', 'mixamorig:LeftFoot'),
    ),
    '右': (
        ('右足D', '右ひざD', '右足首D'),
        ('右足', '右ひざ', '右足首'),
        ('thigh.R', 'shin.R', 'foot.R'),
        ('DEF-thigh.R', 'DEF-shin.R', 'DEF-foot.R'),
        ('RightUpLeg', 'RightLeg', 'RightFoot'),
        ('J_Bip_R_UpperLeg', 'J_Bip_R_LowerLeg', 'J_Bip_R_Foot'),
        ('mixamorig:RightUpLeg', 'mixamorig:RightLeg', 'mixamorig:RightFoot'),
    ),
}


def find_knee_chain(rig, side):
    for names in _KNEE_CHAINS.get(side, ()):
        bones = [rig.data.bones.get(name) for name in names]
        if all(bones):
            return bones
    return None


def has_fit_data(obj):
    if obj is None or obj.type != 'MESH':
        return False
    return bool(obj.get(TAG)) or any(
        obj.modifiers.get(n) or obj.vertex_groups.get(n) for n in FIT_NAMES
    )


def remove(obj, *, force=False):
    if TAG not in obj and not force:
        return
    for name in FIT_NAMES:
        m = obj.modifiers.get(name)
        if m:
            ng = m.node_group if m.type == 'NODES' else None
            if name in (KNEE + '左', KNEE + '右'):
                m.driver_remove('iterations')
            obj.modifiers.remove(m)
            if ng and ng.get('re_mmd_fit') and not ng.users:
                bpy.data.node_groups.remove(ng)
        if name != 'RE_MMD_Lining':
            group = obj.vertex_groups.get(name)
            if group:
                obj.vertex_groups.remove(group)
    if TAG in obj:
        del obj[TAG]

def clear(owner):
    for item in list(bpy.data.objects):
        if item.get(TAG)==owner and owner:remove(item)

def knee(obj,source):
    from . import POSE_REFIT_MOD
    z=[v.co.z for v in source.data.vertices]
    low,top=min(z),max(z)
    transform=source.matrix_world.inverted_safe()@obj.matrix_world
    points=[transform@v.co for v in obj.data.vertices]
    rig=next((m.object for m in source.modifiers if m.type=='ARMATURE' and m.object),None)
    def _place_before_refit(name):
        if obj.modifiers.get(POSE_REFIT_MOD):
            target=obj.modifiers.find(POSE_REFIT_MOD)
            if hasattr(obj.modifiers,'move'):obj.modifiers.move(len(obj.modifiers)-1,target)
            else:
                with bpy.context.temp_override(object=obj,active_object=obj):
                    bpy.ops.object.modifier_move_to_index(modifier=name,index=target)

    def _add_weighted_group(name,weight):
        group=obj.vertex_groups.new(name=name)
        for idx,pt in enumerate(points):
            value=weight(pt,(pt.z-low)/(top-low))
            if value>0:group.add([idx],min(1.,value),'REPLACE')
        return group

    def corrective(name,iterations,factor,weight):
        group=_add_weighted_group(name,weight)
        mod=obj.modifiers.new(name,'CORRECTIVE_SMOOTH')
        mod.vertex_group=group.name
        mod.smooth_type='LENGTH_WEIGHTED'
        mod.rest_source='ORCO'
        mod.factor=factor
        mod.iterations=iterations
        mod.use_pin_boundary=True
        _place_before_refit(name)
        return mod

    def smooth(name,iterations,weight):
        group=_add_weighted_group(name,weight)
        mod=obj.modifiers.new(name,'SMOOTH')
        mod.vertex_group=group.name
        mod.factor=.55
        mod.iterations=iterations
        _place_before_refit(name)
        return mod

    def region(h):return (.206-abs(h-.57))/.08
    corrective(KNEE,14,.65,lambda p,h:region(h))
    smooth(ANKLE,4,lambda p,h:min((h-.11)/.035,(.245-h)/.045))
    if not rig:return
    # Use the animated hip-to-ankle distance. Bone rolls and IK controls may
    # differ between PMXs, so do not assume a particular Euler channel.
    # Apply a C1-smooth raised-cosine x smoothstep bell strictly to the
    # posterior knee crease after volume-preserving CORRECTIVE_SMOOTH so deep
    # flexion clears back-of-knee folds without thigh shrinkage or calf steps.
    for side in '左右':
        bones = find_knee_chain(rig, side)
        if not bones:
            continue
        hip,k,ankle=[source.matrix_world.inverted_safe()@rig.matrix_world@b.head_local for b in bones]
        span=sum((rig.matrix_world.to_3x3()@(b.head_local-c.head_local)).length for b,c in zip(bones,bones[1:]))
        if span<=0:continue
        kh=(k.z-low)/(top-low)
        def fold(p,h,_k=k,_kh=kh):
            if p.x*_k.x<=0:return 0.
            dh=(h-_kh)/(.23 if h>=_kh else .25)
            if abs(dh)>=1.:return 0.
            hv=(.5*(1.+math.cos(math.pi*dh)))**.75
            back=(p.y-_k.y)/(top-low)
            t=max(0.,min(1.,(back+.002)/.074))
            bw=t*t*(3.-2.*t)
            return hv*bw
        mod=smooth(KNEE+side,1,fold)
        curve=mod.driver_add("iterations")
        drv=curve.driver
        var=drv.variables.new()
        var.type='LOC_DIFF'
        var.name='reach'
        for t,b in zip(var.targets,(bones[0],bones[2])):
            t.id=rig
            t.bone_target=b.name
            t.transform_space='WORLD_SPACE'
        drv.expression=f"1 + min(190,max(0,(0.90-reach/{span:.9g})*420))"
    # Keep the extra relaxation local to the medial upper thigh (hidden crotch clearance).
    smooth(HIP,32,lambda p,h:min((h-.81)/.09,(.086-abs(p.x)/(top-low))/.055))

def clearance(obj,body,height,group,gap,name=SHOE):
    tree=bpy.data.node_groups.new(SHOE,'GeometryNodeTree')
    tree['re_mmd_fit']=1
    for side in ('INPUT','OUTPUT'):
        if bpy.app.version<(4,0,0):
            (tree.inputs if side=='INPUT' else tree.outputs).new('NodeSocketGeometry','Geometry')
            continue
        tree.interface.new_socket(name='Geometry',in_out=side,socket_type='NodeSocketGeometry')
    link=tree.links.new
    def node(kind,x,y):
        n=tree.nodes.new(kind)
        n.location=(x,y)
        return n
    src=node('GeometryNodeObjectInfo',-1350,0)
    src.transform_space='RELATIVE'
    src.inputs['Object'].default_value=body
    pos=node('GeometryNodeInputPosition',-1350,-300).outputs[0]
    normal=node('GeometryNodeInputNormal',-1350,-500).outputs[0]
    def sample(field,y):
        n=node('GeometryNodeSampleNearestSurface',-1080,y)
        n.data_type='FLOAT_VECTOR'
        link(src.outputs['Geometry'],n.inputs['Mesh'])
        link(field,next(k for k in n.inputs if k.name=='Value' and k.enabled))
        return next(k for k in n.outputs if k.name=='Value' and k.enabled)
    def calc(op,x,y,a,b=None,vector=False):
        n=node('ShaderNodeVectorMath' if vector else 'ShaderNodeMath',x,y)
        n.operation=op
        for slot,val in [(n.inputs[0],a),(n.inputs['Scale'] if op=='SCALE' else n.inputs[1],b)]:
            if val is None:continue
            if isinstance(val,(int,float)):slot.default_value=val
            else:link(val,slot)
        return n.outputs['Value'] if op in ('DOT_PRODUCT','LENGTH') else n.outputs[0]
    delta=calc('SUBTRACT',-845,-40,pos,sample(pos,0),True)
    axis=calc('NORMALIZE',-845,-340,sample(normal,-300),None,True)
    dot=calc('DOT_PRODUCT',-640,-300,delta,axis,True)
    dist=calc('LENGTH',-640,-60,delta,None,True)
    amt=calc('MAXIMUM',-240,-320,0,calc('SUBTRACT',-440,-320,gap*height,dot))
    limit=calc('LESS_THAN',-440,-60,dist,.019*height)
    use=node('GeometryNodeInputNamedAttribute',-430,200)
    use.data_type='FLOAT'
    use.inputs['Name'].default_value=group.name
    weight=next(s for s in use.outputs if s.name=='Attribute' and s.enabled)
    fac=calc('MULTIPLY',-220,0,limit,weight)
    ofs=calc('SCALE',200,-300,axis,calc('MULTIPLY',0,-30,fac,amt),True)
    apply=node('GeometryNodeSetPosition',460,260)
    link(node('NodeGroupInput',180,260).outputs[0],apply.inputs[0])
    link(ofs,apply.inputs['Offset'])
    link(apply.outputs[0],node('NodeGroupOutput',700,260).inputs[0])
    obj.modifiers.new(name,'NODES').node_group=tree

def shoes(obj,body):
    # Restrict the wrap to an inner lining in rest space. Leave heel tips and far trim alone.
    p=[v.co.copy() for v in body.data.vertices]
    surface=BVHTree.FromPolygons(p,[f.vertices[:] for f in body.data.polygons])
    transform=body.matrix_world.inverted_safe()@obj.matrix_world
    low=min(v.z for v in p)
    h=max(v.z for v in p)-low
    group=obj.vertex_groups.new(name=SHOE)
    skip={f.material_index for f in obj.data.polygons if f.material_index<len(obj.data.materials) and obj.data.materials[f.material_index] and 'nail' in obj.data.materials[f.material_index].name.lower()}
    nails={idx for f in obj.data.polygons if f.material_index in skip for idx in f.vertices}
    for v in obj.data.vertices:
        if v.index in nails:continue
        pt=transform@v.co
        if pt.z>low+h*.34:continue
        nearest,n,_,distance=surface.find_nearest(pt,h*.08)
        if nearest is None:continue
        strength=min(1.,(h*.08-distance)/(h*.03))
        group.add([v.index],strength,'REPLACE')
    lengths=[(transform.to_3x3()@(obj.data.vertices[e.vertices[0]].co-obj.data.vertices[e.vertices[1]].co)).length for e in obj.data.edges]
    original=BVHTree.FromPolygons([transform@v.co for v in obj.data.vertices],[f.vertices[:] for f in obj.data.polygons])
    embedded=len(original.overlap(surface))>100
    if max(lengths,default=0)>.048*h:
        sub=obj.modifiers.new('RE_MMD_Lining','SUBSURF')
        sub.subdivision_type='SIMPLE'
        sub.levels=sub.render_levels=3 if embedded else 2
    gap=.00435 if embedded else .0027
    if bpy.app.version < (4, 4, 0) and embedded:
        gap=.0062
    clearance(obj,body,h,group,gap)
    # Re-sample after moving a buried lining. In older releases the
    # nearest surface may initially be the opposite wall of a narrow crease.
    if bpy.app.version < (4, 4, 0) and embedded:
        for name,step in zip(EXTRA,(.0046,.0035)):
            clearance(obj,body,h,group,step,name)

def apply(obj,body,items):
    members=[obj,body,*items]
    for item in members:
        editable=all(getattr(block, 'is_editable', block.library is None)
                     for block in (item, item.data))
        if not item.data.vertices or not editable or item.data.users>1:
            raise ValueError('请先将腿部和鞋饰设为独立可编辑的网格')
        if TAG in item or any(item.modifiers.get(n) or item.vertex_groups.get(n)
                              for n in FIT_NAMES):
            raise ValueError('已存在动态修正或同名数据，请先移除')
    if not body.modifiers or not any(m.type=='ARMATURE' for m in body.modifiers):
        raise ValueError('需要已绑定骨架的独立腿部网格')
    if not body.dimensions.z or body.dimensions.z>obj.dimensions.z*1.45:
        raise ValueError('请使用独立腿部素体，避免将修正应用到整个角色')
    token=uuid.uuid4().hex
    try:
        for item in members:item[TAG]=token
        for item in (obj,body):knee(item,body)
        for item in items:shoes(item,body)
        from .surface_contact import add_field
        for item in members:add_field(item,body)
    except Exception:
        clear(token)
        raise


def _cutout_state(obj):
    from . import get_stocking_shader_group_node, materials, toe_web
    node = get_stocking_shader_group_node(obj)
    opening = (
        float(node.inputs[materials.OPEN_TOE].default_value)
        if node is not None and materials.OPEN_TOE in node.inputs
        else 0.0
    )
    style = (
        round(node.inputs[materials.OPEN_TOE_STYLE].default_value)
        if node is not None and materials.OPEN_TOE_STYLE in node.inputs
        else 0
    )
    if obj.get(toe_web.CLOSED) or (opening > 0.005 and style >= 1):
        return 'THONG', opening
    if opening > 0.005 and style == 0:
        return 'SANDAL', opening
    return 'OFF', opening


def _fit_targets(context, obj, body):
    token = obj.get(TAG)
    shoes = [
        ob for ob in context.scene.objects
        if ob.type == 'MESH' and ob.get(TAG) == token and ob not in (body, obj)
    ]
    clothes = [
        ob for ob in context.selected_objects
        if ob.type == 'MESH' and ob not in (body, obj, *shoes)
    ]
    return shoes, clothes


class CYRENE_SILK_OT_mmd_fit(bpy.types.Operator):
    bl_idname='cyrene_silk.mmd_fit'
    bl_label='MMD 动态贴合'
    bl_description='先选独立鞋饰，最后选闭趾袜体。为腿部与袜体增加膝部平滑，为选中鞋饰增加间距。再次点击或在残留素体/鞋饰上点击可移除'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        return context.mode=='OBJECT' and context.object is not None and context.object.type=='MESH'

    def execute(self,context):
        from . import POSE_REFIT_MOD,toe_web
        obj=context.object
        if obj.get(TAG):
            clear(obj[TAG])
            self.report({'INFO'},'已移除 MMD 动态贴合修改器与标记')
            return {'FINISHED'}
        if has_fit_data(obj):
            remove(obj,force=True)
            self.report({'INFO'},'已清理残留的 MMD 动态贴合数据')
            return {'FINISHED'}
        refit=obj.modifiers.get(POSE_REFIT_MOD)
        if not refit or not refit.target or obj.get(toe_web.CLOSED):
            self.report({'ERROR'},'请在带有姿态回贴的闭趾袜体上启用')
            return {'CANCELLED'}
        body=refit.target
        items=[item for item in context.selected_objects if item.type=='MESH' and item not in (obj,body)]
        try:apply(obj,body,items)
        except (ValueError,RuntimeError) as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        self.report({'INFO'},f'已添加膝部修正，鞋饰 {len(items)} 件')
        return {'FINISHED'}


class CYRENE_SILK_OT_bake_contacts(bpy.types.Operator):
    bl_idname='cyrene_silk.bake_contacts'
    bl_label='烘焙双腿接触修正'
    bl_description='按场景帧范围计算交叉步的局部网格修正。仅写入动态贴合节点，不改骨架与动作'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        obj=context.object
        return context.mode=='OBJECT' and obj is not None and obj.type=='MESH' and bool(obj.get(TAG))

    def execute(self,context):
        from . import POSE_REFIT_MOD
        from .surface_contact import response, FIELD
        obj=context.object
        mod=obj.modifiers.get(POSE_REFIT_MOD)
        if not mod or not mod.target or not obj.get(TAG):
            self.report({'ERROR'},'请先对独立腿部启用 MMD 动态贴合')
            return {'CANCELLED'}
        body=mod.target
        members=[body]+[ob for ob in context.scene.objects if ob!=body and ob.get(TAG)==obj[TAG]]
        if any(not ob.modifiers.get(FIELD) for ob in members):
            self.report({'ERROR'},'请移除旧的动态贴合并重新启用')
            return {'CANCELLED'}
        scene=context.scene
        start=scene.frame_current
        field=body.modifiers[FIELD]
        visible=field.show_viewport
        results=[]
        try:
            field.show_viewport=False
            for f in range(scene.frame_start,scene.frame_end+1):
                scene.frame_set(f)
                results.append((f,response((body,),measure=True)))
        finally:
            field.show_viewport=visible
            scene.frame_set(start)
        from .surface_contact import set_response
        for f,(center,delta) in results:
            set_response(members,center,delta,f)
        scene.frame_set(start)
        self.report({'INFO'},f'双腿接触修正已烘焙，共 {len(results)} 帧')
        return {'FINISHED'}


class CYRENE_SILK_OT_fit_snapshot(bpy.types.Operator):
    bl_idname='cyrene_silk.fit_snapshot'
    bl_label='生成当前帧接触校对副本'
    bl_description='可选中 0 件或多件独立外衣，最后选动态贴合袜体（支持闭趾/凉鞋/人字夹趾与 0 件或多件鞋饰）。生成当前帧静态副本，原件仅在渲染中隐藏，撤销可恢复'
    bl_options={'REGISTER','UNDO'}

    @classmethod
    def poll(cls,context):
        obj=context.object
        return context.mode=='OBJECT' and obj is not None and obj.type=='MESH' and bool(obj.get(TAG))

    def execute(self,context):
        from . import POSE_REFIT_MOD
        from .surface_contact import FrameFit
        obj=context.object
        refit=obj.modifiers.get(POSE_REFIT_MOD)
        if not refit or not refit.target or not obj.get(TAG):
            self.report({'ERROR'},'请先在带有动态贴合的袜体上执行')
            return {'CANCELLED'}
        body=refit.target
        shoes,clothes=_fit_targets(context,obj,body)
        mode,opening=_cutout_state(obj)
        fit=FrameFit(obj,body,shoes,clothes)
        try:
            _,summary=fit.prepare(mode,opening=opening)
            if not summary['ok']:
                raise ValueError('该帧仍有接触，未保留副本')
        except Exception as exc:
            fit.close()
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        for ob in fit.copies.values():
            ob.name+=f'_{context.scene.frame_current:04d}'
        self.report({'INFO'},f'已生成当前帧静态校对副本（{mode}，鞋饰 {len(shoes)} / 外衣 {len(clothes)}）。撤销可恢复原件渲染')
        return {'FINISHED'}


def _sequence_template(scene):
    """Keep Blender's frame placeholders and dotted names intact."""
    from pathlib import Path
    render = scene.render
    if not render.filepath:
        return str(Path(bpy.app.tempdir) / 're_silk_fit_')
    path = bpy.path.abspath(render.filepath)
    if path.endswith(('/', '\\')) or Path(path).is_dir():
        return str(Path(path) / 'frame_')
    ext = render.file_extension
    if render.use_file_extension and ext and path.lower().endswith(ext.lower()):
        return path[:-len(ext)]
    return path


class CYRENE_SILK_OT_render_fit_sequence(bpy.types.Operator):
    bl_idname='cyrene_silk.render_fit_sequence'
    bl_label='逐帧校对渲染序列'
    bl_description='按场景范围、帧步长和覆盖设置输出静帧序列，提示残余接触帧。Cycles 仅使用 CUDA GPU，结束后恢复设置'
    bl_options={'REGISTER'}

    @classmethod
    def poll(cls,context):
        obj=context.object
        return context.mode=='OBJECT' and obj is not None and obj.type=='MESH' and bool(obj.get(TAG))

    def execute(self,context):
        from contextlib import ExitStack
        from time import perf_counter
        from pathlib import Path
        from . import POSE_REFIT_MOD
        from .cycles_gpu52 import check_device, sequence_device
        from .surface_contact import FrameFit
        obj=context.object
        refit=obj.modifiers.get(POSE_REFIT_MOD)
        if not refit or not refit.target or not obj.get(TAG):
            self.report({'ERROR'},'请先在带有动态贴合的袜体上执行')
            return {'CANCELLED'}
        scene=context.scene
        if scene.camera is None:
            self.report({'ERROR'},'请先在场景中设置活动相机')
            return {'CANCELLED'}
        render = scene.render
        if render.is_movie_format:
            self.report({'ERROR'}, '逐帧校对需要静帧格式，请将输出格式改为 PNG 或 OpenEXR 等图像格式')
            return {'CANCELLED'}
        body = refit.target
        shoes, clothes = _fit_targets(context, obj, body)
        start_frame, subframe = scene.frame_current, scene.frame_subframe
        orig_path = render.filepath
        template = _sequence_template(scene)
        rendered = skipped = contacts = 0
        flagged = []
        fit = None
        frames_to_render = range(scene.frame_start, scene.frame_end + 1, scene.frame_step)
        try:
            with ExitStack() as stack, ExitStack() as copies:
                for f in frames_to_render:
                    render.filepath = template
                    path = render.frame_path(frame=f)
                    if not render.use_overwrite and Path(path).exists():
                        skipped += 1
                        continue
                    scene.frame_set(f)
                    if not rendered:
                        backend = stack.enter_context(sequence_device(scene))
                        if (backend and len(frames_to_render) > 1 and scene.cyrene_silk.fit_persistent_data
                                and not render.use_persistent_data):
                            stack.callback(setattr, render, 'use_persistent_data', False)
                            render.use_persistent_data = True
                    started = perf_counter()
                    mode, opening = _cutout_state(obj)
                    if fit is None or not fit.resume_frame():
                        copies.close()
                        fit = FrameFit(obj, body, shoes, clothes, render_only=True)
                        copies.callback(fit.close)
                    try:
                        summary = fit.prepare(mode, opening=opening)[1]
                        solved = perf_counter()
                        if not summary['ok']:
                            contacts += 1
                            if len(flagged) < 12:
                                flagged.append(f)
                            print(f'RE Silk 第 {f} 帧仍有接触 {summary}', flush=True)
                        render.filepath = path
                        check_device(scene, backend)
                        if bpy.ops.render.render(write_still=True) != {'FINISHED'}:
                            raise RuntimeError('渲染中断')
                        rendered += 1
                        print(f'RE_FIT frame={f} ok={int(summary["ok"])} '
                              f'fit_s={solved-started:.4f} render_s={perf_counter()-solved:.4f} '
                              f'persistent={int(render.use_persistent_data)}', flush=True)
                    finally:
                        fit.release_frame()
        except Exception as exc:
            self.report({'ERROR'}, f'第 {f} 帧校对失败（已输出 {rendered} 帧） {exc}')
            return {'CANCELLED'}
        finally:
            render.filepath = orig_path
            scene.frame_set(start_frame, subframe=subframe)
        msg = f'逐帧校对已输出 {rendered} 帧，跳过已有文件 {skipped} 帧'
        if flagged:
            frames = '、'.join(map(str, flagged))
            more = '…（完整列表见系统控制台）' if contacts > len(flagged) else ''
            msg += f'，{contacts} 帧仍有接触，请检查第 {frames} 帧{more}'
        self.report({'WARNING' if flagged else 'INFO'},msg)
        return {'FINISHED'}

