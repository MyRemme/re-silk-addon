"""Detail views use the same evaluated mesh, lights and materials as the contact sheet."""
import bpy
from time import perf_counter
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def points(obj):
    return np.array([obj.matrix_basis @ v.co for v in obj.data.vertices])


def check_toes(body, silk, accessories, center, tag):
    # Check both sides on the evaluated, triangulated mesh. A low median
    # vertex clearance alone cannot rule out a face cutting through a toe.
    def surface(obj, end, side):
        coords = points(obj)
        tri = np.array([t.vertices[:] for t in obj.data.loop_triangles], dtype=int)
        band = (coords[:, 2] < .10) & (coords[:, 1] < end + .044) & ((coords[:, 0]-center)*side > 0)
        tri = tri[band[tri].any(axis=1)]
        return BVHTree.FromPolygons(coords.tolist(), tri.tolist(), all_triangles=True)

    p = points(body)
    for side in (-1, 1):
        end = p[((p[:, 0]-center)*side > 0) & (p[:, 2] < .10), 1].min()
        shell = surface(silk, end, side)
        counts = [len(shell.overlap(surface(obj, end, side))) for obj in (body, *accessories)]
        print("TOE_CONTACT", tag, silk.name, side, "skin", counts[0], "accessories", counts[1:], flush=True)


def toe_target(body, silk, x):
    p = points(body)
    q = points(silk)
    p = p[(p[:, 0] > x) & (p[:, 2] < .10)]
    end = min(p[:, 1])
    p = p[p[:, 1] < end + .044]
    q = q[(q[:, 0] > x) & (q[:, 1] < end + .044) & (q[:, 2] < .10)]
    tree = BVHTree.FromPolygons(points(body).tolist(), [f.vertices[:] for f in body.data.polygons])
    gaps = [tree.find_nearest(pt)[3] * 1000 for pt in q]
    print("TOES", silk.name, "body", p.min(0), p.max(0), "sock", q.min(0), q.max(0),
          "mm", np.round(np.percentile(gaps, (0, 50, 90, 99, 100)), 2), flush=True)
    return Vector(((p[:, 0].min()+p[:, 0].max())*.5, end+.022, (p[:, 2].min()+p[:, 2].max())*.5))


def damage_target(rgb, i):
    # Find the most exposed textile patch, away from cuff and ankle.
    band = np.hsplit(rgb, 4)[3-i]
    mask = ((band[..., 0] > .53) & (band[..., 0] - band[..., 2] > .045)).astype(float)
    integral = np.pad(mask.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    w = 116
    areas = integral[w:, w:] + integral[:-w, :-w] - integral[:-w, w:] - integral[w:, :-w]
    region = areas[164:790]
    cy, cx = np.unravel_index(region.argmax(), region.shape)
    cy += 164
    yy, xx = np.nonzero(mask[cy:cy+w, cx:cx+w])
    if not len(xx):
        raise ValueError("No visible break in model " + str(i))
    cy += yy.mean()
    cx += xx.mean()
    return Vector((.8-((3-i)*480+cx)/1200, .0, .415+(cy-510)/1200))


def review(studio, backs, backend, out, check_device, tag=None, displays=None, rgb=None):
    cam = studio.camera
    for i, (body, silk) in enumerate(zip(backs, displays)):
        if tag in {"RIP", "RIP_SEED", "SLASH"}:
            target = damage_target(rgb, i)
            # Centre on the photographed surface, not the leg axis.
            bvh = BVHTree.FromPolygons(points(silk).tolist(), [f.vertices[:] for f in silk.data.polygons])
            hit, normal, _, _ = bvh.ray_cast(target + Vector((0, 1, 0)), Vector((0, -1, 0)))
            if hit is not None:
                target = hit
            offset = Vector((normal.x, max(.55, normal.y), 0)).normalized() * .24 if normal else Vector((0, .24, 0))
            scale = .225
        else:
            target = toe_target(body, silk, (i-1.5)*.4)
            offset = Vector((.40, -1, .69)) * .20
            scale = .122
        cam.location = target + offset
        cam.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
        cam.data.ortho_scale = scale
        studio.render.resolution_x, studio.render.resolution_y = 880, 720
        studio.render.filepath = str(out / f"{tag}_{i+1}.png")
        print("DETAIL", tag, i, tuple(target), flush=True)
        check_device(studio, backend)
        exposure = studio.view_settings.exposure
        try:
            if tag == "BLACK_60D":
                studio.view_settings.exposure += 1.5
            assert bpy.ops.render.render(scene=studio.name, write_still=True) == {"FINISHED"}
        finally:
            studio.view_settings.exposure = exposure


def center_fibers(cam, silk):
    """The first cut grows in place. Fix the camera on it for the whole shot."""
    p = points(silk)
    fibers = {i for face in silk.data.polygons if face.material_index == 1 for i in face.vertices}
    target = Vector(p[list(fibers)].mean(axis=0))
    shell = [f.vertices[:] for f in silk.data.polygons if f.material_index == 0]
    _, normal, _, _ = BVHTree.FromPolygons(p.tolist(), shell).find_nearest(target)
    cam.location = target + normal * .24
    cam.rotation_euler = (-normal).to_track_quat('-Z', 'Y').to_euler()
    cam.data.ortho_scale = .135
    print('FIBER_TARGET', tuple(target), tuple(normal), flush=True)


def render_progress(studio, backend, out, check_device, silk, addon):
    """Animate only the last detail view's private material. Keep the rig untouched."""
    frames = out / "progress"
    frames.mkdir()
    original = silk.active_material
    base = silk.data
    material = original.copy()
    silk.active_material = material
    control = addon.get_stocking_shader_group_node(silk).inputs[addon.materials.TEAR_PROGRESS]
    start = studio.frame_current
    window = bpy.context.window
    active_scene = window.scene
    try:
        window.scene = studio
        studio.frame_start, studio.frame_end = 1, 37
        studio.render.filepath = str(frames / "###.png")
        for frame, value in ((1, 0.), (37, 1.)):
            control.default_value = value
            assert control.keyframe_insert(data_path="default_value", frame=frame)
        addon.tear_geometry.sync_from_material(silk)
        previous = -1.
        for frame in range(1, 38):
            started = perf_counter()
            studio.frame_set(frame)
            # The original datablock may retain the last inserted value
            # when the inactive studio starts on its current frame.
            with bpy.context.temp_override(scene=studio, view_layer=studio.view_layers[0]):
                depsgraph = bpy.context.evaluated_depsgraph_get()
                tree = material.evaluated_get(depsgraph).node_tree
                value = tree.nodes[control.node.name].inputs[control.name].default_value
            cuts = silk.data.get(addon.tear_geometry.FIBER_KEY, 0)
            print("PROGRESS", frame, value, "CUTS", cuts, "MS", round((perf_counter()-started)*1000, 2), flush=True)
            threshold = addon.tear_geometry.START
            assert bool(cuts) == (value > threshold), (frame, value, cuts)
            if cuts == 1 and previous <= threshold:
                center_fibers(studio.camera, silk)
            assert value > previous and (frame != 1 or value == 0.)
            previous = value
        assert abs(previous - 1.) < 1e-6
        check_device(studio, backend)
        assert bpy.ops.render.render(animation=True) == {"FINISHED"}
        areas = []
        previous_mask = None
        for frame in range(1, 38):
            image = bpy.data.images.load(str(frames / f"{frame:03}.png"), check_existing=False)
            try:
                data = np.empty(len(image.pixels), dtype=np.float32)
                image.pixels.foreach_get(data)
                rgb = data.reshape(-1, 4)
                mask = (rgb[:, 0] > .53) & (rgb[:, 0]-rgb[:, 2] > .045)
                areas.append(int(mask.sum()))
                if previous_mask is not None and areas[-2] > 100:
                    overlap = np.count_nonzero(mask & previous_mask) / areas[-2]
                    print('PROGRESS_OVERLAP', frame, round(overlap, 4), flush=True)
                    assert overlap > .55, (frame, 'tear moved or vanished', overlap)
                previous_mask = mask
            finally:
                bpy.data.images.remove(image)
        print("PROGRESS_PIXELS", areas, flush=True)
        assert areas[0] < 100 and areas[-1] > 5000 and len(set(areas)) >= 25
        assert areas[0] < areas[12] < areas[24] < areas[-1]
    finally:
        studio.frame_set(start)
        window.scene = active_scene
        addon.tear_geometry.clear(silk)
        assert silk.data == base
        silk.active_material = original
        bpy.data.materials.remove(material)
