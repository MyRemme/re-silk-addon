"""Blender 5.2 material/node idempotence and growth stress test."""
from pathlib import Path
from time import perf_counter
import sys


def main():
    import bpy

    ROOT = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(ROOT / "src"))
    import cyrene_silk_oneclick as addon

    addon.register()

    def stats(label):
        groups = [g for g in bpy.data.node_groups if g.bl_idname == "ShaderNodeTree"]
        generated = [g for g in groups if g.get("re_silk_builder_ver")]
        mats = [m for m in bpy.data.materials if m.get("re_silk_preset")]
        nodes = sum(len(g.nodes) for g in generated)
        links = sum(len(g.links) for g in generated)
        print(f"STATS {label} materials={len(mats)} groups={len(generated)} nodes={nodes} links={links} total_groups={len(groups)}", flush=True)
        return (len(mats), len(generated), nodes, links, len(groups))

    start = perf_counter()
    addon._upgrade_open_file()
    # Warm every architecture once.  The first request for a preset is expected
    # to create its canonical material and shader group.  Growth after this point
    # is the regression signal for duplicate node construction.
    for preset in ("BLACK_60D", "WHITE_15D", "FISHNET", "PEARL_BLACK", "OIL_BLACK", "MATTE_FLESH"):
        for obj in bpy.data.objects:
            if obj.type != "MESH" or not obj.active_material or not obj.name.endswith("_Stockings"):
                continue
            obj.active_material = addon.materials.ensure_material(preset, "CYCLES", current=obj.active_material)
    for mat in list(bpy.data.materials):
        addon.materials.upgrade_material_shader(mat)
    base = stats("after_warmup")
    for i in range(1, 21):
        for mat in list(bpy.data.materials):
            addon.materials.upgrade_material_shader(mat)
        # Exercise the actual switch path on every stocking object without fitting geometry.
        for preset in ("BLACK_60D", "WHITE_15D", "FISHNET", "PEARL_BLACK", "OIL_BLACK", "MATTE_FLESH"):
            for obj in bpy.data.objects:
                if obj.type != "MESH" or not obj.active_material:
                    continue
                if obj.name.endswith("_Stockings"):
                    mat = addon.materials.ensure_material(preset, "CYCLES", current=obj.active_material)
                    obj.active_material = mat
        if i in (1, 2, 5, 10, 20):
            stats(f"round_{i}")
    final = stats("final")
    assert final == base, (base, final)
    print("PASS MATERIAL NODE STABILITY", round(perf_counter()-start, 2), flush=True)


if __name__ == "__main__":
    main()
