"""Build the Blender 4.2–5.x extension and Blender 3.6–4.1 legacy ZIP packages."""

import hashlib
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "src", "cyrene_silk_oneclick")
OUT_DIR = os.path.join(ROOT, "releases")

VERSION_STR = "2.2"
BL_INFO_BLOCK = '''
bl_info = {
    "name": "RE 丝袜预设 V2.2",
    "author": "MyRemme",
    "version": (2, 2, 0),
    "blender": (3, 6, 0),
    "location": "3D 视口 > 侧边栏 (N) > RE 丝袜",
    "description": "跨 Blender 3.6–5.2+ 一键套用 RE_丝袜预设V2 与 RE_ 物理曲率驱动",
    "doc_url": "https://github.com/MyRemme/re-silk-addon",
    "tracker_url": "https://github.com/MyRemme/re-silk-addon/issues",
    "category": "3D View",
}
'''


def inject_bl_info(init_text: str) -> str:
    anchor = "# Homepage: https://space.bilibili.com/1746890498"
    if anchor not in init_text:
        raise ValueError("Expected author/homepage header anchor not found in __init__.py")
    return init_text.replace(anchor, anchor + "\n" + BL_INFO_BLOCK, 1)


def build() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    init_path = os.path.join(SRC_DIR, "__init__.py")
    manifest_path = os.path.join(SRC_DIR, "blender_manifest.toml")
    preset_path = os.path.join(SRC_DIR, "assets", "re_preset.blend")

    with open(init_path, "r", encoding="utf-8") as f:
        init_src = f.read()
    legacy_init_src = inject_bl_info(init_src)

    z42 = os.path.join(OUT_DIR, f"re_silk_addon_v{VERSION_STR}_blender4.2_5.x.zip")
    z36 = os.path.join(OUT_DIR, f"re_silk_addon_v{VERSION_STR}_blender3.6_4.1.zip")

    with zipfile.ZipFile(z42, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(manifest_path, "blender_manifest.toml")
        zf.writestr("__init__.py", init_src.encode("utf-8"))
        zf.write(preset_path, "assets/re_preset.blend")

    with zipfile.ZipFile(z36, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("cyrene_silk_oneclick/__init__.py", legacy_init_src.encode("utf-8"))
        zf.write(preset_path, "cyrene_silk_oneclick/assets/re_preset.blend")

    for zp in (z42, z36):
        with zipfile.ZipFile(zp, "r") as zf:
            assert zf.testzip() is None, f"CRC check failed for {zp}"
        sha = hashlib.sha256(open(zp, "rb").read()).hexdigest()[:12]
        print(f"Built {os.path.basename(zp)} ({os.path.getsize(zp)} B, sha256={sha})")


if __name__ == "__main__":
    build()
