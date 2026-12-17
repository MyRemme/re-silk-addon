"""Blender 5.2 -b V32-copy.blend -P scripts/check_web_pose.py -- RUN copy|real [THONG].

Use an isolated background process for each entry point. All positions in the
report are world mm. The ROI follows skin triangle IDs, never the add-on's SDF.
"""
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
import check_web as qa


def rotate(pivot, angle):
    return Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(angle), 4, 'X') @ Matrix.Translation(-pivot)


def bend(arm, angle, curl):
    # Reproduce the controlled V32 bone poses from the 2026-12-13 audit.
    sides = ('.L', '.R')
    for name in ('足首D', '足先EX'):
        for side in sides:
            bone = arm.pose.bones[name + side]
            for constraint in bone.constraints:
                constraint.mute = True
            for child in bone.children_recursive:
                if '指' in child.name and child.name.endswith(side):
                    child.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()
        for side in sides:
            bone = arm.pose.bones[name + side]
            pivot = arm.pose.bones['足先EX' + side].bone.head_local.copy()
            pivot.y, pivot.z = -.060, .010
            bone.matrix = rotate(pivot, angle if name == '足首D' else 0) @ bone.bone.matrix_local
        bpy.context.view_layer.update()
    for side in sides:
        fore = arm.pose.bones['足先EX' + side]
        for proximal in (True, False):
            for child in fore.children_recursive:
                if '指' in child.name and child.name.endswith(side) and (child.parent == fore) == proximal:
                    pivot = child.head.copy()
                    pivot.y, pivot.z = (-.067 if proximal else -.082), .020
                    child.matrix = rotate(pivot, curl if proximal else .6 * curl) @ child.matrix
            bpy.context.view_layer.update()


def poses(scene, arm):
    for frame in (24, 1, 12):
        scene.frame_set(frame)
        yield f'original_{frame:02}'
    arm.animation_data.action = None
    for bone in arm.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    for i, (angle, curl) in enumerate([(-26, 0), (-12, 0), (0, 0), (14, 0), (0, 10), (0, 20)], 1):
        scene.frame_set(i)
        bend(arm, angle, curl)
        yield f'controlled_{i:02}_{angle}_{curl}'


def geometry(obj):
    mesh = obj.data
    m = np.asarray(obj.matrix_world)
    points = (qa.points(mesh) @ m[:3, :3].T + m[:3, 3]) * 1000
    mesh.calc_loop_triangles()
    triangles = np.empty((len(mesh.loop_triangles), 3), np.int32)
    mesh.loop_triangles.foreach_get('vertices', triangles.ravel())
    return points, triangles


def zero_segments(p, t, d):
    # Exact line segments of the interpolated zero on each cut triangle.
    crosses = t[(d[t].min(1) < 0) & (d[t].max(1) >= 0)]
    b = crosses[:, [1, 2, 0]]
    mask = (d[crosses] < 0) != (d[b] < 0)
    a, b = crosses[mask], b[mask]
    return (p[a] + (p[b] - p[a]) * (d[a] / (d[a] - d[b]))[:, None]).reshape(-1, 2, 3)


def segment_distance(q, segments):
    a, b = segments[:, 0], segments[:, 1]
    v = b - a
    t = np.clip(((q - a) * v).sum(1) / np.maximum((v*v).sum(1), 1e-14), 0, 1)
    return float(np.linalg.norm(q - a - v * t[:, None], axis=1).min())


def tree(points, triangles):
    vertices, local = np.unique(triangles.ravel(), return_inverse=True)
    return BVHTree.FromPolygons(points[vertices].tolist(), local.reshape(-1, 3).tolist(), all_triangles=True)


def inspect(body, sock, rest, variant, key, out):
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    bp, bt = geometry(body.evaluated_get(deps))
    evaluated = sock.evaluated_get(deps)
    p, t = geometry(evaluated)
    print('MESH', key, len(bp), len(p), len(t), flush=True)
    assert len(rest) == len(bp)
    sdf = np.empty((len(p), 4), np.float32)
    hem = np.empty((len(p), 3), np.float32)
    evaluated.data.attributes['RE_Cutout_SDF'].data.foreach_get('color', sdf.ravel())
    evaluated.data.attributes['RE_Hem_Data'].data.foreach_get('vector', hem.ravel())
    pipe = hem[:, 1] > .25
    d = sdf[:, variant]
    # Retain the evaluated surface (including invisible triangles) for independent
    # section checks. Vertices are in world mm, the signed cut field remains in m.
    np.savez(out / (key + '.npz'), p=p, t=t, d=d, piping=pipe, bp=bp, bt=bt, rest=rest)
    rings = np.flatnonzero(pipe).reshape(-1, 10)
    assert len(rings) and np.ptp(hem[rings, 0], axis=1).max() < .000002
    assert np.ptp(hem[rings, 2], axis=1).min() > .75
    centers = p[rings].mean(1)
    segments = zero_segments(p, t[~pipe[t].any(1)], d)
    skin = tree(bp, bt)
    xyz = rest[bt].mean(1)
    for side, label in [(1, 'L'), (-1, 'R')]:
        x, y, z = xyz.T * 1000
        roi = (abs(x * side - 73.0) < 8) & (y > -78) & (y < -52) & (z < 46)
        patch = bp[np.unique(bt[roi])]
        lo, hi = patch.min(0) - 7, patch.max(0) + 7
        near = ((p >= lo) & (p <= hi)).all(1)
        row = dict(pose=key, side=label)
        # Trace the actual core triangle adjacency, using its nearest body
        # triangles only to locate the spatial gates in the undeformed frame.
        mapped = np.zeros_like(p)
        for name, mask in [('core', ~pipe & (d < -.00005)), ('pipe', pipe)]:
            samples = []
            for i in np.flatnonzero(near & mask):
                q, n, j, dist = skin.find_nearest(p[i])
                if roi[j]:
                    mapped[i] = xyz[j]
                    signed = dist if (Vector(p[i]) - q).dot(n) >= 0 else -dist
                    samples.append((signed, int(i), j, p[i].tolist()))
            assert samples, (key, side, name)
            ids = np.flatnonzero(mask[t].all(1) & near[t].any(1))
            pairs = [(int(ids[i]), j) for i, j in tree(p, t[ids]).overlap(skin) if roi[j]]
            row[name] = dict(samples=len(samples), min_mm=min(samples)[0], max_mm=max(samples)[0],
                             worst=min(samples)[1:], intersections=len(pairs), examples=pairs[:10])
        row['connected'] = qa.connected(mapped, t, d, side, pipe)
        ids = [i for i in np.flatnonzero(near[rings].any(1)) if roi[skin.find_nearest(centers[i])[2]]]
        assert ids
        local = segments[((segments >= lo) & (segments <= hi)).all(2).any(1)]
        row['max_center_error_mm'] = max(segment_distance(centers[i], local) for i in ids)
        row['min_diameter_mm'] = float(np.linalg.norm(p[rings[ids, :5]] - p[rings[ids, 5:]], axis=2).min())
        row['passed'] = (row['connected'] and row['min_diameter_mm'] > 0 and
                         all(row[n]['min_mm'] >= 0 and row[n]['intersections'] == 0 for n in ('core', 'pipe')))
        print('POSE', key, label, row['connected'],
              [(row[n]['intersections'], round(row[n]['min_mm'], 5)) for n in ('core', 'pipe')],
              round(row['max_center_error_mm'], 3), flush=True)
        yield row


def run():
    args = sys.argv[sys.argv.index('--') + 1:]
    out, entry = qa.BASE / args[0], args[1]
    mode = args[2] if len(args) > 2 else 'THONG'
    assert entry in ('real', 'copy') and mode == 'THONG'
    assert not (out / 'poses.json').exists()
    addon = qa.install(out)
    scene = bpy.context.scene
    bpy.context.preferences.edit.use_global_undo = False
    body, sock = scene.objects['000_Body'], scene.objects['NewChar_Stockings']
    arm = body.find_armature()
    target = body if entry == 'copy' else sock
    rest = qa.points(body.data)
    for obj in scene.objects:
        if obj.type in ('MESH', 'CURVE') and obj not in (body, target):
            obj.hide_viewport = True
    scene.frame_set(24)
    settings = scene.cyrene_silk
    settings.auto_material_preview = False
    settings.engine_mode = 'CYCLES'
    settings.preset = 'BLACK_60D'
    settings.mitten_toe_wrap = True
    bpy.ops.object.select_all(action='DESELECT')
    target.hide_set(False)
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    ops = bpy.ops.cyrene_silk
    assert ops.apply_oneclick(force_duplicate=entry == 'copy') == {'FINISHED'}
    obj = bpy.context.object
    assert obj != body and obj.find_armature() == arm
    settings.open_toe_piping = True
    denier = 60
    addon.get_stocking_shader_group_node(obj).inputs[addon.materials.DENIER].default_value = denier
    assert ops.set_open_toe_preset(mode=mode) == {'FINISHED'}
    report = dict(archive=hashlib.sha256(qa.package_path().read_bytes()).hexdigest(),
                  scene=hashlib.sha256(Path(bpy.data.filepath).read_bytes()).hexdigest(),
                  module=addon.__file__, version=bpy.app.version, entry=entry, mode=mode, denier=denier,
                  modifiers=[m.name for m in obj.modifiers if m.show_viewport], cases=[])
    for key in poses(scene, arm):
        report['cases'].extend(inspect(body, obj, rest, 1, key, out))
    assert np.array_equal(rest, qa.points(body.data))
    (out / 'poses.json').write_text(json.dumps(report, indent=2), encoding='utf8')
    addon.unregister()
    assert len(report['cases']) == 18 and all(r['passed'] for r in report['cases']), 'See poses.json'
    print('PASS POSES', entry, mode, flush=True)


if __name__ == '__main__':
    run()
