"""Blender -b --factory-startup -P scripts/check_web_upgrade.py -- RUN OLD_DIR.

OLD_DIR contains the V2.4 audit fixture old-copy.blend, old.json and info.json.
All writes go to a fresh RUN. Never save over the input project.
"""
import hashlib
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).parent))
import check_web as qa


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def verify(out, fixture):
    qa.disable_file_previews()
    addon = qa.install(out)
    context = bpy.context
    ops = bpy.ops.cyrene_silk
    io = addon.presets_io
    masks = addon.toe_web.MASKS
    meta = json.loads((fixture / 'info.json').read_text(encoding='utf8'))
    old = io._read_preset(fixture / 'old.json')
    expected_params = {**old['params'], addon.materials.TEAR_SEED: 0.0,
                       addon.materials.WET_SPLASH: 0.0, addon.materials.WET_SWEAT: 0.0,
                       addon.materials.TEAR_PROGRESS: 1.0, addon.materials.TEAR_BRIDGES: 0.5}
    source = fixture / 'old-copy.blend'
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    assert old['schema_ver'] == '2.8.0'
    print('SOURCE', source_hash, source, flush=True)

    def reopen(path):
        assert bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False) == {'FINISHED'}
        ob = bpy.data.objects[meta['object']]
        context.view_layer.objects.active = ob
        return ob

    def roundtrip(name):
        path = out / (name + '.blend')
        assert not path.exists()
        qa.disable_file_previews()
        assert bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True, relative_remap=False) == {'FINISHED'}
        return reopen(path)

    def change(style):
        assert ops.set_open_toe_preset(mode=style) == {'FINISHED'}

    def marked(mesh, name):
        layer = mesh.attributes[name]
        return sorted([list(v.co) + list(layer.data[v.index].color_srgb)
                       for v in mesh.vertices if layer.data[v.index].color_srgb[0] > .95])

    def original_color(mesh, name):
        layer = mesh.attributes[name]
        assert layer.data_type == 'BYTE_COLOR'
        return tuple(layer.data[meta['marker']].color_srgb)

    def state():
        return (obj.data.name, obj.active_material.name, context.scene.cyrene_silk.preset,
                [m.name for m in obj.modifiers], digest(io._capture_preset(context)),
                [digest(marked(obj.data, name)) for name in masks])

    obj = reopen(source)
    assert ops.upgrade_material() == {"FINISHED"}
    node = addon.get_stocking_shader_group_node(obj)
    assert node.node_tree.get('re_silk_builder_ver') == addon.materials.BUILDER_VERSION
    assert obj.modifiers.get(addon.toe_web.FIT)
    pipe = addon.foot_cutout.get_piping_modifier(obj)
    assert pipe.node_group.get('re_silk_pipe_ver') == addon.foot_cutout.PIPING_GN_VERSION
    assert digest(io._capture_preset(context)['params']) == digest(expected_params)
    print('PASS MIGRATION', len(old['params']), digest(old['params']), flush=True)
    expected_colors = {name: original_color(obj.data, name) for name in masks}
    assert all(.75 < rgba[0] < .88 and rgba[1] < .3 for rgba in expected_colors.values())
    change('OFF')
    obj = roundtrip('closed')
    for name in masks:
        assert original_color(obj.data, name) == expected_colors[name]
    print('PASS ORIGINAL BYTES', expected_colors, flush=True)
    assert ops.import_user_preset(filepath=str(fixture / 'old.json'), save_to_library=False) == {'FINISHED'}
    assert digest(io._capture_preset(context)['params']) == digest(expected_params)

    mesh = obj.data
    transient = [i for i, v in enumerate(mesh.attributes[addon.toe_web.ORIGINAL].data) if v.value < 0]
    target = []
    for side in (-1, 1):
        ids = [i for i in transient if side * mesh.vertices[i].co.x > 0]
        target.extend(sorted(ids, key=lambda i: mesh.vertices[i].co.y)[:64])
    assert len(target) == 128
    for name in masks:
        layer = addon.mask_paint.ensure_mask_attribute(mesh, name)
        for i in target:
            layer.data[i].color = (1., .02, .05, 1.)
    expected = {name: marked(mesh, name) for name in masks}
    assert all(len(v) == 128 for v in expected.values())
    # A saved numeric style 2 from an older JSON must select the new
    # strap and must not resurrect a third selectable style on re-import.
    prior = io._capture_preset(context)
    prior['params'][addon.materials.OPEN_TOE_STYLE] = 2.0
    io._apply_preset(context, prior)
    assert io._capture_preset(context)['params'][addon.materials.OPEN_TOE_STYLE] == 1.0
    assert obj.data.get('re_silk_web_pair') == 23
    print('PASS LEGACY STYLE',flush=True)
    obj = roundtrip('painted')
    change('SANDAL')
    change('OFF')
    obj = roundtrip('cached')
    change('THONG')
    obj = roundtrip('restored')
    for name in masks:
        assert original_color(obj.data, name) == expected_colors[name]
        assert marked(obj.data, name) == expected[name], name
        print('PASS MASK', name, len(expected[name]), digest(expected[name]), flush=True)

    change('SANDAL')
    body = addon._pose_refit_source(context, obj)
    original = body.data
    body.data = obj.data.copy()  # No interdigital opening.
    try:
        before = state()
        assert ops.set_open_toe_preset(mode='THONG') == {'CANCELLED'}
        assert state() == before
        for preset, invalid in [('BLACK_60D', False), ('WHITE_60D', False), ('WHITE_60D', True)]:
            data = dict(old, preset_id=preset, params=old['params'].copy())
            if invalid:
                data['params'][addon.materials.COLOR] = 'invalid'
            try:
                io._apply_preset(context, data)
            except ValueError as exc:
                print('REJECTED', preset, invalid, exc, flush=True)
            else:
                raise AssertionError('Invalid preset accepted')
            assert state() == before
    finally:
        body.data = original
    change('OFF')
    assert ops.clear_mask(channel='WET') == {'FINISHED'}
    change('THONG')
    assert not marked(obj.data, 'RE_Wet_Mask')
    assert marked(obj.data, 'RE_Tear_Mask') == expected['RE_Tear_Mask']
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    print('PASS UPGRADE', bpy.app.version, flush=True)
    addon.unregister()


if __name__ == '__main__':
    run, old_dir = sys.argv[sys.argv.index('--') + 1:]
    verify(qa.BASE / run, Path(old_dir).resolve())
