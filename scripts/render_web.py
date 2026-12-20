"""Run with factory settings and -P scripts/render_web.py -- <unique run name> [all|effects|feet]."""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
import check_web as qa
from cycles_gpu52 import configure

args = sys.argv[sys.argv.index('--')+1:]
out, phase = qa.BASE / args[0], args[1] if len(args) > 1 else 'feet'
a = qa.install(out)
m, ops = a.materials, bpy.ops.cyrene_silk
s = bpy.context.scene
s.render.engine = 'CYCLES'
backend = configure(s)
for ob in list(s.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
s.world = bpy.data.worlds.new('Grey')
s.world.color = (.085,.095,.115)
s.render.resolution_x = s.render.resolution_y = 560
s.render.resolution_percentage = 100
s.cycles.samples = 8
s.render.use_persistent_data = True
s.cycles.use_denoising = True
s.cycles.transparent_max_bounces = 16
if bpy.app.version >= (4,0,0):
    s.view_settings.view_transform = "AgX"
st = s.cyrene_silk
st.auto_material_preview = False
st.engine_mode = 'CYCLES'
st.mitten_toe_wrap = True
st.preset = 'BLACK_60D'
body = qa.fixture('000_Body','body',.835)
o = qa.fixture('NewChar_Stockings','raw',.82)
o['re_silk_source_body'] = body.name
skin = bpy.data.materials.new('Skin')
skin.use_nodes = True
skin.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (.60,.335,.233,1)
body.data.materials.append(skin)
for ob in (body,o):
    for f in ob.data.polygons:
        f.use_smooth = True
o.select_set(True)
bpy.context.view_layer.objects.active = o
assert ops.apply_oneclick(force_duplicate=False) == {'FINISHED'}
o = bpy.context.object


def add(name, block):
    ob = bpy.data.objects.new(name,block)
    s.collection.objects.link(ob)
    return ob


cam = add('Orthographic', bpy.data.cameras.new('Lens'))
s.camera = cam
cam.data.type = 'ORTHO'
cam.data.clip_start = .001
lights = []
for x,y,z,w,size in [(-.36,-.38,.38,6,.26),(.35,.05,-.38,4,.25),(.23,.25,.18,3,.19)]:
    lamp = add('Softbox', bpy.data.lights.new('Light','AREA'))
    lamp.data.energy, lamp.data.size = w,size
    delta = Vector((x,y,z))
    lamp.rotation_euler = (-delta).to_track_quat('-Z','Y').to_euler()
    lights.append((lamp,delta))


def style(preset='BLACK_60D', mode='OFF', pipe=False, denier=None, color=None, cuff=0,
          wet="CLEAR", tear="CLEAR", values=None):
    st.open_toe_piping = pipe
    assert ops.switch_preset(preset=preset) == {'FINISHED'}
    node = a.get_stocking_shader_group_node(o)
    if denier is not None:
        node.inputs[m.DENIER].default_value = denier
    if color:
        node.inputs[m.COLOR].default_value = color
    assert ops.set_open_toe_preset(mode=mode) == {'FINISHED'}
    assert ops.set_cuff_style(style=cuff) == {'FINISHED'}
    assert ops.apply_wet_preset(preset=wet) == {'FINISHED'}
    assert ops.apply_tear_preset(preset=tear) == {'FINISHED'}
    for key,val in (values or {}).items():
        node.inputs[key].default_value = val
    return dict(preset=preset,style=mode,wrap=True,piping=pipe,D=node.inputs[m.DENIER].default_value,
                color=tuple(node.inputs[m.COLOR].default_value),cuff=cuff,wet=wet,tear=tear,overrides=values)


def shot(name, params, view, strip=False):
    aim, pos, span = view
    center = Vector(aim)
    v = Vector(pos).normalized()
    distance = .15 if span < .08 else (.26 if span < .23 else .78)
    cam.location = center + v*distance
    cam.rotation_euler = v.to_track_quat('Z','Y').to_euler()
    cam.data.ortho_scale = span
    for lamp,delta in lights:
        lamp.location = center+delta
    key = lights[0][0].data
    key.shape = 'RECTANGLE' if strip else 'SQUARE'
    key.size = .085 if strip else .26
    key.size_y = .8 if strip else .26
    bpy.context.view_layer.update()
    s.render.filepath = str(out/(name+'.png'))
    if phase != 'eevee':
        from cyrene_silk_oneclick.cycles_gpu52 import check_device
        check_device(s, backend)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    with (out/'images.jsonl').open('a',encoding='utf8') as stream:
        print(json.dumps(dict(file=name+'.png',version=bpy.app.version,engine=s.render.engine,view=view,distance=distance,
                              device=backend if s.render.engine=='CYCLES' else 'EEVEE',
                              frame=s.frame_current,strip=strip,bare=o.hide_render,**params),ensure_ascii=False),file=stream)
    print("SHOT",name,flush=True)


top = ((.072,-.04,.037),(.32,-.62,1),.148)
sole = ((.072,-.04,.037),(0,-.15,-1),.148)
web = ((.064,-.068,.019),(-.4,-.72,.50),.079)
legs = ((0,0,.335),(.23,-1,.12),.63)
macro = ((.088,-.017,.303),(.46,-1,.18),.035)
calf = ((.08,0,.305),(.33,-1,.08),.193)
if phase in ('feet','all','key','detail'):
    for d,pipe in (((60,True),) if phase=='key' else () if phase=='detail' else ((60,True),(15,True),(60,False))):
        params = style(mode="THONG",pipe=pipe,denier=d)
        for view,tag in ((top,'top'),(sole,'sole')):
            shot('thong_%s_%s_%s'%(d,int(pipe),tag),params,view)
        if d==60 and pipe and phase!='key':
            shot('web',params,web)
            shot('pair',params,((0,-.028,.041),(0,-.56,1),.24))
    shot('sandal',style(mode='SANDAL',pipe=True,denier=30),top)
if phase=='detail':
    params = style()
    o.hide_render = True
    shot('skin_macro',params,macro)
    o.hide_render = False
    for name,preset in [('velvet','WHITE_60D'),('matte','MATTE_FLESH'),('knit','BLACK_60D')]:
        shot(name+'_macro',style(preset),macro)
if phase in ('all','effects'):
    params = style()
    o.hide_render = True
    shot('skin',params,legs)
    shot('skin_macro',params,macro)
    o.hide_render = False
    for name,preset in [('velvet','WHITE_60D'),('matte','MATTE_FLESH'),('knit','BLACK_60D')]:
        params = style(preset)
        shot(name,params,legs)
        shot(name+'_macro',params,macro)
    for name,col in [('oil_black',None),('oil_purple',(.11,.01,.24,1))]:
        params = style('OIL_BLACK',denier=34,color=col)
        shot(name,params,legs)
        shot(name+'_strip',params,legs,True)
    for name,cuff in [('lace',1),('rib',2)]:
        params = style(cuff=cuff)
        for sign in (-1,1):
            shot(name+('_front' if sign<0 else '_rear'),params,((.078,-.01,.733),(0,sign,.03),.172))
    params = style(denier=35,values={m.BACK_SEAM_STRENGTH:.95,m.CUBAN_HEEL:.90})
    shot('seam',params,((0,.02,.21),(0,1,.01),.42))
    shot('heel',params,((.073,.012,.088),(.66,1,.18),.185))
    shot('dry',style('WHITE_60D'),legs)
    shot('wade',style('WHITE_60D',wet='WADE',values={m.WET_WADE_HEIGHT:.34}),legs)
    shot('intact',style(),calf)
    shot('rain',style(wet='RAIN'),calf)
    shot('snag',style(tear='SNAG'),calf)
    shot('rip',style(tear='RIP'),calf)
if phase=='eevee':
    s.render.engine = 'BLENDER_EEVEE' if bpy.app.version >= (5,0,0) else 'BLENDER_EEVEE_NEXT'
    st.engine_mode = 'EEVEE'
    params = style(mode='THONG',pipe=True,denier=60)
    shot('top_eevee',params,top)
    shot('sole_eevee',params,sole)
    shot('oil_eevee',style('OIL_BLACK',denier=34),legs,True)
    shot('lace_eevee',style(cuff=1),((.078,-.01,.733),(0,-1,.03),.172))
    shot('wade_eevee',style('WHITE_60D',wet='WADE',values={m.WET_WADE_HEIGHT:.34}),legs)
print('PASS SHOTS',bpy.app.version,flush=True)
a.unregister()

