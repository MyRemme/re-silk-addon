"""Build the Blender 4.2–5.x extension and Blender 3.6–4.1 legacy ZIP packages."""

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src" / "cyrene_silk_oneclick"
OUT_DIR = ROOT / "releases"

VERSION_STR = "2.3"
BL_INFO_BLOCK = '''
bl_info = {
    "name": "RE 丝袜预设 V2.3",
    "author": "MyRemme",
    "version": (2, 3, 0),
    "blender": (3, 6, 0),
    "location": "3D 视口 > 侧边栏 (N) > RE 丝袜",
    "description": "一键套用黑丝、白丝、渔网、珠光与马油材质，支持实时物理应变驱动",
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
    OUT_DIR.mkdir(exist_ok=True)
    init_path = SRC_DIR / "__init__.py"
    manifest_path = SRC_DIR / "blender_manifest.toml"
    preset_path = SRC_DIR / "assets" / "re_preset.blend"
    python_paths = sorted(SRC_DIR.rglob("*.py"))
    legacy_init_src = inject_bl_info(init_path.read_text(encoding="utf-8"))

    z42 = OUT_DIR / f"re_silk_addon_v{VERSION_STR}_blender4.2_5.x.zip"
    z36 = OUT_DIR / f"re_silk_addon_v{VERSION_STR}_blender3.6_4.1.zip"

    with zipfile.ZipFile(z42, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(manifest_path, "blender_manifest.toml")
        for path in python_paths:
            zf.write(path, path.relative_to(SRC_DIR).as_posix())
        zf.write(preset_path, "assets/re_preset.blend")

    with zipfile.ZipFile(z36, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in python_paths:
            name = f"{SRC_DIR.name}/{path.relative_to(SRC_DIR).as_posix()}"
            if path == init_path:
                zf.writestr(name, legacy_init_src.encode("utf-8"))
            else:
                zf.write(path, name)
        zf.write(preset_path, f"{SRC_DIR.name}/assets/re_preset.blend")

    for zp in (z42, z36):
        with zipfile.ZipFile(zp, "r") as zf:
            assert zf.testzip() is None, f"CRC check failed for {zp}"
        sha = hashlib.sha256(zp.read_bytes()).hexdigest()[:12]
        print(f"Built {zp.name} ({zp.stat().st_size} B, sha256={sha})")


if __name__ == "__main__":
    build()
