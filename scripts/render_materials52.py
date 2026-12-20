"""Blender 5.2 background only. Use RE_SILK_PACKAGE_DIR and a fresh output path.
blender -b --factory-startup --disable-autoexec --offline-mode -P scripts/render_materials52.py -- RUN gray
For PNGs use a new RUN with 'final velvet:front:side:back:loops matte:front:side:back:loops'.
Set RE_SILK_AUDIT to the directory containing audit_materials.py for the optional material audit.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import bpy
import bmesh
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
import check_web as qa

args = sys.argv[sys.argv.index('--') + 1:]
out = qa.BASE / args[0]
stage = args[1]
assert bpy.app.background and bpy.app.version[:2] == (5, 2) and not bpy.data.filepath
assert 'RE_SILK_PACKAGE_DIR' in os.environ
assert not (out / 'images.jsonl').exists()
archive = qa.package_path()
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
a = qa.install(out)
m, ops = a.materials, bpy.ops.cyrene_silk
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
s.view_settings.view_transform = 'AgX'
s.view_settings.look = 'AgX - Medium High Contrast'
s.view_settings.exposure = 0
s.view_settings.gamma = 1
from cycles_gpu52 import configure
api = configure(s)
s.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.23,.25,.29,1)
s.world.node_tree.nodes['Background'].inputs['Strength'].default_value = .78
st = s.cyrene_silk
st.auto_material_preview = False
st.engine_mode = 'CYCLES'
st.mitten_toe_wrap = True
st.preset = 'BLACK_60D'
body = qa.fixture('000_Body','body',.835)
o = qa.fixture('NewChar_Stockings','raw',.82)
o['re_silk_source_body'] = body.name


def add(name, data):
    ob = bpy.data.objects.new(name,data)
    s.collection.objects.link(ob)
    return ob


def solid(name, rgb, roughness):
    mat = bpy.data.materials.new(name)
    node = mat.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = (*rgb,1)
    node.inputs['Roughness'].default_value = roughness
    return mat


gray = stage == 'gray'
skin = solid('Display form', (.56,.315,.214), .54)
clay = solid('Gray',(.33,.33,.33),.57)
body.data.materials.append(skin)
for ob in (body,o):
    if stage == 'gloss':
        # Recover the nearly rectangular course grid in the triangle export
        # before subdivision. Do not change the source's foot or landmarks.
        bm = bmesh.new()
        try:
            bm.from_mesh(ob.data)
            count = len(bm.verts)
            faces = [face for face in bm.faces if all(v.co.z > .135 for v in face.verts)]
            result = bmesh.ops.join_triangles(bm, faces=faces, angle_face_threshold=.81,
                                               angle_shape_threshold=.8)
            assert len(bm.verts)==count
            print('RESTORED QUADS',ob.name,len(result['faces']),flush=True)
            bm.to_mesh(ob.data)
            ob.data.update()
        finally:
            bm.free()
    ob.data.polygons.foreach_set('use_smooth',np.ones(len(ob.data.polygons),dtype=bool))
o.select_set(True)
bpy.context.view_layer.objects.active = o
assert ops.apply_oneclick(force_duplicate=False) == {'FINISHED'}
o = bpy.context.object
print('STACK', [(md.name,md.type,md.show_viewport,md.show_render) for md in o.modifiers], flush=True)


def isolate(ob):
    # Restrict the render to one leg only AFTER the add-on has computed both UV sets.
    group = bpy.data.node_groups.new('Display one side','GeometryNodeTree')
    for mode in ('INPUT','OUTPUT'):
        group.interface.new_socket(name='Geometry',in_out=mode,socket_type='NodeSocketGeometry')
    n, link = group.nodes.new, group.links.new
    source, target = n('NodeGroupInput'), n('NodeGroupOutput')
    pos, axes, less = n('GeometryNodeInputPosition'), n('ShaderNodeSeparateXYZ'), n('ShaderNodeMath')
    less.operation = 'LESS_THAN'
    less.inputs[1].default_value = 0.
    cut = n('GeometryNodeDeleteGeometry')
    cut.domain = 'POINT'
    link(pos.outputs[0],axes.inputs[0])
    link(axes.outputs['X'],less.inputs[0])
    link(less.outputs[0],cut.inputs['Selection'])
    link(source.outputs[0],cut.inputs[0])
    link(cut.outputs[0],target.inputs[0])
    ob.modifiers.new('Display only +X','NODES').node_group = group


display = add('Form',body.data)
body.hide_render = True
isolate(display)
isolate(o)
if stage != 'gray':
    for ob in (display,o):
        sub = ob.modifiers.new('Studio smoothing','SUBSURF')
        # The open-toe operator already refines the forefoot before the hem sweep.
        sub.levels = sub.render_levels = 1 if stage == 'feet' else 2
        sub.uv_smooth = 'PRESERVE_BOUNDARIES'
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


lamp('Daylight','SUN',1.85 if gray else .48,(-.70,.80,1),.55)
if not gray:
    lamp('Key','AREA',22,(-.54,.61,.29),.38,1.12,(1,.961,.926))
    lamp('Panel','AREA',15,(.5,-.32,.16),.29,1.12,(.84,.92,1))
bpy.context.view_layer.update()
mesh = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
p = qa.points(mesh)
print('MESH',len(p),p.min(0),p.max(0),list(mesh.uv_layers.keys()),flush=True)
assert np.isfinite(p).all() and p[:,0].min() >= 0 and p[:,2].max() > .61
floor_height = float(p[:,2].min()) - .00008
bpy.ops.mesh.primitive_plane_add(size=36,location=(0,0,floor_height))
ground = bpy.context.object
ground.data.materials.append(solid('Studio seamless',(.38,.415,.47),.85))
ground.select_set(False)
o.select_set(True)
bpy.context.view_layer.objects.active = o
if gray:
    display.data.materials[0] = clay
    o.active_material = clay
    o.hide_render = True

views = {
    'front': ((.078,-.009,.37),(0,-1,.105),.810,.92),
    'side': ((.078,-.013,.37),(1,0,.105),.810,.92),
    'back': ((.078,-.009,.37),(0,1,.105),.810,.92),
    'knit': ((.091,-.010,.307),(.49,-1,.12),.034,.16),
    'cuff': ((.078,-.01,.65),(0,-1,.05),.158,.25),
    'heel': ((.074,.026,.083),(.58,1,.17),.166,.29),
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
        x,y,z = offset
        delta = x*right + y*toward + Vector((0,0,z))
        ob.location = Vector((.078,0,.37))+delta
        ob.rotation_euler = (-delta).to_track_quat('-Z','Y').to_euler()
        if ob.name == 'Key':
            ob.data.size = {'strip':.095,'wide':.74}.get(lighting,.38)
        rig.append((ob.name,tuple(ob.location),tuple(ob.rotation_euler),ob.data.energy,
                    ob.data.size if ob.data.type=='AREA' else ob.data.angle))
    s.render.resolution_x, s.render.resolution_y = size
    s.cycles.samples = samples
    bpy.context.view_layer.update()
    path = out / (tag+'.png')
    assert not path.exists()
    s.render.filepath = str(path)
    start = time.monotonic()
    from cyrene_silk_oneclick.cycles_gpu52 import check_device
    check_device(s, api)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'} and path.is_file()
    rec = dict(file=path.name, version=bpy.app.version, engine=s.render.engine, device=api,
               package=digest, module=a.__file__, frame=s.frame_current, target='V32 +X',
               view=view, camera=[list(row) for row in cam.matrix_world], span=span, distance=distance,
               lighting=lighting, rig=rig, transform=s.view_settings.view_transform,look=s.view_settings.look,
               exposure=s.view_settings.exposure, gamma=s.view_settings.gamma, samples=samples,
               dimensions=size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), **params)
    with (out/'images.jsonl').open('a',encoding='utf8') as stream:
        print(json.dumps(rec,ensure_ascii=False),file=stream)
    print('SHOT',tag,round(time.monotonic()-start,2),flush=True)


if gray:
    for key in ('front','side','back'):
        shot(key,key,(210,600),5,dict(material='clay'))


def local_wetness(wet):
    # Model a splash on the shin and perspiration behind the knee using
    # the same point attribute as the add-on's brush. Never reuse a mask.
    layer = o.data.attributes.get(m.WET_MASK_ATTR)
    if wet not in ('SPLASH','SWEAT') and not layer:
        return 0
    layer = a.mask_paint.ensure_mask_attribute(o.data,m.WET_MASK_ATTR)
    p = qa.points(o.data)
    spots = {
        'SPLASH': [(.095,-.016,.341,.025,.027,.041,1.18),
                   (.121,.013,.314,.022,.028,.029,1.14),
                   (.118,-.005,.372,.020,.019,.019,.97),
                   (.091,.065,.359,.021,.025,.038,1.16)],
        'SWEAT': [(.071,.061,.467,.038,.034,.038,1.11),
                  (.105,.042,.449,.018,.019,.030,.83)],
    }
    paint = np.zeros(len(p),dtype=np.float32)
    for x,y,z,w,d,h,weight in spots.get(wet,[]):
        r2 = np.sum(((p-(x,y,z))/(w,d,h))**2,axis=1)
        paint = np.maximum(paint, weight*np.exp(-r2*.84))
    paint = np.clip(paint,0,1)
    rgba = np.column_stack([paint,paint,paint,np.ones(len(p))]).astype('f')
    layer.data.foreach_set('color',rgba.ravel())
    o.data.update()
    return int((paint>.1).sum())

def fit_display_ankle():
    # The display form is subdivided for the camera, while RE_Web_Fit
    # references the faceted source. Correct only their ankle discrepancy.
    name = 'Studio ankle clearance'
    group = o.vertex_groups.get(name) or o.vertex_groups.new(name=name)
    p = qa.points(o.data)
    group.add(np.flatnonzero((p[:,2]>.064) & (p[:,2]<.157)).tolist(),1.0,'REPLACE')
    mod = o.modifiers.get(name) or o.modifiers.new(name,'SHRINKWRAP')
    mod.target = display
    mod.vertex_group = name
    mod.wrap_method = 'NEAREST_SURFACEPOINT'
    mod.wrap_mode = 'OUTSIDE'
    mod.offset = .00030


def setup(preset='BLACK_60D', wet='CLEAR', tear='CLEAR', cuff=0, toe='OFF', pipe=False,
          overrides=None, bare=False):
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
    if stage == 'feet' and toe == 'THONG':
        fit_display_ankle()
    bpy.context.view_layer.update()
    assert m.identify_material(o.active_material) == (preset,'CYCLES')
    inputs = {}
    for k,v in target.items():
        read = node.inputs[k].default_value
        inputs[k] = tuple(read) if hasattr(read,'__len__') else read
        assert np.allclose(inputs[k],v,atol=1e-5), (k,inputs[k],v)
    mat = o.active_material
    mat['production_material_class'] = 'fabric'
    mat['production_hero'] = True
    mat['production_texture_scale_m'] = 1/220 if preset != 'FISHNET' else .26/inputs[m.FISHNET_DENSITY]
    if 'RE_SILK_AUDIT' in os.environ:
        sys.path.insert(0,os.environ['RE_SILK_AUDIT'])
        import audit_materials
        res = audit_materials.audit_material(mat)
        with (out/'audit.jsonl').open('a',encoding='utf8') as fp:
            print(json.dumps(res,ensure_ascii=False),file=fp)
        assert not res['failures'],res
    textures = [(n.image.name,n.image.colorspace_settings.name) for n in node.node_tree.nodes
                if n.type == 'TEX_IMAGE' and n.image]
    assert all(space in ('Non-Color','Raw') for _,space in textures)
    o.hide_render = bare
    print('STYLE',mat.name, inputs.get(m.DENIER),wet,tear,cuff,toe,pipe,flush=True)
    return dict(preset=preset,wet=wet,tear=tear,cuff=cuff,toe=toe,pipe=pipe,wrap=st.mitten_toe_wrap,
                inputs=inputs,bare=bare,schema=m.BUILDER_VERSION, textures=textures,
                denier=inputs.get(m.DENIER), overrides=overrides, mask_vertices=painted,
                ankle_fit_m=.00030 if o.modifiers.get('Studio ankle clearance') else None)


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
    'splash':dict(preset='WHITE_60D',wet='SPLASH',overrides={'WET_RAIN_DENSITY':0.,'WET_TRANSLUCENCY':.48}),
    'sweat':dict(preset='WHITE_60D',wet='SWEAT',overrides={'WET_RAIN_DENSITY':0.,'WET_GLOSS':.37}),
    'snag':dict(tear='SNAG'),
    'ladder':dict(tear='LADDER'),
    'rip':dict(tear='RIP'),
    'sandal':dict(toe='SANDAL',pipe=True,overrides={'DENIER':30}),
    'thong':dict(toe='THONG',pipe=True),
    'control':dict(bare=True),
}
views.update({
    'water': ((.08,0,.263),(.18,-1,.07),.104,.215),
    'toe': ((.073,-.048,.031),(.15,-.63,1),.131,.23),
    'sidefoot': ((.073,-.015,.062),(1,0,.2),.207,.3),
    'rain': ((.088,.008,.366),(.94,-.63,.09),.080,.185),
    'damage': ((.07,0,.192),(-.16,-1,.09),.19,.27)
})

views.update({
    'fibre': ((.104,.013,.313),(.23,-1,.12),.025,.135),
    'loops': ((.098,.014,.309),(.32,-1,.11),.014,.139),
    'join': ((.082,-.012,.646),(.38,-1,.1),.053,.18),
    'crown': ((.08,-.01,.636),(.22,-1,.09),.103,.22),
    'stitch': ((.082,.04,.306),(.1,1,.02),.051,.158),
    'calf': ((.081,.021,.34),(.47,-1,.07),.159,.255),
    'sheen': ((.08,.01,.395),(.55,-1,.05),.114,.197),
    'mark': ((.075,.018,.166),(-.08,-1,.065),.110,.195),
    'water2': ((.08,0,.267),(.38,-1,.09),.067,.18),
    'ankle': ((.073,.025,.102),(.55,1,.09),.118,.24),
})
recipes.update({
    'blackwet':dict(wet='WADE',overrides={'WET_WADE_HEIGHT':.34}),
    'oil34':dict(preset='OIL_BLACK',overrides={'DENIER':34,'油亮清漆强度':.42,'油光柔度':.16}),
    'matte20':dict(preset='MATTE_FLESH',overrides={'DENIER':20}),
})

views.update({
    'rung': ((.071,.02,.166),(-.12,-1,.07),.055,.163),
    'snag': ((.08,.024,.335),(1,-.04,.09),.061,.162),
    'fray': ((.071,.02,.165),(-.12,-1,.07),.080,.184),
    'runs': ((.074,.016,.168),(-.12,-1,.07),.184,.24),
    'splash': ((.088,.012,.336),(.78,-1,.09),.112,.219),
    'knee': ((.08,.041,.462),(.35,1,.03),.137,.228),
    'cuffback': ((.078,-.01,.65),(0,1,.05),.158,.25),
    'cuffside': ((.078,-.01,.65),(1,0,.05),.158,.25),
    'rib': ((.108,-.016,.677),(.06,-1,.08),.05,.17),
    'hem': ((.077,-.016,.677),(.3,-1,.08),.042,.17),
    'rose': ((.077,-.016,.652),(.24,-1,.06),.094,.208),
    'drops': ((.089,.011,.366),(.94,-.63,.09),.05,.15),
    'heelback': ((.075,.027,.102),(.19,1,.07),.137,.23),
    'toe2': ((.071,-.059,.028),(-.22,-.66,1),.108,.202),
})

if stage == 'test':
    for item in args[2:]:
        name,*keys = item.split(':')
        params = setup(**recipes[name])
        for key in keys or ['front']:
            shot(name+'_'+key,key,(252,756) if key in ('front','side','back') else (408,408),8,params)

if stage in ('final','details','feet','gloss'):
    for item in args[2:]:
        name,*keys = item.split(':')
        params = setup(**recipes[name])
        for arg in keys:
            key,_,light = arg.partition('-')
            portrait = key in ('front','side','back')
            size = (512,1536) if portrait else (960,960)
            samples = (32 if portrait else 40) if stage=='final' else (18 if portrait else 24)
            shot(name+'_'+arg,key,size,samples,params,light or 'studio')
print('COMPLETE',out,bpy.app.version_string,flush=True)
a.unregister()
