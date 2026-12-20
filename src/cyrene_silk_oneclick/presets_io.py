"""Reset stocking materials and exchange user presets as JSON."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from zlib import crc32

import bpy
from bpy.props import BoolProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import materials


_NO_PRESET = ":none"
_EMPTY_ITEM = (_NO_PRESET, "选择自定义预设", "", 0)
_ENUM_ITEMS = [_EMPTY_ITEM]
_ENUM_ITEMS_BY_NAME = {}
_ENUM_NUMBERS = {0}
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]+')
_RESERVED_FILENAME = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.IGNORECASE)
_FLOAT32_MAX = float.fromhex("0x1.fffffep127")


def get_presets_dir():
    directory = bpy.utils.user_resource("CONFIG", path="re_silk_presets", create=True)
    path = Path(directory) if directory else Path.home() / ".re_silk_presets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_name(name):
    name = _INVALID_FILENAME_CHARS.sub("_", name).strip(" .")
    if _RESERVED_FILENAME.fullmatch(name.split(".", 1)[0].rstrip()):
        name = "_" + name
    # Allow room for the extension on filesystems with a byte-based name limit.
    return name.encode("utf-8")[:240].decode("utf-8", errors="ignore").rstrip(" .")


def list_user_presets():
    try:
        return sorted(
            (path.stem for path in get_presets_dir().glob("*.json")
             if path.suffix == ".json" and path.is_file() and _safe_name(path.stem) == path.stem),
            key=lambda name: (name.casefold(), name),
        )
    except OSError:
        return []


def user_preset_enum_items(self, context):
    items = [_EMPTY_ITEM]
    for name in list_user_presets():
        if name not in _ENUM_ITEMS_BY_NAME:
            number = crc32(name.encode("utf-8")) & 0x7fffffff
            while number in _ENUM_NUMBERS:
                number = (number + 1) & 0x7fffffff
            _ENUM_NUMBERS.add(number)
            # Keep all returned tuples alive for Blender's dynamic enum callbacks.
            _ENUM_ITEMS_BY_NAME[name] = (name, name, "", number)
        items.append(_ENUM_ITEMS_BY_NAME[name])
    _ENUM_ITEMS[:] = items
    return _ENUM_ITEMS


def _library_path(name):
    if not name or name == _NO_PRESET:
        raise ValueError("请先选择自定义预设")
    safe_name = _safe_name(name)
    if not safe_name:
        raise ValueError("请输入有效的预设名称")
    return get_presets_dir() / (safe_name + ".json")


def _select_library_preset(context, path):
    key = os.path.normcase(path.stem)
    for name in list_user_presets():
        if os.path.normcase(name) == key:
            context.scene.cyrene_silk.user_preset_name = name
            break


def _stocking_target(context):
    from . import get_drive_modifier

    obj = context.active_object
    if obj is not None and obj.type == "MESH" and (
        materials.get_preset_id_from_material(obj.active_material) is not None or get_drive_modifier(obj) is not None
    ):
        return obj
    return None


def _current_shader(context):
    from . import get_stocking_shader_group_node

    obj = context.active_object
    node = get_stocking_shader_group_node(obj)
    if node is not None and materials.uses_metric_uv(materials.get_preset_id_from_material(obj.active_material)):
        return node
    return None


def _capture_preset(context):
    node = _current_shader(context)
    if node is None:
        raise ValueError("当前物体没有可保存的丝袜材质参数")
    params = {
        socket.name: tuple(socket.default_value) if socket.type == "RGBA" else socket.default_value
        for socket in node.inputs if socket.type in {"VALUE", "RGBA"}
    }
    return {
        "schema_ver": materials.BUILDER_VERSION,
        "preset_id": materials.get_preset_id_from_material(context.active_object.active_material),
        "params": params,
    }


def _write_preset(path, data):
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent,
                                suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read_preset(path):
    with path.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or not isinstance(data.get("schema_ver"), str):
        raise ValueError("无效的预设 JSON 格式")
    preset_id = data.get("preset_id")
    if not isinstance(preset_id, str) or not materials.uses_metric_uv(preset_id):
        raise ValueError("预设 JSON 中的丝袜预设类型无效")
    if not isinstance(data.get("params"), dict):
        raise ValueError("预设 JSON 缺少有效的材质参数")
    return data


def _validate_parameter(name, value, is_color):
    def is_number(channel):
        return type(channel) in (int, float) and -_FLOAT32_MAX <= channel <= _FLOAT32_MAX

    if is_color:
        if isinstance(value, (tuple, list)) and len(value) == 4 and all(map(is_number, value)):
            return tuple(value)
    elif is_number(value):
        return value
    raise ValueError(f"材质参数值无效：{name}")


def _apply_params(obj, node, params):
    from . import get_drive_modifier, sync_cuff_cut_to_material, prepare_cutout, sync_cutout, tear_geometry

    mat = obj.active_material
    if mat.library is not None:
        raise ValueError("链接材质的参数不可编辑")
    values = [
        (socket, _validate_parameter(socket.name, params[socket.name], socket.type == "RGBA"))
        for socket in node.inputs if socket.name in params and socket.type in {"VALUE", "RGBA"}
    ]
    cuff = node.inputs.get(materials.CUFF_TOP)
    old_cuff = cuff.default_value if cuff is not None else None
    tear_geometry.clear(obj)
    if materials.OPEN_TOE in node.inputs:
        opening = params.get(materials.OPEN_TOE, node.inputs[materials.OPEN_TOE].default_value)
        style = params.get(materials.OPEN_TOE_STYLE, node.inputs[materials.OPEN_TOE_STYLE].default_value)
        prepare_cutout(obj, opening, min(1, round(style)), bpy.context.scene.cyrene_silk)
    for socket, value in values:
        socket.default_value = min(value, 1.0) if socket.name == materials.OPEN_TOE_STYLE else value
        if socket.name == materials.COLOR:
            mat.diffuse_color = socket.default_value
    sync_cutout(obj, bpy.context.scene.cyrene_silk)
    if cuff is not None and cuff.default_value != old_cuff:
        sync_cuff_cut_to_material(obj, get_drive_modifier(obj), mat)
    tear_geometry.sync_from_material(obj)


def _apply_preset(context, data):
    obj = _stocking_target(context)
    if obj is None:
        raise ValueError("请先选中丝袜物体")
    preset_id, params = data["preset_id"], data["params"]
    current_id, engine_key = materials.identify_material(obj.active_material)
    # Validate known inputs before switching so a malformed file cannot change the material.
    defaults = materials.get_factory_defaults(preset_id, engine_key)
    for name, default in defaults.items():
        if name in params:
            _validate_parameter(name, params[name], isinstance(default, tuple))
    if current_id != preset_id:
        # Reject an impossible web before switch_preset can change the current material.
        from . import toe_web, _pose_refit_source
        opening = params.get(materials.OPEN_TOE, defaults.get(materials.OPEN_TOE, 0.0))
        style = round(params.get(materials.OPEN_TOE_STYLE, defaults.get(materials.OPEN_TOE_STYLE, 0)))
        if opening > .005 and style >= 1:
            settings = context.scene.cyrene_silk
            toe_web.open_mesh(obj, _pose_refit_source(context, obj),
                              (settings.web_left, settings.web_right), probe=True)
        if "FINISHED" not in bpy.ops.cyrene_silk.switch_preset(preset=preset_id):
            raise ValueError("无法切换到预设 JSON 对应的丝袜材质")
    else:
        materials.upgrade_material_shader(obj.active_material)
    node = _current_shader(context)
    if node is None:
        raise ValueError("当前物体没有可编辑的丝袜着色器组")
    _apply_params(obj, node, params)


class CYRENE_SILK_OT_reset_material_params(Operator):
    bl_idname = "cyrene_silk.reset_material_params"
    bl_label = "重置参数"
    bl_options = {"REGISTER", "UNDO"}

    keep_cuff_height: BoolProperty(name="保留当前袜口高度", default=True)

    @classmethod
    def poll(cls, context):
        return _current_shader(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.active_object
        mat = obj.active_material
        try:
            materials.upgrade_material_shader(mat)
            defaults = materials.get_factory_defaults(*materials.identify_material(mat))
            if self.keep_cuff_height:
                defaults.pop(materials.CUFF_TOP, None)
            _apply_params(obj, _current_shader(context), defaults)
        except (RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "已重置丝袜材质参数")
        return {"FINISHED"}


class CYRENE_SILK_OT_save_user_preset(Operator):
    bl_idname = "cyrene_silk.save_user_preset"
    bl_label = "保存自定义预设"

    preset_name: StringProperty(name="预设名称")

    @classmethod
    def poll(cls, context):
        return _current_shader(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        try:
            path = _library_path(self.preset_name)
            _write_preset(path, _capture_preset(context))
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _select_library_preset(context, path)
        self.report({"INFO"}, f"已保存预设：{path.stem}")
        return {"FINISHED"}


class CYRENE_SILK_OT_load_user_preset(Operator):
    bl_idname = "cyrene_silk.load_user_preset"
    bl_label = "加载自定义预设"
    bl_options = {"REGISTER", "UNDO"}

    preset_name: StringProperty(name="预设名称", default="")

    @classmethod
    def poll(cls, context):
        return _stocking_target(context) is not None

    def execute(self, context):
        name = self.preset_name or context.scene.cyrene_silk.user_preset_name
        try:
            path = _library_path(name)
            _apply_preset(context, _read_preset(path))
        except (OSError, RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _select_library_preset(context, path)
        self.report({"INFO"}, f"已加载预设：{path.stem}")
        return {"FINISHED"}


class CYRENE_SILK_OT_delete_user_preset(Operator):
    bl_idname = "cyrene_silk.delete_user_preset"
    bl_label = "删除自定义预设"

    preset_name: StringProperty(name="预设名称", default="")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        settings = context.scene.cyrene_silk
        selected = settings.user_preset_name or ""
        try:
            path = _library_path(self.preset_name or selected)
            path.unlink()
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if os.path.normcase(path.stem) == os.path.normcase(selected):
            settings.user_preset_name = _NO_PRESET
        self.report({"INFO"}, f"已删除预设：{path.stem}")
        return {"FINISHED"}


class CYRENE_SILK_OT_export_user_preset(Operator, ExportHelper):
    bl_idname = "cyrene_silk.export_user_preset"
    bl_label = "导出自定义预设"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return _current_shader(context) is not None

    def execute(self, context):
        try:
            path = Path(bpy.path.ensure_ext(self.filepath, self.filename_ext))
            _write_preset(path, _capture_preset(context))
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"已导出预设：{path.name}")
        return {"FINISHED"}


class CYRENE_SILK_OT_import_user_preset(Operator, ImportHelper):
    bl_idname = "cyrene_silk.import_user_preset"
    bl_label = "导入自定义预设"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})
    save_to_library: BoolProperty(name="保存到自定义预设库", default=True)

    @classmethod
    def poll(cls, context):
        return _stocking_target(context) is not None

    def execute(self, context):
        path = Path(self.filepath)
        try:
            data = _read_preset(path)
            _apply_preset(context, data)
        except (OSError, RuntimeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if self.save_to_library:
            try:
                saved_path = _library_path(_safe_name(path.stem) or "导入的预设")
                _write_preset(saved_path, data)
                _select_library_preset(context, saved_path)
            except (OSError, ValueError) as exc:
                self.report({"WARNING"}, f"已应用预设，保存到预设库失败：{exc}")
                return {"FINISHED"}
        self.report({"INFO"}, f"已导入预设：{path.name}")
        return {"FINISHED"}


CLASSES = (
    CYRENE_SILK_OT_reset_material_params,
    CYRENE_SILK_OT_save_user_preset,
    CYRENE_SILK_OT_load_user_preset,
    CYRENE_SILK_OT_delete_user_preset,
    CYRENE_SILK_OT_export_user_preset,
    CYRENE_SILK_OT_import_user_preset,
)
