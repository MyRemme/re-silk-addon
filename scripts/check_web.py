"""Regression test for the supplied V32 feet. Run with Blender -b -P scripts/check_web.py -- <run> [real|copy|fixture]."""
import hashlib
import os
import sys
import zipfile
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "handoff_assets/renders/v24_rework"


def package_path():
    legacy = bpy.app.version < (4, 2, 0)
    suffix = "3.6_4.1" if legacy else "4.2_5.x"
    directory = Path(os.environ.get("RE_SILK_PACKAGE_DIR", ROOT / "releases"))
    return directory.resolve() / f"re_silk_addon_v2.4.1_blender{suffix}.zip"


def disable_file_previews():
    """Avoid writing .blend preview thumbnails during headless tests (works around Blender 5.2.2 Windows .thumbnails path bug)."""
    filepaths = bpy.context.preferences.filepaths
    if hasattr(filepaths, "file_preview_type"):
        filepaths.file_preview_type = "NONE"
    if hasattr(filepaths, "save_preview_images"):
        filepaths.save_preview_images = False


def install(out):
    legacy = bpy.app.version < (4, 2, 0)
    archive = package_path()
    staging = out / 'addons'
    package = staging / 'cyrene_silk_oneclick'
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        z.extractall(staging if legacy else package)
    sys.path.insert(0, str(staging))
    import cyrene_silk_oneclick as addon
    assert Path(addon.__file__).parent == package.resolve()
    print("ZIP", hashlib.sha256(archive.read_bytes()).hexdigest(), addon.__file__, bpy.app.version, flush=True)
    addon.register()
    return addon


def fixture(name, key, height=.5):
    # 3.6 and 4.2 cannot open a 5.2 blend. Use the same rest triangles.
    data = np.load(BASE / (key+'.npz'))
    p, t = data['p'], data['t']
    t = t[(p[t,2] < height).all(axis=1)]
    ids, inv = np.unique(t.flatten(), return_inverse=True)
    m = bpy.data.meshes.new(name)
    m.from_pydata(p[ids].tolist(), [], inv.reshape(-1,3).tolist())
    m.update()
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    return o


def connected(p, t, d, side, piping):
    # The II/III split lies at x=±73 mm at the 20 mm horizontal section.
    # Tight spatial gates in V32 rest space, independent of plugin landmarks.
    # Require full opaque-core triangles sharing EDGES, not one touching point.
    x,y,z = p.T * 1000
    keep = (abs(x*side-73.0)<8) & (y<-52) & (y>-78) & (z<46) & (d<-.00005) & ~piping
    faces = t[keep[t].all(axis=1)]
    if not len(faces):
        return False
    xyz = p[faces].mean(1)*1000
    gates = (xyz[:,1]>-64) & (xyz[:,2]>29)
    gap = (xyz[:,1]<-68) & (abs(xyz[:,0]*side-73.0)<2.7) & (abs(xyz[:,2]-20)<3.2)
    sole = (xyz[:,1]>-64) & (xyz[:,2]<14)
    edges = {}
    neighbors = [[] for _ in faces]
    for i,(a,b,c) in enumerate(faces):
        for u,v in ((a,b),(b,c),(c,a)):
            j = edges.setdefault((min(u,v),max(u,v)),i)
            if i != j:
                neighbors[i].append(j)
                neighbors[j].append(i)
    seen = set()
    for start in np.flatnonzero(gap):
        if start in seen:
            continue
        q = [start]
        seen.add(start)
        for i in q:
            for j in neighbors[i]:
                if j not in seen:
                    seen.add(j)
                    q.append(j)
        if gates[q].any() and sole[q].any():
            return True
    return False


def evaluate(o, side=1, variant=1, negative=True, undo_pose=None, expect_pipe=None, save=None):
    bpy.context.view_layer.update()
    mesh = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    p = np.empty((len(mesh.vertices),3),dtype=np.float32)
    mesh.vertices.foreach_get('co',p.ravel())
    mesh.calc_loop_triangles()
    t = np.empty((len(mesh.loop_triangles),3),dtype=np.int32)
    mesh.loop_triangles.foreach_get('vertices',t.ravel())
    color = np.empty((len(p),4),dtype=np.float32)
    mesh.attributes["RE_Cutout_SDF"].data.foreach_get("color",color.ravel())
    hem = np.empty_like(p)
    mesh.attributes["RE_Hem_Data"].data.foreach_get('vector',hem.ravel())
    piping = hem[:,1]>.25
    d = color[:,variant]
    if undo_pose:
        p[:,2] -= undo_pose(p[:,1])
    if save:
        np.savez_compressed(save,p=p,t=t,d=d,piping=piping)
    print("WEB",side,variant,len(p),"piping",int((hem[:,1]>.25).sum()),flush=True)
    if expect_pipe is not None:
        assert bool(piping.any()) == expect_pipe
    assert connected(p,t,d,side,piping), 'No continuous web band'
    if negative:
        assert not connected(p,t,np.where(abs(p[:,2]-.020)<.002,1,d),side,piping)
        shifted = p.copy()
        shifted[(p[:,2]>.015)&(p[:,2]<.025),0] += .015
        assert not connected(shifted,t,d,side,piping)
        assert not connected(p,t,np.where(piping,-1,1),side,piping)
    return p,t,d


def points(mesh):
    p = np.empty((len(mesh.vertices),3), dtype=np.float32)
    mesh.vertices.foreach_get("co",p.ravel())
    return p


def put(mesh,p):
    mesh.vertices.foreach_set("co",p.ravel())
    mesh.update()


def extra_checks(a,body,o,out):
    ops = bpy.ops.cyrene_silk
    opts = bpy.context.scene.cyrene_silk
    opts.open_toe_piping = True
    rest = points(body.data)
    closed = o.data
    marker = int(np.argmax(points(closed)[:,2]))
    for name in a.toe_web.MASKS:
        a.mask_paint.ensure_mask_attribute(closed,name).data[marker].color = (.8,.5,.2,1)
    assert ops.set_open_toe_preset(mode="THONG")=={'FINISHED'}
    io = a.presets_io
    data = io._capture_preset(bpy.context)
    data['schema_ver'] = '2.8.0'
    io._write_preset(out/'style.json',data)
    open_rest = points(o.data)
    for i,(lift,curl) in enumerate([(0,0),(.12,0),(.24,0),(.12,.13),(0,.26)]):
        # Analytically invertible displacement. It bends both feet without
        # consulting the plugin's fitted landmark positions or cutout fields.
        def offset(y):
            return lift*np.maximum(0,y+.06)-curl*np.maximum(0,-.062-y)
        for obj,p in ((body,rest),(o,open_rest)):
            moved = p.copy()
            moved[:,2] += offset(p[:,1])
            put(obj.data,moved)
        for side in (1,-1):
            evaluate(o,side,negative=False,undo_pose=offset,expect_pipe=True,
                     save=(out/'proof.npz' if side==1 and i==0 else None))
        print("PASS POSE",i,lift,curl,flush=True)
    put(body.data,rest)
    put(o.data,open_rest)
    frames = list(o.data[a.toe_web.LANDMARKS])
    opts.web_left = .004
    assert ops.set_open_toe_preset(mode="THONG")=={'FINISHED'}
    new = list(o.data[a.toe_web.LANDMARKS])
    for i in range(0,len(frames),14):
        assert (frames[i+10] != new[i+10]) == (frames[i]>0)
    opts.web_left = 0.
    assert ops.set_open_toe_preset(mode="OFF")=={'FINISHED'}
    for name in a.toe_web.MASKS:
        assert closed.attributes[name].data[marker].color[0]>.77
    io._apply_preset(bpy.context,io._read_preset(out/'style.json'))
    evaluate(o)
    print("PASS MASK JSON ADJUST",flush=True)
    assert ops.set_open_toe_preset(mode='SANDAL')=={'FINISHED'}
    old = body.data
    body.data = closed.copy()
    assert ops.set_open_toe_preset(mode='THONG')=={'CANCELLED'}
    assert o.data == closed
    assert a.get_stocking_shader_group_node(o).inputs[a.materials.OPEN_TOE_STYLE].default_value == 0
    body.data = old
    print("PASS NO CHANNEL",flush=True)
    for name in ('narrow','length'):
        v = rest.copy()
        x,y,z = v.T
        weight = np.clip((-y-.064)/.012,0,1)*np.clip((.090-abs(x))/.012,0,1)
        if name=='narrow':
            x -= np.sign(x)*weight*.00008*np.tanh((abs(x)-.0730)/.001)
        else:
            y -= weight*.004*np.clip((abs(x)-.073)/.005,0,1)
        put(body.data,v)
        assert ops.set_open_toe_preset(mode="THONG")=={'FINISHED'}
        for side in (1,-1):
            evaluate(o,side,negative=False,expect_pipe=True)
        assert ops.set_open_toe_preset(mode='OFF')=={'FINISHED'}
        print('PASS SHAPE',name,flush=True)
    put(body.data,rest)


def run(unregister=True):
    args = sys.argv[sys.argv.index('--')+1:]
    out = BASE/args[0]
    mode = args[1] if len(args)>1 else 'fixture'
    a = install(out)
    disable_file_previews()
    ops = bpy.ops.cyrene_silk
    s = bpy.context.scene
    settings = s.cyrene_silk
    settings.auto_material_preview=False
    settings.engine_mode="CYCLES"
    settings.preset="BLACK_60D"
    settings.mitten_toe_wrap=True
    if mode in ('fixture','extra'):
        body = fixture('000_Body','body')
        sock = fixture('NewChar_Stockings','raw')
        sock["re_silk_source_body"]=body.name
    else:
        sock,body = s.objects['NewChar_Stockings'],s.objects['000_Body']
        if sock.modifiers.get("Shrinkwrap_NoClip"):
            sock.modifiers.remove(sock.modifiers["Shrinkwrap_NoClip"])
    dup = mode=='copy'
    target=body if dup else sock
    bpy.ops.object.select_all(action='DESELECT')
    target.hide_set(False)
    target.select_set(True)
    bpy.context.view_layer.objects.active=target
    before=np.array([v.co[:] for v in body.data.vertices])
    assert ops.apply_oneclick(force_duplicate=dup)=={'FINISHED'}
    o=bpy.context.object
    print('START',o.name,len(o.data.vertices),flush=True)
    closed=o.data
    if mode=='extra':
        extra_checks(a,body,o,out)
        a.unregister()
        return
    for i in range(2):
        settings.open_toe_piping=(i==0)
        for style in ['THONG','SANDAL','OFF']:
            assert ops.set_open_toe_preset(mode=style)=={'FINISHED'},style
            if style == 'THONG':
                assert o.get(a.toe_web.CLOSED)==closed
                assert len([m for m in o.modifiers if m.name.startswith(a.toe_web.FIT)])==1
                evaluate(o,1,1,expect_pipe=i==0)
                if mode=='fixture':
                    evaluate(o,-1,1)
            else:
                assert o.data==closed and not o.get(a.toe_web.CLOSED)
            print('MODE',i,style,flush=True)
    assert np.array_equal(before,[v.co[:] for v in body.data.vertices])
    assert ops.set_open_toe_preset(mode='THONG')=={'FINISHED'}
    reopened=out/'web.blend'
    disable_file_previews()
    bpy.ops.wm.save_as_mainfile(filepath=str(reopened),copy=True)
    bpy.ops.wm.open_mainfile(filepath=str(reopened),use_scripts=False)
    o=bpy.context.object
    evaluate(o)
    assert ops.set_open_toe_preset(mode='OFF')=={'FINISHED'}
    assert not o.get(a.toe_web.CLOSED)
    print('PASS WEB',mode,bpy.app.version,flush=True)
    if unregister:
        a.unregister()


if __name__=='__main__':
    run()

