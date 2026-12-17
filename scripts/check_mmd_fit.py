"""Blender 5.2 isolated integration tests for T1/T2 mmd_fit & surface_contact fixes.

Run via:
  $env:RE_SILK_PACKAGE_DIR = '<pkg_dir>'
  blender -b --factory-startup --disable-autoexec --offline-mode -t 2 `
    --python-exit-code 1 -P scripts/test_mmd_fit_blender.py -- <run_subdir>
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
