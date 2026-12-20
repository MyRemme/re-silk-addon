"""Run in a fresh background Blender on 测试模型/丝袜测试-1.blend. See check_four_models.ps1."""
import json
from pathlib import Path
import sys
from time import perf_counter

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
import check_web as qa
from cycles_gpu52 import configure

MODELS = (
    ("心_arm", "038_Down_Skin", None),
    ("千咲_arm", "035_Down_Skin.001", None),
    ("卡提希娅_arm", "015_Up_Skin.002", "Up_Skin.002"),
    ("祀 R18_arm", "祀 R18_mesh", "Body"),
)
out, engine, *only = sys.argv[sys.argv.index("--") + 1:]
if engine != "CYCLES":
    raise ValueError("Four-model renders require Cycles CUDA")
close = "--close" in only
sequence = "--sequence" in only
fresh = "--fresh" in only
only = [tag for tag in only if not tag.startswith("--")]
out = Path(out).resolve()
assert bpy.app.background and Path(bpy.data.filepath).samefile(qa.ROOT / "测试模型/丝袜测试-1.blend")
assert not (out / "results.jsonl").exists()
started = perf_counter()
addon = qa.install(out)
from cyrene_silk_oneclick.cycles_gpu52 import check_device

m, ops = addon.materials, bpy.ops.cyrene_silk
ctx = bpy.context
settings = ctx.scene.cyrene_silk
settings.auto_material_preview = False
settings.engine_mode = engine
addon._upgrade_open_file()
print("LOAD_MS", round((perf_counter()-started)*1000, 2), flush=True)


def activate(obj):
    for item in ctx.selected_objects:
        item.select_set(False)
    obj.select_set(True)
    ctx.view_layer.objects.active = obj


def prepare(arm, name, slot):
    started = perf_counter()
    body = bpy.data.objects[name]
    assert body.parent.name == arm
    if slot is None:
        sock = bpy.data.objects[name + "_Stockings"]
        assert sock.get("re_silk_source_body") == name
        assert addon.get_stocking_shader_group_node(sock).node_tree.get("re_silk_builder_ver") == m.BUILDER_VERSION
        if fresh:
            activate(sock)
            old = sock
            assert ops.rebuild_shell() == {"FINISHED"}
            sock = ctx.object
            assert sock not in (body, old) and old.hide_render and old.hide_get()
            assert sock.active_material != old.active_material
    else:
        # Real edit-mode selection, preserving vertex groups, modifiers and body for pose refit.
        activate(body)
        settings.preset = "BLACK_60D"
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="FACE")
        bpy.ops.mesh.select_all(action="DESELECT")
        body.active_material_index = body.data.materials.keys().index(slot)
        bpy.ops.object.material_slot_select()
        assert ops.apply_oneclick(force_duplicate=False) == {"FINISHED"}
        sock = ctx.object
        assert sock != body
    print("MODEL", arm, sock.name, len(sock.data.vertices), "FIT_MS", round((perf_counter()-started)*1000, 2), flush=True)
    return body, sock


pairs = [prepare(*model) for model in MODELS]
for i, (body, sock) in enumerate(pairs):
    if not fresh and i < 2:
        continue
    activate(sock)
    settings.preset = 'BLACK_60D'
    cage = sock.data
    drive_id = addon.get_drive_modifier(sock).as_pointer()
    started = perf_counter()
    assert ops.apply_oneclick(force_duplicate=False) == {'FINISHED'}
    print('REAPPLY_MS', sock.name, round((perf_counter()-started)*1000, 2), flush=True)
    assert sock.data == cage and addon.get_drive_modifier(sock).as_pointer() == drive_id, sock.name
studio = bpy.data.scenes.new("Textile review")
studio.render.engine = "CYCLES" if engine == "CYCLES" else "BLENDER_EEVEE"
studio.render.resolution_percentage = 100
studio.render.image_settings.file_format = "PNG"
studio.render.image_settings.color_mode = "RGB"
studio.world = bpy.data.worlds.new("Neutral")
studio.world.color = (.13, .15, .18)
backend = engine
if engine == "CYCLES":
    studio.cycles.samples = 16
    studio.cycles.max_bounces = 3
    studio.cycles.transparent_max_bounces = 16
    studio.cycles.use_denoising = True
    studio.render.use_persistent_data = True
    backend = configure(studio)
else:
    studio.eevee.taa_render_samples = 12


def add(data):
    ob = bpy.data.objects.new(data.name, data)
    studio.collection.objects.link(ob)
    return ob


cam = studio.camera = add(bpy.data.cameras.new("Legs"))
cam.data.type = "ORTHO"
cam.data.clip_start = .01
for pos, energy, size in (((-1, -1.4, 1.4), 68, 1.3), ((1.2, -.6, .5), 32, .36), ((0, 1, 1), 60, 1.6)):
    key = add(bpy.data.lights.new("Panel", "AREA"))
    key.location = pos
    key.rotation_euler = (Vector((0, 0, .42)) - key.location).to_track_quat("-Z", "Y").to_euler()
    key.data.energy = energy
    key.data.shape = "RECTANGLE"
    key.data.size, key.data.size_y = size, 1.35

lining = bpy.data.materials.new("Neutral backing")
lining.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (.42, .29, .22, 1)


def snapshot(source, index, backing=False):
    evaluated = source.evaluated_get(ctx.evaluated_depsgraph_get())
    mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                          depsgraph=ctx.evaluated_depsgraph_get())
    if backing:
        # The fourth model has shoes, tail and clothing in the same object.
        if index == 3:
            import bmesh
            bm = bmesh.new()
            bm.from_mesh(mesh)
            slot = source.data.materials.keys().index("Body")
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index != slot], context="FACES")
            bm.to_mesh(mesh)
            bm.free()
        mesh.materials.clear()
        mesh.materials.append(lining)
    else:
        assert len(mesh.polygons) > 500 and mesh.materials[0] == source.active_material
        for layer in (m.UV_MAP, m.FISHNET_UV_MAP):
            coords = np.empty(len(mesh.loops)*2, np.float32)
            mesh.uv_layers[layer].uv.foreach_get("vector", coords)
            spans = np.ptp(coords.reshape(-1, 2), axis=0)
            if source.get(addon.tear_geometry.BASE_KEY):
                print("TEAR_UV", source.name, layer, spans.tolist(), flush=True)
            assert np.isfinite(coords).all() and min(spans) > .05
    ob = add(mesh)
    ob.name = ("Backing" if backing else "Silk") + str(index)
    if source.get('RE_Tear_Geometry'):
        ob['RE_Tear_Geometry'] = 1.
    ob.matrix_world = evaluated.matrix_world.copy()
    ob.location.x += (index-1.5)*.40 - pairs[index][0].matrix_world.translation.x
    return ob


backs = [snapshot(body, i, True) for i, (body, _) in enumerate(pairs)]
details = [[] for _ in pairs]
for i, (body, sock) in enumerate(pairs):
    for nail, slots in addon._nearby_nails(sock, body):
        if slots is None and nail != body and i in (0, 1):
            details[i].append(snapshot(nail, i, True))
# This model has a 16-edge opening under each big-toe ring. Keep the
# original ring visible, without copying the overlapping ankle ornaments.
def toe_rings():
    import bmesh
    ring = snapshot(bpy.data.objects["014_Up_Metal.002"], 2, True)
    bm = bmesh.new()
    bm.from_mesh(ring.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y > -.01], context="VERTS")
    bm.to_mesh(ring.data)
    bm.free()
    assert len(ring.data.polygons)
    return ring


details[2].append(toe_rings())
if close:
    from four_closeups import review, check_toes
cases = [(key, key, "CLEAR") for key, *_ in m.PRESET_ITEMS]
cases += [(key, "BLACK_60D", key) for key in m.TEAR_SCENE_PRESETS if key != "CLEAR"]
stages = {"RIP_START": 0., "RIP_EARLY": .30, "RIP_MID": .65}
cases += [(tag, "BLACK_60D", "RIP") for tag in stages]
cases += [("RIP_SEED", "BLACK_60D", "RIP"), ("RESTORED", "BLACK_60D", "CLEAR")]
cases += [("SLASH_" + key, key, "SLASH") for key, *_ in m.PRESET_ITEMS
          if key not in {"BLACK_60D", "FISHNET", "HEATMAP"}]
cases += [(key, "BLACK_60D", "CLEAR") for key in m.WET_SCENE_PRESETS if key != "CLEAR"]
assert set(only).issubset(tag for tag, _, _ in cases)
trees = set()
checks = {}
intact_faces = {}


def shell_boundary(mesh):
    # Count edges with exactly one fabric user. Exclude all loose yarns.
    ids = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get('edge_index', ids)
    materials = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get('material_index', materials)
    sizes = np.empty_like(materials)
    mesh.polygons.foreach_get('loop_total', sizes)
    return int(np.count_nonzero(np.bincount(ids[np.repeat(materials == 0, sizes)]) == 1))


intact_edges = {}
for tag, preset, tear in cases:
    if only and tag not in only:
        continue
    displays = []
    for i, (_, sock) in enumerate(pairs):
        activate(sock)
        assert ops.switch_preset(preset=preset) == {"FINISHED"}
        if preset != "HEATMAP":
            node = addon.get_stocking_shader_group_node(sock)
            assert node.node_tree.get("re_silk_builder_ver") == m.BUILDER_VERSION
            trees.add(node.node_tree)
            assert list(node.inputs.keys()) == list(m.get_factory_defaults(preset, engine))
            assert m.identify_material(sock.active_material) == (preset, engine)
            if m.TEAR_STRENGTH in node.inputs:
                node.inputs[m.TEAR_SEED].default_value = 7 if tag == "RIP_SEED" else 0
                node.inputs[m.TEAR_PROGRESS].default_value = stages.get(tag, 1.)
                addon.set_cuff_height_on_object(sock, .80)
                started = perf_counter()
                assert ops.apply_tear_preset(preset=tear) == {"FINISHED"}
                print("TEAR_MS", tag, sock.name, round((perf_counter()-started)*1000, 2), flush=True)
                if tag == "RIP":
                    started = perf_counter()
                    current = sock.data
                    for _ in range(20):
                        assert not addon.tear_geometry.sync_from_material(sock)
                    assert sock.data == current
                    print("UNCHANGED_MS", sock.name, round((perf_counter()-started)*50, 4), flush=True)
            if tag in m.WET_SCENE_PRESETS:
                assert ops.apply_wet_preset(preset=tag) == {"FINISHED"}
            addon.set_cuff_height_on_object(sock, .80)
        ctx.view_layer.update()
        displays.append(snapshot(sock, i))
        if tear != "CLEAR" and tag != "RIP_START":
            base = addon.tear_geometry.base_mesh(sock)
            assert base is not None, (tag, sock.name, "missing tear base")
            mesh = displays[-1].data
            indices = np.empty(len(mesh.polygons), dtype=np.int32)
            mesh.polygons.foreach_get('material_index', indices)
            fibers = int((indices == len(base.materials)).sum())
            print("TEAR_FACES", tag, sock.name, len(mesh.polygons)-fibers, fibers, sock.data.get(addon.tear_geometry.FIBER_KEY), flush=True)
            assert fibers and sock.data.get(addon.tear_geometry.FIBER_KEY), (tag, sock.name, "missing strands")
            assert displays[-1].get('RE_Tear_Geometry')
            if i in intact_faces:
                assert len(mesh.polygons)-fibers >= .90*intact_faces[i], (tag, sock.name, 'shell loss')
                if tag in {'RIP', 'SLASH', 'RIP_EARLY', 'RIP_MID', 'RIP_SEED'}:
                    extra = shell_boundary(mesh) - intact_edges[i]
                    print('OPEN_EDGES', tag, sock.name, extra, flush=True)
                    assert extra > 0, (tag, sock.name, 'no open fabric boundary')
        else:
            assert not sock.data.get(addon.tear_geometry.FIBER_KEY), (tag, sock.name, "residual geometry")
            if tag == 'BLACK_60D':
                intact_faces[i] = len(displays[-1].data.polygons)
                intact_edges[i] = shell_boundary(displays[-1].data)
            if i in intact_faces and tag in {'RIP_START', 'RESTORED'}:
                assert len(displays[-1].data.polygons) == intact_faces[i]
                assert shell_boundary(displays[-1].data) == intact_edges[i]
        if close and tag in {"BLACK_60D", "FISHNET"}:
            check_toes(backs[i], displays[-1], details[i], (i-1.5)*.40, tag)
    back = tear != "CLEAR"
    cam.location = (0, 2 if back else -2, .415)
    cam.rotation_euler = (Vector((0, 0, .415)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = 1.6
    studio.render.resolution_x, studio.render.resolution_y = (1920, 1020) if back else (1152, 612)
    studio.render.filepath = str(out / (tag + ".png"))
    if engine == "CYCLES":
        check_device(studio, backend)
    assert bpy.ops.render.render(scene=studio.name, write_still=True) == {"FINISHED"}
    image = bpy.data.images.load(studio.render.filepath, check_existing=False)
    try:
        pixels = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(pixels)
        rgb = pixels.reshape(image.size[1], image.size[0], 4)[:, :, :3]
        assert np.isfinite(rgb).all()
        for strip in np.hsplit(rgb, 4):
            assert strip.std() > .005, (tag, "empty model")
            pink = (strip[:, :, 0] > .65) & (strip[:, :, 1] < .56) & (strip[:, :, 2] > .65)
            assert pink.mean() < .001, (tag, 'shader failure')
        if not only:
            if tag in {"RIP", "BLACK_60D", "RIP_START", "RIP_EARLY", "RIP_MID"}:
                checks[tag] = rgb
            if tag == "RIP_SEED":
                for index in range(4):
                    def exposed(key):
                        strip = np.hsplit(checks[key], 4)[index]
                        return int(((strip[..., 0] > .53) & (strip[..., 0]-strip[..., 2] > .045)).sum())
                    counts = [exposed(k) for k in (*stages, "RIP")]
                    print("TEAR_PIXELS", MODELS[3-index][0], counts, flush=True)
                    assert all(a < b for a, b in zip(counts, counts[1:])), counts
                for key in stages:
                    checks.pop(key)
                delta = np.abs(rgb - checks.pop("RIP"))
                assert all(np.max(strip) > .05 for strip in np.hsplit(delta, 4)), "seed ignored"
            if tag == "RESTORED":
                delta = np.abs(rgb - checks.pop("BLACK_60D"))
                print("CLEAR DELTA", float(delta.mean()), float(delta.max()), flush=True)
                assert delta.mean() < .002, "residual damage"
    finally:
        bpy.data.images.remove(image)
    row = dict(tag=tag, engine=engine, device=backend, models=[arm for arm, *_ in MODELS],
               faces=[len(o.data.polygons) for o in displays])
    if back:
        row["models"].reverse()
        row["faces"].reverse()
    print("RENDER", row, flush=True)
    with (out / "results.jsonl").open("a", encoding="utf8") as handle:
        print(json.dumps(row, ensure_ascii=False), file=handle)
    if close and (tag in {"RIP", "SLASH"} or (engine == "CYCLES" and tag in {"RIP_SEED", "FISHNET", "BLACK_60D"})):
        review(studio, backs, backend, out, check_device, tag, displays, rgb)
        if sequence and tag == "SLASH":
            from four_closeups import render_progress
            # Start from the intact evaluated shell, never a raw unposed cage
            # or the already torn snapshot. Preserve the studio transform.
            source = pairs[-1][1]
            addon.tear_geometry.clear(source)
            ctx.view_layer.update()
            dg = ctx.evaluated_depsgraph_get()
            old = displays[-1].data
            displays[-1].data = bpy.data.meshes.new_from_object(
                source.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
            bpy.data.meshes.remove(old)
            render_progress(studio, backend, out, check_device, displays[-1], addon)
    for obj in displays:
        bpy.data.meshes.remove(obj.data, do_unlink=True)
if not only:
    assert len(trees) == len(m._ARCHITECTURES)
    assert all(len(tree.nodes) <= 20 for tree in trees)
    for tree in trees:
        # The largest cable bundle must follow the public controls in order.
        branch = max((n for n in tree.nodes if n.type == "GROUP"), key=lambda n: len(n.inputs))
        links = [l for l in tree.links if l.from_node.type == "GROUP_INPUT" and l.to_node == branch]
        links.sort(key=lambda l: list(l.from_node.outputs).index(l.from_socket))
        assert links and [l.to_socket for l in links] == list(branch.inputs)[:len(links)], tree.name
    groups = {g for g in bpy.data.node_groups if g.name.startswith("RE · ")}
    assert sum(g.name.startswith("RE · 破损与抽丝") for g in groups) == 1
    for tree in groups | trees:
        assert all(link.is_valid and link.from_node.location.x < link.to_node.location.x
                   for link in tree.links), tree.name
        for n in tree.nodes:
            if n.type == "TEX_IMAGE":
                assert n.image and n.image.packed_file and n.image.colorspace_settings.name == "Non-Color"
    print("SHADERS", {t.name: len(t.nodes) for t in trees}, "TOTAL", sum(len(t.nodes) for t in trees | groups))
print("PASS FOUR", engine, flush=True)

