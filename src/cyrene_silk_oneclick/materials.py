"""Stocking preset registry and runtime shader construction for Blender 3.6+."""

import math
from pathlib import Path

import bpy


BUILDER_VERSION = "2.5.0"
PRESET_BLEND_PATH = Path(__file__).resolve().parent / "assets" / "re_preset.blend"
SHADER_GROUP_PREFIX = "RE_丝袜预设"
UV_MAP = "RE_Metric_UV"
FISHNET_UV_MAP = "RE_Fishnet_UV"

PRESET_ITEMS = (
    # Keep the v2.2 enum numbers so saved scene settings still resolve.
    ("BLACK_60D", "黑丝 60D", "60D 半透哑光黑丝（推荐）", 0),
    ("WHITE_15D", "白丝 15D", "15D 超薄暖肤白丝", 1),
    ("FISHNET", "渔网袜", "菱形网眼与实心罗纹袜口", 3),
    ("PEARL_BLACK", "珠光黑", "冷调珠光与细腻微闪", 4),
    ("PEARL_FLESH", "珠光肉", "暖香槟珠光与细腻微闪", 5),
    ("OIL_BLACK", "马油黑", "纵向油亮高光黑丝", 6),
    ("OIL_FLESH", "马油肉", "纵向油亮高光肤色丝袜", 7),
    ("HEATMAP", "主曲率热力图", "调试用：可视化 κ2 主曲率分布", 2),
)

_MATERIAL_STEMS = {
    "BLACK_60D": "M_黑丝_60D",
    "WHITE_15D": "M_白丝_15D",
    "FISHNET": "M_渔网袜",
    "PEARL_BLACK": "M_珠光黑",
    "PEARL_FLESH": "M_珠光肉",
    "OIL_BLACK": "M_马油黑",
    "OIL_FLESH": "M_马油肉",
}
PRESET_MATERIALS = {
    (preset_id, engine_key): f"{stem}_{suffix}"
    for preset_id, stem in _MATERIAL_STEMS.items()
    for engine_key, suffix in (("EEVEE", "EEVEE"), ("CYCLES", "Cycles"))
}
PRESET_MATERIALS["HEATMAP", "EEVEE"] = PRESET_MATERIALS["HEATMAP", "CYCLES"] = "M_主曲率可视化热力图"

FISHNET_SIZE_PRESETS = {
    "SMALL": ("小网", 28.0, 0.115),
    "MEDIUM": ("中网", 18.0, 0.095),
    "LARGE": ("大网", 11.0, 0.080),
}
_LEGACY_FISHNET_SIZES = {
    "SMALL": (62.0, 0.095),
    "MEDIUM": (38.0, 0.075),
    "LARGE": (24.0, 0.062),
}
_V23_FISHNET_WIDTHS = {"SMALL": 0.165, "LARGE": 0.125}
FISHNET_DENSITY = "网眼密度"
FISHNET_WIDTH = "网绳粗细"
DENIER = "丹尼尔厚度 (D)"
COLOR = "丝袜颜色"
STRETCH = "物理拉伸透肤强度 (全腿)"
GRAZING = "边缘掠射变厚强度"
ROUGHNESS = "织物粗糙度 (哑光感)"
KNIT = "细密针织凹凸强度"
SPECULAR = "丝绸高光强度"
WRINKLES = "受压褶皱强度 (膝窝/脚踝)"
CUFF_TOP = "袜口顶部高度 %"
CUFF_LENGTH = "袜口罗纹宽度 %"
ANTI_RUN = "防脱丝带宽度 %"
SHADOW_GUARD = "EEVEE防阴影噪点"
HIGHLIGHT_ROTATION = "高光带旋转"
PEARL_TINT = "珠光色调"
TOE = "脚尖加固强度"
SPECULAR_TINT = "高光染色"
SHEEN_TINT = "纤维光泽色调"
SHEEN_WEIGHT = "纤维光泽强度"
NYLON_IOR = "尼龙折射率"
TENSION_ROUGHNESS_MIN = "紧绷粗糙度下限"

_ZONES_GROUP = "NG_Stocking_Zones_Pct"
_SHEER_GROUP = "NG_Sheer_TensionDominant"
_WRINKLE_GROUP = "NG_Fabric_Wrinkles"
_SHADER_OUTPUT = "着色器输出"
_EEVEE_FISHNET_OUTPUT = "EEVEE 着色器输出"
_WHITE = (1.0, 1.0, 1.0, 1.0)

_ZONE_INPUTS = (
    (CUFF_TOP, 0.872, 0.0, 1.0),
    (CUFF_LENGTH, 0.010, 0.0, 0.20),
    (ANTI_RUN, 0.025, 0.0, 0.20),
    (SHADOW_GUARD, 0.0, 0.0, 1.0),
)
_MATTE_INPUTS = (
    (COLOR, (0.0045, 0.0038, 0.0036, 1.0)),
    (DENIER, 60.0, 5.0, 200.0),
    (STRETCH, 0.62, 0.0, 2.0),
    (GRAZING, 1.52, 0.0, 3.0),
    (ROUGHNESS, 0.74, 0.65, 0.85),
    (KNIT, 0.28, 0.0, 1.0),
    (SPECULAR, 0.22, 0.0, 1.0),
    (WRINKLES, 0.34, 0.0, 1.0),
    (TOE, 0.35, 0.0, 1.0),
    *_ZONE_INPUTS,
)
_FISHNET_INPUTS = (
    (COLOR, (0.006, 0.006, 0.007, 1.0)),
    (FISHNET_DENSITY, 18.0, 6.0, 48.0),
    (FISHNET_WIDTH, 0.095, 0.03, 0.35),
    ("UV纵横比校正", 1.0, 0.4, 2.5),
    ("网格旋转角度", 45.0, -180.0, 180.0),
    ("绳股捻度", 8.0, 2.0, 16.0),
    ("网绳圆润凹凸", 0.85, 0.0, 1.5),
    ("拉伸变细强度", 0.25, 0.0, 1.0),
    (ROUGHNESS, 0.72, 0.0, 1.0),
    (SPECULAR, 0.24, 0.0, 1.0),
    ("网绳投影浓度", 0.65, 0.0, 1.0),
    ("脚尖实心包头", 0.0, 0.0, 1.0),
    (CUFF_TOP, 0.872, 0.0, 1.0),
    (CUFF_LENGTH, 0.036, 0.0, 0.20),
    (ANTI_RUN, 0.018, 0.0, 0.20),
    (SHADOW_GUARD, 0.0, 0.0, 1.0),
)
_PEARL_INPUTS = (
    (COLOR, (0.0020, 0.0020, 0.0026, 1.0)),
    (PEARL_TINT, (0.90, 0.92, 1.0, 1.0)),
    (DENIER, 30.0, 5.0, 200.0),
    (STRETCH, 0.56, 0.0, 2.0),
    (GRAZING, 1.75, 0.0, 3.0),
    ("珠光强度", 0.85, 0.0, 2.5),
    ("微闪颗粒强度", 1.0, 0.0, 1.0),
    ("微闪颗粒密度", 2100.0, 600.0, 3600.0),
    ("星光闪烁锐度", 20.0, 2.0, 40.0),
    ("星光自发光强度", 9.0, 0.0, 25.0),
    ("珠光柔度", 0.55, 0.0, 1.0),
    ("丝缎各向异性", 0.45, 0.0, 1.0),
    (HIGHLIGHT_ROTATION, 0.0, 0.0, 1.0),
    (ROUGHNESS, 0.50, 0.0, 1.0),
    (KNIT, 0.18, 0.0, 1.0),
    (SPECULAR, 0.32, 0.0, 1.0),
    (SHEEN_WEIGHT, 0.12, 0.0, 1.0),
    (SHEEN_TINT, (0.16, 0.16, 0.20, 1.0)),
    (WRINKLES, 0.28, 0.0, 1.0),
    (TOE, 0.35, 0.0, 1.0),
    *_ZONE_INPUTS,
)
_OIL_INPUTS = (
    (COLOR, (0.0042, 0.0030, 0.0026, 1.0)),
    (DENIER, 24.0, 5.0, 200.0),
    (STRETCH, 0.58, 0.0, 2.0),
    (GRAZING, 1.55, 0.0, 3.0),
    ("油亮清漆强度", 0.0, 0.0, 0.25),
    ("油光柔度", 0.38, 0.38, 1.0),
    ("纵向拉光强度", 0.68, 0.0, 1.0),
    (HIGHLIGHT_ROTATION, 0.25, 0.0, 1.0),
    ("紧绷增亮强度", 0.55, 0.0, 1.0),
    (ROUGHNESS, 0.29, 0.0, 1.0),
    (TENSION_ROUGHNESS_MIN, 0.21, 0.0, 0.60),
    (KNIT, 0.16, 0.0, 1.0),
    (SPECULAR, 0.62, 0.0, 1.0),
    (SPECULAR_TINT, (0.78, 0.66, 0.58, 1.0)),
    (NYLON_IOR, 1.53, 1.0, 2.0),
    (SHEEN_WEIGHT, 0.03, 0.0, 1.0),
    (SHEEN_TINT, (0.12, 0.10, 0.10, 1.0)),
    (WRINKLES, 0.28, 0.0, 1.0),
    (TOE, 0.35, 0.0, 1.0),
    *_ZONE_INPUTS,
)
_LEGACY_SLIDERS = (
    COLOR, DENIER, STRETCH, GRAZING, ROUGHNESS, KNIT, SPECULAR,
    CUFF_TOP, CUFF_LENGTH, ANTI_RUN, WRINKLES, SHADOW_GUARD,
)

_PRESET_OVERRIDES = {
    "PEARL_FLESH": {
        COLOR: (0.46, 0.27, 0.17, 1.0),
        PEARL_TINT: (1.0, 0.93, 0.80, 1.0),
        DENIER: 17.0, STRETCH: 0.50, GRAZING: 1.28,
        ROUGHNESS: 0.42, "珠光强度": 0.90,
        "丝缎各向异性": 0.52, SPECULAR: 0.36,
        SHEEN_WEIGHT: 0.20, SHEEN_TINT: (1.0, 0.90, 0.78, 1.0),
        WRINKLES: 0.25, TOE: 0.30,
    },
    "OIL_FLESH": {
        COLOR: (0.50, 0.26, 0.135, 1.0),
        DENIER: 15.0, STRETCH: 0.48, GRAZING: 1.25,
        ROUGHNESS: 0.26, TENSION_ROUGHNESS_MIN: 0.19,
        "纵向拉光强度": 0.72, SPECULAR: 0.66, SPECULAR_TINT: (1.0, 0.82, 0.65, 1.0),
        NYLON_IOR: 1.52, SHEEN_WEIGHT: 0.08, SHEEN_TINT: (0.96, 0.78, 0.64, 1.0),
        KNIT: 0.12, WRINKLES: 0.25, TOE: 0.30,
    },
}
_EEVEE_KNIT = {"BLACK_60D": 0.16, "PEARL_BLACK": 0.18, "PEARL_FLESH": 0.18, "OIL_BLACK": 0.16, "OIL_FLESH": 0.14}
_V23_OLD_EEVEE_KNIT = {"PEARL_BLACK": 0.22, "PEARL_FLESH": 0.20, "OIL_BLACK": 0.18, "OIL_FLESH": 0.16}
_V232_EEVEE_KNIT = {**_EEVEE_KNIT, "OIL_BLACK": 0.10, "OIL_FLESH": 0.08}

# The old group interface supplies the other v2.3.0 defaults during migration.
_V230_PRESET_OVERRIDES = {
    "PEARL_FLESH": {
        COLOR: (0.78, 0.58, 0.46, 1.0),
        PEARL_TINT: (1.0, 0.93, 0.84, 1.0),
        DENIER: 20.0,
        ROUGHNESS: 0.32,
        "珠光强度": 0.82,
        "丝缎各向异性": 0.48,
        SPECULAR: 0.58,
        KNIT: 0.45,
    },
    "OIL_FLESH": {
        COLOR: (0.76, 0.55, 0.43, 1.0),
        DENIER: 18.0,
        ROUGHNESS: 0.19,
        "油亮清漆强度": 0.72,
        "油光柔度": 0.16,
        "纵向拉光强度": 0.80,
        SPECULAR: 0.70,
        KNIT: 0.30,
    },
}


_V231_PRESET_OVERRIDES = {
    "PEARL_FLESH": {
        COLOR: (0.42, 0.22, 0.15, 1.0), PEARL_TINT: (0.96, 0.86, 0.74, 1.0),
        DENIER: 16.0, STRETCH: 0.50, GRAZING: 1.25, ROUGHNESS: 0.28,
        "珠光强度": 0.90, "微闪颗粒强度": 0.70, "珠光柔度": 0.22,
        "丝缎各向异性": 0.48, HIGHLIGHT_ROTATION: 0.0, SPECULAR: 0.60, KNIT: 0.42,
    },
    "OIL_FLESH": {
        COLOR: (0.40, 0.21, 0.14, 1.0), DENIER: 16.0, STRETCH: 0.52, GRAZING: 1.25,
        ROUGHNESS: 0.21, "油亮清漆强度": 0.58, "油光柔度": 0.19, "纵向拉光强度": 0.80,
        HIGHLIGHT_ROTATION: 0.0, "紧绷增亮强度": 0.55, SPECULAR: 0.72, KNIT: 0.26,
    },
}
_V233_PRESET_OVERRIDES = {
    **_PRESET_OVERRIDES,
    "PEARL_FLESH": {
        **_PRESET_OVERRIDES["PEARL_FLESH"], PEARL_TINT: (1.0, 0.90, 0.78, 1.0),
        ROUGHNESS: 0.44, "微闪颗粒强度": 0.80, SHEEN_WEIGHT: 0.24,
    },
}
_V232_PRESET_OVERRIDES = {
    **_V233_PRESET_OVERRIDES,
    "OIL_FLESH": {
        **_PRESET_OVERRIDES["OIL_FLESH"],
        ROUGHNESS: 0.31, TENSION_ROUGHNESS_MIN: 0.24,
        "纵向拉光强度": 0.68, SPECULAR: 0.58, SPECULAR_TINT: (1.0, 0.80, 0.62, 1.0),
    },
}
_LEGACY_MATTE_OVERRIDES = {
    "EEVEE": {STRETCH: 0.56, GRAZING: 1.48, KNIT: 0.22, CUFF_TOP: 0.872, SHADOW_GUARD: 1.0},
    "CYCLES": {CUFF_TOP: 0.872},
}


def _check_preset_file():
    if not PRESET_BLEND_PATH.is_file():
        raise FileNotFoundError(f"未找到内置预设文件: {PRESET_BLEND_PATH}")


def ensure_library_node_groups(names):
    missing = [name for name in names if name not in bpy.data.node_groups]
    if missing:
        _check_preset_file()
        with bpy.data.libraries.load(str(PRESET_BLEND_PATH), link=False) as (data_from, data_to):
            data_to.node_groups = [name for name in missing if name in data_from.node_groups]
    groups = tuple(bpy.data.node_groups.get(name) for name in names)
    unavailable = [name for name, group in zip(names, groups) if group is None]
    if unavailable:
        raise RuntimeError(f"未能加载节点组: {', '.join(unavailable)}")
    return groups


def identify_material(mat):
    if mat is None:
        return None, None
    preset_id = mat.get("re_silk_preset")
    engine_key = mat.get("re_silk_engine")
    if isinstance(preset_id, str) and isinstance(engine_key, str) and (preset_id, engine_key) in PRESET_MATERIALS:
        return preset_id, engine_key
    # Old files have untagged materials, including Blender's numbered copies.
    for (preset_id, engine_key), name in PRESET_MATERIALS.items():
        if mat.name == name or mat.name.startswith(name + "."):
            return preset_id, engine_key
    return None, None


def get_preset_id_from_material(mat):
    return identify_material(mat)[0]


def configure_material_engine_flags(mat, preset_id, engine_key):
    is_eevee = engine_key == "EEVEE"
    is_fishnet = preset_id == "FISHNET"
    is_blended = is_eevee and not is_fishnet and preset_id != "HEATMAP"

    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED" if is_blended else "DITHERED"
    elif hasattr(mat, "blend_method"):
        if preset_id == "HEATMAP":
            mat.blend_method = "OPAQUE"
        elif is_fishnet and is_eevee:
            mat.blend_method = "CLIP"
            mat.alpha_threshold = 0.5
        else:
            mat.blend_method = "BLEND" if is_blended else "HASHED"

    if hasattr(mat, "shadow_method"):
        if preset_id == "HEATMAP":
            mat.shadow_method = "OPAQUE"
        elif is_fishnet and is_eevee:
            mat.shadow_method = "CLIP"
        else:
            mat.shadow_method = "NONE" if is_blended else "HASHED"
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = not is_blended
    if is_blended:
        if hasattr(mat, "use_transparency_overlap"):
            mat.use_transparency_overlap = False
        if hasattr(mat, "show_transparent_back"):
            mat.show_transparent_back = False


def get_shader_sliders_for_group(group_node):
    names = tuple(sock.name for sock in group_node.inputs if hasattr(sock, "default_value"))
    if group_node.node_tree.name.startswith(SHADER_GROUP_PREFIX + "V2"):
        ordered = tuple(name for name in _LEGACY_SLIDERS if name in names)
        return ordered + tuple(name for name in names if name not in ordered)
    return names


def _group_socket(tree, name, in_out, socket_type, default=None, limits=()):
    if hasattr(tree, "interface"):
        socket = tree.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    else:
        sockets = tree.inputs if in_out == "INPUT" else tree.outputs
        socket = sockets.new(socket_type, name)
    for attr, value in zip(("min_value", "max_value"), limits):
        if hasattr(socket, attr):
            setattr(socket, attr, value)
    if default is not None and hasattr(socket, "default_value"):
        socket.default_value = default


_PRINCIPLED_ALIASES = {
    "Specular IOR Level": ("Specular",),
    "Anisotropic IOR Level": ("Anisotropic",),
    "Emission Color": ("Emission",),
    "Coat Weight": ("Clearcoat",),
    "Coat Roughness": ("Clearcoat Roughness",),
    "Coat Normal": ("Clearcoat Normal",),
    "Sheen Weight": ("Sheen",),
}
_OPTIONAL_PRINCIPLED = {"Coat IOR", "Coat Tint", "Coat Normal", "Sheen Roughness"}


class _ShaderGraph:
    def __init__(self, tree):
        self.tree = tree
        self.column = 0
        self.rows = {}

    def node(self, kind, label="", **properties):
        node = self.tree.nodes.new(kind)
        node.label = label
        row = self.rows.get(self.column, 0)
        node.location = (self.column * 240, -row * 290)
        self.rows[self.column] = row + 1
        for name, value in properties.items():
            setattr(node, name, value)
        return node

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def bind(self, node, values):
        for name, value in values.items():
            self.set(node.inputs[name], value)

    def math(self, operation, a, b=None, label=""):
        node = self.node("ShaderNodeMath", label, operation=operation)
        self.set(node.inputs[0], a)
        if b is not None:
            self.set(node.inputs[1], b)
        return node.outputs[0]

    def clamp(self, value, low, high):
        node = self.node("ShaderNodeClamp")
        self.bind(node, {"Value": value, "Min": low, "Max": high})
        return node.outputs["Result"]

    def map_range(self, value, low, high, start, end, label=""):
        node = self.node("ShaderNodeMapRange", label, clamp=True)
        self.bind(node, {"Value": value, "From Min": low, "From Max": high, "To Min": start, "To Max": end})
        return node.outputs[0]

    def mix(self, data_type, factor, a, b, label=""):
        node = self.node("ShaderNodeMix", label, data_type=data_type, clamp_factor=True)
        a_index, b_index, out_index, socket_type = (2, 3, 0, "VALUE") if data_type == "FLOAT" else (6, 7, 2, "RGBA")
        # Mix has duplicate display names. Fall back to name and type together.
        self.set(_mix_socket(node.inputs, 0, "Factor", "VALUE"), factor)
        self.set(_mix_socket(node.inputs, a_index, "A", socket_type), a)
        self.set(_mix_socket(node.inputs, b_index, "B", socket_type), b)
        return _mix_socket(node.outputs, out_index, "Result", socket_type)

    def attribute(self, name):
        return self.node("ShaderNodeAttribute", name, attribute_name=name).outputs["Fac"]

    def bump(self, height, strength, distance, normal=None, label=""):
        node = self.node("ShaderNodeBump", label)
        self.bind(node, {"Height": height, "Strength": strength, "Distance": distance})
        if normal is not None:
            self.set(node.inputs["Normal"], normal)
        return node.outputs["Normal"]

    def wave(self, uv, direction, scale, distortion=0.0, label=""):
        node = self.node("ShaderNodeTexWave", label, wave_type="BANDS", bands_direction=direction)
        self.bind(node, {"Vector": uv, "Scale": scale, "Distortion": distortion})
        return node.outputs["Fac"]

    def noise(self, coordinates, scale, detail, roughness=0.5, label=""):
        node = self.node("ShaderNodeTexNoise", label, noise_dimensions="3D")
        self.bind(node, {"Vector": coordinates, "Scale": scale, "Detail": detail, "Roughness": roughness})
        return node.outputs["Fac"]

    def vector(self, operation, a, b=None):
        node = self.node("ShaderNodeVectorMath", operation=operation)
        self.set(node.inputs[0], a)
        if b is not None:
            self.set(node.inputs["Scale"] if operation == "SCALE" else node.inputs[1], b)
        return node.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]

    def subgroup(self, tree, values):
        node = self.node("ShaderNodeGroup", tree.name, node_tree=tree)
        self.bind(node, values)
        return node.outputs

    def principled(self, values):
        node = self.node("ShaderNodeBsdfPrincipled")
        for name, value in values.items():
            socket = node.inputs.get(name)
            if socket is None:
                for alias in _PRINCIPLED_ALIASES.get(name, ()):
                    socket = node.inputs.get(alias)
                    if socket is not None:
                        break
            if socket is None and name in _OPTIONAL_PRINCIPLED:
                continue
            if socket is None:
                raise RuntimeError(f"Principled BSDF: {name}")
            if name == "Specular Tint" and socket.type == "VALUE":
                value = 0.35
            elif name == "Sheen Tint" and socket.type == "VALUE":
                if isinstance(value, tuple):
                    red, green, blue, _ = value
                    value = red * 0.2126 + green * 0.7152 + blue * 0.0722
                else:
                    value = 0.0
            self.set(socket, value)
        return node.outputs["BSDF"]

    def transparent(self, color=_WHITE):
        node = self.node("ShaderNodeBsdfTransparent")
        self.set(node.inputs["Color"], color)
        return node.outputs["BSDF"]

    def mix_shader(self, factor, a, b, label=""):
        node = self.node("ShaderNodeMixShader", label)
        for socket, value in zip(node.inputs, (factor, a, b)):
            self.set(socket, value)
        return node.outputs[0]


def _mix_socket(sockets, index, name, socket_type):
    socket = sockets[index] if index < len(sockets) else None
    if socket is not None and socket.name == name and socket.type == socket_type:
        return socket
    return next(socket for socket in sockets if socket.name == name and socket.type == socket_type)


def _stocking_zones(graph, inputs, zones_tree):
    return graph.subgroup(zones_tree, {
        "Cuff Top Height %": inputs[CUFF_TOP],
        "Cuff Length %": inputs[CUFF_LENGTH],
        "Anti-Run Length %": inputs[ANTI_RUN],
    })


def _uv_inputs(graph, uv_map=UV_MAP):
    uv = graph.node("ShaderNodeUVMap", uv_map=uv_map).outputs["UV"]
    tangent = graph.node("ShaderNodeTangent", direction_type="UV_MAP", uv_map=uv_map).outputs["Tangent"]
    distance = graph.node("ShaderNodeCameraData").outputs["View Distance"]
    knee_stretch = graph.attribute("knee_stretch")
    return uv, tangent, distance, knee_stretch


def _cord_coordinate(graph, coordinate):
    fractional = graph.math("FRACT", coordinate)
    centered = graph.math("SUBTRACT", fractional, 0.5)
    return graph.math("MULTIPLY", centered, 2.0)


def _view_alignment(graph, geometry, normal):
    return graph.clamp(graph.vector("DOT_PRODUCT", geometry["Incoming"], normal), 0.0, 1.0)


def _fishnet_rope(graph, along, across, width, turns, twist_sign, fade, knot):
    math_node = graph.math
    radius = graph.clamp(math_node("DIVIDE", across, math_node("MAXIMUM", width, 0.01)), -1.0, 1.0)
    tile = math_node("FRACT", along)
    twist = math_node("ADD", math_node("MULTIPLY", turns, tile), math_node("MULTIPLY", radius, twist_sign * 0.55))
    phase = math_node("MULTIPLY", twist, math.tau)
    crown = math_node("MULTIPLY", math_node("SINE", phase), 0.35)
    harmonic = math_node("ADD", math_node("MULTIPLY", phase, 2.0), 0.7)
    crevice = math_node("MULTIPLY", math_node("SINE", harmonic), 0.15)
    ply = graph.mix("FLOAT", fade, 0.5, math_node("ADD", 0.5, math_node("ADD", crown, crevice)))
    edge = math_node("ADD", 1.0, math_node("MULTIPLY", math_node("SUBTRACT", ply, 0.5), 0.09))
    knot_width = math_node("ADD", 1.0, math_node("MULTIPLY", knot, 0.34))
    effective_width = math_node("MULTIPLY", width, math_node("MULTIPLY", edge, knot_width))
    distance = math_node("ABSOLUTE", across)
    mask = graph.map_range(distance, math_node("MULTIPLY", effective_width, 0.88), effective_width, 1.0, 0.0)
    normalized = math_node("DIVIDE", distance, effective_width)
    profile = math_node("SUBTRACT", 1.0, math_node("MULTIPLY", normalized, normalized))
    arch = math_node("SQRT", graph.clamp(profile, 0.0, 1.0))
    height = math_node("MULTIPLY", arch, graph.mix("FLOAT", ply, 0.62, 1.0))

    fiber_phase = math_node("MULTIPLY", tile, math.tau)
    fiber_coords = graph.node("ShaderNodeCombineXYZ", "Periodic fiber noise coordinates")
    graph.bind(fiber_coords, {
        "X": math_node("COSINE", fiber_phase), "Y": math_node("SINE", fiber_phase),
        "Z": math_node("MULTIPLY", radius, 18.0),
    })
    fiber = graph.noise(fiber_coords.outputs["Vector"], 3.0, 2.0, label="Longitudinal nylon fibers")
    return mask, height, ply, fiber, normalized


def _build_fishnet(graph, inputs):
    zones_tree, = ensure_library_node_groups((_ZONES_GROUP,))
    graph.column = 1
    uv, tangent, distance, knee = _uv_inputs(graph, FISHNET_UV_MAP)
    zones = _stocking_zones(graph, inputs, zones_tree)
    height = graph.attribute("stocking_h")
    math_node = graph.math

    graph.column = 2
    xy = graph.node("ShaderNodeSeparateXYZ")
    graph.set(xy.inputs["Vector"], uv)
    count = math_node("MAXIMUM", 6.0, math_node("ROUND", inputs[FISHNET_DENSITY]), "Whole cells around each leg")
    wrapped_u = math_node("FRACT", xy.outputs["X"], label="One-period circumferential phase")
    u_cells = math_node("MULTIPLY", count, wrapped_u)
    v_cells = math_node("MULTIPLY", count, math_node("MULTIPLY", inputs["UV纵横比校正"], xy.outputs["Y"]))
    shear = math_node("DIVIDE", math_node("SUBTRACT", inputs["网格旋转角度"], 45.0), 180.0)
    u_cells = math_node("ADD", u_cells, math_node("MULTIPLY", shear, v_cells), "Seam-safe lattice shear")
    coord_a = math_node("ADD", u_cells, v_cells)
    coord_b = math_node("SUBTRACT", u_cells, v_cells)
    cross_a = _cord_coordinate(graph, coord_a)
    cross_b = _cord_coordinate(graph, coord_b)

    graph.column = 3
    thinning = math_node("MULTIPLY", inputs["拉伸变细强度"], 0.45)
    stretch = math_node("MULTIPLY", knee, thinning)
    width_scale = math_node("SUBTRACT", 1.0, stretch)
    width = graph.clamp(math_node("MULTIPLY", inputs[FISHNET_WIDTH], width_scale), 0.02, 0.35)
    geometry = graph.node("ShaderNodeNewGeometry").outputs
    ndotv = _view_alignment(graph, geometry, geometry["Normal"])
    grazing_trim = graph.map_range(ndotv, 0.0, 0.45, 0.92, 1.0, "Grazing cord trim")
    width = math_node("MULTIPLY", width, grazing_trim)
    knot_radius = math_node("MULTIPLY", width, 0.85)
    radius_sq = math_node("MAXIMUM", math_node("MULTIPLY", knot_radius, knot_radius), 1e-4)
    crossing_sq = math_node("ADD", math_node("MULTIPLY", cross_a, cross_a), math_node("MULTIPLY", cross_b, cross_b))
    exponent = math_node("DIVIDE", crossing_sq, math_node("MULTIPLY", radius_sq, -1.0))
    knot = math_node("EXPONENT", exponent, label="Woven intersection")
    fade = _detail_fade(graph, distance)
    turns = math_node("ROUND", inputs["绳股捻度"])

    graph.column = 4
    mask_a, height_a, ply_a, fiber_a, radius_a = _fishnet_rope(graph, coord_b, cross_a, width, turns, 1.0, fade, knot)
    graph.column = 5
    mask_b, height_b, ply_b, fiber_b, _ = _fishnet_rope(graph, coord_a, cross_b, width, turns, -1.0, fade, knot)
    graph.column = 6
    over = math_node("MULTIPLY", height_a, math_node("ADD", 1.0, math_node("MULTIPLY", knot, 0.32)))
    tuck = graph.map_range(radius_a, 0.75, 1.15, 0.55, 1.0, "Under-crossing tuck")
    under = math_node("MULTIPLY", height_b, graph.mix("FLOAT", knot, 1.0, tuck))
    active_strand = math_node("GREATER_THAN", over, under)
    active_ply = graph.mix("FLOAT", active_strand, ply_b, ply_a)
    fiber = graph.mix("FLOAT", active_strand, fiber_b, fiber_a)

    cuff_opacity = zones["Cuff Mask"]
    cuff_hard = graph.map_range(cuff_opacity, 0.15, 0.35, 0.0, 1.0, "Hard cuff mask")
    cuff_bottom = graph.math("SUBTRACT", inputs[CUFF_TOP], inputs[CUFF_LENGTH])
    hem_top = graph.math("ADD", cuff_bottom, 0.003)
    hem_falloff = graph.map_range(height, cuff_bottom, hem_top, 1.0, 0.0, "Overlock hem falloff")
    seam_band = graph.math("MULTIPLY", cuff_hard, hem_falloff, "Overlock shading inside cuff")
    inv_cuff = graph.math("SUBTRACT", 1.0, cuff_hard)
    cord_mask = math_node("MULTIPLY", math_node("MAXIMUM", mask_a, mask_b), inv_cuff, "Mask cords out of cuff")
    toe = graph.map_range(height, 0.055, 0.022, 0.0, 1.0, "Reinforced toe")
    toe_mask = graph.math("MULTIPLY", toe, inputs["脚尖实心包头"])
    toe_opacity = graph.math("MULTIPLY", toe_mask, 0.92)
    solid = graph.math("MAXIMUM", cuff_opacity, toe_opacity)
    coverage = graph.clamp(graph.math("MAXIMUM", cord_mask, solid), 0.0, 1.0)
    alpha = graph.math("MULTIPLY", coverage, zones["Visible Mask"], "Final alpha")

    graph.column = 7
    cord_height = math_node("MULTIPLY", math_node("MAXIMUM", over, under), inv_cuff)
    micro = math_node("MULTIPLY", math_node("SUBTRACT", fiber, 0.5), math_node("MULTIPLY", fade, 0.10))
    cord_height = math_node("ADD", cord_height, math_node("MULTIPLY", micro, cord_mask))
    normal = graph.bump(cord_height, inputs["网绳圆润凹凸"], 0.00085, label="Twisted nylon cords")
    normal = _cuff_normal(graph, uv, cuff_hard, fade, normal, scale=90.0)
    roughness_delta = graph.mix("FLOAT", active_ply, 0.16, -0.10)
    roughness = graph.clamp(math_node("ADD", inputs[ROUGHNESS], math_node("MULTIPLY", roughness_delta, fade)), 0.45, 0.95)
    specular = math_node("MULTIPLY", inputs[SPECULAR], graph.mix("FLOAT", active_ply, 0.45, 1.0))
    groove = graph.mix("FLOAT", active_ply, 0.76, 1.0)
    crossing = graph.mix("FLOAT", knot, 1.0, 0.88)
    cord_ao = graph.clamp(math_node("MULTIPLY", groove, crossing), 0.68, 1.0)
    color_gain = graph.mix("FLOAT", cord_mask, 1.0, cord_ao)
    color_gain = math_node("MULTIPLY", color_gain, graph.mix("FLOAT", seam_band, 1.0, 0.76))
    base_color = graph.vector("SCALE", inputs[COLOR], color_gain)
    fabric = _cuff_principled(graph, inputs, height, cuff_hard, zones["Visible Mask"], {
        "Base Color": base_color, "IOR": 1.54, "Roughness": roughness,
        "Specular IOR Level": specular, "Anisotropic IOR Level": 0.08,
        "Tangent": tangent, "Normal": normal, "Alpha": alpha, "Sheen Weight": 0.55,
        "Sheen Roughness": 0.68, "Sheen Tint": (0.14, 0.14, 0.16, 1.0), "Coat Weight": 0.0,
    }, cuff_specular=0.22, cuff_sheen=0.32)
    clear = graph.transparent()
    surface = graph.mix_shader(zones["Visible Mask"], clear, fabric, "Clear above cuff")
    shadow_ray = graph.node("ShaderNodeLightPath").outputs["Is Shadow Ray"]
    guard = graph.math("GREATER_THAN", inputs[SHADOW_GUARD], 0.5)

    graph.column = 8
    cord_transmission = graph.math("SUBTRACT", 1.0, inputs["网绳投影浓度"])
    cord_transmission = graph.mix("FLOAT", cuff_hard, cord_transmission, 0.48)
    shadow_color = graph.mix("FLOAT", alpha, 1.0, cord_transmission, "Cord shadow transmission")
    shadow_color = graph.mix("FLOAT", guard, shadow_color, 1.0)
    cycles = graph.mix_shader(shadow_ray, surface, graph.transparent(shadow_color), "Cycles shadow rays")
    # Eevee shadow maps use surface coverage, including the legacy 0.5 clip threshold.
    eevee = graph.mix_shader(graph.math("MULTIPLY", shadow_ray, guard), surface, clear, "Eevee shadow guard")
    return {_SHADER_OUTPUT: cycles, _EEVEE_FISHNET_OUTPUT: eevee}


def _detail_fade(graph, distance):
    return graph.map_range(distance, 0.18, 1.10, 1.0, 0.15, "Knit distance fade")


def _cuff_normal(graph, uv, cuff, fade, normal, scale=260.0):
    ribs = graph.wave(uv, "Y", scale, label="Horizontal elastic ribs")
    strength = graph.math("MULTIPLY", graph.math("MULTIPLY", cuff, fade), 0.32)
    return graph.bump(ribs, strength, 0.00018, normal, "Elastic cuff bump")


def _cuff_principled(graph, inputs, height, cuff, visible, values, cuff_specular=None, cuff_sheen=0.30):
    ao = graph.node("ShaderNodeAmbientOcclusion", "Elastic contact AO", samples=8, inside=False, only_local=True)
    graph.set(ao.inputs["Distance"], 0.012)
    ao_strength = graph.math("MULTIPLY", cuff, 0.45)
    contact = graph.mix("FLOAT", ao_strength, 1.0, ao.outputs["AO"])
    rim_top = graph.math("MULTIPLY", inputs[CUFF_TOP], 0.992)
    rim = graph.map_range(height, rim_top, inputs[CUFF_TOP], 0.0, 1.0, "Top lip")
    lip = graph.math("MULTIPLY", rim, cuff)
    darkening = graph.math("MULTIPLY", contact, graph.mix("FLOAT", lip, 1.0, 0.78))
    color = graph.node("ShaderNodeVectorMath", "Cuff color attenuation", operation="SCALE")
    graph.set(color.inputs[0], values["Base Color"])
    graph.set(color.inputs["Scale"], darkening)
    values["Base Color"] = color.outputs["Vector"]
    values["Roughness"] = graph.mix("FLOAT", cuff, values["Roughness"], 0.72)
    specular = values["Specular IOR Level"]
    if cuff_specular is None:
        cuff_specular = graph.math("MULTIPLY", specular, 0.38)
    values["Specular IOR Level"] = graph.mix("FLOAT", cuff, specular, cuff_specular)
    values["Sheen Weight"] = graph.mix("FLOAT", cuff, values["Sheen Weight"], cuff_sheen)
    for socket_name in ("Coat Weight", "Anisotropic IOR Level"):
        value = values.get(socket_name)
        if value is not None and value != 0.0:
            values[socket_name] = graph.mix("FLOAT", cuff, value, 0.0)
    for socket_name in ("Specular IOR Level", "Sheen Weight", "Coat Weight", "Emission Strength"):
        value = values.get(socket_name, 0.0)
        values[socket_name] = graph.math("MULTIPLY", value, visible) if value != 0.0 else 0.0
    return graph.principled(values)


def _sheer_foundation(graph, inputs, uv, distance, knee, knit_distance, *,
                      wrinkle_distance=0.0014, grazing_edge_boost=0.0):
    zones_tree, sheer_tree, wrinkle_tree = ensure_library_node_groups((_ZONES_GROUP, _SHEER_GROUP, _WRINKLE_GROUP))
    graph.column = 2
    zones = _stocking_zones(graph, inputs, zones_tree)
    wrinkles = graph.subgroup(wrinkle_tree, {"Wrinkle Strength": inputs[WRINKLES]})
    concavity = graph.attribute("kappa_concave")
    height = graph.attribute("stocking_h")
    toe = graph.map_range(height, 0.055, 0.022, 0.0, 1.0, "Reinforced toe")
    toe_mask = graph.math("MULTIPLY", toe, inputs[TOE])
    cuff = zones["Cuff Mask"]

    graph.column = 3
    strain = graph.math("MULTIPLY", inputs[STRETCH], knee)
    stretch_tau = graph.clamp(graph.math("SUBTRACT", 1.0, strain), 0.08, 1.0)
    denier_tau = graph.math("DIVIDE", inputs[DENIER], 24.0)
    zoned_tau = graph.math("MULTIPLY", denier_tau, zones["Zone Tau Multiplier"])
    toe_tau = graph.math("ADD", 1.0, graph.math("MULTIPLY", toe_mask, 1.8))
    tau = graph.math("MULTIPLY", graph.math("MULTIPLY", zoned_tau, stretch_tau), toe_tau, "Effective optical depth")
    if grazing_edge_boost:
        geometry = graph.node("ShaderNodeNewGeometry").outputs
        ndotv = _view_alignment(graph, geometry, geometry["Normal"])
        rim = graph.math("POWER", graph.math("SUBTRACT", 1.0, ndotv), 2.6)
        # The contour adjustment targets dark fabric, including custom oil colors.
        boost = graph.map_range(inputs[COLOR], 0.02, 0.12, grazing_edge_boost, 0.0, "Dark fabric rim strength")
        tau = graph.math("MULTIPLY", tau, graph.math("ADD", 1.0, graph.math("MULTIPLY", rim, boost)), "Grazing optical depth")
    concave_tau = graph.math("MULTIPLY", concavity, 0.95)
    wrinkle_tau = graph.math("ADD", wrinkles["Wrinkle Tau Add"], concave_tau)
    sheer = graph.subgroup(sheer_tree, {
        "Tau_eff": tau, "Knee Stretch": knee, "Grazing Rim Strength": inputs[GRAZING],
        "Wrinkle Tau Add": wrinkle_tau, "Yarn Mask": 1.0,
    })
    alpha = graph.math("MULTIPLY", sheer["Final Alpha"], zones["Visible Mask"], "Final alpha")

    graph.column = 4
    warp = graph.wave(uv, "X", 950.0, 0.6, "Nylon warp")
    weft = graph.wave(uv, "Y", 1150.0, 0.4, "Nylon weft")
    yarn = graph.noise(uv, 1600.0, 4.0, 0.60, "Nylon yarn grain")
    weave = graph.mix("FLOAT", 0.35, graph.math("MULTIPLY", warp, weft), yarn)
    fade = _detail_fade(graph, distance)
    strength = graph.math("MULTIPLY", inputs[KNIT], fade)
    strength = graph.mix("FLOAT", cuff, strength, 0.0)
    normal = graph.bump(weave, strength, knit_distance, label="Micro-weave bump")
    wrinkle_strength = graph.math("MULTIPLY", inputs[WRINKLES], 0.42)
    normal = graph.bump(wrinkles["Wrinkle Height"], wrinkle_strength, wrinkle_distance, normal, "Compression wrinkles")
    normal = _cuff_normal(graph, uv, cuff, fade, normal)
    return alpha, zones, normal, height, toe_mask


def _toe_finish(graph, toe, roughness, specular):
    roughness = graph.math("ADD", roughness, graph.math("MULTIPLY", toe, 0.18))
    specular = graph.math("MULTIPLY", specular, graph.mix("FLOAT", toe, 1.0, 0.50))
    return graph.clamp(roughness, 0.0, 1.0), specular


def _sheer_surface(graph, fabric, zones, shadow_guard):
    visible = zones["Visible Mask"]
    clear = graph.transparent()
    surface = graph.mix_shader(visible, clear, fabric, "Clear above cuff")
    shadow_tint = graph.mix("FLOAT", zones["Cuff Mask"], 0.86, 0.48, "Elastic cuff contact shadow")
    guarded_color = graph.mix("FLOAT", shadow_guard, shadow_tint, 1.0, "Neutral shadow transmission")
    shadow_color = graph.mix("FLOAT", visible, 1.0, guarded_color)
    shadow_ray = graph.node("ShaderNodeLightPath").outputs["Is Shadow Ray"]
    return {_SHADER_OUTPUT: graph.mix_shader(shadow_ray, surface, graph.transparent(shadow_color), "Shadow rays")}


def _build_matte(graph, inputs):
    graph.column = 1
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, zones, normal, height, toe = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00012, grazing_edge_boost=0.55,
    )
    graph.column = 5
    roughness, specular = _toe_finish(graph, toe, inputs[ROUGHNESS], inputs[SPECULAR])
    fabric = _cuff_principled(graph, inputs, height, zones["Cuff Mask"], zones["Visible Mask"], {
        "Base Color": inputs[COLOR], "IOR": 1.53, "Alpha": alpha, "Normal": normal, "Tangent": tangent,
        "Roughness": roughness, "Specular IOR Level": specular, "Specular Tint": (0.55, 0.52, 0.50, 1.0),
        "Coat Weight": 0.0, "Sheen Weight": 0.18, "Sheen Roughness": 0.56, "Sheen Tint": (0.10, 0.10, 0.12, 1.0),
    }, cuff_sheen=0.18)
    graph.column = 6
    return _sheer_surface(graph, fabric, zones, inputs[SHADOW_GUARD])


def _build_pearl(graph, inputs):
    graph.column = 1
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, zones, normal, height, toe = _sheer_foundation(graph, inputs, uv, distance, knee, 0.00009)
    cuff = zones["Cuff Mask"]

    graph.column = 5
    grains = graph.node("ShaderNodeTexVoronoi", "Pinpoint micro-flakes", feature="F1", voronoi_dimensions="2D")
    graph.bind(grains, {"Vector": uv, "Scale": inputs["微闪颗粒密度"], "Randomness": 1.0})
    rgb = graph.node("ShaderNodeSeparateColor", "Cell color channels", mode="RGB")
    graph.set(rgb.inputs["Color"], grains.outputs["Color"])
    cell_pick = graph.map_range(rgb.outputs["Red"], 0.955, 0.985, 0.0, 1.0, "Sparse star cells")
    dot = graph.map_range(grains.outputs["Distance"], 0.05, 0.22, 1.0, 0.0, "Pinpoint star core")
    raw_flake = graph.math("MULTIPLY", cell_pick, dot)
    fade = graph.map_range(distance, 0.30, 3.20, 1.0, 0.55, "Star distance visibility")
    flake = graph.math("MULTIPLY", raw_flake, graph.math("MULTIPLY", fade, inputs["微闪颗粒强度"]))
    cuff_hard = graph.map_range(cuff, 0.15, 0.35, 0.0, 1.0, "Hard cuff mask")
    flake = graph.math("MULTIPLY", flake, graph.math("SUBTRACT", 1.0, cuff_hard))

    graph.column = 6
    normal_color = graph.node("ShaderNodeCombineColor", "Encoded tangent-space normal", mode="RGB")
    # Encode [-0.45, 0.45] for X/Y and [0.80, 1.00] for Z directly into RGB.
    graph.bind(normal_color, {
        "Red": graph.map_range(rgb.outputs["Red"], 0.0, 1.0, 0.275, 0.725),
        "Green": graph.map_range(rgb.outputs["Green"], 0.0, 1.0, 0.275, 0.725),
        "Blue": graph.map_range(rgb.outputs["Blue"], 0.0, 1.0, 0.90, 1.0),
    })
    flake_normal = graph.node("ShaderNodeNormalMap", "Random flake orientation", space="TANGENT", uv_map=UV_MAP)
    graph.bind(flake_normal, {"Color": normal_color.outputs["Color"], "Strength": 1.0})
    star_normal = graph.vector("NORMALIZE", flake_normal.outputs["Normal"])
    geometry = graph.node("ShaderNodeNewGeometry").outputs
    glint_dot = _view_alignment(graph, geometry, star_normal)
    glint = graph.math("POWER", glint_dot, inputs["星光闪烁锐度"], "View-dependent glint")
    sparkle_mask = graph.math("MULTIPLY", flake, glint)
    emission = graph.math("MULTIPLY", sparkle_mask, inputs["星光自发光强度"], "HDR star emission")
    max_strength = graph.math("MULTIPLY", inputs["珠光强度"], 0.45)
    delta = graph.vector("SUBTRACT", star_normal, geometry["Normal"])
    flake_delta = graph.vector("SCALE", delta, graph.math("MULTIPLY", flake, max_strength))
    normal = graph.vector("NORMALIZE", graph.vector("ADD", normal, flake_delta))
    base_color = graph.mix("RGBA", graph.math("MULTIPLY", flake, 0.06), inputs[COLOR], inputs[PEARL_TINT])
    roughness = graph.mix("FLOAT", flake, inputs[ROUGHNESS], 0.10)
    specular = graph.mix("FLOAT", flake, inputs[SPECULAR], 0.92)
    roughness, specular = _toe_finish(graph, toe, roughness, specular)

    graph.column = 7
    fabric = _cuff_principled(graph, inputs, height, cuff, zones["Visible Mask"], {
        "Base Color": base_color, "IOR": 1.53, "Alpha": alpha, "Normal": normal,
        "Roughness": roughness, "Specular IOR Level": specular, "Metallic": graph.math("MULTIPLY", flake, 0.72),
        "Emission Color": inputs[PEARL_TINT], "Emission Strength": emission,
        "Coat Weight": 0.0, "Anisotropic IOR Level": inputs["丝缎各向异性"],
        "Anisotropic Rotation": inputs[HIGHLIGHT_ROTATION], "Tangent": tangent,
        "Sheen Weight": inputs[SHEEN_WEIGHT], "Sheen Roughness": inputs["珠光柔度"], "Sheen Tint": inputs[SHEEN_TINT],
    })
    graph.column = 8
    return _sheer_surface(graph, fabric, zones, inputs[SHADOW_GUARD])


def _build_oil(graph, inputs):
    graph.column = 1
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, zones, normal, height, toe = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00007, wrinkle_distance=0.00042, grazing_edge_boost=0.55,
    )

    graph.column = 5
    tension = graph.math("MULTIPLY", knee, inputs["紧绷增亮强度"])
    roughness = graph.math("SUBTRACT", inputs[ROUGHNESS], graph.math("MULTIPLY", tension, 0.15))
    roughness = graph.clamp(roughness, inputs[TENSION_ROUGHNESS_MIN], 0.60)
    roughness, specular = _toe_finish(graph, toe, roughness, inputs[SPECULAR])

    graph.column = 6
    fabric = _cuff_principled(graph, inputs, height, zones["Cuff Mask"], zones["Visible Mask"], {
        "Base Color": inputs[COLOR], "IOR": inputs[NYLON_IOR], "Alpha": alpha, "Normal": normal,
        "Roughness": roughness, "Specular IOR Level": specular, "Specular Tint": inputs[SPECULAR_TINT],
        "Coat Weight": graph.clamp(inputs["油亮清漆强度"], 0.0, 0.25), "Coat Normal": normal,
        "Coat Roughness": graph.math("MAXIMUM", inputs["油光柔度"], 0.38), "Coat IOR": inputs[NYLON_IOR],
        "Coat Tint": _WHITE, "Sheen Weight": inputs[SHEEN_WEIGHT], "Sheen Roughness": 0.55, "Sheen Tint": inputs[SHEEN_TINT],
        "Anisotropic IOR Level": inputs["纵向拉光强度"], "Anisotropic Rotation": inputs[HIGHLIGHT_ROTATION],
        "Tangent": tangent,
    })
    graph.column = 7
    return _sheer_surface(graph, fabric, zones, inputs[SHADOW_GUARD])


_ARCHITECTURES = {
    "BLACK": ("RE_丝袜预设_哑光V23", _MATTE_INPUTS, _build_matte),
    "FISHNET": ("RE_丝袜预设_渔网V23", _FISHNET_INPUTS, _build_fishnet),
    "PEARL": ("RE_丝袜预设_珠光V23", _PEARL_INPUTS, _build_pearl),
    "OIL": ("RE_丝袜预设_马油V23", _OIL_INPUTS, _build_oil),
}


def uses_metric_uv(preset_id):
    return preset_id.split("_", 1)[0] in _ARCHITECTURES


def _ensure_shader_group(architecture):
    name, input_specs, build = _ARCHITECTURES[architecture]
    for group in bpy.data.node_groups:
        if (group.name == name or group.name.startswith(name + ".")) and group.get("re_silk_builder_ver") == BUILDER_VERSION:
            return group

    tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
    try:
        for label, default, *limits in input_specs:
            socket_type = "NodeSocketColor" if isinstance(default, tuple) else "NodeSocketFloat"
            _group_socket(tree, label, "INPUT", socket_type, default, limits)
        _group_socket(tree, _SHADER_OUTPUT, "OUTPUT", "NodeSocketShader")
        if architecture == "FISHNET":
            _group_socket(tree, _EEVEE_FISHNET_OUTPUT, "OUTPUT", "NodeSocketShader")
        graph = _ShaderGraph(tree)
        inputs = graph.node("NodeGroupInput").outputs
        shaders = build(graph, inputs)
        graph.column += 1
        graph.bind(graph.node("NodeGroupOutput"), shaders)
        tree["re_silk_builder_ver"] = BUILDER_VERSION
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise
    return tree


def _preset_overrides(preset_id, engine_key, overrides=_PRESET_OVERRIDES, eevee_knit=_EEVEE_KNIT):
    values = dict(overrides.get(preset_id, {}))
    if engine_key == "EEVEE" and preset_id in eevee_knit:
        values.update({KNIT: eevee_knit[preset_id], SHADOW_GUARD: 1.0})
    return values


def _build_material(name, preset_id, engine_key, architecture):
    shader_group = _ensure_shader_group(architecture)
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
        mat.node_tree.nodes.clear()
        graph = _ShaderGraph(mat.node_tree)
        instance = graph.node("ShaderNodeGroup", node_tree=shader_group)
        graph.bind(instance, _preset_overrides(preset_id, engine_key))
        mat.diffuse_color = instance.inputs[COLOR].default_value

        graph.column = 2
        output_name = _EEVEE_FISHNET_OUTPUT if preset_id == "FISHNET" and engine_key == "EEVEE" else _SHADER_OUTPUT
        graph.set(graph.node("ShaderNodeOutputMaterial").inputs["Surface"], instance.outputs[output_name])
    except Exception:
        bpy.data.materials.remove(mat)
        raise
    return mat


def _same_default(value, default):
    if isinstance(default, (int, float)):
        return math.isclose(value, default, rel_tol=1e-6, abs_tol=1e-7)
    return all(
        math.isclose(channel, expected, rel_tol=1e-6, abs_tol=1e-7)
        for channel, expected in zip(value, default)
    )


def _upgrade_material_shader(mat, preset_id, engine_key, architecture):
    tree = mat.node_tree
    if tree is None:
        return
    group_name, input_specs, _ = _ARCHITECTURES[architecture]
    new_defaults = {name: default for name, default, *_ in input_specs}
    new_defaults.update(_preset_overrides(preset_id, engine_key))
    for node in tree.nodes:
        if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
            continue
        previous = node.node_tree
        previous_name = previous.name.split(".", 1)[0]
        version = previous.get("re_silk_builder_ver")
        if architecture == "BLACK" and previous_name == SHADER_GROUP_PREFIX + "V2":
            old_overrides = _LEGACY_MATTE_OVERRIDES[engine_key]
        elif previous_name == group_name and version in {"2.3.0", "2.3.1"}:
            overrides = _V230_PRESET_OVERRIDES if version == "2.3.0" else _V231_PRESET_OVERRIDES
            old_overrides = _preset_overrides(preset_id, engine_key, overrides, _V23_OLD_EEVEE_KNIT)
        elif previous_name == group_name and version in {"2.3.2", "2.3.3"}:
            overrides = _V232_PRESET_OVERRIDES if version == "2.3.2" else _V233_PRESET_OVERRIDES
            old_overrides = _preset_overrides(preset_id, engine_key, overrides, _V232_EEVEE_KNIT)
        elif previous_name == group_name and version in {"2.4.0", "2.4.1"}:
            old_overrides = _preset_overrides(preset_id, engine_key)
        else:
            continue

        if hasattr(previous, "interface"):
            sockets = (
                item for item in previous.interface.items_tree
                if item.item_type == "SOCKET" and item.in_out == "INPUT"
            )
        else:
            sockets = previous.inputs
        old_defaults = {socket.name: socket.default_value for socket in sockets if hasattr(socket, "default_value")}
        old_defaults.update(old_overrides)

        # Refresh factory values and retain edits such as a custom cuff height.
        values = new_defaults.copy()
        for socket in node.inputs:
            name = socket.name
            if name not in new_defaults:
                continue
            value = tuple(socket.default_value) if socket.type == "RGBA" else socket.default_value
            if name in old_defaults and _same_default(value, old_defaults[name]):
                value = new_defaults[name]
            values[name] = value
        if preset_id == "FISHNET" and FISHNET_DENSITY in node.inputs and FISHNET_WIDTH in node.inputs:
            density_socket = node.inputs[FISHNET_DENSITY]
            width_socket = node.inputs[FISHNET_WIDTH]
            for size, (old_density, old_width) in _LEGACY_FISHNET_SIZES.items():
                if version in {"2.3.0", "2.3.1", "2.3.2", "2.3.3"}:
                    old_width = _V23_FISHNET_WIDTHS.get(size, old_defaults.get(FISHNET_WIDTH, old_width))
                if (_same_default(density_socket.default_value, old_density)
                        and _same_default(width_socket.default_value, old_width)):
                    _, new_density, new_width = FISHNET_SIZE_PRESETS[size]
                    values[FISHNET_DENSITY] = new_density
                    values[FISHNET_WIDTH] = new_width
                    break
        update_diffuse = COLOR in values and COLOR in old_defaults and _same_default(mat.diffuse_color, old_defaults[COLOR])

        # Saved groups can have different socket identifiers across Blender versions.
        incoming = [(link.from_socket, link.to_socket.name) for link in tree.links if link.to_node == node]
        outgoing = [(link.from_socket.name, link.to_socket) for link in tree.links if link.from_node == node]
        output_names = (_SHADER_OUTPUT, _EEVEE_FISHNET_OUTPUT) if architecture == "FISHNET" else (_SHADER_OUTPUT,)
        if any(name not in new_defaults for _, name in incoming) or any(name not in output_names for name, _ in outgoing):
            continue
        node.node_tree = _ensure_shader_group(architecture)
        _ShaderGraph(tree).bind(node, values)
        for source, name in incoming:
            target = node.inputs[name]
            if not any(link.from_socket == source for link in target.links):
                tree.links.new(source, target)
        for name, target in outgoing:
            source = node.outputs[name]
            if not any(link.to_socket == target for link in source.links):
                tree.links.new(source, target)
        if update_diffuse:
            mat.diffuse_color = values[COLOR]


def ensure_material(preset_id, engine_key, *, current=None):
    name = PRESET_MATERIALS[preset_id, engine_key]
    if current is not None and current.library is None and identify_material(current) == (preset_id, engine_key):
        mat = current
    else:
        mat = bpy.data.materials.get(name)
    architecture = preset_id.split("_", 1)[0]
    if mat is None:
        if architecture in _ARCHITECTURES:
            mat = _build_material(name, preset_id, engine_key, architecture)
        else:
            _check_preset_file()
            with bpy.data.libraries.load(str(PRESET_BLEND_PATH), link=False) as (data_from, data_to):
                data_to.materials = [name] if name in data_from.materials else []
            mat = next(iter(data_to.materials), None)
        if mat is None:
            raise RuntimeError(f"未能加载材质: {name}")
    elif architecture in _ARCHITECTURES:
        _upgrade_material_shader(mat, preset_id, engine_key, architecture)
    configure_material_engine_flags(mat, preset_id, engine_key)
    mat.use_fake_user = True
    mat["re_silk_preset"] = preset_id
    mat["re_silk_engine"] = engine_key
    return mat
