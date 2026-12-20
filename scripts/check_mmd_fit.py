"""Blender 5.2 isolated integration tests for T1/T2 mmd_fit & surface_contact fixes.

Run via:
  $env:RE_SILK_PACKAGE_DIR = '<pkg_dir>'
  blender -b --factory-startup --disable-autoexec --offline-mode -t 2 `
    --python-exit-code 1 -P scripts/check_mmd_fit.py -- <fresh_run_subdir> [cycles [nocache|soak]]
"""
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_web as qa


def _make_leg_mesh(name, height=1.0):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        for sign in (1.0, -1.0):
            # Simple cylindrical leg + foot extending in -Y
            rings = 16
            segs = 12
            r_leg = 0.055 * height
            ring_verts = []
            for iz in range(rings + 1):
                z = (iz / rings) * height
                ring = []
                for j in range(segs):
                    ang = 2.0 * math.pi * j / segs
                    x = sign * 0.10 * height + r_leg * math.cos(ang)
                    y = r_leg * math.sin(ang)
                    if z < 0.08 * height and y < 0:
                        y -= 0.10 * height * (1.0 - z / (0.08 * height))
                    ring.append(bm.verts.new((x, y, z)))
                ring_verts.append(ring)
            for iz in range(rings):
                for j in range(segs):
                    jn = (j + 1) % segs
                    bm.faces.new((ring_verts[iz][j], ring_verts[iz][jn], ring_verts[iz + 1][jn], ring_verts[iz + 1][j]))
            bm.faces.new(list(reversed(ring_verts[0])))
        bm.normal_update()
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _make_standard_mmd_rig(height=1.0):
    arm_data = bpy.data.armatures.new("StdMMD_Arm")
    arm = bpy.data.objects.new("StdMMD_Arm", arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for side, sx in (("左", 0.10), ("右", -0.10)):
        hip = arm_data.edit_bones.new(side + "足")
        hip.head = Vector((sx * height, 0.0, 0.92 * height))
        hip.tail = Vector((sx * height, 0.0, 0.56 * height))
        knee = arm_data.edit_bones.new(side + "ひざ")
        knee.head = hip.tail.copy()
        knee.tail = Vector((sx * height, 0.0, 0.12 * height))
        knee.parent = hip
        ankle = arm_data.edit_bones.new(side + "足首")
        ankle.head = knee.tail.copy()
        ankle.tail = Vector((sx * height, -0.06 * height, 0.02 * height))
        ankle.parent = knee
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.select_set(False)
    return arm


def _skin_to_rig(obj, rig, height=1.0):
    for b in rig.data.bones:
        obj.vertex_groups.new(name=b.name)
    for v in obj.data.vertices:
        side = "左" if v.co.x >= 0 else "右"
        if v.co.z > 0.56 * height:
            gname = side + "足"
        elif v.co.z > 0.12 * height:
            gname = side + "ひざ"
        else:
            gname = side + "足首"
        obj.vertex_groups[gname].add([v.index], 1.0, "REPLACE")
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig


def _make_garment_band(name, z0, z1, radius, height=1.0):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        segs = 16
        r0 = [bm.verts.new((radius * math.cos(2 * math.pi * j / segs), radius * math.sin(2 * math.pi * j / segs), z0 * height)) for j in range(segs)]
        r1 = [bm.verts.new((radius * math.cos(2 * math.pi * j / segs), radius * math.sin(2 * math.pi * j / segs), z1 * height)) for j in range(segs)]
        for j in range(segs):
            jn = (j + 1) % segs
            bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
        bm.normal_update()
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _soak(out, sock, body, garments, socket):
    """Render four repeated 60-frame motions. Compare the actual fitted vertices."""
    import json
    import numpy as np
    from unittest.mock import patch
    from cyrene_silk_oneclick import surface_contact as sc

    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, scene.frame_step = 1, 240, 1
    scene.render.filepath = str(out / 'loop_####')
    rig = body.find_armature()
    knee = rig.pose.bones['左ひざ']
    knee.rotation_mode = 'XYZ'
    band, trim = garments
    for f in range(1, 241):
        phase = 2 * math.pi * ((f - 1) % 60) / 60
        knee.rotation_euler.x = 0.10 * math.sin(phase)
        knee.keyframe_insert('rotation_euler', frame=f)
        band.location.x = 0.025 * math.cos(phase)
        band.keyframe_insert('location', frame=f)
        trim.hide_render = 81 <= f <= 120
        trim.keyframe_insert('hide_render', frame=f)
        socket.default_value = .46 + .04 * math.sin(phase)
        socket.keyframe_insert('default_value', frame=f)
    scene.frame_set(2, subframe=.25)
    reference, stats, sessions = {}, [], []
    prepare = sc.FrameFit.prepare
    initial = (len(bpy.data.objects), len(bpy.data.meshes))

    def record(fit, mode, opening):
        f = scene.frame_current
        data, summary = prepare(fit, mode, opening)
        core = data['s'][~data['pipe']]
        assert np.isfinite(core).all() and len(core)
        phase = (f-1) % 60
        if phase not in reference:
            reference[phase] = core.copy()
        drift = float(np.linalg.norm(core-reference[phase], axis=1).max())
        assert drift < 1e-5, (f, drift)
        count = 2 if 81 <= f <= 120 else 3
        assert len(bpy.data.objects) == initial[0]+count and len(bpy.data.meshes) == initial[1]+count
        assert (trim in fit.garments) == (count == 3)
        for key, original, _, _ in fit._copy_entries:
            copy = fit.copies[key]
            assert original.hide_render
            assert not copy.hide_render
            assert (copy.matrix_world.translation-original.matrix_world.translation).length < 1e-6
        if not sessions or sessions[-1] is not fit:
            sessions.append(fit)
        stats.append(dict(frame=f, ok=bool(summary['ok']), drift_m=drift,
                          vertices=len(core), correction_mm=summary['adjust_mm']))
        return data, summary

    with patch.object(sc.FrameFit, 'prepare', record):
        assert bpy.ops.cyrene_silk.render_fit_sequence() == {'FINISHED'}
    assert initial == (len(bpy.data.objects), len(bpy.data.meshes))
    assert (scene.frame_current, scene.frame_subframe) == (2, .25)
    assert [s['frame'] for s in stats] == list(range(1, 241))
    assert len(sessions) == 3, len(sessions)
    for f in range(1, 241):
        assert (out / f'loop_{f:04d}.png').read_bytes().startswith(b'\x89PNG')
    report = dict(frames=stats, sessions=len(sessions), contacts=sum(not s['ok'] for s in stats),
                  peak_drift_m=max(s['drift_m'] for s in stats))
    (out / 'soak.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    assert not report['contacts'], 'Residual contact in the synthetic loop, see soak.json'
    print('PASS SOAK', len(stats), report['contacts'], report['peak_drift_m'], flush=True)


def _check_sequence(out, addon, sock, body, garments, cycles):
    from unittest.mock import Mock, patch
    from cyrene_silk_oneclick import surface_contact as sc
    scene = bpy.context.scene
    render = scene.render
    camera = bpy.data.objects.new('TestCamera', bpy.data.cameras.new('TestCamera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location.z = 4.0
    scene.frame_start, scene.frame_end, scene.frame_step = 1, 5, 2
    scene.frame_set(2, subframe=0.25)
    render.engine = 'BLENDER_WORKBENCH'
    render.image_settings.file_format = 'PNG'
    render.use_overwrite = False
    render.use_file_extension = True
    template = str(out / 'take.v2.###.png')
    render.filepath = template
    render.resolution_x = render.resolution_y = 32
    render.resolution_percentage = 100
    sentinel = out / 'take.v2.003.png'
    with sentinel.open('xb') as fp:
        fp.write(b'keep')
    originals = (sock, body, *garments)
    initial = [ob.hide_render for ob in originals]
    counts = (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.scenes))

    def restored():
        assert (scene.frame_current, scene.frame_subframe) == (2, 0.25)
        assert render.filepath == template, render.filepath
        assert [ob.hide_render for ob in originals] == initial
        assert (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.scenes)) == counts
        assert sentinel.read_bytes() == b'keep'

    garment = garments[0]
    for frame, x in ((1, 0.0), (5, 0.04)):
        garment.location.x = x
        garment.keyframe_insert(data_path='location', frame=frame)
    session = sc.FrameFit(sock, body, None, garments)
    try:
        for frame, x in ((1, 0.0), (5, 0.04)):
            scene.frame_set(frame)
            session.prepare(*addon.mmd_fit._cutout_state(sock))
            assert abs(session.copies['c_0'].matrix_world.translation.x - x) < 1e-6
    finally:
        session.close()
        scene.frame_set(2, subframe=0.25)
    restored()

    # A solver error occurs after copies are linked but before any render is requested.
    def fail(data):
        raise RuntimeError('intentional contact failure')

    solve = sc.surface_pass
    sc.surface_pass = fail
    try:
        bpy.ops.cyrene_silk.render_fit_sequence()
        raise AssertionError('expected an operator error')
    except RuntimeError as exc:
        assert 'intentional contact failure' in str(exc), exc
    finally:
        sc.surface_pass = solve
    restored()
    print('PASS SEQUENCE_TRANSFORM_AND_ROLLBACK', flush=True)

    # Exercise a keyed material and warnings without an actual Workbench render.
    socket = addon.get_stocking_shader_group_node(sock).inputs[addon.materials.OPEN_TOE]
    for frame, value in ((1, 0.4), (5, 0.6)):
        socket.default_value = value
        socket.keyframe_insert(data_path='default_value', frame=frame)
    observed = []
    prepare = sc.FrameFit.prepare

    def track(fit, mode, opening):
        observed.append((scene.frame_current, mode, round(opening, 2)))
        data, summary = prepare(fit, mode, opening)
        summary['ok'] = scene.frame_current != 5
        return data, summary

    operator = addon.mmd_fit.CYRENE_SILK_OT_render_fit_sequence
    reporter = Mock()
    with patch.object(addon.mmd_fit, 'bpy', wraps=bpy) as stub, patch.object(sc.FrameFit, 'prepare', track):
        stub.ops.render.render.return_value = {'FINISHED'}
        assert operator.execute(reporter, bpy.context) == {'FINISHED'}
        assert observed == [(1, 'SANDAL', 0.4), (5, 'SANDAL', 0.6)], observed
        severity, message = reporter.report.call_args.args
        assert severity == {'WARNING'} and '第 5 帧' in message, message
        restored()
        stub.ops.render.render.side_effect = [{'FINISHED'}, {'CANCELLED'}]
        assert operator.execute(reporter, bpy.context) == {'CANCELLED'}
        severity, message = reporter.report.call_args.args
        assert severity == {'ERROR'} and '第 5 帧' in message and '已输出 1 帧' in message, message
        restored()
    print('PASS SEQUENCE_KEYED_OPENING_WARNING_AND_CANCEL', flush=True)
    if not cycles:
        return

    render.engine = 'CYCLES'
    scene.cyrene_silk.fit_persistent_data = 'nocache' not in sys.argv
    render.use_persistent_data = False
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.refresh_devices()

    def settings():
        return (prefs.compute_device_type, scene.cycles.device,
                {(d.type, d.id): d.use for d in prefs.devices})

    before = settings()
    if 'soak' in sys.argv:
        _soak(out, sock, body, garments, socket)
        assert settings() == before and not render.use_persistent_data
        render.filepath = template
        restored()
        return
    assert bpy.ops.cyrene_silk.render_fit_sequence() == {'FINISHED'}
    restored()
    assert settings() == before, (settings(), before)
    assert not render.use_persistent_data
    assert sorted(p.name for p in out.glob('take*')) == [
        'take.v2.001.png', 'take.v2.003.png', 'take.v2.005.png']
    for frame in (1, 5):
        assert (out / f'take.v2.{frame:03}.png').read_bytes().startswith(b'\x89PNG')
    print('PASS SEQUENCE_CYCLES_STEP_OVERWRITE_AND_RESTORE', flush=True)


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    out = qa.BASE / args[0]
    out.mkdir(parents=True, exist_ok=True)
    assert bpy.app.background and "RE_SILK_PACKAGE_DIR" in os.environ
    addon = qa.install(out)
    ops = bpy.ops.cyrene_silk
    from cyrene_silk_oneclick import surface_contact as sc

    # Clear default cube/light/camera
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)

    # 1. poll() must be False safely when no active object
    bpy.context.view_layer.objects.active = None
    assert not ops.mmd_fit.poll()
    assert not ops.bake_contacts.poll()
    assert not ops.fit_snapshot.poll()
    assert not ops.render_fit_sequence.poll()
    print("PASS POLL_NONE", flush=True)

    # 2. Test scale-proportional RE_Contact_Field (height=2.2m) & non-D MMD bones
    height = 2.2
    rig = _make_standard_mmd_rig(height)
    body = _make_leg_mesh("TestLegs_22", height)
    _skin_to_rig(body, rig, height)

    st = bpy.context.scene.cyrene_silk
    st.auto_material_preview = False
    st.engine_mode = "CYCLES"
    st.preset = "BLACK_60D"
    st.mitten_toe_wrap = False
    st.auto_pose_refit = True

    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    assert ops.apply_oneclick(force_duplicate=True) == {"FINISHED"}
    sock = bpy.context.object
    assert sock != body

    assert ops.mmd_fit() == {"FINISHED"}
    # Standard non-D MMD bones must have created both knee drivers
    assert sock.modifiers.get("RE_MMD_Knee左") is not None
    assert sock.modifiers.get("RE_MMD_Knee右") is not None
    # Check RE_Contact_Field MapRange matches field_radii(height)
    field_mod = body.modifiers.get(sc.FIELD)
    assert field_mod is not None
    falloff = field_mod.node_group.nodes["Falloff"]
    exp_in, exp_out = sc.field_radii(height)
    assert abs(falloff.inputs[1].default_value - exp_in) < 1e-4, (falloff.inputs[1].default_value, exp_in)
    assert abs(falloff.inputs[2].default_value - exp_out) < 1e-4, (falloff.inputs[2].default_value, exp_out)
    print("PASS SCALE_AND_STANDARD_BONES", round(exp_in, 4), round(exp_out, 4), flush=True)

    # 3. Test SANDAL mode + 0 shoes + 2 garments in fit_snapshot
    st.open_toe_piping = True
    assert ops.set_open_toe_preset(mode="SANDAL") == {"FINISHED"}
    g1 = _make_garment_band("Skirt_Outer", 0.72, 0.85, 0.25 * height, height)
    g2 = _make_garment_band("Ribbon_Trim", 0.65, 0.70, 0.28 * height, height)
    bpy.ops.object.select_all(action="DESELECT")
    g1.select_set(True)
    g2.select_set(True)
    sock.select_set(True)
    bpy.context.view_layer.objects.active = sock
    mode, opening = addon.mmd_fit._cutout_state(sock)
    assert mode == "SANDAL" and opening > 0.005, (mode, opening)
    assert ops.fit_snapshot() == {"FINISHED"}
    fit_objs = [ob for ob in bpy.context.scene.objects if ob.name.startswith("RE_Fit_")]
    assert len(fit_objs) == 3, [o.name for o in fit_objs]  # sock + 2 garments, 0 shoes
    print("PASS SANDAL_MULTI_GARMENT_SNAPSHOT", [o.name for o in fit_objs], flush=True)

    # Clean up snapshot copies & restore render flags for next test
    for ob in fit_objs:
        bpy.data.objects.remove(ob, do_unlink=True)
    sock.hide_render = False
    g1.hide_render = False
    g2.hide_render = False
    _check_sequence(out, addon, sock, body, [g1, g2], 'cycles' in args[1:])

    # 4. Orphan cleanup: delete stocking directly, then clear residual mmd_fit from body!
    bpy.data.objects.remove(sock, do_unlink=True)
    assert addon.mmd_fit.has_fit_data(body)
    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    assert ops.mmd_fit() == {"FINISHED"}
    assert not addon.mmd_fit.has_fit_data(body)
    assert addon.mmd_fit.TAG not in body

    # Re-applying stocking + mmd_fit on cleaned body must succeed!
    assert ops.apply_oneclick(force_duplicate=True) == {"FINISHED"}
    sock2 = bpy.context.object
    assert ops.mmd_fit() == {"FINISHED"}
    assert ops.mmd_fit() == {"FINISHED"}
    assert not addon.mmd_fit.has_fit_data(body) and not addon.mmd_fit.has_fit_data(sock2)
    print("PASS ORPHAN_CLEANUP_AND_REAPPLY", flush=True)

    addon.unregister()
    print("PASS MMD_FIT_BLENDER_ALL", flush=True)


if __name__ == "__main__":
    main()
