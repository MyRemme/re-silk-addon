"""Blender 5.2 EEVEE Next + Cycles A/B visual regression for RE Silk V2.4.1.

Run from repo root:
  $env:RE_SILK_PACKAGE_DIR = '<pkg_dir>'
  blender -b --factory-startup --disable-autoexec --offline-mode -t 2 `
    --python-exit-code 1 -P scripts/render_eevee52.py -- <run_subdir>

Installs the candidate ZIP into an isolated staging directory (never imports workspace src/),
renders all 9 stocking presets + V2.4.1 effects/cutouts/glare in EEVEE Next and key Cycles A/B
comparisons (strict OptiX -> CUDA GPU fallback, CPU disabled), and outputs labeled contact sheets.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

if "--compose-only" not in sys.argv:
    import bpy
    from mathutils import Vector
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import check_web as qa
    from cycles_gpu52 import configure as configure_cycles_gpu


def _resolve_eevee_engine(scene):
    ids = {item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items}
    for cand in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if cand in ids:
            return cand
    raise RuntimeError(f"No EEVEE engine found in {sorted(ids)}")


def _compose_grid(out_dir: Path, title: str, cells: list[tuple[str, str]], cols: int, filename: str):
    from PIL import Image, ImageDraw, ImageFont

    def _font(sz, bold=False):
        for name in ("msyhbd.ttc" if bold else "msyh.ttc", "arialbd.ttf" if bold else "arial.ttf"):
            fp = Path("C:/Windows/Fonts") / name
            if fp.is_file():
                return ImageFont.truetype(str(fp), sz)
        return ImageFont.load_default()

    imgs = []
    for label, fname in cells:
        p = out_dir / fname
        if p.is_file():
            imgs.append((label, Image.open(p).convert("RGB")))
    if not imgs:
        return
    w, h = imgs[0][1].size
    rows = (len(imgs) + cols - 1) // cols
    hdr, cap, pad = 46, 30, 12
    canvas = Image.new("RGB", (cols * (w + pad) + pad, hdr + rows * (h + cap + pad) + pad), "#121820")
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 12), title, fill="#f2f6fa", font=_font(20, bold=True))
    for idx, (label, im) in enumerate(imgs):
        r, c = divmod(idx, cols)
        x = pad + c * (w + pad)
        y = hdr + pad + r * (h + cap + pad)
        if im.size != (w, h):
            tile = Image.new("RGB", (w, h), "#1b2028")
            fit = im.copy()
            fit.thumbnail((w, h), Image.Resampling.LANCZOS)
            tile.paste(fit, ((w - fit.width) // 2, (h - fit.height) // 2))
            canvas.paste(tile, (x, y))
        else:
            canvas.paste(im, (x, y))
        draw.rectangle((x, y + h, x + w, y + h + cap), fill="#1b2430")
        draw.text((x + 8, y + h + 6), label, fill="#dbe7f3", font=_font(14))
    canvas.save(out_dir / filename, quality=92)


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    run = args[0]
    only_tags = None
    if "--only" in args:
        oi = args.index("--only")
        only_tags = {t.strip() for t in args[oi + 1].split(",") if t.strip()}
    out = qa.BASE / run
    out.mkdir(parents=True, exist_ok=True)
    assert bpy.app.background and "RE_SILK_PACKAGE_DIR" in os.environ
    assert only_tags is not None or not (out / "images.jsonl").exists(), f"Output already exists: {out}"

    archive = qa.package_path()
    pkg_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    addon = qa.install(out)
    m = addon.materials
    ops = bpy.ops.cyrene_silk

    scene_path = qa.ROOT / "handoff_assets/test_scene/Cyrene_Silk_V32_SmoothNormals_EEVEE_v5.2_LTS.blend"
    assert scene_path.is_file(), f"Missing test scene: {scene_path}"
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), load_ui=False, use_scripts=False)

    s = bpy.context.scene
    eevee_id = _resolve_eevee_engine(s)
    s.frame_set(24)

    # Keep body + lights from test_scene, hide unrelated meshes, apply fresh to legs-only NewChar_Stockings.
    body = s.objects["000_Body"]
    sock = s.objects["NewChar_Stockings"]
    for ob in s.objects:
        if ob.type in ("MESH", "CURVE") and ob not in (body, sock):
            ob.hide_viewport = True
            ob.hide_render = True
    body.hide_viewport = False
    body.hide_render = False
    sock.hide_viewport = False
    sock.hide_render = False
    for md in list(sock.modifiers):
        if md.name in ("Shrinkwrap_NoClip", "Subsurf_Smooth"):
            sock.modifiers.remove(md)
    bpy.ops.object.select_all(action="DESELECT")
    sock.select_set(True)
    bpy.context.view_layer.objects.active = sock

    st = s.cyrene_silk
    st.auto_material_preview = False
    st.engine_mode = "AUTO"
    st.mitten_toe_wrap = False
    st.auto_pose_refit = True
    st.preset = "BLACK_60D"
    s.render.engine = eevee_id
    assert ops.apply_oneclick(force_duplicate=False) == {"FINISHED"}
    sock = bpy.context.object

    # Neutral dark-grey studio backdrop so BLACK_60D silhouette stays crisp
    if s.world and getattr(s.world, "node_tree", None):
        bg = next((n for n in s.world.node_tree.nodes if n.bl_idname == "ShaderNodeBackground"), None)
        if bg is not None:
            bg.inputs[0].default_value = (0.11, 0.12, 0.14, 1.0)
            bg.inputs[1].default_value = 0.50

    # Ensure crisp studio three-point lighting + subtle side rim + AgX Punchy
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Punchy"
    s.view_settings.exposure = 0.05
    s.view_settings.gamma = 1.0
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGB"
    s.render.image_settings.color_depth = "8"
    s.render.resolution_percentage = 100
    if hasattr(s, "eevee"):
        if hasattr(s.eevee, "taa_render_samples"):
            s.eevee.taa_render_samples = 48
        if hasattr(s.eevee, "use_raytracing"):
            s.eevee.use_raytracing = True

    # Deterministic SFW cameras (mid-upper thigh down to full toes; centered cuff, foot, tear, oil macro)
    cam_data = bpy.data.cameras.new("RE_QA_Cam")
    cam_data.lens = 66.0
    cam_data.clip_start = 0.01
    cam = bpy.data.objects.new("RE_QA_Cam", cam_data)
    s.collection.objects.link(cam)
    s.camera = cam

    views = {
        "front": ((0.0, -0.01, 0.335), (-0.16, -1.24, 0.37), 66.0, (520, 680)),
        "back": ((0.0, 0.02, 0.335), (0.14, 1.24, 0.37), 66.0, (520, 680)),
        "foot": ((0.068, -0.055, 0.048), (0.12, -0.34, 0.24), 78.0, (520, 520)),
        "cuff": ((0.080, -0.042, 0.535), (0.15, -0.46, 0.56), 74.0, (520, 520)),
        "macro": ((0.082, -0.026, 0.405), (0.10, -0.36, 0.415), 82.0, (520, 520)),
        "oil_macro": ((0.083, -0.025, 0.355), (0.14, -0.22, 0.365), 98.0, (520, 520)),
    }

    cycles_backend = None

    def aim(view_key):
        target, loc, lens, size = views[view_key]
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        s.render.resolution_x, s.render.resolution_y = size

    def set_glare(want: bool):
        tree = addon._compositor_tree(s)
        node = tree.nodes.get(addon._GLARE_NODE) if tree is not None else None
        is_on = node is not None and not node.mute
        if is_on != want:
            assert ops.setup_glare() == {"FINISHED"}

    def paint_sweat_patch(enable: bool):
        layer = sock.data.attributes.get(m.WET_MASK_ATTR)
        if not enable and layer is None:
            return
        layer = addon.mask_paint.ensure_mask_attribute(sock.data, m.WET_MASK_ATTR)
        pts = qa.points(sock.data)
        if not enable:
            rgba = np.column_stack([np.zeros((len(pts), 3), dtype="f"), np.ones(len(pts), dtype="f")])
        else:
            # Soft feathered organic sweat patches on thigh & calf (matching real vertex paint).
            spots = [
                (0.085, -0.055, 0.455, 0.052, 0.048, 0.088),
                (0.068, -0.032, 0.360, 0.040, 0.038, 0.062),
                (-0.085, -0.050, 0.450, 0.050, 0.045, 0.082),
            ]
            w = np.zeros(len(pts), dtype="f")
            for cx, cy, cz, rx, ry, rz in spots:
                r2 = (((pts - (cx, cy, cz)) / (rx, ry, rz)) ** 2).sum(axis=1)
                w = np.maximum(w, np.exp(-r2 * 1.15))
            rgba = np.column_stack([w, w, w, np.ones(len(pts), dtype="f")])
        layer.data.foreach_set("color", rgba.astype("f").ravel())
        sock.data.update()

    def _eval_world_points():
        deps = bpy.context.evaluated_depsgraph_get()
        ev = sock.evaluated_get(deps)
        if len(ev.data.vertices) == len(sock.data.vertices):
            mw = ev.matrix_world
            return np.array([mw @ v.co for v in ev.data.vertices], dtype="f")
        return qa.points(sock.data)

    def paint_tear_patch(mode: str):
        layer = sock.data.attributes.get(m.TEAR_MASK_ATTR)
        if mode not in ("LADDER", "RIP") and layer is None:
            return
        layer = addon.mask_paint.ensure_mask_attribute(sock.data, m.TEAR_MASK_ATTR)
        pts = _eval_world_points()
        w = np.zeros(len(pts), dtype="f")
        if mode == "LADDER":
            # Vertical ladder runs centered directly on evaluated Frame-24 front thigh/knee surface (y ~ -0.026).
            spots = [
                (0.083, -0.026, 0.412, 0.015, 0.038, 0.072, 0.49),
                (0.068, -0.024, 0.368, 0.011, 0.034, 0.048, 0.45),
            ]
            for cx, cy, cz, rx, ry, rz, amp in spots:
                r2 = (((pts - (cx, cy, cz)) / (rx, ry, rz)) ** 2).sum(axis=1)
                w = np.maximum(w, amp * np.exp(-r2 * 0.95))
        elif mode == "RIP":
            # Hero ragged opening (>0.61 perforation) + vertical frayed ladder halo dead-center on foreground leg.
            spots = [
                (0.082, -0.026, 0.410, 0.020, 0.042, 0.030, 1.00),
                (0.082, -0.026, 0.410, 0.016, 0.042, 0.078, 0.50),
                (0.069, -0.025, 0.362, 0.014, 0.038, 0.020, 0.92),
            ]
            for cx, cy, cz, rx, ry, rz, amp in spots:
                r2 = (((pts - (cx, cy, cz)) / (rx, ry, rz)) ** 2).sum(axis=1)
                w = np.maximum(w, amp * np.exp(-r2 * 0.95))
        rgba = np.column_stack([w, w, w, np.ones(len(pts), dtype="f")])
        layer.data.foreach_set("color", rgba.astype("f").ravel())
        sock.data.update()

    def configure_look(*, engine: str, preset="BLACK_60D", toe="OFF", pipe=True,
                       cuff=0, wet="CLEAR", tear="CLEAR", glare=False, overrides=None, samples=32):
        nonlocal cycles_backend
        if engine == "CYCLES":
            s.render.engine = "CYCLES"
            if cycles_backend is None:
                cycles_backend = configure_cycles_gpu(s)
            s.cycles.samples = samples
            s.cycles.use_denoising = True
            s.cycles.max_bounces = 4
            s.cycles.transparent_max_bounces = 14
        else:
            s.render.engine = eevee_id
        st.engine_mode = "AUTO"
        sock.select_set(True)
        bpy.context.view_layer.objects.active = sock

        if sock.get(addon.toe_web.CLOSED) or addon.foot_cutout.get_piping_modifier(sock):
            assert ops.set_open_toe_preset(mode="OFF") == {"FINISHED"}
        assert ops.switch_preset(preset=preset) == {"FINISHED"}
        assert ops.sync_engine() == {"FINISHED"}

        eng_key = "CYCLES" if engine == "CYCLES" else "EEVEE"
        node = addon.get_stocking_shader_group_node(sock)
        defaults = m.get_factory_defaults(preset, eng_key)
        for k, v in defaults.items():
            if k in node.inputs:
                node.inputs[k].default_value = v
        cuff_val = (overrides or {}).get(m.CUFF_TOP, (overrides or {}).get("CUFF_TOP", defaults.get(m.CUFF_TOP)))
        if cuff_val is not None:
            addon.set_cuff_height_on_object(sock, float(cuff_val))
        paint_sweat_patch(wet == "SWEAT")
        paint_tear_patch(tear)

        st.open_toe_piping = bool(pipe)
        if toe != "OFF":
            assert ops.set_open_toe_preset(mode=toe) == {"FINISHED"}
        if m.CUFF_STYLE in node.inputs:
            assert ops.set_cuff_style(style=cuff) == {"FINISHED"}
        if wet != "CLEAR" and m.WET_STRENGTH in node.inputs:
            assert ops.apply_wet_preset(preset=wet) == {"FINISHED"}
        if tear != "CLEAR" and m.TEAR_STRENGTH in node.inputs:
            assert ops.apply_tear_preset(preset=tear) == {"FINISHED"}

        node = addon.get_stocking_shader_group_node(sock)
        for k, v in (overrides or {}).items():
            key = getattr(m, k, k)
            if key in node.inputs:
                node.inputs[key].default_value = v
        set_glare(glare)
        bpy.context.view_layer.update()
        assert m.identify_material(sock.active_material) == (preset, eng_key)
        return eng_key

    def render_shot(tag: str, view_key: str, **cfg):
        fp = out / f"{tag}.png"
        if only_tags is not None and tag not in only_tags:
            assert fp.is_file(), f"Missing existing shot for --only mode: {fp}"
            return fp.name
        eng_key = configure_look(**cfg)
        aim(view_key)
        s.render.filepath = str(fp)
        if s.render.engine == "CYCLES":
            assert s.cycles.device == "GPU" and cycles_backend in ("OPTIX", "CUDA")
            assert not any(
                d.use and d.type == "CPU"
                for d in bpy.context.preferences.addons["cycles"].preferences.devices
            )
        t0 = time.monotonic()
        assert bpy.ops.render.render(write_still=True) == {"FINISHED"} and fp.is_file()
        dt = round(time.monotonic() - t0, 2)
        img = bpy.data.images.load(str(fp), check_existing=False)
        try:
            w, h = img.size[0], img.size[1]
            buf = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(buf)
            rgb = buf.reshape((h, w, 4))[:, :, :3]
            assert float(rgb.std()) > 0.02, f"Flat/blank frame: {tag}"
            pink = int(((rgb[:, :, 0] > 0.92) & (rgb[:, :, 1] < 0.10) & (rgb[:, :, 2] > 0.92)).sum())
            assert pink < 12, f"Missing texture magenta pixels ({pink}) in {tag}"
        finally:
            bpy.data.images.remove(img)
        rec = dict(
            file=fp.name,
            version=list(bpy.app.version),
            engine=s.render.engine,
            engine_key=eng_key,
            device=(cycles_backend if s.render.engine == "CYCLES" else "EEVEE_GPU"),
            package=pkg_sha,
            module=addon.__file__,
            builder_ver=m.BUILDER_VERSION,
            piping_ver=addon.foot_cutout.PIPING_GN_VERSION,
            toe_coord_ver=addon.foot_cutout.TOE_COORD_VERSION,
            view=view_key,
            seconds=dt,
            sha256=hashlib.sha256(fp.read_bytes()).hexdigest(),
            **{k: v for k, v in cfg.items() if k not in ("overrides", "engine")},
        )
        with (out / "images.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"SHOT {tag} [{rec['engine']}/{rec['device']}] {dt}s", flush=True)
        return fp.name

    # 1. All 9 presets in EEVEE Next
    preset_cells = []
    for pid, label, extra in (
        ("BLACK_60D", "EEVEE 黑丝 60D", {}),
        ("WHITE_15D", "EEVEE 白丝 15D", {}),
        ("WHITE_60D", "EEVEE 天鹅绒白丝 60D", {}),
        ("MATTE_FLESH", "EEVEE 哑光肉丝 18D", {}),
        ("FISHNET", "EEVEE 渔网袜", {}),
        ("PEARL_BLACK", "EEVEE 珠光黑 + 辉光", {"glare": True}),
        ("PEARL_FLESH", "EEVEE 珠光肉 + 辉光", {"glare": True}),
        ("OIL_BLACK", "EEVEE 马油黑 (水油)", {"overrides": {"油亮清漆强度": 0.65, "油光柔度": 0.12}}),
        ("OIL_FLESH", "EEVEE 马油肉 (水油)", {"overrides": {"油亮清漆强度": 0.55, "油光柔度": 0.14}}),
    ):
        fname = render_shot(f"eevee_preset_{pid.lower()}", "front", engine="EEVEE", preset=pid, **extra)
        preset_cells.append((label, fname))

    # 2. V2.4.1 Cutouts, Cuff Styles, Wet & Tear in EEVEE Next
    feat_cells = [
        ("EEVEE 闭趾 60D", render_shot("eevee_foot_off", "foot", engine="EEVEE", preset="WHITE_60D", toe="OFF")),
        ("EEVEE 凉鞋露趾 30D 实体边", render_shot("eevee_foot_sandal_pipe", "foot", engine="EEVEE", preset="BLACK_60D", toe="SANDAL", pipe=True, overrides={"DENIER": 30.0})),
        ("EEVEE 凉鞋露趾 纯着色器", render_shot("eevee_foot_sandal_nopipe", "foot", engine="EEVEE", preset="BLACK_60D", toe="SANDAL", pipe=False, overrides={"DENIER": 30.0})),
        ("EEVEE 人字夹趾(二三趾) 实体边", render_shot("eevee_foot_thong_pipe", "foot", engine="EEVEE", preset="WHITE_60D", toe="THONG", pipe=True)),
        ("EEVEE 人字夹趾 纯着色器", render_shot("eevee_foot_thong_nopipe", "foot", engine="EEVEE", preset="WHITE_60D", toe="THONG", pipe=False)),
        ("EEVEE 法式蕾丝袜口", render_shot("eevee_cuff_lace", "cuff", engine="EEVEE", preset="BLACK_60D", cuff=1, overrides={"CUFF_TOP": 0.70})),
        ("EEVEE 学院条纹罗纹", render_shot("eevee_cuff_stripe", "cuff", engine="EEVEE", preset="WHITE_60D", cuff=2, overrides={"CUFF_TOP": 0.70, "STRIPE_COLOR": (0.06, 0.13, 0.34, 1.0)})),
        ("EEVEE 后中缝 + 古巴跟", render_shot("eevee_back_seam", "back", engine="EEVEE", preset="BLACK_60D", overrides={"DENIER": 32.0, "BACK_SEAM_STRENGTH": 0.98, "CUBAN_HEEL": 0.96})),
        ("EEVEE 白丝涉水", render_shot("eevee_wet_wade", "front", engine="EEVEE", preset="WHITE_60D", wet="WADE", overrides={"WET_WADE_HEIGHT": 0.42})),
        ("EEVEE 白丝局部汗渍", render_shot("eevee_wet_sweat", "macro", engine="EEVEE", preset="WHITE_60D", wet="SWEAT")),
        ("EEVEE 经典抽丝", render_shot("eevee_tear_ladder", "macro", engine="EEVEE", preset="BLACK_60D", tear="LADDER", overrides={"TEAR_DENSITY": 0.35})),
        ("EEVEE 重度撕裂", render_shot("eevee_tear_rip", "macro", engine="EEVEE", preset="BLACK_60D", tear="RIP", overrides={"TEAR_DENSITY": 0.35})),
    ]

    # 3. Direct EEVEE vs Cycles GPU A/B comparison on key upgraded shaders
    ab_cells = []
    for tag, view, label, kwargs in (
        ("ab_thong", "foot", "人字夹趾 60D", dict(preset="WHITE_60D", toe="THONG", pipe=True)),
        ("ab_sandal", "foot", "凉鞋露趾 30D", dict(preset="BLACK_60D", toe="SANDAL", pipe=True, overrides={"DENIER": 30.0})),
        ("ab_oil", "oil_macro", "马油黑微距织纹", dict(preset="OIL_BLACK", samples=64, overrides={"DENIER": 34.0, "油亮清漆强度": 0.55, "油光柔度": 0.14})),
        ("ab_rip", "macro", "重度撕裂毛边", dict(preset="BLACK_60D", tear="RIP", overrides={"TEAR_DENSITY": 0.35})),
        ("ab_sweat", "macro", "白丝局部汗渍", dict(preset="WHITE_60D", wet="SWEAT")),
        ("ab_lace", "cuff", "法式蕾丝袜口", dict(preset="BLACK_60D", cuff=1, overrides={"CUFF_TOP": 0.70})),
    ):
        fe = render_shot(f"{tag}_eevee", view, engine="EEVEE", **kwargs)
        fc = render_shot(f"{tag}_cycles", view, engine="CYCLES", **kwargs)
        ab_cells.append((f"EEVEE · {label}", fe))
        ab_cells.append((f"Cycles · {label}", fc))

    if only_tags is not None and (out / "grids_meta.json").is_file():
        old_meta = json.loads((out / "grids_meta.json").read_text(encoding="utf-8"))
        if cycles_backend is None:
            cycles_backend = old_meta.get("cycles_backend", "CUDA")
    meta = dict(
        builder_ver=m.BUILDER_VERSION,
        piping_ver=addon.foot_cutout.PIPING_GN_VERSION,
        toe_coord_ver=addon.foot_cutout.TOE_COORD_VERSION,
        package=pkg_sha,
        cycles_backend=cycles_backend,
        preset_cells=preset_cells,
        feat_cells=feat_cells,
        ab_cells=ab_cells,
    )
    (out / "grids_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("PASS EEVEE52", len(preset_cells) + len(feat_cells) + len(ab_cells), flush=True)


def compose_only(out_dir: Path):
    meta = json.loads((out_dir / "grids_meta.json").read_text(encoding="utf-8"))
    _compose_grid(out_dir, "RE 丝袜预设 V2.4.1 — EEVEE Next 全部 9 款材质预设", meta["preset_cells"], 3, "eevee_presets_grid.png")
    _compose_grid(out_dir, "RE 丝袜预设 V2.4.1 — EEVEE Next 露趾 / 袜口 / 湿润 / 破洞细节展示", meta["feat_cells"], 4, "eevee_features_grid.png")
    _compose_grid(out_dir, "RE 丝袜预设 V2.4.1 — EEVEE Next vs Cycles GPU 同机位对照", meta["ab_cells"], 4, "eevee_vs_cycles_ab.png")
    print("COMPOSED GRIDS in", out_dir, flush=True)


if __name__ == "__main__":
    if "--compose-only" in sys.argv:
        idx = sys.argv.index("--compose-only")
        compose_only(Path(sys.argv[idx + 1]).resolve())
    else:
        main()
