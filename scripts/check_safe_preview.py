"""Run on the four-model fixture in an isolated background process, without rendering."""
import sys
from pathlib import Path
import bpy

sys.path.insert(0, str(Path(__file__).parent))
import check_web as qa
import os

out = Path(os.environ['TMPDIR']).parent
addon = qa.install(out)
m = addon.materials
assert not bpy.app.timers.is_registered(addon._upgrade_open_file)
assert not bpy.types.Scene.bl_rna.properties.get('auto_material_preview')
assert not addon.CyreneSilkSettings.bl_rna.properties['auto_material_preview'].default
assert addon._safe_open in bpy.app.handlers.load_post
assert addon._upgrade_loaded_materials not in bpy.app.handlers.load_post
addon._safe_open(None)
assert not any(s.shading.type in {'MATERIAL','RENDERED'} for screen in bpy.data.screens
               for area in screen.areas for s in area.spaces if s.type=='VIEW_3D')
objects = [o for o in bpy.data.objects if o.name.endswith('_Stockings')]
assert len(objects) == 2
first, second = objects
before = addon.get_stocking_shader_group_node(second).node_tree
bpy.context.view_layer.objects.active = first
assert bpy.ops.cyrene_silk.upgrade_material() == {'FINISHED'}
assert addon.get_stocking_shader_group_node(first).node_tree.get('re_silk_builder_ver') == m.BUILDER_VERSION
assert addon.get_stocking_shader_group_node(second).node_tree == before
print('PASS SINGLE MIGRATION', first.name, second.name, flush=True)


def reachable(tree, engine):
    output = tree.get_output_node(engine)
    print(engine, output.target, output.inputs['Surface'].links[0].from_socket.name, flush=True)
    assert output.target == ('EEVEE' if engine == 'EEVEE' else 'ALL')
    seen = set()
    stack = [(output.inputs['Surface'].links[0].from_socket, ())]
    while stack:
        sock, parents = stack.pop()
        key = (sock.as_pointer(), tuple(p.as_pointer() for p in parents))
        if key in seen:
            continue
        seen.add(key)
        node = sock.node
        inputs = node.inputs
        if node.type == 'GROUP':
            inputs = [i for n in node.node_tree.nodes if n.type == 'GROUP_OUTPUT' and n.is_active_output
                      for i in n.inputs if i.identifier == sock.identifier]
            parents += (node,)
        elif node.type == 'GROUP_INPUT' and parents:
            inputs = [i for i in parents[-1].inputs if i.identifier == sock.identifier]
            parents = parents[:-1]
        stack.extend((link.from_socket, parents) for i in inputs if i.enabled for link in i.links if not link.is_muted)
    return len(seen)


for preset in m._PRESET_ARCH:
    for engine in ('CYCLES', 'EEVEE'):
        mat = m.ensure_material(preset, engine)
        lite = reachable(mat.node_tree, 'EEVEE')
        full = reachable(mat.node_tree, 'CYCLES')
        print('PORTS', mat.name, lite, full, flush=True)
        assert 10 < lite < 100 < full
        assert mat.node_tree.get_output_node('CYCLES').inputs[0].links[0].from_socket.name != m._PREVIEW
addon.unregister()
assert addon._safe_open not in bpy.app.handlers.load_post
print('PASS PREVIEW ROUTES', flush=True)
