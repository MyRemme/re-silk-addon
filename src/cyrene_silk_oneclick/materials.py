"""Stocking preset registry and runtime shader construction for Blender 3.6+."""

from functools import wraps
from inspect import signature
import math
from pathlib import Path

import bpy

from . import shader_layout


BUILDER_VERSION = "2.16.0"
_PREVIEW = "轻量预览"
TEAR_START = .045
_MATERIAL_SCHEMA_KEY = "re_silk_material_schema"
PRESET_BLEND_PATH = Path(__file__).resolve().parent / "assets" / "re_preset.blend"
TEXTURES_DIR = Path(__file__).resolve().parent / "assets" / "textures"
TEX_OVERLOCK = "overlock_stitch_256.png"
TEX_KNIT_LOOP = "knit_loop_256.png"
TEX_FRENCH_LACE = "french_lace_512x256.png"
SHADER_GROUP_PREFIX = "RE_丝袜预设"
UV_MAP = "RE_Metric_UV"
FISHNET_UV_MAP = "RE_Fishnet_UV"

PRESET_ITEMS = (
    # Keep the v2.2 enum numbers so saved scene settings still resolve.
    ("BLACK_60D", "黑丝 60D", "60D 半透哑光黑丝（推荐）", 0),
    ("WHITE_15D", "白丝 15D", "15D 超薄暖肤白丝", 1),
    ("WHITE_60D", "白丝 60D", "60D 天鹅绒奶白微透丝袜", 9),
    ("MATTE_FLESH", "哑光肉丝", "18D 裸感哑光肤色丝袜", 8),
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
    "WHITE_60D": "M_白丝_60D",
    "MATTE_FLESH": "M_哑光肉丝",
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
SUBSURFACE = "纤维暖透散射"
NYLON_IOR = "尼龙折射率"
TENSION_ROUGHNESS_MIN = "紧绷粗糙度下限"
OMBRE_STRENGTH = "渐变强度"
OMBRE_COLOR = "渐变上部颜色"
OMBRE_DENIER_SCALE = "渐变上部厚度倍率"
OMBRE_CENTER = "渐变中心高度"
OMBRE_SOFTNESS = "渐变过渡柔度"
WET_MASK_ATTR = "RE_Wet_Mask"
WET_STRENGTH = "水渍总强度"
WET_WADE_HEIGHT = "涉水浸湿高度"
WET_RAIN_DENSITY = "雨淋水渍密度"
WET_PAINT_WEIGHT = "手绘水渍权重"
WET_EDGE_SPREAD = "边缘毛细扩散"
WET_STAIN_COLOR = "液体染渍颜色"
WET_STAIN_AMOUNT = "液体染渍浓度"
WET_TRANSLUCENCY = "湿透增透强度"
WET_GLOSS = "水膜高光强度"
WET_DROPLETS = "水珠与流痕强度"
WET_SPLASH = "泼溅不规则度"
WET_SWEAT = "汗液扩散度"
TEAR_MASK_ATTR = "RE_Tear_Mask"
TEAR_STRENGTH = "破损总强度"
TEAR_DENSITY = "随机战损密度"
TEAR_SIZE = "破口大小"
TEAR_RIM_THICK = "卷边增厚强度"
TEAR_RUN_LENGTH = "抽丝延伸长度"
TEAR_RUN_SHEER = "抽丝梯纹透肉"
TEAR_PROGRESS = "撕裂进度"
TEAR_BRIDGES = "横向残丝量"
TEAR_SEED = "破损随机种子"
TEAR_SNAG = "勾丝暗线强度"
CUFF_STYLE = "袜口样式"
LACE_SCALLOPS = "蕾丝花瓣数量"
STRIPE_COUNT = "条纹数量"
STRIPE_WIDTH = "条纹宽度"
STRIPE_COLOR = "条纹颜色"
BACK_SEAM_STRENGTH = "后中缝强度"
BACK_SEAM_WIDTH = "后中缝宽度"
CUBAN_HEEL = "古巴跟加强"
TOE_COORD_ATTR = "RE_Toe_Coord"
TOE_SIDE_ATTR = "RE_Toe_Side"
CUTOUT_SDF_PACKED_ATTR = "RE_Cutout_SDF"
HEM_DATA_PACKED_ATTR = "RE_Hem_Data"
OPEN_TOE = "露趾开孔位置"
OPEN_TOE_STYLE = "露趾样式"

TEAR_SCENE_PRESETS = {
    "SNAG": ("轻微勾丝", {
        TEAR_STRENGTH: 0.90, TEAR_DENSITY: 0.55, TEAR_SIZE: 0.18,
        TEAR_SNAG: 0.95, TEAR_RUN_LENGTH: 0.0, TEAR_RUN_SHEER: 0.55,
    }),
    "LADDER": ("经典抽丝", {
        TEAR_STRENGTH: 0.92, TEAR_DENSITY: 0.55, TEAR_SIZE: 0.56,
        TEAR_SNAG: 0.55, TEAR_RUN_LENGTH: 0.80, TEAR_RUN_SHEER: 0.88,
    }),
    "SLASH": ("横向连裂", {
        TEAR_STRENGTH: 1.0, TEAR_DENSITY: 0.73, TEAR_SIZE: 1.05, TEAR_BRIDGES: 0.82,
        TEAR_RIM_THICK: 0.95, TEAR_SNAG: 0.23, TEAR_RUN_LENGTH: 0.72, TEAR_RUN_SHEER: 0.75,
    }),
    "RIP": ("重度撕裂", {
        TEAR_STRENGTH: 1.0, TEAR_DENSITY: 0.70, TEAR_SIZE: 1.35, TEAR_BRIDGES: 0.48,
        TEAR_RIM_THICK: 0.85, TEAR_SNAG: 0.45, TEAR_RUN_LENGTH: 0.92, TEAR_RUN_SHEER: 0.92,
    }),
    "CLEAR": ("完好", {
        TEAR_STRENGTH: 0.0, TEAR_DENSITY: 0.0, TEAR_SNAG: 0.0,
    }),
}

WET_SCENE_PRESETS = {
    "WADE": ("涉水", {
        WET_STRENGTH: 0.90, WET_WADE_HEIGHT: 0.22, WET_RAIN_DENSITY: 0.0,
        WET_STAIN_AMOUNT: 0.0, WET_DROPLETS: 0.55,
    }),
    "RAIN": ("雨淋", {
        WET_STRENGTH: 0.85, WET_WADE_HEIGHT: 0.0, WET_RAIN_DENSITY: 0.42,
        WET_STAIN_AMOUNT: 0.0, WET_DROPLETS: 0.75,
    }),
    "SPLASH": ("湿斑", {
        WET_STRENGTH: 0.80, WET_WADE_HEIGHT: 0.0, WET_RAIN_DENSITY: 0.28,
        WET_EDGE_SPREAD: 0.70, WET_STAIN_AMOUNT: 0.0, WET_DROPLETS: 0.45, WET_SPLASH: 0.88,
    }),
    "SWEAT": ("汗渍", {
        WET_STRENGTH: 0.82, WET_WADE_HEIGHT: 0.0, WET_RAIN_DENSITY: 0.0,
        WET_EDGE_SPREAD: 0.72, WET_STAIN_COLOR: (0.94, 0.89, 0.80, 1.0),
        WET_STAIN_AMOUNT: 0.14, WET_TRANSLUCENCY: 0.72, WET_GLOSS: 0.64, WET_DROPLETS: 0.06,
        WET_SWEAT: 0.84,
    }),
    "CLEAR": ("干燥", {
        WET_STRENGTH: 0.0, WET_WADE_HEIGHT: 0.0, WET_RAIN_DENSITY: 0.0, WET_STAIN_AMOUNT: 0.0,
        WET_SPLASH: 0.0, WET_SWEAT: 0.0,
    }),
}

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
_OMBRE_INPUTS = (
    (OMBRE_STRENGTH, 0.0, 0.0, 1.0),
    (OMBRE_COLOR, (0.65, 0.45, 0.38, 1.0)),
    (OMBRE_DENIER_SCALE, 0.45, 0.1, 3.0),
    (OMBRE_CENTER, 0.45, 0.05, 0.95),
    (OMBRE_SOFTNESS, 0.35, 0.05, 0.80),
)
_WET_CORE_INPUTS = (
    (WET_STRENGTH, 0.0, 0.0, 1.0),
    (WET_WADE_HEIGHT, 0.0, 0.0, 1.0),
    (WET_RAIN_DENSITY, 0.0, 0.0, 1.0),
    (WET_PAINT_WEIGHT, 1.0, 0.0, 1.0),
    (WET_EDGE_SPREAD, 0.55, 0.0, 1.0),
    (WET_GLOSS, 0.78, 0.0, 1.0),
)
_WET_INPUTS = (
    *_WET_CORE_INPUTS,
    (WET_STAIN_COLOR, _WHITE),
    (WET_STAIN_AMOUNT, 0.0, 0.0, 1.0),
    (WET_TRANSLUCENCY, 0.32, 0.0, 1.0),
    (WET_DROPLETS, 0.45, 0.0, 1.0),
)
# New controls are appended after all legacy inputs to preserve keyframe paths.
_WET_EXTRA = (
    (WET_SPLASH, 0.0, 0.0, 1.0),
    (WET_SWEAT, 0.0, 0.0, 1.0),
)
_TEAR_INPUTS = (
    (TEAR_STRENGTH, 0.0, 0.0, 1.0),
    (TEAR_DENSITY, 0.0, 0.0, 1.0),
    (TEAR_SIZE, 0.85, 0.1, 2.0),
    (TEAR_RIM_THICK, 0.65, 0.0, 1.0),
    (TEAR_RUN_LENGTH, 0.60, 0.0, 1.0),
    (TEAR_RUN_SHEER, 0.75, 0.0, 1.0),
    (TEAR_SNAG, 0.0, 0.0, 1.0),
)
# Append to preserve existing animated socket indices.
# Append controls to preserve the RNA indices of animated legacy inputs.
_TEAR_EXTRA = (
    (TEAR_SEED, 0.0, 0.0, 100.0),
    (TEAR_PROGRESS, 1.0, 0.0, 1.0),
    (TEAR_BRIDGES, 0.5, 0.0, 1.0),
)
_CUFF_STYLE_INPUTS = (
    (CUFF_STYLE, 0.0, 0.0, 2.0),
    (LACE_SCALLOPS, 10.0, 8.0, 32.0),
    (STRIPE_COUNT, 3.0, 2.0, 3.0),
    (STRIPE_WIDTH, 0.0072, 0.005, 0.035),
    (STRIPE_COLOR, (0.82, 0.81, 0.79, 1.0)),
)
_STYLE_INPUTS = (
    (BACK_SEAM_STRENGTH, 0.0, 0.0, 1.0),
    (BACK_SEAM_WIDTH, 0.006, 0.002, 0.025),
    (CUBAN_HEEL, 0.0, 0.0, 1.0),
)
_OPEN_TOE_INPUTS = (
    (OPEN_TOE, 0.0, 0.0, 1.0),
    (OPEN_TOE_STYLE, 0.0, 0.0, 1.0),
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
    *_OMBRE_INPUTS,
    *_WET_INPUTS,
    *_TEAR_INPUTS,
    *_CUFF_STYLE_INPUTS,
    *_STYLE_INPUTS,
    *_OPEN_TOE_INPUTS,
    *_TEAR_EXTRA,
)
_SHEER_MATTE_INPUTS = (
    (COLOR, (0.80, 0.58, 0.44, 1.0)),
    (DENIER, 18.0, 5.0, 200.0),
    (STRETCH, 0.54, 0.0, 2.0),
    (GRAZING, 1.18, 0.0, 3.0),
    (ROUGHNESS, 0.65, 0.35, 0.90),
    (KNIT, 0.18, 0.0, 1.0),
    (SPECULAR, 0.24, 0.0, 1.0),
    (SPECULAR_TINT, (1.0, 0.91, 0.83, 1.0)),
    (SHEEN_WEIGHT, 0.28, 0.0, 1.0),
    (SHEEN_TINT, (1.0, 0.89, 0.80, 1.0)),
    (SUBSURFACE, 0.06, 0.0, 0.5),
    (WRINKLES, 0.26, 0.0, 1.0),
    (TOE, 0.20, 0.0, 1.0),
    (CUFF_TOP, 0.872, 0.0, 1.0),
    (CUFF_LENGTH, 0.018, 0.0, 0.20),
    (ANTI_RUN, 0.008, 0.0, 0.20),
    (SHADOW_GUARD, 0.0, 0.0, 1.0),
    *_OMBRE_INPUTS,
    *_WET_INPUTS,
    *_TEAR_INPUTS,
    *_CUFF_STYLE_INPUTS,
    *_STYLE_INPUTS,
    *_OPEN_TOE_INPUTS,
    *_TEAR_EXTRA,
)
_VELVET_WHITE_INPUTS = (
    (COLOR, (0.90, 0.885, 0.865, 1.0)),
    (DENIER, 60.0, 5.0, 200.0),
    (STRETCH, 0.64, 0.0, 2.0),
    (GRAZING, 2.35, 0.0, 3.5),
    (ROUGHNESS, 0.82, 0.35, 0.95),
    (KNIT, 0.42, 0.0, 1.0),
    (SPECULAR, 0.10, 0.0, 1.0),
    (SPECULAR_TINT, (0.98, 0.96, 0.94, 1.0)),
    (SHEEN_WEIGHT, 0.65, 0.0, 1.0),
    (SHEEN_TINT, (1.0, 0.985, 0.96, 1.0)),
    (SUBSURFACE, 0.12, 0.0, 0.5),
    (WRINKLES, 0.42, 0.0, 1.0),
    (TOE, 0.30, 0.0, 1.0),
    (CUFF_TOP, 0.872, 0.0, 1.0),
    (CUFF_LENGTH, 0.022, 0.0, 0.20),
    (ANTI_RUN, 0.008, 0.0, 0.20),
    (SHADOW_GUARD, 0.0, 0.0, 1.0),
    *_OMBRE_INPUTS,
    *_WET_INPUTS,
    *_TEAR_INPUTS,
    *_CUFF_STYLE_INPUTS,
    *_STYLE_INPUTS,
    *_OPEN_TOE_INPUTS,
    *_TEAR_EXTRA,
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
    *_WET_CORE_INPUTS,
    *_CUFF_STYLE_INPUTS,
    *_OPEN_TOE_INPUTS,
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
    *_OMBRE_INPUTS,
    *_WET_INPUTS,
    *_TEAR_INPUTS,
    *_CUFF_STYLE_INPUTS,
    *_STYLE_INPUTS,
    *_OPEN_TOE_INPUTS,
    *_TEAR_EXTRA,
)
_OIL_INPUTS = (
    (COLOR, (0.0042, 0.0030, 0.0026, 1.0)),
    (DENIER, 24.0, 5.0, 200.0),
    (STRETCH, 0.58, 0.0, 2.0),
    (GRAZING, 1.55, 0.0, 3.0),
    ("油亮清漆强度", 0.0, 0.0, 1.0),
    ("油光柔度", 0.38, 0.04, 1.0),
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
    *_OMBRE_INPUTS,
    *_WET_INPUTS,
    *_TEAR_INPUTS,
    *_CUFF_STYLE_INPUTS,
    *_STYLE_INPUTS,
    *_OPEN_TOE_INPUTS,
    *_TEAR_EXTRA,
)
_LEGACY_SLIDERS = (
    COLOR, DENIER, STRETCH, GRAZING, ROUGHNESS, KNIT, SPECULAR,
    CUFF_TOP, CUFF_LENGTH, ANTI_RUN, WRINKLES, SHADOW_GUARD,
)
_SHADER_SLIDER_GROUPS = (
    ("basic", "基础外观", (
        COLOR, DENIER, STRETCH, GRAZING, FISHNET_DENSITY, FISHNET_WIDTH,
        OMBRE_STRENGTH, OMBRE_COLOR, OMBRE_DENIER_SCALE, OMBRE_CENTER, OMBRE_SOFTNESS,
    ), (OMBRE_STRENGTH,)),
    ("surface", "质感与高光", (), (
        KNIT, SPECULAR, WRINKLES, "珠光强度", "微闪颗粒强度", "油亮清漆强度", "纵向拉光强度", "网绳圆润凹凸",
    )),
    ("cuff_toe", "袜口与脚尖", (
        CUFF_STYLE, LACE_SCALLOPS, STRIPE_COUNT, STRIPE_WIDTH, STRIPE_COLOR,
        CUFF_TOP, CUFF_LENGTH, ANTI_RUN, TOE, "脚尖实心包头", OPEN_TOE, OPEN_TOE_STYLE,
    ), (CUFF_STYLE, OPEN_TOE)),
    ("wet", "湿润水渍", tuple(name for name, *_ in _WET_INPUTS + _WET_EXTRA), (WET_STRENGTH,)),
    ("tear", "破洞与抽丝", tuple(name for name, *_ in _TEAR_INPUTS) + (TEAR_SEED, TEAR_PROGRESS, TEAR_BRIDGES), (TEAR_STRENGTH,)),
    ("style", "款式与花纹", tuple(name for name, *_ in _STYLE_INPUTS), (BACK_SEAM_STRENGTH, CUBAN_HEEL)),
)

_V250_PRESET_OVERRIDES = {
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
_V260_PRESET_OVERRIDES = {
    "PEARL_FLESH": {**_V250_PRESET_OVERRIDES["PEARL_FLESH"], WET_TRANSLUCENCY: 0.45},
    "OIL_FLESH": {**_V250_PRESET_OVERRIDES["OIL_FLESH"], WET_TRANSLUCENCY: 0.45},
    "WHITE_15D": {
        COLOR: (0.86, 0.83, 0.79, 1.0),
        DENIER: 15.0, STRETCH: 0.55, GRAZING: 1.18,
        ROUGHNESS: 0.76, KNIT: 0.22, TOE: 0.30, WRINKLES: 0.28,
        WET_TRANSLUCENCY: 0.65,
    },
    "MATTE_FLESH": {
        COLOR: (0.52, 0.30, 0.18, 1.0),
        DENIER: 20.0, STRETCH: 0.48, GRAZING: 1.15,
        ROUGHNESS: 0.72, KNIT: 0.20, TOE: 0.30, WRINKLES: 0.28,
        WET_TRANSLUCENCY: 0.50,
    },
}
_PRESET_OVERRIDES = {
    "PEARL_FLESH": {**_V250_PRESET_OVERRIDES["PEARL_FLESH"], WET_TRANSLUCENCY: 0.45},
    "OIL_FLESH": {**_V250_PRESET_OVERRIDES["OIL_FLESH"], WET_TRANSLUCENCY: 0.45},
    "WHITE_15D": {
        COLOR: (0.86, 0.83, 0.79, 1.0),
        DENIER: 15.0, STRETCH: 0.55, GRAZING: 1.18,
        ROUGHNESS: 0.76, KNIT: 0.22, TOE: 0.30, WRINKLES: 0.28,
        WET_TRANSLUCENCY: 0.86,
    },
    "WHITE_60D": {
        WET_TRANSLUCENCY: 0.86,
    },
    "MATTE_FLESH": {
        WET_TRANSLUCENCY: 0.55,
    },
}
_V250_EEVEE_KNIT = {"BLACK_60D": 0.16, "PEARL_BLACK": 0.18, "PEARL_FLESH": 0.18, "OIL_BLACK": 0.16, "OIL_FLESH": 0.14}
_V260_EEVEE_KNIT = {**_V250_EEVEE_KNIT, "WHITE_15D": 0.14, "MATTE_FLESH": 0.12}
_EEVEE_KNIT = {**_V250_EEVEE_KNIT, "WHITE_15D": 0.14, "WHITE_60D": 0.34, "MATTE_FLESH": 0.11}
_V23_OLD_EEVEE_KNIT = {"PEARL_BLACK": 0.22, "PEARL_FLESH": 0.20, "OIL_BLACK": 0.18, "OIL_FLESH": 0.16}
_V232_EEVEE_KNIT = {**_V250_EEVEE_KNIT, "OIL_BLACK": 0.10, "OIL_FLESH": 0.08}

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
    **_V250_PRESET_OVERRIDES,
    "PEARL_FLESH": {
        **_V250_PRESET_OVERRIDES["PEARL_FLESH"], PEARL_TINT: (1.0, 0.90, 0.78, 1.0),
        ROUGHNESS: 0.44, "微闪颗粒强度": 0.80, SHEEN_WEIGHT: 0.24,
    },
}
_V232_PRESET_OVERRIDES = {
    **_V233_PRESET_OVERRIDES,
    "OIL_FLESH": {
        **_V250_PRESET_OVERRIDES["OIL_FLESH"],
        ROUGHNESS: 0.31, TENSION_ROUGHNESS_MIN: 0.24,
        "纵向拉光强度": 0.68, SPECULAR: 0.58, SPECULAR_TINT: (1.0, 0.80, 0.62, 1.0),
    },
}
_LEGACY_MATTE_OVERRIDES = {
    "EEVEE": {STRETCH: 0.56, GRAZING: 1.48, KNIT: 0.22, CUFF_TOP: 0.872, SHADOW_GUARD: 1.0},
    "CYCLES": {CUFF_TOP: 0.872},
}
_LEGACY_WHITE_COMMON = {
    COLOR: (0.93, 0.92, 0.91, 1.0), DENIER: 15.0, ROUGHNESS: 0.70,
    SPECULAR: 0.14, CUFF_TOP: 0.872,
}
_LEGACY_WHITE_OVERRIDES = {
    "EEVEE": {**_LEGACY_WHITE_COMMON, STRETCH: 0.68, GRAZING: 1.38, KNIT: 0.20, SHADOW_GUARD: 1.0},
    "CYCLES": _LEGACY_WHITE_COMMON,
}
_V23_MIGRATION_DEFAULTS = {
    "2.3.0": (_V230_PRESET_OVERRIDES, _V23_OLD_EEVEE_KNIT),
    "2.3.1": (_V231_PRESET_OVERRIDES, _V23_OLD_EEVEE_KNIT),
    "2.3.2": (_V232_PRESET_OVERRIDES, _V232_EEVEE_KNIT),
    "2.3.3": (_V233_PRESET_OVERRIDES, _V232_EEVEE_KNIT),
    "2.4.0": (_V250_PRESET_OVERRIDES, _V250_EEVEE_KNIT),
    "2.4.1": (_V250_PRESET_OVERRIDES, _V250_EEVEE_KNIT),
    "2.5.0": (_V250_PRESET_OVERRIDES, _V250_EEVEE_KNIT),
    "2.6.0": (_V260_PRESET_OVERRIDES, _V260_EEVEE_KNIT),
    "2.7.0": (_PRESET_OVERRIDES, _EEVEE_KNIT),
    "2.8.0": (_PRESET_OVERRIDES, _EEVEE_KNIT),
    "2.9.0": (_PRESET_OVERRIDES, _EEVEE_KNIT),
    "2.9.1": (_PRESET_OVERRIDES, _EEVEE_KNIT),
    "2.9.2": (_PRESET_OVERRIDES, _EEVEE_KNIT),
}


def _load_bundled_texture(filename):
    """Load and pack one bundled non-color grayscale/channel-packed texture."""
    path = TEXTURES_DIR / filename
    if not path.is_file():
        raise FileNotFoundError(f"未找到内置纹理文件: {path}")
    img_name = f"RE_Silk_{filename}"
    img = bpy.data.images.get(img_name)
    if img is not None and img.size[0] > 0:
        if img.colorspace_settings.name != "Non-Color":
            img.colorspace_settings.name = "Non-Color"
        return img
    if img is not None:
        bpy.data.images.remove(img)
    img = bpy.data.images.load(str(path), check_existing=False)
    img.name = img_name
    img.colorspace_settings.name = "Non-Color"
    if hasattr(img, "alpha_mode"):
        img.alpha_mode = "NONE"
    img.use_fake_user = True
    try:
        img.pack()
    except RuntimeError:
        pass
    return img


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
        if hasattr(mat, "use_backface_culling"):
            mat.use_backface_culling = True


def get_shader_sliders_for_group(group_node):
    names = tuple(sock.name for sock in group_node.inputs if hasattr(sock, "default_value"))
    if group_node.node_tree.name.startswith(SHADER_GROUP_PREFIX + "V2"):
        ordered = tuple(name for name in _LEGACY_SLIDERS if name in names)
        return ordered + tuple(name for name in names if name not in ordered)
    return names


def get_shader_slider_groups(group_node):
    available = get_shader_sliders_for_group(group_node)
    categorized = {name for _, _, names, _ in _SHADER_SLIDER_GROUPS for name in names}
    remaining = tuple(name for name in available if name not in categorized)
    return tuple(
        (group_id, label,
         tuple(name for name in names if name in available) + (remaining if group_id == "surface" else ()),
         tuple(name for name in checks if name in available))
        for group_id, label, names, checks in _SHADER_SLIDER_GROUPS
    )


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
_OPTIONAL_PRINCIPLED = {
    "Coat IOR", "Coat Tint", "Coat Normal", "Sheen Roughness",
    "Subsurface Weight", "Subsurface Scale", "Subsurface Radius",
}


_PORT_TYPES = {"VALUE": "NodeSocketFloat", "VECTOR": "NodeSocketVector",
               "RGBA": "NodeSocketColor", "SHADER": "NodeSocketShader"}


def _section(title, *outputs, shared=False):
    """Wrap a shader function as a native, editable group. Only used inputs cross the boundary."""
    def decorate(build):
        @wraps(build)
        def grouped(parent, *args, **kwargs):
            arguments = signature(build).bind(parent, *args, **kwargs).arguments
            # Only share mask functions whose outputs form a flat dictionary.
            # Fishnet omits both denier and water beads, so keep its variant separate.
            if shared:
                controls = arguments["inputs"]
                variant = "sheer" if DENIER in controls else "net"
                key = f"{BUILDER_VERSION}:{build.__name__}:{variant}"
                for group in bpy.data.node_groups:
                    if group.library or group.get("re_silk_mask") != key:
                        continue
                    ports = [s.name for s in _shader_input_sockets(group)]
                    if all(k in controls or k in arguments for k in ports):
                        node = parent.node("ShaderNodeGroup", title, node_tree=group)
                        parent.bind(node, {k: controls[k] if k in controls else arguments[k] for k in ports})
                        return {s.name: s for s in node.outputs}
            tree = bpy.data.node_groups.new("RE · " + title, "ShaderNodeTree")
            parent.created.append(tree)
            child = _ShaderGraph(tree, parent.created)
            # Prefer semantic argument names over ambiguous 'Value'/'Result' sockets.
            for name, arg in arguments.items():
                if isinstance(arg, bpy.types.NodeSocket):
                    child.names[arg] = name
                elif isinstance(arg, dict):
                    for key, value in arg.items():
                        if isinstance(value, bpy.types.NodeSocket):
                            child.names.setdefault(value, name + " · " + key)
            result = build(child, *args, **kwargs)
            sink = child.node("NodeGroupOutput")
            exported = {}

            def expose(value, label):
                if isinstance(value, dict):
                    for name, item in value.items():
                        expose(item, label + name)
                elif isinstance(value, tuple):
                    for item, name in zip(value, outputs, strict=True):
                        expose(item, name)
                elif isinstance(value, bpy.types.NodeSocket) and value not in exported:
                    port = label or value.name
                    _group_socket(tree, port, "OUTPUT", _PORT_TYPES[value.type])
                    child.set(sink.inputs[port], value)
                    exported[value] = port

            expose(result, "")
            if shared:
                tree["re_silk_mask"] = key
            shader_layout.align_inputs(tree, child.sources)
            shader_layout.layout(tree)
            node = parent.node("ShaderNodeGroup", title, node_tree=tree)
            for source, name in child.sources.items():
                parent.set(node.inputs[name], source)

            def remap(value):
                if isinstance(value, dict):
                    return {k: remap(v) for k, v in value.items()}
                if isinstance(value, tuple):
                    return tuple(remap(v) for v in value)
                return node.outputs[exported[value]] if isinstance(value, bpy.types.NodeSocket) else value

            return remap(result)
        return grouped
    return decorate


class _ShaderGraph:
    def __init__(self, tree, created=None):
        self.created = [] if created is None else created
        self.names = {}
        self.sources = {}
        self.source_node = None
        self.tree = tree
        self.expressions = {}

    def node(self, kind, label="", **properties):
        node = self.tree.nodes.new(kind)
        node.label = label
        for name, value in properties.items():
            setattr(node, name, value)
        return node

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            if value.id_data != self.tree:
                if self.source_node is None:
                    self.source_node = self.node("NodeGroupInput")
                if value not in self.sources:
                    name = self.names.get(value, value.name)
                    if name in self.sources.values():
                        name += " " + str(len(self.sources))
                    _group_socket(self.tree, name, "INPUT", _PORT_TYPES[value.type])
                    self.sources[value] = name
                value = self.source_node.outputs[self.sources[value]]
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def bind(self, node, values):
        for name, value in values.items():
            self.set(node.inputs[name], value)

    def madd(self, a, b, bias, label=""):
        node = self.node("ShaderNodeMath", label, operation="MULTIPLY_ADD")
        for socket, value in zip(node.inputs, (a, b, bias)):
            self.set(socket, value)
        return node.outputs[0]

    def math(self, operation, a, b=None, label=""):
        key = (operation, a, b)
        if key in self.expressions:
            return self.expressions[key]
        node = self.node("ShaderNodeMath", label, operation=operation)
        self.expressions[key] = node.outputs[0]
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
        a_index, b_index, out_index, socket_type = {
            "FLOAT": (2, 3, 0, "VALUE"),
            "VECTOR": (4, 5, 1, "VECTOR"),
            "RGBA": (6, 7, 2, "RGBA"),
        }[data_type]
        # Mix has duplicate display names. Fall back to name and type together.
        self.set(_mix_socket(node.inputs, 0, "Factor", "VALUE"), factor)
        self.set(_mix_socket(node.inputs, a_index, "A", socket_type), a)
        self.set(_mix_socket(node.inputs, b_index, "B", socket_type), b)
        return _mix_socket(node.outputs, out_index, "Result", socket_type)

    def attribute(self, name):
        return self.node("ShaderNodeAttribute", name, attribute_name=name).outputs["Fac"]

    def attribute_outputs(self, name):
        return self.node("ShaderNodeAttribute", name, attribute_name=name).outputs

    def image_rgb(self, filename, vector, *, extension="REPEAT", label=""):
        img = _load_bundled_texture(filename)
        tex = self.node("ShaderNodeTexImage", label or filename, image=img, extension=extension, interpolation="Linear")
        self.set(tex.inputs["Vector"], vector)
        sep = self.node("ShaderNodeSeparateColor", f"{label or filename} RGB", mode="RGB")
        self.set(sep.inputs["Color"], tex.outputs["Color"])
        return sep.outputs["Red"], sep.outputs["Green"], sep.outputs["Blue"]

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

    def voronoi(self, coordinates, scale, label, *, randomness=1.0):
        node = self.node("ShaderNodeTexVoronoi", label, feature="F1", voronoi_dimensions="2D")
        self.bind(node, {"Vector": coordinates, "Scale": scale, "Randomness": randomness})
        return node.outputs

    def voronoi_distance(self, coordinates, scale, label):
        return self.voronoi(coordinates, scale, label)["Distance"]

    def vector(self, operation, a, b=None):
        node = self.node("ShaderNodeVectorMath", operation=operation)
        self.set(node.inputs[0], a)
        if b is not None:
            self.set(node.inputs["Scale"] if operation == "SCALE" else node.inputs[1], b)
        return node.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]

    def luminance(self, color, label="Color luminance"):
        node = self.node("ShaderNodeRGBToBW", label)
        self.set(node.inputs["Color"], color)
        return node.outputs["Val"]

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


@_section("网绳捻股", "覆盖", "高度", "股线", "纤维", "半径")
def _fishnet_rope(graph, along, across, width, turns, twist_sign, fade, knot):
    math_node = graph.math
    radius = graph.clamp(math_node("DIVIDE", across, math_node("MAXIMUM", width, 0.01)), -1.0, 1.0)
    tile = math_node("FRACT", along)
    twist = graph.madd(radius, twist_sign * 0.55, math_node("MULTIPLY", turns, tile))
    phase = math_node("MULTIPLY", twist, math.tau)
    crown = math_node("MULTIPLY", math_node("SINE", phase), 0.35)
    harmonic = graph.madd(phase, 2.0, 0.7)
    crevice = math_node("MULTIPLY", math_node("SINE", harmonic), 0.15)
    ply = graph.mix("FLOAT", fade, 0.5, math_node("ADD", 0.5, math_node("ADD", crown, crevice)))
    edge = graph.madd(math_node("SUBTRACT", ply, 0.5), 0.09, 1.0)
    knot_width = graph.madd(knot, 0.34, 1.0)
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


@_section("水珠截面", "高度", "覆盖", "边缘")
def _spherical_cap_tier(graph, metric_uv, scale, density_gate, min_r, max_r, *,
                        stretch_y=1.0, teardrop=False, label="Droplet tier"):
    math_node = graph.math
    scaled_uv = graph.vector("MULTIPLY", metric_uv, (scale, scale * stretch_y, 1.0))
    cells = graph.voronoi(scaled_uv, 1.0, label)
    ch = graph.node("ShaderNodeSeparateColor", f"{label} channels", mode="RGB")
    graph.set(ch.inputs["Color"], cells["Color"])
    picked = graph.map_range(ch.outputs["Red"], density_gate, math_node("ADD", density_gate, 0.05), 0.0, 1.0)
    radius = graph.map_range(ch.outputs["Green"], 0.0, 1.0, min_r, max_r)
    if teardrop:
        delta = graph.vector("SUBTRACT", scaled_uv, cells["Position"])
        axes = graph.node("ShaderNodeSeparateXYZ")
        graph.set(axes.inputs["Vector"], delta)
        dx, dy = axes.outputs["X"], axes.outputs["Y"]
        # Taper upper tail (dy > 0) and bulge plump bottom (dy < 0) like a gravity-sagged teardrop.
        asymm = graph.mix("FLOAT", graph.map_range(dy, -0.35, 0.35, 1.0, 0.0), 0.72, 1.20)
        dy_s = math_node("MULTIPLY", dy, asymm)
        dist = math_node("SQRT", graph.madd(dy_s, dy_s, math_node("MULTIPLY", dx, dx)))
    else:
        dist = cells["Distance"]
    r = graph.clamp(math_node("DIVIDE", dist, math_node("MAXIMUM", radius, 1e-4)), 0.0, 1.0)
    cap = math_node("SQRT", graph.clamp(math_node("SUBTRACT", 1.0, math_node("MULTIPLY", r, r)), 0.0, 1.0))
    height = math_node("MULTIPLY", cap, picked)
    mask = math_node("MULTIPLY", graph.map_range(r, 0.88, 1.0, 1.0, 0.0), picked)
    rim_in = graph.map_range(r, 0.76, 0.93, 0.0, 1.0)
    rim_out = graph.map_range(r, 0.93, 1.0, 1.0, 0.0)
    rim = math_node("MULTIPLY", math_node("MULTIPLY", rim_in, rim_out), picked)
    return height, mask, rim


def _rain_coverage(graph, metric_uv, density, wade_active=0.0):
    """Realistic 1.0-5.6mm convex raindrops, gravity teardrops & meandering vertical rain runnels (ZERO blotches!)."""
    math_node = graph.math
    active = graph.map_range(density, 0.0, 0.005, 0.0, 1.0, "Enable rain")
    bead_density = math_node("MAXIMUM", density, math_node("MULTIPLY", wade_active, 0.34))
    # Tier 1: realistic 2.8-5.6mm gravity-sagged teardrops (scale=85 -> 11.8mm cells!).
    gate_primary = graph.mix("FLOAT", bead_density, 0.88, 0.38)
    h1, m1, rim1 = _spherical_cap_tier(
        graph, metric_uv, 85.0, gate_primary, 0.12, 0.24, stretch_y=0.58, teardrop=True, label="Primary teardrops",
    )
    # Tier 2: crisp 1.0-2.2mm fine water beads (scale=195 -> 5.1mm cells!).
    gate_med = graph.mix("FLOAT", bead_density, 0.84, 0.32)
    h2, m2, rim2 = _spherical_cap_tier(
        graph, metric_uv, 195.0, gate_med, 0.10, 0.22, stretch_y=1.0, teardrop=False, label="Medium beads",
    )
    # Visible thin 1-2mm meandering vertical rain runnels via narrow ridge around Noise Fac=0.5!
    runnel_node = graph.node("ShaderNodeTexNoise", "Meandering rain runnels")
    graph.bind(runnel_node, {
        "Vector": graph.vector("MULTIPLY", metric_uv, (34.0, 2.2, 1.0)),
        "Scale": 1.0, "Detail": 2.0, "Roughness": 0.45, "Distortion": 0.55,
    })
    runnel_ridge = graph.map_range(math_node("ABSOLUTE", math_node("SUBTRACT", runnel_node.outputs["Fac"], 0.5)), 0.0, 0.032, 1.0, 0.0, "Thin gravity runnel ridge")
    runnel_gate = graph.map_range(graph.noise(graph.vector("MULTIPLY", metric_uv, (6.5, 2.8, 1.0)), 1.0, 2.0, label="Runnel intermittent breaks"), 0.46, 0.62, 0.0, 1.0)
    runnels = math_node("MULTIPLY", math_node("MULTIPLY", runnel_ridge, runnel_gate), active)
    # Wet fabric soak exists ONLY under droplets & thin gravity runnels (zero muddy blotches!).
    rain_drops = math_node("MULTIPLY", math_node("MAXIMUM", m1, m2), active)
    coverage = graph.clamp(math_node("MAXIMUM", rain_drops, math_node("MULTIPLY", runnels, 0.85)), 0.0, 1.0)
    return coverage, active, runnels, (h1, m1, rim1), (h2, m2, rim2)


@_section("湿润与水滴", shared=True)
def _compute_wet_masks(graph, inputs, metric_uv, height, distance=None):
    math_node = graph.math
    paint_raw = math_node("MULTIPLY", graph.attribute(WET_MASK_ATTR), inputs[WET_PAINT_WEIGHT])

    wade_h = inputs[WET_WADE_HEIGHT]
    wade_active = graph.map_range(wade_h, 0.0, 0.005, 0.0, 1.0, "Enable wading")
    # Crisp multi-scale organic wading waterline: macro slanted splash + uneven tongues + vertical knit-wale capillary creep!
    wade_macro = graph.noise(graph.vector("MULTIPLY", metric_uv, (2.2, 1.8, 1.0)), 1.0, 3.0, 0.52, "Macro slanted waterline")
    wade_mid = graph.noise(graph.vector("MULTIPLY", metric_uv, (9.5, 4.5, 1.0)), 1.0, 4.0, 0.58, "Medium splash tongues")
    wade_wick = graph.noise(graph.vector("MULTIPLY", metric_uv, (95.0, 6.0, 1.0)), 1.0, 3.0, 0.64, "Vertical wale capillary creep")
    off_macro = math_node("MULTIPLY", math_node("SUBTRACT", wade_macro, 0.5), 0.145)
    off_mid = math_node("MULTIPLY", math_node("SUBTRACT", wade_mid, 0.5), 0.075)
    off_wick = math_node("MULTIPLY", math_node("SUBTRACT", wade_wick, 0.36), 0.065)
    wade_offset = math_node("ADD", math_node("ADD", off_macro, off_mid), off_wick, "Multi-scale wading offset")
    perturbed_height = graph.madd(wade_offset, wade_active, height)
    # Tight crisp waterline transition (~2cm) so organic splash tongues & capillary creep read unmistakably!
    wade_low = math_node("SUBTRACT", wade_h, 0.008)
    wade_high = math_node("ADD", wade_h, 0.014)
    wade_mask = graph.map_range(perturbed_height, wade_low, wade_high, 1.0, 0.0, "Wading falloff")
    wade_mask = math_node("MULTIPLY", wade_mask, wade_active)

    rain_mask, rain_active, rain_runnels, tier1, tier2 = _rain_coverage(graph, metric_uv, inputs[WET_RAIN_DENSITY], wade_active)

    # Splash follows isolated patches, sweat spreads along the knit. Retain
    # the user's painted mask as a separate source in every preset.
    splash = inputs.get(WET_SPLASH, 0.)
    sweat = inputs.get(WET_SWEAT, 0.)
    patch = graph.map_range(wade_mid, .49, .67, 0., 1., "Splash islands")
    splash_mask = math_node("MULTIPLY", splash, patch)
    rain_mask = graph.mix("FLOAT", splash, rain_mask, math_node("MULTIPLY", rain_mask, patch))
    sweat_noise = math_node("ADD", math_node("MULTIPLY", wade_macro, .58), math_node("MULTIPLY", wade_mid, .42))
    sweat_mask = math_node("MULTIPLY", sweat, graph.map_range(sweat_noise, .50, .70, 0., .68, "Damp knit"))
    paint_raw = math_node("MAXIMUM", paint_raw, math_node("MAXIMUM", splash_mask, sweat_mask))
    raw_wet = math_node("MAXIMUM", paint_raw, math_node("MAXIMUM", wade_mask, rain_mask))
    raw_wet = math_node("MULTIPLY", graph.clamp(raw_wet, 0.0, 1.0), inputs[WET_STRENGTH])
    active_gate = graph.map_range(raw_wet, 0.002, 0.02, 0.0, 1.0, "Dry fabric gate")

    # Anisotropic capillary wicking along warp wales on wading/paint edges (keep rain droplets crisp!).
    capillary = graph.noise(graph.vector("MULTIPLY", metric_uv, (18.0, 14.0, 1.0)), 1.0, 4.0, label="Capillary breakup")
    fiber_wick = graph.noise(graph.vector("MULTIPLY", metric_uv, (125.0, 16.0, 1.0)), 1.0, 2.5, label="Anisotropic knit wicking")
    cap_grain = graph.mix("FLOAT", 0.60, capillary, fiber_wick)
    wade_or_paint = math_node("MAXIMUM", wade_active, graph.map_range(paint_raw, 0.01, 0.05, 0.0, 1.0))
    eff_spread = math_node("MULTIPLY", inputs[WET_EDGE_SPREAD], graph.mix("FLOAT", wade_or_paint, 0.10, 0.44))
    cap_offset = math_node("MULTIPLY", math_node("SUBTRACT", cap_grain, 0.5), eff_spread)
    perturbed = graph.madd(cap_offset, active_gate, raw_wet)
    fringe = graph.map_range(perturbed, 0.24, 0.44, 0.0, 1.0, "Damp fringe")
    core = graph.map_range(perturbed, 0.36, 0.56, 0.0, 1.0, "Wet core")
    tide_ring = math_node("MULTIPLY", fringe, math_node("SUBTRACT", 1.0, core))
    tide_ring = graph.clamp(math_node("MULTIPLY", tide_ring, 4.2), 0.0, 1.0)
    # Keep tide ring strictly on wading/paint edges, not muddying discrete rain beads.
    tide_ring = math_node("MULTIPLY", tide_ring, wade_or_paint)

    # 2-tier convex spherical-cap droplets (gravity teardrops + fine beads).
    h1, m1, rim1 = tier1
    h2, m2, rim2 = tier2
    if distance is not None:
        bead_fade = graph.map_range(distance, 0.35, 1.60, 1.0, 0.30, "Fine bead distance fade")
        h2 = math_node("MULTIPLY", h2, bead_fade)
        m2 = math_node("MULTIPLY", m2, bead_fade)
        rim2 = math_node("MULTIPLY", rim2, bead_fade)

    wet_str_gate = graph.map_range(inputs[WET_STRENGTH], 0.0, 0.01, 0.0, 1.0)
    drop_gate_input = inputs[WET_DROPLETS] if WET_DROPLETS in inputs else 0.0
    drop_weight = math_node("MULTIPLY", drop_gate_input, wet_str_gate)
    drop_zone = math_node("MAXIMUM", core, math_node("MULTIPLY", rain_active, graph.mix("FLOAT", splash, 1., patch)))
    raw_h = math_node("MAXIMUM", h1, math_node("MULTIPLY", h2, 0.72))
    raw_m = math_node("MAXIMUM", m1, m2)
    raw_rim = math_node("MAXIMUM", rim1, math_node("MULTIPLY", rim2, 0.72))

    drop_height = math_node("MULTIPLY", math_node("MAXIMUM", raw_h, math_node("MULTIPLY", rain_runnels, 0.36)), math_node("MULTIPLY", drop_zone, drop_weight))
    drop_mask = math_node("MULTIPLY", math_node("MAXIMUM", raw_m, math_node("MULTIPLY", rain_runnels, 0.48)), math_node("MULTIPLY", drop_zone, drop_weight))
    drop_rim = math_node("MULTIPLY", raw_rim, math_node("MULTIPLY", drop_zone, drop_weight))
    return {
        "fringe": fringe, "core": core, "tide_ring": tide_ring,
        "drop_height": drop_height, "drop_mask": drop_mask, "drop_rim": drop_rim,
        "wade_or_paint": wade_or_paint,
        "immersion": graph.map_range(wade_mask, 0.0, 0.18, 0.0, 1.0, "Local immersion"),
        "active": active_gate,
    }


def _wet_attenuation(graph, weight, amount):
    return graph.math("SUBTRACT", 1.0, graph.math("MULTIPLY", weight, amount))


def _wet_dark_color(graph, base_color, fringe, tide_ring=None, drop_rim=None):
    """Albedo-aware physical wet darkening: dark silk deepens to wet-black (0.34x), white silk shows crisp translucent contrast (0.74x)."""
    math_node = graph.math
    luma = graph.luminance(base_color, "Wet base luminance")
    luma_curve = math_node("POWER", graph.clamp(luma, 0.0, 1.0), 0.60)
    wet_factor = graph.mix("FLOAT", luma_curve, 0.38, 0.68, "Albedo-aware wet darkening")
    scale = graph.mix("FLOAT", fringe, 1.0, wet_factor)
    if tide_ring is not None:
        tide_factor = graph.mix("FLOAT", luma_curve, 0.76, 0.83, "Crisp organic capillary tide line")
        scale = math_node("MULTIPLY", scale, graph.mix("FLOAT", tide_ring, 1.0, tide_factor, "Capillary tide line"))
    if drop_rim is not None:
        # Deep thin meniscus refraction rim around convex water beads (never brightens base color!).
        scale = math_node("MULTIPLY", scale, graph.mix("FLOAT", drop_rim, 1.0, 0.45, "Droplet meniscus rim"))
    return graph.vector("SCALE", base_color, scale)


@_section("水膜光泽")
def _apply_wet_surface(graph, inputs, wet, base_color, roughness, coat_weight, coat_roughness, coat_ior, sheen_weight, specular=None):
    math_node = graph.math
    fringe, core = wet["fringe"], wet["core"]
    drop_mask = wet.get("drop_mask", 0.0)
    dark_color = _wet_dark_color(graph, base_color, fringe, wet.get("tide_ring"), wet.get("drop_rim"))
    stain_color = inputs[WET_STAIN_COLOR]
    stain_mul = graph.vector("MULTIPLY", dark_color, stain_color)
    stain_blend = graph.mix("RGBA", 0.25, stain_mul, stain_color, "Liquid tint")
    stain_area = graph.madd(wet["tide_ring"], 0.45, math_node("MULTIPLY", fringe, 0.75))
    stain_weight = math_node("MULTIPLY", inputs[WET_STAIN_AMOUNT], graph.clamp(stain_area, 0.0, 1.0))
    film = math_node("MULTIPLY", core, inputs[WET_GLOSS], "Water film")
    coat_add = math_node("MAXIMUM", math_node("MULTIPLY", film, 0.96), drop_mask)
    wet_coat_zone = graph.clamp(math_node("MAXIMUM", core, drop_mask), 0.0, 1.0)
    wet_coat_rough = graph.mix("FLOAT", drop_mask, graph.mix("FLOAT", core, coat_roughness, 0.17), 0.062, "Film vs pinpoint droplet roughness")
    # Soaked velvet/matte fabric collapses fuzzy surface Sheen almost completely so wet skin-clinging gloss dominates!
    sheen_damp = math_node("MULTIPLY", _wet_attenuation(graph, core, 0.96), _wet_attenuation(graph, fringe, 0.40))
    out = {
        "Base Color": graph.mix("RGBA", stain_weight, dark_color, stain_blend, "Liquid micro-staining"),
        "Roughness": graph.mix("FLOAT", film, roughness, 0.26),
        "Coat Weight": graph.clamp(math_node("ADD", coat_weight, coat_add), 0.0, 1.0),
        "Coat Roughness": wet_coat_rough,
        "Coat IOR": graph.mix("FLOAT", wet_coat_zone, coat_ior, 1.333),
        "Sheen Weight": math_node("MULTIPLY", sheen_weight, sheen_damp),
    }
    if specular is not None:
        out["Specular IOR Level"] = graph.clamp(graph.madd(film, 0.26, specular), 0.0, 1.0)
    return out


def _apply_wet_surface_fishnet(graph, inputs, wet, values):
    core = wet["core"]
    film = graph.math("MULTIPLY", core, inputs[WET_GLOSS], "Water film on cords")
    return {
        "Base Color": _wet_dark_color(graph, values["Base Color"], wet["fringe"], wet.get("tide_ring")),
        "Roughness": graph.mix("FLOAT", film, values["Roughness"], 0.24),
        "Specular IOR Level": graph.mix("FLOAT", film, values["Specular IOR Level"], 0.58),
        "Coat Weight": graph.math("MULTIPLY", film, 0.75),
        "Coat Roughness": 0.05,
        "Sheen Weight": graph.math("MULTIPLY", values["Sheen Weight"], _wet_attenuation(graph, core, 0.88)),
    }


def _damage_coordinates(graph, inputs, u, height):
    """Use rest coordinates so neither leg follows the camera or a moving bone."""
    math_node = graph.math
    # Periodic U follows the wales even on disconnected/rotated metric islands.
    # Put the wrap on the inside rather than splitting the back of a run.
    coords = graph.node("ShaderNodeCombineXYZ", "腿围与纵向高度")
    wrap = math_node("FRACT", math_node("ADD", u, 0.25))
    graph.bind(coords, {"X": math_node("MULTIPLY", wrap, 0.39), "Y": height})
    uv = coords.outputs[0]
    generated = graph.node("ShaderNodeTexCoord").outputs["Generated"]
    x = graph.node("ShaderNodeSeparateXYZ")
    graph.set(x.inputs[0], generated)
    side = math_node("GREATER_THAN", x.outputs["X"], 0.5)
    random = graph.node("ShaderNodeObjectInfo").outputs["Random"]
    phase = math_node("ADD", inputs[TEAR_SEED], graph.madd(side, 0.618, random))
    return graph.vector("ADD", uv, graph.vector("SCALE", (1.317, 2.713, 0.0), phase)), phase


@_section("破损与抽丝", shared=True)
def _apply_tears(graph, inputs, u, height, cuff_hard):
    """Dropped stitches, partial ladders and torn courses in rest-space stocking coordinates."""
    math_node = graph.math
    paint = graph.attribute(TEAR_MASK_ATTR)
    strength = inputs[TEAR_STRENGTH]
    density = inputs[TEAR_DENSITY]
    off_cuff = math_node("SUBTRACT", 1.0, cuff_hard)
    mul = lambda a, b: math_node("MULTIPLY", a, b)
    sub = lambda a, b: math_node("SUBTRACT", a, b)
    add = lambda a, b: math_node("ADD", a, b)
    div = lambda a, b: math_node("DIVIDE", a, b)
    absolute = lambda a: math_node("ABSOLUTE", a)
    peak = lambda a, b: math_node("MAXIMUM", a, b)
    ramp = graph.map_range
    progress = inputs[TEAR_PROGRESS]
    weight = mul(mul(strength, off_cuff), ramp(progress, TEAR_START, .16, 0., 1.))
    uv, phase = _damage_coordinates(graph, inputs, u, height)
    size = inputs[TEAR_SIZE]
    run_len = inputs[TEAR_RUN_LENGTH]
    bridges = inputs[TEAR_BRIDGES]

    # Two periodic sectors around each leg. The rear UV seam goes through
    # the middle of a sector, with the same hash and offset on both sides.
    # Stagger successive breaks, including the front and rear courses.
    sector = mul(math_node("FRACT", add(u, .25)), 2.)
    column = math_node("FLOOR", sector)
    row = graph.madd(height, 3.85, graph.madd(column, .43, mul(phase, 5.71)))
    key = graph.node("ShaderNodeCombineXYZ", "断针位置 · 侧面与高度")
    graph.bind(key, {"X": column, "Y": math_node("FLOOR", row), "Z": phase})

    def random_channels(offset):
        noise = graph.node("ShaderNodeTexWhiteNoise", "逐处张力", noise_dimensions="3D")
        graph.set(noise.inputs["Vector"], graph.vector("ADD", key.outputs[0], offset))
        rgb = graph.node("ShaderNodeSeparateColor", mode="RGB")
        graph.set(rgb.inputs[0], noise.outputs["Color"])
        return rgb.outputs[:3]

    pick, width, depth = random_channels((1., 3., 7.))
    shift, level, bias = random_channels((11., 0., 2.))
    curl, loose, slant = random_channels((2., 17., 6.))
    dx = mul(sub(math_node("FRACT", sector), graph.madd(shift, .32, .34)), .195)
    dy = mul(sub(math_node("FRACT", row), graph.madd(level, .30, .35)), 1./3.85)
    # Confine each run to its own continuous chart. Fade near the ankle
    # before the radial chart narrows to the pole under the foot.
    margin = mul(ramp(absolute(sub(math_node("FRACT", row), .5)), .44, .5, 1., 0.),
                 ramp(absolute(sub(math_node("FRACT", sector), .5)), .47, .5, 1., 0.))
    select = ramp(sub(density, pick), 0., .025, 0., 1.)
    active = mul(mul(weight, select), mul(margin, ramp(height, .09, .16, 0., 1.)))
    local = graph.node("ShaderNodeCombineXYZ", "局部织向")
    graph.bind(local, {"X": dx, "Y": dy, "Z": phase})
    local_uv = local.outputs[0]
    drift = graph.noise(local_uv, 39., 1.3, label="织物偏移")
    fray = graph.noise(graph.vector("MULTIPLY", local_uv, (330., 540., 1.)), 1., 1.6, .58, "卷边细纱")
    # A real run tear is made from broken courses. Two slower, independent
    # noise fields deform the lips and move the break off a perfect ellipse.
    # Keep the displacement below a yarn width so the silhouette stays woven.
    rag_a = graph.noise(graph.vector("MULTIPLY", local_uv, (13., 23., 1.)), 1., 3., .72, "撕裂边缘起伏")
    rag_b = graph.noise(graph.vector("MULTIPLY", local_uv, (27., 11., 1.)), 1., 2., .68, "撕裂边缘偏移")

    # A pulled course spreads laterally first, then opens under longitudinal
    # tension. The two lips have independent curvature and meet at the tips.
    span = graph.clamp(mul(size, graph.madd(width, .022, .021)), .004, .061)
    radius = mul(span, ramp(progress, 0., .78, .08, 1.))
    x = div(dx, radius)
    arc = mul(x, x)
    dome = math_node("POWER", peak(sub(1., arc), 0.), graph.madd(bias, .47, .34))
    opening = ramp(size, .58, .98, 0., 1.)
    gain = graph.madd(mul(progress, progress), .95, .05)
    half = mul(mul(size, gain), graph.madd(depth, .017, .008))
    # Unbroken transverse yarn holds the lips together. A clean rupture
    # can open much farther than the same cut with four courses intact.
    half = mul(half, graph.madd(mul(bridges, bridges), -.62, 1.))
    stretch = mul(half, graph.madd(x, graph.madd(loose, .60, -.30), 1.))
    lip = mul(stretch, dome)
    lip = mul(lip, graph.madd(sub(rag_a, .5), .48, .76))
    radius = mul(radius, graph.madd(sub(rag_b, .5), .42, .79))
    slope = graph.madd(slant, .44, -.22)
    center = graph.madd(dx, slope, mul(lip, graph.madd(curl, .75, -.375)))
    center = add(center, graph.madd(sub(rag_b, .5), .0085, 0.))
    y = sub(dy, center)
    flutter = graph.madd(sub(drift, .5), .0055, mul(sub(fray, .5), .0026))
    edge = peak(sub(absolute(dx), radius), sub(absolute(y), lip))
    edge = add(edge, mul(flutter, ramp(lip, 0., .006, 0., 1.)))
    edge = add(edge, graph.madd(sub(rag_a, .5), .008, 0.))
    # A neighbouring course can break separately beyond one rolled lip.
    # Keep an unbroken strip of cloth between the two cuts.
    level_sign = graph.madd(math_node("GREATER_THAN", level, .5), 2., -1.)
    echo_x = graph.madd(x, graph.madd(curl, 1.20, 1.37), graph.madd(shift, 1.12, -.56))
    echo_arc = peak(sub(1., mul(echo_x, echo_x)), 0.)
    echo_width = mul(mul(half, graph.madd(bias, .12, .065)), echo_arc)
    outside = sub(mul(y, level_sign), lip)
    separation = graph.madd(loose, .008, .003)
    separation = graph.madd(half, graph.madd(mul(echo_x, echo_x), .14, .15), separation)
    echo_edge = sub(absolute(sub(outside, add(separation, flutter))), echo_width)
    echo_edge = peak(echo_edge, mul(sub(absolute(echo_x), 1.), .021))
    echo = mul(math_node("GREATER_THAN", slant, .72), ramp(progress, .60, .89, 0., 1.))
    slit = mul(echo, ramp(echo_edge, -.00025, .00010, 1., 0.))
    cut = mul(mul(active, opening), peak(slit, ramp(edge, -.00022, .00012, 1., 0.)))

    # Sparse stretched courses span both sides. Each surviving bundle has
    # its own thickness, not a regularly repeated fine ladder across the hole.
    count = math_node("FLOOR", mul(bridges, graph.madd(loose, 4.6, 2.)))
    count = peak(count, 0.)
    bands = add(count, 1.)
    # Anchor adjacent yarns at different points on the rim, letting the
    # outer ones meet the sides sooner instead of converging at two poles.
    hang = graph.madd(sub(1., arc), graph.madd(curl, .20, -.10), mul(x, graph.madd(bias, .24, -.12)))
    vertical = graph.clamp(sub(div(sub(dy, mul(dx, slope)), peak(half, .0005)), hang), -1., 1.)
    fraction = graph.madd(vertical, .53, .5)
    curved = graph.madd(sub(1., mul(vertical, vertical)), graph.madd(bias, .24, -.12), fraction)
    curved = graph.madd(sub(drift, .5), .026, curved)
    course = mul(curved, bands)
    # Break the regular ladder rhythm. The offset is coherent over a few
    # courses, then changes at the torn edge.
    course = add(course, graph.madd(sub(rag_b, .5), .34, 0.))
    nearest = math_node("ROUND", course)
    internal = mul(math_node("GREATER_THAN", nearest, 0.), math_node("LESS_THAN", nearest, bands))
    width_factor = graph.madd(math_node("SINE", graph.madd(nearest, 8.3, mul(level, 12.))), .5, .5)
    thread = graph.madd(mul(width_factor, width_factor), .00078, .00016)
    thread = mul(thread, graph.madd(fray, .85, .55))
    thread = mul(thread, ramp(progress, .25, 1., 1.6, 1.))
    pitch = div(mul(half, 2.), bands)
    thread = math_node("MINIMUM", thread, mul(pitch, .58))
    strand_edge = sub(mul(absolute(sub(course, nearest)), pitch), thread)
    bridge = mul(internal, ramp(strand_edge, -.00010, .00015, 1., 0.))
    # Bundled ends release a few fine strands just outside the main yarn.
    ends = ramp(absolute(x), .30, .94, 0., 1.)
    tail = sub(strand_edge, mul(ends, graph.madd(width_factor, .0017, .00035)))
    wisps = mul(mul(internal, ends), ramp(absolute(tail), .00003, .00019, .87, 0.))
    bridge = mul(peak(bridge, wisps), sub(1., slit))
    # Individual threads fail at different points. The break field runs
    # across the course direction, giving short hanging ends and gaps.
    bridge_break = graph.noise(graph.vector("MULTIPLY", local_uv, (55., 9., 1.)), 1., 2., .72, "残丝断点")
    bridge = mul(bridge, graph.map_range(bridge_break, .18, .82, .38, 1.))
    # The structural layer already removed the fabric. Keep legacy alpha cuts
    # for meshes without it and hand-painted coverage on both paths.
    # Use an object uniform. The EEVEE vertex attribute slots are already full.
    structural = graph.node("ShaderNodeAttribute", "真实切口", attribute_type='OBJECT',
                            attribute_name="RE_Tear_Geometry").outputs["Fac"]
    proc_hole = mul(mul(cut, sub(1., bridge)), sub(1., structural))

    # Hand painting remains usable with procedural density zero.
    paint_field = mul(paint, mul(weight, ramp(fray, 0., 1., .75, 1.25)))
    paint_hole = ramp(paint_field, .54, .61, 0., 1., "手绘破口")
    fabric = sub(1., peak(proc_hole, paint_hole))
    thick = graph.madd(fray, .0018, .00065)
    rolled = peak(ramp(absolute(edge), .00016, thick, 1., 0.),
                  mul(echo, ramp(absolute(echo_edge), .00016, thick, 1., 0.)))
    rim_zone = mul(mul(active, opening), rolled)
    rim_zone = mul(peak(rim_zone, mul(cut, bridge)), sub(1., structural))
    rim = mul(fabric, peak(rim_zone, ramp(paint_field, .34, .54, 0., 1.)))

    # Wale bundles continue from each lip. Neighbouring columns release
    # different lengths; some loops remain as short crossbars between them.
    pull = graph.madd(sub(drift, .5), .0022, mul(mul(y, x), .075))
    warped = graph.vector("ADD", local_uv, graph.vector("SCALE", (1., 0., 0.), pull))
    pulled = graph.vector("MULTIPLY", warped, (136., 5.2, 1.))
    lanes = graph.noise(pulled, 1., 1.5, label="纵向脱圈束")
    fibers = graph.noise(graph.vector("MULTIPLY", warped, (680., 14., 1.)), 1., 1., label="残留经线")
    distance = peak(sub(absolute(y), mul(lip, opening)), 0.)
    direction = graph.mix("FLOAT", math_node("GREATER_THAN", y, 0.), bias, sub(1., bias))
    reach = mul(mul(progress, run_len), graph.madd(direction, .116, .013))
    reach = mul(reach, ramp(lanes, .26, .72, .36, 1.34))
    across = mul(absolute(x), graph.madd(opening, -.95, 2.0))
    taper = ramp(add(across, mul(sub(fibers, .5), .20)), .58, 1.03, 1., 0.)
    fade = ramp(div(distance, peak(.0001, reach)), .52, 1., 1., 0.)
    run = mul(mul(active, taper), mul(fade, ramp(run_len, 0., .04, 0., 1.)))
    # Release only some wale bundles beyond each lip. This creates loose
    # one-sided filaments instead of an even halo around the entire hole.
    run = mul(run, graph.map_range(graph.noise(graph.vector("MULTIPLY", local_uv, (7., 19., 1.)), 1., 2., .7, "断续残丝"), .28, .76, .35, 1.))
    # Broad areas stay relatively intact after a transverse pull, while
    # deep tears release much longer tracks of missing stitches.
    # A torn stocking keeps a few longitudinal wales crossing the opening.
    # Suppress most of them, then let the survivors fall away at irregular
    # lengths instead of erasing every thread inside the skin-colored gap.
    run = mul(run, mul(graph.madd(cut, -.68, 1.),
                       graph.madd(mul(bridges, opening), -.42, 1.)))
    # Vary missing courses along each wale instead of continuous parallel bars.
    release = ramp(fray, .33, .63, .14, 1.)
    rail = mul(ramp(fibers, .44, .68, 0., 1.), release)
    run_rail = mul(run, rail)
    course_uv = graph.vector("ADD", local_uv, graph.vector("SCALE", (0., 1., 0.), mul(sub(drift, .5), .003)))
    ladder_wave = graph.wave(course_uv, "Y", 192., .62)
    weft_rung = mul(ramp(ladder_wave, .72, .98, 0., .87), release)
    track = mul(run, ramp(lanes, .25, .66, .28, .89))
    paint_track = mul(ramp(paint, .04, .44, 0., 1.), mul(weight, ramp(drift, .36, .58, 0., 1.)))
    ladder = mul(peak(track, paint_track), fabric)
    intact = peak(rail, weft_rung)
    thin = graph.madd(inputs[TEAR_RUN_SHEER], -.91, 1.)
    run_transmission = graph.mix("FLOAT", ladder, 1., graph.mix("FLOAT", intact, thin, .98))

    # Keep a sparse set of intact longitudinal wales visible through the
    # opening. They carry alpha and bump across the exposed skin, then fade
    # irregularly outside the torn lips.
    wale_wave = graph.wave(local_uv, "X", 28., 2.8, "洞内不齐纵丝")
    wale_mask = mul(graph.map_range(wale_wave, .68, .92, 0.0, .72, "洞内挂丝"),
                    graph.map_range(fibers, .34, .78, .42, 1.0, "挂丝粗细变化"))
    hanging_wales = mul(mul(cut, active), wale_mask)
    fabric = peak(fabric, peak(run_rail, hanging_wales))

    # 2. Ultra-fine 0.25-0.38mm pulled horizontal filament snags (轻微勾丝 — zero thick black eyebrows!).
    snag_input = inputs[TEAR_SNAG]
    snag_sx, snag_sy = 10.5, 26.0
    snag_uv = graph.vector("MULTIPLY", uv, (snag_sx, snag_sy, 1.0))
    snag_cells = graph.voronoi(snag_uv, 1.0, "Fine horizontal snag cells")
    snag_ch = graph.node("ShaderNodeSeparateColor", "Snag cell hashes", mode="RGB")
    graph.set(snag_ch.inputs["Color"], snag_cells["Color"])
    snag_r, snag_g = snag_ch.outputs["Red"], snag_ch.outputs["Green"]
    snag_pick = graph.map_range(math_node("SUBTRACT", density, snag_r), 0.0, 0.06, 0.0, 1.0)
    snag_delta = graph.vector("SUBTRACT", snag_uv, snag_cells["Position"])
    s_axes = graph.node("ShaderNodeSeparateXYZ")
    graph.set(s_axes.inputs["Vector"], snag_delta)
    snag_dx = math_node("ABSOLUTE", math_node("DIVIDE", s_axes.outputs["X"], snag_sx))
    snag_dy_raw = math_node("DIVIDE", s_axes.outputs["Y"], snag_sy)
    snag_warp = graph.noise(graph.vector("MULTIPLY", uv, (86.0, 32.0, 1.0)), 1.0, 2.0, label="Snag thread micro-kink")
    snag_dy = math_node("ABSOLUTE", graph.madd(math_node("SUBTRACT", snag_warp, 0.5), 0.0022, snag_dy_raw))
    snag_len_m = graph.map_range(snag_g, 0.0, 1.0, 0.006, 0.022)
    snag_x = graph.map_range(snag_dx, math_node("MULTIPLY", snag_len_m, 0.58), snag_len_m, 1.0, 0.0, "Horizontal snag taper")
    # Crisp 0.25-0.38mm pulled filament core + legible delicate flanking pulled-open sheer halo!
    snag_core_y = graph.map_range(snag_dy, 0.000065, 0.00023, 1.0, 0.0, "0.25mm pulled filament core")
    snag_halo_y = math_node("MULTIPLY", graph.map_range(snag_dy, 0.00028, 0.00220, 1.0, 0.0, "Delicate pulled sheer halo"), math_node("SUBTRACT", 1.0, snag_core_y))
    snag_gate = math_node("MULTIPLY", math_node("MULTIPLY", snag_input, weight), math_node("MULTIPLY", snag_pick, fabric))
    snag_core = math_node("MULTIPLY", math_node("MULTIPLY", snag_core_y, snag_x), snag_gate)
    snag_halo = math_node("MULTIPLY", math_node("MULTIPLY", snag_halo_y, snag_x), snag_gate)

    return {
        "visible": fabric, "rim": rim,
        "run_transmission": run_transmission, "ladder": ladder, "run_rail": run_rail,
        "weft_rung": weft_rung, "snag_core": snag_core, "snag_halo": snag_halo,
    }


def _lace_pattern(graph, u, band, count):
    """Authentic French Chantilly wide lace driven by seamless channel-packed french_lace_512x256.png.

    R = layered rose/vine/leaf embroidery + cordonnet 3D relief
    G = ultra-fine regular hexagonal Chantilly tulle + opaque embroidery alpha
    B = dual natural scalloped silhouette with delicate picot eyelashes
    """
    math_node = graph.math
    # Texture contains 2 full scallop motifs horizontally; round count/2 to an exact integer
    # so the periodic RE_Fishnet_UV U coordinate tiles with ZERO seam discontinuity down the back thigh!
    tiles_u = math_node("MAXIMUM", math_node("ROUND", math_node("MULTIPLY", count, 0.5)), 4.0)
    # Periodic motif spacing variation, with matching end derivatives.
    phase = math_node("SINE", math_node("MULTIPLY", u, 12.566370614))
    u_lace = graph.madd(phase, 0.052, math_node("MULTIPLY", u, tiles_u))
    v_lace = graph.clamp(band, 0.0, 1.0)
    lace_uv = graph.node("ShaderNodeCombineXYZ", "French Chantilly lace UV")
    graph.bind(lace_uv, {"X": u_lace, "Y": v_lace, "Z": 0.0})
    relief, lace_alpha, silhouette = graph.image_rgb(
        TEX_FRENCH_LACE, lace_uv.outputs["Vector"], extension="REPEAT", label="French Chantilly lace",
    )
    embroidery = graph.map_range(relief, 0.32, 0.78, 0.0, 1.0, "Raised silk embroidery")
    return lace_alpha, relief, embroidery, silhouette


@_section("学院条纹", "条纹", "袜带", "纵纹", "起伏", "收紧", "上缘")
def _academy_stripes(graph, inputs, height, uv, is_stripe):
    """3-stripe athletic coarse-ribbed cotton cuff with authentic proportions, thickness step & thigh pinch."""
    math_node = graph.math
    stripe_count = math_node("ROUND", graph.clamp(inputs[STRIPE_COUNT], 2.0, 3.0))
    width = graph.clamp(inputs[STRIPE_WIDTH], 0.005, 0.035)
    pitch = 1.72
    top_lip = math_node("MULTIPLY", width, 1.15)
    bottom_lip = math_node("MULTIPLY", width, 1.10)
    span_stripes = graph.madd(math_node("SUBTRACT", stripe_count, 1.0), math_node("MULTIPLY", pitch, width), width)
    band_total = math_node("ADD", math_node("ADD", top_lip, span_stripes), bottom_lip)

    # 1.8 mm period vertical coarse cotton rib wales (Scale=175 -> ~557 cycles/m = 1.8mm pitch).
    wales_raw = graph.wave(uv, "X", 175.0, 0.10, "1.8mm cotton rib wales")
    rib_micro = math_node("MULTIPLY", math_node("SUBTRACT", wales_raw, 0.5), 0.00035)
    below_top = math_node("ADD", math_node("SUBTRACT", inputs[CUFF_TOP], height), rib_micro)
    in_top = graph.map_range(below_top, -0.0012, 0.0012, 0.0, 1.0)
    in_bot = graph.map_range(below_top, math_node("SUBTRACT", band_total, 0.0022), band_total, 1.0, 0.0)
    athletic_band = math_node("MULTIPLY", math_node("MULTIPLY", in_top, in_bot), is_stripe, "Unified athletic ribbed cuff")

    # Crisp knit-step stripes inside the ribbed cotton cuff.
    stripe_coord = math_node("DIVIDE", math_node("SUBTRACT", below_top, top_lip), width)
    ring = math_node("DIVIDE", stripe_coord, pitch)
    index = math_node("FLOOR", ring)
    first = math_node("SUBTRACT", 1.0, math_node("LESS_THAN", ring, 0.0))
    last = math_node("LESS_THAN", index, stripe_count)
    phase = math_node("MULTIPLY", math_node("FRACT", ring), pitch)
    start = graph.map_range(phase, 0.0, 0.05, 0.0, 1.0)
    end = graph.map_range(phase, 0.95, 1.0, 1.0, 0.0)
    rings = math_node("MULTIPLY", math_node("MULTIPLY", start, end), math_node("MULTIPLY", first, last))
    stripes = math_node("MULTIPLY", rings, athletic_band, "Athletic cuff stripes")

    # Clear thickness step ridge at the cuff-to-sheer seam + soft compression shadow + top rolled-lip contact shadow!
    step_d = math_node("ABSOLUTE", math_node("SUBTRACT", below_top, math_node("SUBTRACT", band_total, 0.0022)))
    step_ridge = math_node("MULTIPLY", graph.map_range(step_d, 0.0005, 0.0036, 1.0, 0.0), is_stripe, "Cotton welt step")
    pinch_in = graph.map_range(below_top, band_total, math_node("ADD", band_total, 0.0018), 0.0, 1.0)
    pinch_out = graph.map_range(below_top, math_node("ADD", band_total, 0.0015), math_node("ADD", band_total, 0.0110), 1.0, 0.0)
    pinch_shadow = math_node("MULTIPLY", math_node("MULTIPLY", pinch_in, pinch_out), is_stripe, "Thigh welt pinch shadow")
    top_lip_shadow = math_node("MULTIPLY", graph.map_range(below_top, 0.0, 0.0028, 1.0, 0.0), athletic_band, "Top rolled-lip contact shadow")
    return stripes, athletic_band, wales_raw, step_ridge, pinch_shadow, top_lip_shadow


@_section("袜口与蕾丝", shared=True)
def _apply_cuff_style(graph, inputs, u, height, uv, cuff, base_visible):
    math_node = graph.math
    mode = inputs[CUFF_STYLE]
    lace_distance = math_node("ABSOLUTE", math_node("SUBTRACT", mode, 1.0))
    is_lace = graph.map_range(lace_distance, 0.25, 0.5, 1.0, 0.0, "Lace style")
    is_stripe = graph.map_range(mode, 1.5, 1.75, 0.0, 1.0, "Academy stripe style")
    is_classic = graph.clamp(math_node("SUBTRACT", math_node("SUBTRACT", 1.0, is_lace), is_stripe), 0.0, 1.0)

    # French wide Chantilly lace band (~7.2% leg height -> ~6.2 cm, matched to 10 scallops for 1:1 circular roses!).
    count = math_node("ROUND", graph.clamp(inputs[LACE_SCALLOPS], 8.0, 32.0))
    length = math_node("MAXIMUM", inputs[CUFF_LENGTH], 0.072)
    bottom = math_node("SUBTRACT", inputs[CUFF_TOP], length)
    band = math_node("DIVIDE", math_node("SUBTRACT", height, bottom), length)
    lace_alpha, relief, embroidery, lace_sil = _lace_pattern(graph, u, band, count)

    # Top edge clips cleanly to the scalloped picot silhouette; lower scallop overlaps sheer thigh with zero white gap!
    below_cuff_top = graph.map_range(band, 0.992, 1.004, 1.0, 0.0)
    in_upper_half = graph.map_range(band, 0.45, 0.55, 0.0, 1.0)
    top_trim = graph.mix("FLOAT", in_upper_half, 1.0, math_node("MULTIPLY", lace_sil, below_cuff_top), "Scalloped picot top cut")
    lace_selected = math_node("GREATER_THAN", is_lace, 0.5)
    silhouette = graph.mix("FLOAT", lace_selected, base_visible, top_trim)

    above_lace_bottom = graph.map_range(band, -0.005, 0.015, 0.0, 1.0)
    lace_band = math_node("MULTIPLY", above_lace_bottom, lace_sil, "Scalloped lace band mask")
    lace = math_node("MULTIPLY", lace_band, is_lace)
    # Overlap sheer stocking cleanly beneath the lower scalloped lace border (band < 0.16) so zero bare-skin gap forms!
    lace_join = graph.map_range(band, 0.08, 0.16, 1.0, 0.0, "Sheer under-lace overlap")

    stripes, athletic_band, ath_wales, ath_step, ath_pinch, ath_top_lip = _academy_stripes(graph, inputs, height, uv, is_stripe)
    styled_cuff = graph.mix("FLOAT", is_lace, cuff, lace_band)
    styled_cuff = graph.mix("FLOAT", is_stripe, styled_cuff, athletic_band)
    return {
        "visible": silhouette,
        "lace": lace,
        "is_lace": is_lace,
        "lace_alpha": lace_alpha,
        "lace_join": lace_join,
        "embroidery": math_node("MULTIPLY", lace, embroidery),
        "relief": relief,
        "stripe": stripes,
        "cuff": styled_cuff,
        "ribs": math_node("MULTIPLY", cuff, is_classic),
        "athletic_band": athletic_band,
        "athletic_wales": ath_wales,
        "athletic_step": ath_step,
        "athletic_pinch": ath_pinch,
        "athletic_top_lip": ath_top_lip,
    }


@_section("后缝与古巴跟", shared=True)
def _apply_back_seam(graph, inputs, u, height, uv, is_lace, cuff_hard):
    """Twin-needle raised round back seam with flanking tension lines + classic 2-tier stepped Cuban heel."""
    math_node = graph.math
    centered = math_node("FRACT", math_node("ADD", u, 0.5))
    seam_dist = math_node("ABSOLUTE", math_node("SUBTRACT", centered, 0.5))

    # Convert periodic angular distance to physical meters via anatomical circumference C(h).
    c_linear = graph.mix("FLOAT", graph.map_range(height, 0.08, 0.86, 0.0, 1.0), 0.21, 0.53)
    calf_t = math_node("DIVIDE", math_node("SUBTRACT", height, 0.34), 0.11)
    calf_bulge = math_node("MULTIPLY", math_node("EXPONENT", math_node("MULTIPLY", math_node("MULTIPLY", calf_t, calf_t), -1.0)), 0.055)
    circ_m = math_node("ADD", c_linear, calf_bulge, "Anatomical leg circumference (m)")
    seam_dist_m = math_node("MULTIPLY", seam_dist, circ_m, "Rear centerline distance (m)")

    # 1. Twin-needle raised cylindrical back seam + twin pulled-fabric tension hairlines flanking both sides!
    # Taper seam width subtly on the lower heel bulb where RE_Fishnet_UV U compresses so the cord stays sleek.
    seam_heel_taper = graph.map_range(height, 0.035, 0.098, 0.56, 1.0, "Lower heel seam taper")
    half_seam_m = math_node("MULTIPLY", math_node("MULTIPLY", inputs[BACK_SEAM_WIDTH], 0.16), seam_heel_taper)
    raw_seam = graph.map_range(seam_dist_m, math_node("SUBTRACT", half_seam_m, 0.00025), math_node("ADD", half_seam_m, 0.00025), 1.0, 0.0, "Constant-width back seam")
    lace_stop = math_node("SUBTRACT", 1.0, math_node("MULTIPLY", is_lace, cuff_hard))
    seam_gate = math_node("MULTIPLY", lace_stop, inputs[BACK_SEAM_STRENGTH])
    center_seam = math_node("MULTIPLY", raw_seam, seam_gate)

    # Raised twin-cord round ridge (arched profile with fine central lockstitch valley + micro-stitches).
    s_norm = graph.clamp(math_node("DIVIDE", seam_dist_m, math_node("MAXIMUM", half_seam_m, 1e-4)), 0.0, 1.0)
    seam_arch = math_node("SQRT", graph.clamp(math_node("SUBTRACT", 1.0, math_node("MULTIPLY", s_norm, s_norm)), 0.0, 1.0))
    twin_groove = graph.map_range(s_norm, 0.0, 0.24, 0.72, 1.0, "Twin-needle center groove")
    stitch = graph.mix("FLOAT", graph.wave(uv, "Y", 420.0, 0.08, "Back seam micro-stitches"), 0.70, 1.0)
    seam_relief = math_node("MULTIPLY", math_node("MULTIPLY", math_node("MULTIPLY", seam_arch, twin_groove), stitch), center_seam)

    # 2. Classic symmetric 2-tier stepped Cuban heel inside rear ankle view (level steps, zero M-notch or barb!).
    h_step_base = 0.088
    h_top_base = 0.138
    heel_x_top = graph.clamp(math_node("DIVIDE", seam_dist_m, 0.0105), 0.0, 1.0)
    crown_top = math_node("SUBTRACT", 1.0, math_node("MULTIPLY", heel_x_top, heel_x_top))
    heel_x_step = graph.clamp(math_node("DIVIDE", seam_dist_m, 0.0160), 0.0, 1.0)
    crown_step = math_node("SUBTRACT", 1.0, math_node("MULTIPLY", heel_x_step, heel_x_step))
    h_step = graph.madd(crown_step, 0.0022, h_step_base, "Level Cuban stairstep height")
    h_top = graph.madd(crown_top, 0.0068, h_top_base, "Level Cuban heel top height")

    heel_t_lo = graph.map_range(height, 0.032, h_step, 0.0, 1.0)
    heel_w_lo = graph.mix("FLOAT", heel_t_lo, 0.024, 0.0155, "Lower Cuban heel taper")
    heel_t_hi = graph.map_range(height, h_step, h_top, 0.0, 1.0)
    heel_w_hi = graph.mix("FLOAT", heel_t_hi, 0.0105, 0.0080, "Upper Cuban step taper")
    in_upper_step = graph.map_range(height, math_node("SUBTRACT", h_step, 0.013), math_node("ADD", h_step, 0.013), 0.0, 1.0, "Cuban heel stairstep")
    heel_w = graph.mix("FLOAT", in_upper_step, heel_w_lo, heel_w_hi, "Blended Cuban heel width")

    in_heel_x = graph.map_range(seam_dist_m, math_node("SUBTRACT", heel_w, 0.00050), math_node("ADD", heel_w, 0.00050), 1.0, 0.0)
    in_heel_y = graph.map_range(height, h_top, math_node("ADD", h_top, 0.0018), 1.0, 0.0, "Flat Cuban heel top")
    heel_raw = math_node("MULTIPLY", in_heel_x, in_heel_y)
    cuban_str = inputs[CUBAN_HEEL]
    heel_panel = math_node("MULTIPLY", heel_raw, cuban_str)

    # Distinct twin pulled-fabric tension hairlines in sheer leg ONLY (strictly masked out of heel bulb to prevent trident!).
    flank_d = math_node("ABSOLUTE", math_node("SUBTRACT", seam_dist_m, math_node("ADD", half_seam_m, 0.00160)))
    flank_above_heel = math_node("MULTIPLY", graph.map_range(height, 0.118, 0.152, 0.0, 1.0, "Mask flank above heel"), math_node("SUBTRACT", 1.0, heel_panel))
    flank_line = math_node("MULTIPLY", math_node("MULTIPLY", graph.map_range(flank_d, 0.00018, 0.00058, 1.0, 0.0, "Flanking seam tension"), seam_gate), flank_above_heel)

    # 3. Crisp 1.4 mm darker knitted selvedge border framing sides, horizontal stairstep ledges, and flat top plateau!
    side_edge_d = math_node("ABSOLUTE", math_node("SUBTRACT", seam_dist_m, math_node("SUBTRACT", heel_w, 0.00070)))
    side_border = math_node("MULTIPLY", graph.map_range(side_edge_d, 0.00050, 0.00140, 1.0, 0.0), in_heel_y)
    step_edge_d = math_node("ABSOLUTE", math_node("SUBTRACT", height, h_step))
    step_x_span = math_node("MULTIPLY", graph.map_range(seam_dist_m, 0.0150, 0.0165, 1.0, 0.0), graph.map_range(seam_dist_m, 0.0098, 0.0110, 0.0, 1.0))
    step_border = math_node("MULTIPLY", graph.map_range(step_edge_d, 0.0006, 0.0017, 1.0, 0.0), step_x_span)
    top_edge_d = math_node("ABSOLUTE", math_node("SUBTRACT", height, math_node("SUBTRACT", h_top, 0.0008)))
    top_border = math_node("MULTIPLY", graph.map_range(top_edge_d, 0.0006, 0.0017, 1.0, 0.0), in_heel_x)
    heel_border = math_node("MULTIPLY", math_node("MAXIMUM", side_border, top_border), cuban_str)

    center_seam = math_node("MULTIPLY", center_seam, _wet_attenuation(graph, heel_panel, 0.94))
    seam_relief = math_node("MULTIPLY", seam_relief, _wet_attenuation(graph, heel_panel, 0.94))
    return {
        "seam": center_seam,
        "arch": math_node("MULTIPLY", seam_arch, center_seam),
        "flank": flank_line,
        "heel": heel_panel,
        "border": heel_border,
        "relief": math_node("MAXIMUM", seam_relief, math_node("MULTIPLY", heel_border, 0.58)),
        "any": math_node("MAXIMUM", center_seam, math_node("MAXIMUM", heel_panel, math_node("MAXIMUM", heel_border, flank_line))),
    }


@_section("露趾与包边", shared=True)
def _apply_open_toe(graph, inputs, denier=None):
    """Metric SDF open-toe cutout using packed attributes (RE_Cutout_SDF RGBA + RE_Hem_Data XYZ)
    to keep EEVEE Next GPU vertex attribute count well within limits.
    """
    math_node = graph.math
    opening = inputs[OPEN_TOE]
    active = graph.map_range(opening, 0.0, 0.005, 0.0, 1.0, "Open toe activation")

    # 2 packed attribute nodes total (instead of 7 separate ones -> zero EEVEE Next attr overflow!).
    cutout_attr = graph.attribute_outputs(CUTOUT_SDF_PACKED_ATTR)
    sdf_rgb = graph.node("ShaderNodeSeparateColor", "Unpack Cutout SDFs", mode="RGB")
    graph.set(sdf_rgb.inputs["Color"], cutout_attr["Color"])
    sandal_raw = sdf_rgb.outputs["Red"]
    thong_raw = sdf_rgb.outputs["Green"]
    toe_coord = cutout_attr["Alpha"]

    hem_attr = graph.attribute_outputs(HEM_DATA_PACKED_ATTR)
    hem_xyz = graph.node("ShaderNodeSeparateXYZ", "Unpack Hem Data")
    graph.set(hem_xyz.inputs["Vector"], hem_attr["Vector"])
    hem_arc = hem_xyz.outputs["X"]
    is_piping = graph.map_range(hem_xyz.outputs["Y"], 0.25, 0.75, 0.0, 1.0, "3D piping mesh")
    pipe_v = hem_xyz.outputs["Z"]

    # Shift Style 0 sandal cutout linearly in meters with OPEN_TOE slider.
    sandal_shift = math_node("MULTIPLY", math_node("SUBTRACT", opening, 0.48), 0.11)
    sandal_sdf = math_node("ADD", sandal_raw, sandal_shift)

    style_val = inputs[OPEN_TOE_STYLE] if OPEN_TOE_STYLE in inputs else 0.0
    is_s1 = graph.map_range(style_val, 0.4, 0.6, 0.0, 1.0, "Style 1 thong")
    sdf = graph.mix("FLOAT", is_s1, sandal_sdf, thong_raw)

    # Hard physical cutout edge (0.4 mm total width; zero blurry feathering!).
    cut = graph.map_range(sdf, -0.00020, 0.00020, 0.0, 1.0, "Hard 0.4mm physical cutout")
    fabric_vis = math_node("SUBTRACT", 1.0, math_node("MULTIPLY", cut, active))
    piping_active = math_node("MULTIPLY", is_piping, active)
    fabric_vis = math_node("MAXIMUM", fabric_vis, piping_active)

    # Crisp 0.8 mm skin-contact micro-shadow hugging the outside of the cutout edge.
    sh_in = graph.map_range(sdf, -0.00005, 0.00015, 0.0, 1.0)
    sh_out = graph.map_range(sdf, 0.00005, 0.00085, 1.0, 0.0)
    contact_shadow = math_node(
        "MULTIPLY",
        math_node("MULTIPLY", sh_in, sh_out),
        math_node("MULTIPLY", active, math_node("SUBTRACT", 1.0, is_piping)),
        "0.8mm skin contact shadow",
    )
    shadow_vis = graph.map_range(contact_shadow, 0.02, 0.15, 0.0, 1.0)
    visible = math_node("MAXIMUM", fabric_vis, shadow_vis)

    # Scale the inner stitch separately from the rounded physical edging.
    hem_w = graph.map_range(denier, 15.0, 60.0, 0.00048, 0.00092, "Denier-adaptive hem width") if denier is not None else 0.0022
    neg_hem_w = math_node("MULTIPLY", hem_w, -1.0)
    v_hem_shader = graph.map_range(sdf, neg_hem_w, 0.0, 0.0, 1.0, "Shader hem V")
    v_hem = graph.mix("FLOAT", is_piping, v_hem_shader, pipe_v)
    u_hem = math_node("DIVIDE", hem_arc, 0.0096, "Overlock repeat")
    hem_uv = graph.node("ShaderNodeCombineXYZ", "Overlock stitch UV")
    graph.bind(hem_uv, {"X": u_hem, "Y": v_hem, "Z": 0.0})
    stitch_h, stitch_ao, _ = graph.image_rgb(TEX_OVERLOCK, hem_uv.outputs["Vector"], extension="REPEAT", label="Overlock stitch")

    hem_inner = graph.map_range(sdf, neg_hem_w, math_node("ADD", neg_hem_w, 0.00035), 0.0, 1.0)
    hem_band = math_node("MULTIPLY", math_node("MULTIPLY", hem_inner, fabric_vis), active)
    hem_mask = math_node("MAXIMUM", hem_band, piping_active)
    hem_relief = math_node("MULTIPLY", stitch_h, hem_mask)
    # Clearly darkened corded overlock edge (26%-48% darkening in stitch crevices) matching 夹指袜 (8).jpg!
    hem_dark = graph.mix("FLOAT", hem_mask, 1.0, graph.mix("FLOAT", stitch_ao, 0.65, 0.88), "Overlock darkening")
    suppress_toe = math_node("SUBTRACT", 1.0, graph.map_range(opening, 0.0, 0.08, 0.0, 1.0, "Retract closed-toe shading"))
    return {
        "visible": visible,
        "fabric_visible": fabric_vis,
        "hem": hem_mask,
        "is_piping": piping_active,
        "relief": hem_relief,
        "hem_dark": hem_dark,
        "contact_shadow": contact_shadow,
        "suppress_toe": suppress_toe,
        "toe_coord": toe_coord,
        "panel_x": sdf_rgb.outputs["Blue"], "panel_y": pipe_v,
    }


def _masked_bump(graph, normal, height, strength, distance, mask, label):
    bumped = graph.bump(height, strength, distance, normal, label)
    enabled = graph.math("GREATER_THAN", mask, 0.0)
    return graph.mix("VECTOR", enabled, normal, bumped)


def _lace_bump(graph, normal, cuff_style, fade):
    strength = graph.math("MULTIPLY", graph.math("MULTIPLY", cuff_style["lace"], fade), 0.85)
    return _masked_bump(graph, normal, cuff_style["relief"], strength, 0.00046, strength, "Lace embroidery")


@_section("网眼与交织")
def _fishnet_body(graph, inputs):
    zones_tree, = ensure_library_node_groups((_ZONES_GROUP,))
    uv, tangent, distance, knee = _uv_inputs(graph, FISHNET_UV_MAP)
    zones = _stocking_zones(graph, inputs, zones_tree)
    height = graph.attribute("stocking_h")
    math_node = graph.math

    metric_uv = graph.node("ShaderNodeUVMap", "Metric wetness UV", uv_map=UV_MAP).outputs["UV"]
    wet = _compute_wet_masks(graph, inputs, metric_uv, height, distance)

    xy = graph.node("ShaderNodeSeparateXYZ")
    graph.set(xy.inputs["Vector"], uv)
    u = xy.outputs["X"]
    count = math_node("MAXIMUM", 6.0, math_node("ROUND", inputs[FISHNET_DENSITY]), "Whole cells around each leg")
    wrapped_u = math_node("FRACT", u, label="One-period circumferential phase")
    u_cells = math_node("MULTIPLY", count, wrapped_u)
    v_cells = math_node("MULTIPLY", count, math_node("MULTIPLY", inputs["UV纵横比校正"], xy.outputs["Y"]))
    shear = math_node("DIVIDE", math_node("SUBTRACT", inputs["网格旋转角度"], 45.0), 180.0)
    u_cells = graph.madd(shear, v_cells, u_cells, "Seam-safe lattice shear")
    coord_a = math_node("ADD", u_cells, v_cells)
    coord_b = math_node("SUBTRACT", u_cells, v_cells)
    cross_a = _cord_coordinate(graph, coord_a)
    cross_b = _cord_coordinate(graph, coord_b)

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
    crossing_sq = graph.madd(cross_b, cross_b, math_node("MULTIPLY", cross_a, cross_a))
    exponent = math_node("DIVIDE", crossing_sq, math_node("MULTIPLY", radius_sq, -1.0))
    knot = math_node("EXPONENT", exponent, label="Woven intersection")
    fade = _detail_fade(graph, distance)
    turns = math_node("ROUND", inputs["绳股捻度"])

    mask_a, height_a, ply_a, fiber_a, radius_a = _fishnet_rope(graph, coord_b, cross_a, width, turns, 1.0, fade, knot)
    mask_b, height_b, ply_b, fiber_b, _ = _fishnet_rope(graph, coord_a, cross_b, width, turns, -1.0, fade, knot)
    over = math_node("MULTIPLY", height_a, graph.madd(knot, 0.32, 1.0))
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
    cuff_style = _apply_cuff_style(graph, inputs, u, height, metric_uv, cuff_hard, zones["Visible Mask"])
    open_toe = _apply_open_toe(graph, inputs)
    toe_visible, toe_hem = open_toe["visible"], open_toe["hem"]
    toe = open_toe["toe_coord"]
    panel = math_node("MULTIPLY", graph.map_range(toe, .27, .33, 0.0, 1.0), open_toe["suppress_toe"])
    toe_mask = math_node("MULTIPLY", graph.map_range(toe, .43, .52, 0., 1.), open_toe["suppress_toe"])
    toe_mask = math_node("MULTIPLY", toe_mask, inputs["脚尖实心包头"])
    # A bound transition joins the fine diamond knit to the larger body mesh.
    gauge = graph.map_range(count, 11.0, 28.0, 158.0, 275.0)
    sx, sy = (math_node("MULTIPLY", gauge, open_toe[k]) for k in ("panel_x", "panel_y"))
    warp, weft = (math_node("ABSOLUTE", _cord_coordinate(graph, math_node(op, sx, sy)))
                  for op in ("ADD", "SUBTRACT"))
    cross = math_node("MINIMUM", warp, weft)
    join = graph.map_range(math_node("MAXIMUM", warp, weft), .05, .24, 1., 0., "Forefoot knots")
    fine_width = math_node("MULTIPLY", graph.clamp(width, .064, .16), graph.madd(join, .48, 1.))
    strand = graph.map_range(cross, math_node("MULTIPLY", fine_width, .75),
                             math_node("MULTIPLY", fine_width, 1.25), 1.0, 0.0)
    binding = graph.map_range(math_node("ABSOLUTE", math_node("SUBTRACT", toe, .30)), .006, .010, 1.0, 0.0)
    binding = math_node("MULTIPLY", binding, open_toe["suppress_toe"])
    fine = math_node("MULTIPLY", strand, math_node("SUBTRACT", 1.0, toe_mask))
    cord_mask = math_node("MAXIMUM", binding, graph.mix("FLOAT", panel, cord_mask, fine, "前掌细网"))
    # Mask fishnet ropes cleanly out of both the styled cuff/athletic band and the open-toe elastic hem!
    cuff_or_hem = graph.clamp(math_node("MAXIMUM", math_node("MAXIMUM", cuff_style["cuff"], cuff_style["athletic_band"]), toe_hem), 0.0, 1.0)
    inv_solid_zones = math_node("SUBTRACT", 1.0, cuff_or_hem)
    cord_mask_clean = math_node("MULTIPLY", cord_mask, inv_solid_zones)
    solid_clean = math_node("MAXIMUM", math_node("MAXIMUM", cuff_opacity, math_node("MULTIPLY", toe_mask, 0.92)), math_node("MAXIMUM", cuff_style["athletic_band"], toe_hem))
    coverage = graph.clamp(math_node("MAXIMUM", cord_mask_clean, solid_clean), 0.0, 1.0)
    coverage = graph.mix("FLOAT", cuff_style["lace"], coverage, cuff_style["lace_alpha"], "3-tier lace alpha on fishnet")
    final_visible = math_node("MULTIPLY", cuff_style["visible"], toe_visible, "Final fabric visibility")
    fabric_vis = math_node("MULTIPLY", cuff_style["visible"], open_toe["fabric_visible"])
    shadow_alpha = math_node("MULTIPLY", open_toe["contact_shadow"], 0.34)
    alpha = math_node("MAXIMUM", math_node("MULTIPLY", coverage, fabric_vis), shadow_alpha, "Final alpha")
    wet = {
        **wet,
        "fringe": math_node("MULTIPLY", wet["fringe"], coverage),
        "core": math_node("MULTIPLY", wet["core"], coverage),
        "tide_ring": math_node("MULTIPLY", wet["tide_ring"], coverage),
    }

    cord_height = math_node("MULTIPLY", math_node("MAXIMUM", over, under), math_node("MULTIPLY", inv_cuff, inv_solid_zones))
    crown = math_node("SQRT", graph.clamp(math_node("SUBTRACT", 1., math_node("DIVIDE", cross, fine_width)), 0., 1.))
    relief = math_node("MULTIPLY", crown, graph.madd(join, .18, .32))
    cord_height = graph.mix("FLOAT", panel, cord_height, math_node("MULTIPLY", fine, relief))
    cord_height = math_node("MAXIMUM", cord_height, math_node("MULTIPLY", binding, .45))
    micro = math_node("MULTIPLY", math_node("SUBTRACT", fiber, 0.5), math_node("MULTIPLY", fade, 0.10))
    cord_height = graph.madd(micro, cord_mask_clean, cord_height)
    normal = graph.bump(cord_height, inputs["网绳圆润凹凸"], 0.00085, label="Twisted nylon cords")
    normal = _cuff_normal(graph, uv, cuff_style["ribs"], fade, normal, scale=90.0)
    normal = _athletic_rib_normal(graph, metric_uv, cuff_style["athletic_band"], fade, normal)
    normal = graph.mix("VECTOR", cuff_style["lace"], normal, geometry["Normal"], "Replace cord relief under lace")
    normal = _lace_bump(graph, normal, cuff_style, fade)
    normal = _masked_bump(graph, normal, open_toe["relief"], 0.62, 0.00030, toe_hem, "Fishnet open-toe elastic hem")
    roughness_delta = graph.mix("FLOAT", active_ply, 0.16, -0.10)
    roughness = graph.clamp(graph.madd(roughness_delta, fade, inputs[ROUGHNESS]), 0.45, 0.95)
    specular = math_node("MULTIPLY", inputs[SPECULAR], graph.mix("FLOAT", active_ply, 0.45, 1.0))
    groove = graph.mix("FLOAT", active_ply, 0.76, 1.0)
    crossing = graph.mix("FLOAT", knot, 1.0, 0.88)
    cord_ao = graph.clamp(math_node("MULTIPLY", groove, crossing), 0.68, 1.0)
    cord_ao = graph.mix("FLOAT", panel, cord_ao, .86)
    color_gain = graph.mix("FLOAT", cord_mask_clean, 1.0, cord_ao)
    color_gain = math_node("MULTIPLY", color_gain, graph.mix("FLOAT", seam_band, 1.0, 0.76))
    base_color = graph.vector("SCALE", inputs[COLOR], color_gain)
    finish = {
        "cuff": cuff_style["cuff"], "visible": final_visible, "lobe_visible": fabric_vis, "stripe": cuff_style["stripe"],
        "is_lace": cuff_style["is_lace"],
        "color_gain": math_node("MULTIPLY", open_toe["hem_dark"], graph.madd(open_toe["fabric_visible"], 0.96, 0.04)),
    }
    fabric = _cuff_principled(graph, inputs, height, {
        "Base Color": base_color, "IOR": 1.54, "Roughness": roughness,
        "Specular IOR Level": specular, "Anisotropic IOR Level": 0.08,
        "Tangent": tangent, "Normal": normal, "Alpha": alpha, "Sheen Weight": 0.55,
        "Sheen Roughness": 0.68, "Sheen Tint": (0.14, 0.14, 0.16, 1.0), "Coat Weight": 0.0,
    }, wet, finish, cuff_specular=0.22, cuff_sheen=0.32, fishnet=True)
    return {"fabric": fabric, "visible": final_visible, "alpha": alpha, "cuff": cuff_style["cuff"]}


def _build_fishnet(graph, inputs):
    finish = _fishnet_body(graph, inputs)
    fabric, final_visible, alpha = finish["fabric"], finish["visible"], finish["alpha"]
    clear = graph.transparent()
    surface = graph.mix_shader(final_visible, clear, fabric, "Clear above cuff")
    shadow_ray = graph.node("ShaderNodeLightPath").outputs["Is Shadow Ray"]
    guard = graph.math("GREATER_THAN", inputs[SHADOW_GUARD], 0.5)

    cord_transmission = graph.math("SUBTRACT", 1.0, inputs["网绳投影浓度"])
    cord_transmission = graph.mix("FLOAT", finish["cuff"], cord_transmission, 0.48)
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


def _athletic_rib_normal(graph, uv, athletic_ribs, fade, normal):
    # Authentic vertical knit rib-knit wales (direction="X") across athletic stripe cuffs.
    wales = graph.wave(uv, "X", 180.0, 0.12, "Vertical athletic rib wales")
    courses = graph.wave(uv, "Y", 520.0, 0.10, "Fine athletic knit courses")
    height = graph.mix("FLOAT", 0.16, wales, courses)
    strength = graph.math("MULTIPLY", graph.math("MULTIPLY", athletic_ribs, fade), 0.58)
    return _masked_bump(graph, normal, height, strength, 0.00028, strength, "Vertical athletic rib-knit")


@_section("纱线反射与光泽")
def _cuff_principled(graph, inputs, height, values, wet, finish, *,
                     cuff_specular=None, cuff_sheen=0.30, fishnet=False,
                     cuff_ao=0.45, cuff_lip=0.78):
    cuff = finish["cuff"]
    stripe = finish["stripe"]
    athletic_band = finish.get("athletic_band")
    # Lift pure-black base slightly to knitted cotton charcoal inside athletic ribbed cuff (no dead pitch-black).
    base_for_stripe = values["Base Color"]
    if athletic_band is not None:
        cotton_lift = graph.vector("MAXIMUM", base_for_stripe, (0.025, 0.025, 0.028))
        base_for_stripe = graph.mix("RGBA", athletic_band, base_for_stripe, cotton_lift, "Cotton charcoal base")
    stripe_color = graph.mix("RGBA", stripe, base_for_stripe, inputs[STRIPE_COLOR], "Academy stripe color")
    # Protect light ombré upper cuffs & sheer lace from muddy Cycles-only AO (improves Cycles/EEVEE parity).
    ombre_fac = finish.get("ombre_factor")
    is_lace = finish.get("is_lace")
    eff_cuff_ao = graph.mix("FLOAT", is_lace, cuff_ao, min(cuff_ao, 0.14)) if is_lace is not None else cuff_ao
    eff_cuff_lip = cuff_lip
    if ombre_fac is not None:
        luma_o = graph.luminance(stripe_color, "Ombré cuff luminance")
        light_ombre = graph.math("MULTIPLY", ombre_fac, graph.map_range(luma_o, 0.30, 0.75, 0.0, 1.0))
        eff_cuff_ao = graph.mix("FLOAT", light_ombre, eff_cuff_ao, min(cuff_ao, 0.16))
        eff_cuff_lip = graph.mix("FLOAT", light_ombre, cuff_lip, max(cuff_lip, 0.94))

    ao = graph.node("ShaderNodeAmbientOcclusion", "Elastic contact AO", samples=8, inside=False, only_local=True)
    graph.set(ao.inputs["Distance"], 0.012)
    ao_strength = graph.math("MULTIPLY", cuff, eff_cuff_ao)
    contact = graph.mix("FLOAT", ao_strength, 1.0, ao.outputs["AO"])
    rim_top = graph.math("MULTIPLY", inputs[CUFF_TOP], 0.992)
    rim = graph.map_range(height, rim_top, inputs[CUFF_TOP], 0.0, 1.0, "Top lip")
    if is_lace is not None:
        rim = graph.math("MULTIPLY", rim, graph.math("SUBTRACT", 1.0, is_lace))
    lip = graph.math("MULTIPLY", rim, cuff)
    darkening = graph.math("MULTIPLY", contact, graph.mix("FLOAT", lip, 1.0, eff_cuff_lip))
    darkening = graph.math("MULTIPLY", darkening, finish["color_gain"])
    color = graph.node("ShaderNodeVectorMath", "Cuff color attenuation", operation="SCALE")
    graph.set(color.inputs[0], stripe_color)
    graph.set(color.inputs["Scale"], darkening)
    values["Base Color"] = color.outputs["Vector"]
    cuff_rough = graph.mix("FLOAT", athletic_band, 0.72, 0.88) if athletic_band is not None else 0.72
    values["Roughness"] = graph.mix("FLOAT", cuff, values["Roughness"], cuff_rough)
    values["Roughness"] = graph.mix("FLOAT", stripe, values["Roughness"], 0.88)
    specular = values["Specular IOR Level"]
    if cuff_specular is None:
        cuff_specular = graph.math("MULTIPLY", specular, 0.38)
    values["Specular IOR Level"] = graph.mix("FLOAT", cuff, specular, cuff_specular)
    # Give the raised cylindrical back-seam ridge a subtle silk specular glint so it reads 3D!
    seam_arch = finish.get("seam_arch")
    if seam_arch is not None:
        values["Specular IOR Level"] = graph.clamp(graph.madd(seam_arch, 0.18, values["Specular IOR Level"]), 0.0, 1.0)
        values["Roughness"] = graph.clamp(graph.madd(seam_arch, -0.14, values["Roughness"]), 0.12, 1.0)
    eff_cuff_sheen = graph.mix("FLOAT", athletic_band, cuff_sheen, 0.84) if athletic_band is not None else cuff_sheen
    values["Sheen Weight"] = graph.mix("FLOAT", cuff, values["Sheen Weight"], eff_cuff_sheen)
    if athletic_band is not None and "Sheen Roughness" in values:
        values["Sheen Roughness"] = graph.mix("FLOAT", athletic_band, values["Sheen Roughness"], 0.45)
    for socket_name in ("Coat Weight", "Anisotropic IOR Level"):
        value = values.get(socket_name)
        if value is not None and value != 0.0:
            values[socket_name] = graph.mix("FLOAT", cuff, value, 0.0)
    # Apply water film before the same cutout mask isolates every radiating lobe.
    if fishnet:
        values.update(_apply_wet_surface_fishnet(graph, inputs, wet, values))
    else:
        values.update(_apply_wet_surface(
            graph, inputs, wet, values["Base Color"], values["Roughness"], values["Coat Weight"],
            values.get("Coat Roughness", 0.03), values.get("Coat IOR", 1.5), values["Sheen Weight"],
            values.get("Specular IOR Level"),
        ))
    wet_coat_normal = finish.get("coat_normal")
    if wet_coat_normal is not None:
        values["Coat Normal"] = wet_coat_normal
    else:
        values.setdefault("Coat Normal", values["Normal"])
    lobe_vis = finish.get("lobe_visible", finish["visible"])
    for socket_name in ("Specular IOR Level", "Sheen Weight", "Coat Weight", "Emission Strength"):
        values[socket_name] = graph.math("MULTIPLY", values.get(socket_name, 0.0), lobe_vis)
    return graph.principled(values)


def _apply_ombre(graph, inputs, height):
    half_soft = graph.math("MULTIPLY", inputs[OMBRE_SOFTNESS], 0.5)
    low = graph.math("SUBTRACT", inputs[OMBRE_CENTER], half_soft)
    high = graph.math("ADD", inputs[OMBRE_CENTER], half_soft)
    smooth = graph.map_range(height, low, high, 0.0, 1.0, "Ombré height")
    smooth.node.interpolation_type = "SMOOTHSTEP"
    factor = graph.math("MULTIPLY", smooth, inputs[OMBRE_STRENGTH])
    effective_color = graph.mix("RGBA", factor, inputs[COLOR], inputs[OMBRE_COLOR], "Ombré color")
    denier_scale = graph.mix("FLOAT", factor, 1.0, inputs[OMBRE_DENIER_SCALE], "Ombré thickness")
    effective_denier = graph.math("MULTIPLY", inputs[DENIER], denier_scale)
    return effective_color, effective_denier, factor


def _apply_wetness_sheer(graph, inputs, wet, tau, base_normal, macro_normal, fade, luma=None):
    math_node = graph.math
    translucency = wet["translucency"]
    luma_gate = graph.map_range(luma, 0.08, 0.45, 0.0, 1.0, "Light fabric translucency gate") if luma is not None else 1.0
    wade_or_paint = wet.get("wade_or_paint", 1.0)
    eff_trans = math_node("MULTIPLY", translucency, math_node("MAXIMUM", luma_gate, math_node("MULTIPLY", wade_or_paint, 0.35)))
    fringe_scale = graph.mix("FLOAT", wet["fringe"], 1.0, _wet_attenuation(graph, eff_trans, 0.34))
    core_scale = graph.mix("FLOAT", wet["core"], 1.0, _wet_attenuation(graph, eff_trans, 0.96))
    # Only apply subtle droplet transmission boost on light stockings (never punch grey skin dots on black silk!).
    drop_scale = graph.mix("FLOAT", math_node("MULTIPLY", wet["drop_mask"], luma_gate), 1.0, _wet_attenuation(graph, translucency, 0.36))
    tau_wet = math_node("MULTIPLY", math_node("MULTIPLY", math_node("MULTIPLY", tau, fringe_scale), core_scale), drop_scale, "Wet optical depth")

    drop_height = wet["drop_height"]
    drop_active = math_node("GREATER_THAN", drop_height, 0.0)
    # Crisp 2.2mm convex droplet lens domes on Coat Normal + subtle fabric refraction warp on Base Normal!
    base_wet = graph.bump(drop_height, math_node("MULTIPLY", fade, 0.48), 0.00065, base_normal, "Wet fabric drop refraction")
    out_normal = graph.mix("VECTOR", drop_active, base_normal, base_wet, "Wet base normal")
    coat_wet = graph.bump(drop_height, math_node("MAXIMUM", fade, 0.65), 0.00115, macro_normal, "Convex water droplet domes")
    has_wet = math_node("GREATER_THAN", math_node("MAXIMUM", wet["core"], wet["drop_mask"]), 0.001)
    coat_normal = graph.mix("VECTOR", has_wet, base_normal, graph.mix("VECTOR", drop_active, macro_normal, coat_wet), "Smooth wet Coat Normal")
    return tau_wet, out_normal, coat_normal


@_section("纹理与透光合成", "光学厚度", "法线", "涂层法线", "色调", "掠射", "透光")
def _apply_shared_v24_effects(graph, inputs, uv, u, height, distance, zones, base_normal, macro_normal,
                              tau, effective_color, fade, wet, style, tears, seam, open_toe, ombre_factor):
    math_node = graph.math
    # Combine all V2.4 feature relief heights into ONE physically scaled 1.4mm bump (cuts chained bumps -> 1 for EEVEE!).
    # Fine features are scaled by ~0.32x to preserve verified sub-mm depth while athletic ribs, welt step & back seam get true 3D depth!
    cuff_ribs_h = math_node("MULTIPLY", graph.wave(uv, "Y", 260.0, label="Horizontal elastic ribs"), math_node("MULTIPLY", math_node("MULTIPLY", style["ribs"], fade), 0.046))
    ath_wales_shaped = math_node("POWER", graph.clamp(style["athletic_wales"], 0.0, 1.0), 0.65)
    ath_courses = graph.wave(uv, "Y", 520.0, 0.08, "Fine athletic knit courses")
    ath_fade = math_node("MAXIMUM", fade, 0.72)
    ath_rib_h = math_node("MULTIPLY", graph.mix("FLOAT", 0.14, ath_wales_shaped, ath_courses), math_node("MULTIPLY", math_node("MULTIPLY", style["athletic_band"], ath_fade), 0.66))
    ath_step_h = math_node("MULTIPLY", style["athletic_step"], 0.92)
    ath_h = math_node("ADD", ath_rib_h, ath_step_h)
    lace_h = math_node("MULTIPLY", style["relief"], math_node("MULTIPLY", math_node("MULTIPLY", style["lace"], math_node("MAXIMUM", fade, 0.55)), 0.44))

    rim_weight = math_node("MULTIPLY", tears["rim"], inputs[TEAR_RIM_THICK])
    rim_h = math_node("MULTIPLY", rim_weight, 0.38)
    run_mask = math_node("MAXIMUM", tears["ladder"], tears["run_rail"])
    run_relief = math_node("MAXIMUM", math_node("MULTIPLY", tears["ladder"], tears["weft_rung"]), tears["run_rail"])
    run_h = math_node("MULTIPLY", run_relief, math_node("MULTIPLY", math_node("MULTIPLY", run_mask, fade), 0.14))
    snag_h = math_node("MULTIPLY", tears["snag_core"], 0.061)
    seam_h = math_node("MULTIPLY", seam["relief"], 1.05)
    toe_h = math_node("MULTIPLY", open_toe["relief"], 0.43)

    h_total = cuff_ribs_h
    for h_part in (ath_h, lace_h, rim_h, run_h, snag_h, seam_h, toe_h):
        h_total = math_node("ADD", h_total, h_part)
    any_relief = style["ribs"]
    for m_part in (style["athletic_band"], style["athletic_step"], style["lace"], rim_weight, run_mask, tears["snag_core"], seam["any"], open_toe["hem"]):
        any_relief = math_node("MAXIMUM", any_relief, m_part)
    normal = _masked_bump(graph, base_normal, h_total, 1.0, 0.0014, any_relief, "Unified V24 feature relief")

    luma = graph.luminance(effective_color, "Effect albedo luminance")
    # The fringe and the core both reduce optical depth. Limit their combined
    # loss on immersed light fabric, leaving rain, painted wetness and dark
    # fabric alone. Use the same response for grazing angles and folds.
    light = graph.map_range(luma, 0.08, 0.45, 0.0, 1.0, "Immersed light fabric")
    local = math_node("MULTIPLY", wet["immersion"], light)
    wet = dict(wet, translucency=math_node("MULTIPLY", inputs[WET_TRANSLUCENCY], _wet_attenuation(graph, local, 0.68)))
    tau, normal, coat_normal = _apply_wetness_sheer(graph, inputs, wet, tau, normal, macro_normal, fade, luma=luma)
    # Wet index-matching also collapses grazing diffuse rim scatter (zero impact when dry wet["core"]==0).
    wet_grazing_scale = graph.madd(math_node("MULTIPLY", wet["core"], wet["translucency"]), -0.88, 1.0)
    wet_grazing = math_node("MULTIPLY", inputs[GRAZING], wet_grazing_scale, "Wet-attenuated grazing rim")

    # Overlock hem & 3D piping are dense, nearly opaque corded fabric.
    light_t = graph.map_range(luma, 0.25, 0.75, 0.0, 1.0)
    for mask, multiplier in (
        (rim_weight, 1.15),
        (tears["run_rail"], 0.72),
        (tears["snag_core"], 1.1),
        (style["athletic_band"], 5.8),
        (style["athletic_pinch"], 0.55),
        (seam["heel"], 0.68),
        (seam["border"], 1.3),
        (seam["seam"], 3.0),
        (seam["flank"], 0.85),
        (open_toe["hem"], 4.8),
        (style["embroidery"], 5.0),
    ):
        tau = math_node("MULTIPLY", tau, graph.madd(mask, multiplier, 1.0))
    # Snag halo visibly thins adjacent fibers without creating a hole.
    tau = math_node("MULTIPLY", tau, graph.madd(tears["snag_halo"], -0.3, 1.0))
    tau = math_node("MULTIPLY", tau, tears["run_transmission"], "Ladder optical depth")

    rim_dark = graph.mix("FLOAT", light_t, 0.76, 0.92)
    rim_gain = graph.mix("FLOAT", rim_weight, 1.0, rim_dark)
    rail_gain = graph.mix("FLOAT", tears["run_rail"], 1.0, graph.mix("FLOAT", light_t, 0.78, 0.94))
    snag_gain = graph.mix("FLOAT", tears["snag_core"], 1.0, graph.mix("FLOAT", light_t, 0.50, 0.84))
    seam_gain = graph.mix("FLOAT", seam["seam"], 1.0, 0.58)
    flank_gain = graph.mix("FLOAT", seam["flank"], 1.0, 0.78)
    heel_gain = graph.mix("FLOAT", seam["heel"], 1.0, 0.88)
    border_gain = graph.mix("FLOAT", seam["border"], 1.0, 0.72)
    # Deep cotton rib groove micro-AO, thigh welt compression shadow & top rolled-lip contact shadow!
    ath_groove_ao = graph.mix("FLOAT", style["athletic_band"], 1.0, graph.mix("FLOAT", style["athletic_wales"], 0.62, 1.06))
    ath_pinch_ao = graph.mix("FLOAT", style["athletic_pinch"], 1.0, 0.70)
    ath_top_ao = graph.mix("FLOAT", style["athletic_top_lip"], 1.0, 0.55)
    hem_gain = open_toe["hem_dark"]
    shadow_dark = graph.madd(open_toe["fabric_visible"], 0.96, 0.04)

    color_gain = rim_gain
    for g in (rail_gain, snag_gain, seam_gain, flank_gain, heel_gain, border_gain, ath_groove_ao, ath_pinch_ao, ath_top_ao, hem_gain, shadow_dark):
        color_gain = math_node("MULTIPLY", color_gain, g)
    return tau, normal, coat_normal, color_gain, wet_grazing, wet["translucency"]


def _beer_lambert_absorb(graph, color, ndotv, knee, tau):
    """Beer-Lambert chromatic absorption: C_out = C_in ^ path_exp.

    Stretched facing zones soften & brighten toward warm skin transmission, while grazing
    contours deepen chromatic saturation (e.g. lavender -> royal eggplant) instead of turning muddy gray.
    Neutral on near-black and near-white V2.3 defaults.
    """
    math_node = graph.math
    grazing_curve = math_node("POWER", graph.clamp(math_node("SUBTRACT", 1.0, ndotv), 0.0, 1.0), 1.35)
    tau_factor = graph.clamp(math_node("DIVIDE", tau, 1.10), 0.40, 2.10)
    stretch_lift = math_node("MULTIPLY", knee, 0.28)
    path_exp = graph.clamp(
        math_node("SUBTRACT", graph.madd(math_node("MULTIPLY", grazing_curve, tau_factor), 1.45, 1.02), stretch_lift),
        0.72, 2.85,
    )
    sep = graph.node("ShaderNodeSeparateColor", "Beer-Lambert split", mode="RGB")
    graph.set(sep.inputs["Color"], color)
    comb = graph.node("ShaderNodeCombineColor", "Beer-Lambert absorbed", mode="RGB")
    for ch in ("Red", "Green", "Blue"):
        safe = math_node("MAXIMUM", sep.outputs[ch], 0.0004)
        graph.set(comb.inputs[ch], math_node("POWER", safe, path_exp))
    return comb.outputs["Color"]


@_section("针织线圈", "高度", "强度", "网孔", "闪光", "淡出")
def _macro_jersey_knit(graph, uv, distance, knit_input, cuff, wet_core):
    """Real interlocking single-jersey knit loops (knit_loop_256.png) fading smoothly in at <0.55m."""
    math_node = graph.math
    # 220 tiles/m * 8 loops/tile = 1760 loops/m (~0.56 mm authentic nylon stitch pitch).
    # Vary loop spacing slowly along the wales while preserving the metre scale.
    drift = graph.noise(uv, 32.0, 2.0, 0.43, "Knit draw variation")
    offset = graph.vector("SCALE", (0.00063, 0.00025, 0.0), math_node("SUBTRACT", drift, 0.5))
    knit_uv = graph.vector("SCALE", graph.vector("ADD", uv, offset), 220.0)
    loop_h, loop_density, loop_sheen = graph.image_rgb(TEX_KNIT_LOOP, knit_uv, extension="REPEAT", label="Single-jersey knit")

    macro_fade = graph.map_range(distance, 0.12, 0.42, 1.0, 0.0, "Macro knit fade")
    geometry = graph.node("ShaderNodeNewGeometry").outputs
    facing = _view_alignment(graph, geometry, geometry["Normal"])
    macro_fade = math_node("MULTIPLY", macro_fade, graph.map_range(facing, .12, .76, .04, 1., "Foreshortening filter"))
    mid_fade = _detail_fade(graph, distance)
    mid_grain = graph.noise(uv, 850.0, 1.5, 0.48, "Mid-range nylon yarn grain")

    knit_gate = math_node("MULTIPLY", knit_input, graph.mix("FLOAT", cuff, 1.0, 0.0))
    knit_gate = math_node("MULTIPLY", knit_gate, _wet_attenuation(graph, wet_core, 0.68), "Flatten wet knit")

    # Blend macro interlocking jersey loops (<0.55m) smoothly into subtle mid-range textile grain.
    height = graph.mix("FLOAT", macro_fade, mid_grain, loop_h, "Macro loop vs mid grain")
    bump_strength = graph.clamp(
        math_node("MULTIPLY", knit_gate, graph.math("MAXIMUM", math_node("MULTIPLY", mid_fade, 0.55), math_node("MULTIPLY", macro_fade, 1.45))),
        0.0, 1.5,
    )

    # Macro pinhole/keyhole pore transmission (<0.55m) lets warm skin peek cleanly through knit pores!
    pore_weight = math_node("MULTIPLY", macro_fade, graph.clamp(math_node("MULTIPLY", knit_gate, 2.4), 0.0, 1.0))
    pore_tau_scale = graph.mix("FLOAT", pore_weight, 1.0, graph.mix("FLOAT", loop_density, 0.68, 1.20), "Macro knit porosity")

    # Silver-white diagonal yarn-leg micro-glint (alternating left/right wales in B channel).
    diag_tilt = math_node("MULTIPLY", math_node("ABSOLUTE", math_node("SUBTRACT", loop_sheen, 0.5)), 2.0)
    glint_mask = math_node("MULTIPLY", diag_tilt, pore_weight, "Macro diagonal yarn glint")
    return height, bump_strength, pore_tau_scale, glint_mask, mid_fade


@_section("织物与款式", "覆盖", "款式 · ", "法线", "高度", "袜尖", "颜色", "湿润 · ")
def _sheer_foundation(graph, inputs, uv, distance, knee, knit_distance, *,
                      wrinkle_distance=0.0014, grazing_edge_boost=0.0,
                      tau_scale=1.0, zone_tau_soften=1.0, toe_tau_mult=1.8,
                      use_toe_coord=False, popliteal_creases=False):
    zones_tree, sheer_tree, wrinkle_tree = ensure_library_node_groups((_ZONES_GROUP, _SHEER_GROUP, _WRINKLE_GROUP))
    math_node = graph.math
    zones = _stocking_zones(graph, inputs, zones_tree)
    wrinkles = graph.subgroup(wrinkle_tree, {"Wrinkle Strength": inputs[WRINKLES]})
    concavity = graph.attribute("kappa_concave")
    height = graph.attribute("stocking_h")
    effective_color, effective_denier, ombre_factor = _apply_ombre(graph, inputs, height)
    cuff = zones["Cuff Mask"]

    wet = _compute_wet_masks(graph, inputs, uv, height, distance)

    fishnet_uv = graph.node("ShaderNodeUVMap", "Periodic style UV", uv_map=FISHNET_UV_MAP).outputs["UV"]
    axes = graph.node("ShaderNodeSeparateXYZ")
    graph.set(axes.inputs["Vector"], fishnet_uv)
    u = axes.outputs["X"]
    style = _apply_cuff_style(graph, inputs, u, height, uv, cuff, zones["Visible Mask"])
    cuff = style["cuff"]
    cuff_hard = graph.map_range(cuff, 0.15, 0.35, 0.0, 1.0, "Hard styled cuff mask")
    tears = _apply_tears(graph, inputs, u, height, cuff_hard)
    seam = _apply_back_seam(graph, inputs, u, height, uv, style["is_lace"], cuff_hard)
    open_toe = _apply_open_toe(graph, inputs, effective_denier)

    if use_toe_coord:
        toe_coord = open_toe["toe_coord"]
        has_tc = math_node("GREATER_THAN", toe_coord, 0.0)
        toe = graph.mix("FLOAT", has_tc, graph.map_range(height, 0.052, 0.022, 0.0, 1.0), graph.map_range(toe_coord, 0.58, 0.86, 0.0, 1.0))
    else:
        toe = graph.map_range(height, 0.055, 0.022, 0.0, 1.0, "Reinforced toe")
    toe_mask = math_node("MULTIPLY", math_node("MULTIPLY", toe, inputs[TOE]), open_toe["suppress_toe"])
    tear_visibility = math_node("MAXIMUM", tears["visible"], tears["run_rail"], "Visible torn wales")
    cutout_visible = math_node("MULTIPLY", tear_visibility, open_toe["visible"])
    final_visible = math_node("MULTIPLY", style["visible"], cutout_visible, "Final fabric visibility")
    lobe_visible = math_node("MULTIPLY", style["visible"], math_node("MULTIPLY", tear_visibility, open_toe["fabric_visible"]))

    # Bound joint thinning and ease the transition at the ends of the mask.
    knee = graph.clamp(knee, 0., 1.)
    knee = math_node("MULTIPLY", math_node("MULTIPLY", knee, knee), graph.madd(knee, -2., 3.))
    knee = math_node("MULTIPLY", knee, .74)
    strain = math_node("MULTIPLY", inputs[STRETCH], knee)
    stretch_tau = graph.clamp(math_node("SUBTRACT", 1.0, strain), 0.08, 1.0)
    denier_tau = math_node("DIVIDE", effective_denier, 24.0)
    if tau_scale == 1.0:
        light_yarn = graph.map_range(graph.luminance(effective_color), .42, .78, 0., 1.)
        fine = graph.map_range(effective_denier, 12., 42., 1., 0., "Sheer white transmission")
        denier_tau = math_node("MULTIPLY", denier_tau, graph.madd(math_node("MULTIPLY", light_yarn, fine), -.64, 1.))
    if tau_scale != 1.0:
        denier_tau = math_node("MULTIPLY", denier_tau, tau_scale)
    raw_zone_tau = zones["Zone Tau Multiplier"]
    if zone_tau_soften != 1.0:
        raw_zone_tau = graph.madd(math_node("SUBTRACT", raw_zone_tau, 1.0), zone_tau_soften, 1.0)
    zoned_tau = math_node("MULTIPLY", denier_tau, raw_zone_tau)
    toe_tau = graph.madd(toe_mask, toe_tau_mult, 1.0)
    tau = math_node("MULTIPLY", math_node("MULTIPLY", zoned_tau, stretch_tau), toe_tau, "Effective optical depth")

    geometry = graph.node("ShaderNodeNewGeometry").outputs
    ndotv = _view_alignment(graph, geometry, geometry["Normal"])
    if grazing_edge_boost:
        rim = math_node("POWER", math_node("SUBTRACT", 1.0, ndotv), 2.3)
        # Apply full grazing optical-depth buildup to BOTH dark AND saturated colored stockings (purple/burgundy),
        # tapering off only for pale white/flesh colors (luma > 0.20..0.55).
        col_luma = graph.luminance(effective_color, "Grazing rim luma gate")
        boost = graph.map_range(col_luma, 0.20, 0.55, grazing_edge_boost, 0.0, "Dark & chromatic rim strength")
        tau = math_node("MULTIPLY", tau, graph.madd(rim, boost, 1.0), "Grazing optical depth")

    # Apply Beer-Lambert chromatic absorption (deepens colored stockings at grazing, warms stretched zones).
    effective_color = _beer_lambert_absorb(graph, effective_color, ndotv, knee, tau)

    concave_tau = math_node("MULTIPLY", concavity, 0.95)
    wrinkle_height = wrinkles["Wrinkle Height"]
    crease_dark = 1.0
    if popliteal_creases:
        # Confine 1-3 crisp flexion folds strictly to concave popliteal fossa / anterior ankle bends!
        hollow = graph.map_range(concavity, 0.12, 0.48, 0.0, 1.0, "Popliteal/ankle concavity")
        fold_warp = math_node("MULTIPLY", math_node("SUBTRACT", graph.noise(uv, 12.0, 2.0, label="Crease organic drift"), 0.5), 0.018)
        fold_phase = math_node("MULTIPLY", math_node("ADD", height, fold_warp), 115.0)
        fold_wave = math_node("POWER", math_node("SUBTRACT", 1.0, math_node("ABSOLUTE", math_node("SINE", fold_phase))), 2.2)
        sharp_crease = math_node("MULTIPLY", math_node("MULTIPLY", fold_wave, hollow), inputs[WRINKLES], "Sharp joint flexion folds")
        wrinkle_height = graph.madd(sharp_crease, -1.15, wrinkle_height)
        concave_tau = graph.madd(sharp_crease, 1.55, concave_tau)
        crease_dark = graph.mix("FLOAT", sharp_crease, 1.0, 0.56, "Popliteal fold shadow")
    wrinkle_tau = math_node("ADD", wrinkles["Wrinkle Tau Add"], concave_tau)

    knit_h, knit_strength, pore_tau_scale, knit_glint, fade = _macro_jersey_knit(graph, uv, distance, inputs[KNIT], cuff, wet["core"])
    tau = math_node("MULTIPLY", tau, pore_tau_scale, "Macro jersey pore transmission")
    normal = graph.bump(knit_h, knit_strength, knit_distance, label="Single-jersey micro-weave")
    wrinkle_strength = math_node("MULTIPLY", inputs[WRINKLES], 0.62 if popliteal_creases else 0.42)
    macro_normal = graph.bump(wrinkle_height, wrinkle_strength, wrinkle_distance, label="Macro wrinkles for coat")
    normal = graph.bump(wrinkle_height, wrinkle_strength, wrinkle_distance, normal, "Compression wrinkles")
    tau, normal, coat_normal, color_gain, wet_grazing, wet["translucency"] = _apply_shared_v24_effects(
        graph, inputs, uv, u, height, distance, zones, normal, macro_normal,
        tau, effective_color, fade, wet, style, tears, seam, open_toe, ombre_factor,
    )
    if popliteal_creases:
        color_gain = math_node("MULTIPLY", color_gain, crease_dark)
    # Attenuate wrinkle optical depth in soaked fabric so wet white stockings turn genuinely skin-clinging translucent!
    wrinkle_tau_wet = math_node("MULTIPLY", wrinkle_tau, graph.madd(math_node("MULTIPLY", wet["core"], wet["translucency"]), -0.82, 1.0))
    sheer = graph.subgroup(sheer_tree, {
        "Tau_eff": tau, "Knee Stretch": knee, "Grazing Rim Strength": wet_grazing,
        "Wrinkle Tau Add": wrinkle_tau_wet, "Yarn Mask": 1.0,
    })
    sheer_under_lace = math_node("MULTIPLY", sheer["Final Alpha"], style["lace_join"])
    lace_cov = math_node("MAXIMUM", style["lace_alpha"], sheer_under_lace, "Overlap sheer under bottom lace scallop")
    coverage = graph.mix("FLOAT", style["lace"], sheer["Final Alpha"], lace_cov, "3-tier French lace coverage")
    coverage = graph.mix("FLOAT", open_toe["is_piping"], coverage, 0.86)
    alpha = math_node("MAXIMUM", math_node("MULTIPLY", coverage, lobe_visible), math_node("MULTIPLY", open_toe["contact_shadow"], 0.21), "Final alpha")
    finish = {
        "cuff": cuff, "cuff_hard": cuff_hard, "visible": final_visible, "lobe_visible": lobe_visible,
        "stripe": style["stripe"], "is_lace": style["is_lace"],
        "athletic_band": style["athletic_band"], "ombre_factor": ombre_factor,
        "seam_arch": seam["arch"],
        "coat_normal": coat_normal, "macro_normal": macro_normal,
        "color_gain": color_gain, "knit_glint": knit_glint, "ndotv": ndotv,
    }
    return alpha, finish, normal, height, toe_mask, effective_color, wet


@_section("脚尖加固", "粗糙度", "高光")
def _toe_finish(graph, toe, roughness, specular, knit_glint=None):
    roughness = graph.madd(toe, 0.18, roughness)
    specular = graph.math("MULTIPLY", specular, graph.mix("FLOAT", toe, 1.0, 0.50))
    if knit_glint is not None:
        # Macro (<0.55m) silver-white diagonal yarn filament glint (matches 夹指袜 (6).jpg right panel).
        specular = graph.clamp(graph.madd(knit_glint, 0.38, specular), 0.0, 1.0)
        roughness = graph.madd(knit_glint, -0.16, roughness)
    return graph.clamp(roughness, 0.08, 1.0), specular


@_section("透射与投影")
def _sheer_surface(graph, fabric, finish, shadow_guard, *, shadow_rgba=None, cuff_shadow_rgba=None):
    visible = finish["visible"]
    clear = graph.transparent()
    surface = graph.mix_shader(visible, clear, fabric, "Clear above cuff")
    if shadow_rgba is not None and cuff_shadow_rgba is not None:
        shadow_tint = graph.mix("RGBA", finish["cuff"], shadow_rgba, cuff_shadow_rgba, "Tinted shadow")
        guarded_color = graph.mix("RGBA", shadow_guard, shadow_tint, _WHITE)
        shadow_color = graph.mix("RGBA", visible, _WHITE, guarded_color)
    else:
        is_lace = finish.get("is_lace")
        cuff_sh = graph.mix("FLOAT", is_lace, 0.48, 0.84, "Lighter shadow for sheer lace") if is_lace is not None else 0.48
        shadow_tint = graph.mix("FLOAT", finish["cuff"], 0.86, cuff_sh, "Cuff contact shadow")
        guarded_color = graph.mix("FLOAT", shadow_guard, shadow_tint, 1.0, "Neutral shadow transmission")
        shadow_color = graph.mix("FLOAT", visible, 1.0, guarded_color)
    shadow_ray = graph.node("ShaderNodeLightPath").outputs["Is Shadow Ray"]
    return {_SHADER_OUTPUT: graph.mix_shader(shadow_ray, surface, graph.transparent(shadow_color), "Shadow rays")}


def _build_matte(graph, inputs):
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, finish, normal, height, toe, effective_color, wet = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00022, grazing_edge_boost=0.55, use_toe_coord=True,
    )
    roughness, specular = _toe_finish(graph, toe, inputs[ROUGHNESS], inputs[SPECULAR], finish["knit_glint"])
    fabric = _cuff_principled(graph, inputs, height, {
        "Base Color": effective_color, "IOR": 1.53, "Alpha": alpha, "Normal": normal, "Tangent": tangent,
        "Roughness": roughness, "Specular IOR Level": specular, "Specular Tint": (0.55, 0.52, 0.50, 1.0),
        "Coat Weight": 0.0, "Sheen Weight": 0.18, "Sheen Roughness": 0.56, "Sheen Tint": (0.10, 0.10, 0.12, 1.0),
    }, wet, finish, cuff_sheen=0.18)
    return _sheer_surface(graph, fabric, finish, inputs[SHADOW_GUARD])


def _build_sheer_matte(graph, inputs):
    """Soft-focus 18D matte flesh stocking built on unified Beer-Lambert optical foundation."""
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, finish, normal, height, toe, effective_color, wet = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00020,
        wrinkle_distance=0.0012, tau_scale=0.61, zone_tau_soften=0.16,
        toe_tau_mult=1.20, use_toe_coord=True,
    )
    roughness, specular = _toe_finish(graph, toe, inputs[ROUGHNESS], inputs[SPECULAR], finish["knit_glint"])
    fabric = _cuff_principled(graph, inputs, height, {
        "Base Color": effective_color, "IOR": 1.53, "Alpha": alpha, "Normal": normal, "Tangent": tangent,
        "Roughness": roughness, "Specular IOR Level": specular, "Specular Tint": inputs[SPECULAR_TINT],
        "Coat Weight": 0.0, "Sheen Weight": inputs[SHEEN_WEIGHT], "Sheen Roughness": 0.58, "Sheen Tint": inputs[SHEEN_TINT],
        "Subsurface Weight": inputs[SUBSURFACE], "Subsurface Scale": 0.0018, "Subsurface Radius": (1.0, 0.62, 0.52),
    }, wet, finish, cuff_sheen=0.22, cuff_ao=0.06, cuff_lip=0.97)
    return _sheer_surface(
        graph, fabric, finish, inputs[SHADOW_GUARD],
        shadow_rgba=(0.94, 0.89, 0.85, 1.0), cuff_shadow_rgba=(0.82, 0.76, 0.72, 1.0),
    )


def _build_velvet_white(graph, inputs):
    """60D velvet milky-white/grey stocking with warm backlit sheen, bone-tip translucency, and crisp joint creases."""
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, finish, normal, height, toe, effective_color, wet = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00030,
        wrinkle_distance=0.0016, tau_scale=0.64, toe_tau_mult=1.30,
        use_toe_coord=True, popliteal_creases=True,
    )
    roughness, specular = _toe_finish(graph, toe, inputs[ROUGHNESS], inputs[SPECULAR], finish["knit_glint"])
    wet_sss = graph.math("MULTIPLY", inputs[SUBSURFACE], _wet_attenuation(graph, wet["core"], 0.70))
    fabric = _cuff_principled(graph, inputs, height, {
        "Base Color": effective_color, "IOR": 1.53, "Alpha": alpha, "Normal": normal, "Tangent": tangent,
        "Roughness": roughness, "Specular IOR Level": specular, "Specular Tint": inputs[SPECULAR_TINT],
        "Coat Weight": 0.0, "Sheen Weight": inputs[SHEEN_WEIGHT], "Sheen Roughness": 0.44, "Sheen Tint": inputs[SHEEN_TINT],
        "Subsurface Weight": wet_sss, "Subsurface Scale": 0.0024, "Subsurface Radius": (1.0, 0.58, 0.48),
    }, wet, finish, cuff_sheen=0.45, cuff_ao=0.12, cuff_lip=0.95)
    return _sheer_surface(
        graph, fabric, finish, inputs[SHADOW_GUARD],
        shadow_rgba=(0.96, 0.94, 0.92, 1.0), cuff_shadow_rgba=(0.85, 0.82, 0.80, 1.0),
    )


@_section("珠光与微闪", "normal", "base_color", "roughness", "specular", "flake", "emission")
def _finish_pearl(graph, inputs, uv, distance, toe, effective_color, normal, finish):
    grains = graph.node("ShaderNodeTexVoronoi", "Pinpoint micro-flakes", feature="F1", voronoi_dimensions="2D")
    graph.bind(grains, {"Vector": uv, "Scale": inputs["微闪颗粒密度"], "Randomness": 1.0})
    rgb = graph.node("ShaderNodeSeparateColor", "Cell color channels", mode="RGB")
    graph.set(rgb.inputs["Color"], grains.outputs["Color"])
    cell_pick = graph.map_range(rgb.outputs["Red"], 0.78, 0.94, 0.0, 1.0, "Sparse star cells")
    dot = graph.map_range(grains.outputs["Distance"], 0.05, 0.22, 1.0, 0.0, "Pinpoint star core")
    raw_flake = graph.math("MULTIPLY", cell_pick, dot)
    fade = graph.map_range(distance, 0.30, 3.20, 1.0, 0.55, "Star distance visibility")
    flake = graph.math("MULTIPLY", raw_flake, graph.math("MULTIPLY", fade, inputs["微闪颗粒强度"]))
    flake = graph.math("MULTIPLY", flake, graph.math("SUBTRACT", 1.0, finish["cuff_hard"]))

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
    pearl = graph.math("MULTIPLY", inputs["珠光强度"], graph.madd(glint, .065, .018))
    base_color = graph.mix("RGBA", graph.math("MULTIPLY", flake, pearl), effective_color, inputs[PEARL_TINT])
    roughness = graph.mix("FLOAT", flake, inputs[ROUGHNESS], 0.16)
    specular = graph.mix("FLOAT", flake, inputs[SPECULAR], 0.92)
    roughness, specular = _toe_finish(graph, toe, roughness, specular)

    return normal, base_color, roughness, specular, flake, emission


def _build_pearl(graph, inputs):
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, finish, normal, height, toe, effective_color, wet = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00009,
    )
    normal, base_color, roughness, specular, flake, emission = _finish_pearl(graph, inputs, uv, distance, toe, effective_color, normal, finish)
    fabric = _cuff_principled(graph, inputs, height, {
        "Base Color": base_color, "IOR": 1.53, "Alpha": alpha, "Normal": normal,
        "Roughness": roughness, "Specular IOR Level": specular, "Metallic": graph.math("MULTIPLY", flake, 0.72),
        "Emission Color": inputs[PEARL_TINT], "Emission Strength": emission,
        "Coat Weight": 0.0, "Anisotropic IOR Level": inputs["丝缎各向异性"],
        "Anisotropic Rotation": inputs[HIGHLIGHT_ROTATION], "Tangent": tangent,
        "Sheen Weight": inputs[SHEEN_WEIGHT], "Sheen Roughness": inputs["珠光柔度"], "Sheen Tint": inputs[SHEEN_TINT],
    }, wet, finish)
    return _sheer_surface(graph, fabric, finish, inputs[SHADOW_GUARD])


@_section("油膜与各向异性", "roughness", "base_spec", "coat_w", "final_coat_nrm", "oil_coat_rough")
def _finish_oil(graph, inputs, uv, knee, toe, normal, wet, finish):
    math_node = graph.math
    tension = math_node("MULTIPLY", knee, inputs["紧绷增亮强度"])
    roughness = graph.madd(tension, -0.14, inputs[ROUGHNESS])
    roughness = graph.clamp(roughness, inputs[TENSION_ROUGHNESS_MIN], 0.60)
    roughness, specular = _toe_finish(graph, toe, roughness, inputs[SPECULAR], finish["knit_glint"])

    # Energy-conserving dual-lobe balance: attenuate base Specular & extreme-grazing Coat so dark/purple
    # contours stay deep & jewel-saturated while tibia & kneecap catch a razor-sharp pure white liquid ribbon!
    coat_w_raw = graph.clamp(inputs["油亮清漆强度"], 0.0, 1.0)
    base_spec = graph.mix("FLOAT", coat_w_raw, specular, math_node("MULTIPLY", specular, 0.38), "Prevent double Fresnel")
    grazing_rim = math_node("POWER", graph.clamp(math_node("SUBTRACT", 1.0, finish["ndotv"]), 0.0, 1.0), 3.0)
    coat_w = math_node("MULTIPLY", coat_w_raw, graph.mix("FLOAT", grazing_rim, 0.74, 0.16), "Keep grazing contours deep")
    base_spec = math_node("MULTIPLY", base_spec, graph.madd(grazing_rim, -.48, 1.))

    # Low-frequency micro-perturbed Coat Normal with subtle underlying knit weave breaks the
    # clearcoat ribbon into realistic sheer nylon liquid glints instead of smooth latex!
    oil_ripple = graph.noise(graph.vector("MULTIPLY", uv, (3.4, .75, 1.)), 24.0, 2.0, 0.45, "Oil film micro-undulation")
    oil_base_nrm = graph.vector("NORMALIZE", graph.mix("VECTOR", 0.48, finish["macro_normal"], normal))
    oil_coat_nrm = graph.bump(oil_ripple, 0.24, 0.00052, oil_base_nrm, "Liquid oil film normal")
    coat_active = graph.map_range(coat_w_raw, 0.02, 0.15, 0.0, 1.0)
    wet_active = math_node("GREATER_THAN", math_node("MAXIMUM", wet["core"], wet["drop_mask"]), 0.001)
    oil_or_base_nrm = graph.mix("VECTOR", coat_active, normal, oil_coat_nrm)
    final_coat_nrm = graph.mix("VECTOR", wet_active, oil_or_base_nrm, finish["coat_normal"])
    # Subtle micro-knit roughness glint preserves weave readability beneath liquid sheen even after denoising.
    oil_knit_rough = math_node("MULTIPLY", math_node("SUBTRACT", 0.5, finish["knit_glint"]), 0.075)
    oil_coat_rough = graph.clamp(
        math_node("ADD", graph.madd(oil_ripple, 0.095, inputs["油光柔度"]), oil_knit_rough),
        0.070, 1.0,
    )

    return roughness, base_spec, coat_w, final_coat_nrm, oil_coat_rough


def _build_oil(graph, inputs):
    """Dual-lobe horse-oil stocking: broad anisotropic satin under-lobe + razor-sharp uncolored
    white dielectric clearcoat film (energy-balanced so base Specular & Coat never double-stack Fresnel).
    V2.3 defaults stay zero-regression (Coat Weight=0.0, Roughness=0.29); raising 油亮清漆强度
    to 0.75-0.90 & 油光柔度 to 0.05-0.10 unlocks authentic liquid horse-oil sheen.
    """
    uv, tangent, distance, knee = _uv_inputs(graph)
    alpha, finish, normal, height, toe, effective_color, wet = _sheer_foundation(
        graph, inputs, uv, distance, knee, 0.00030, wrinkle_distance=0.00050,
        grazing_edge_boost=0.95, popliteal_creases=True,
    )

    roughness, base_spec, coat_w, final_coat_nrm, oil_coat_rough = _finish_oil(graph, inputs, uv, knee, toe, normal, wet, finish)
    oil_finish = {**finish, "coat_normal": final_coat_nrm}
    fabric = _cuff_principled(graph, inputs, height, {
        "Base Color": effective_color, "IOR": inputs[NYLON_IOR], "Alpha": alpha, "Normal": normal,
        "Roughness": roughness, "Specular IOR Level": base_spec, "Specular Tint": inputs[SPECULAR_TINT],
        "Coat Weight": coat_w, "Coat Normal": final_coat_nrm,
        "Coat Roughness": oil_coat_rough, "Coat IOR": 1.44,
        "Coat Tint": _WHITE, "Sheen Weight": inputs[SHEEN_WEIGHT], "Sheen Roughness": 0.55, "Sheen Tint": inputs[SHEEN_TINT],
        "Anisotropic IOR Level": inputs["纵向拉光强度"], "Anisotropic Rotation": inputs[HIGHLIGHT_ROTATION],
        "Tangent": tangent,
    }, wet, oil_finish)
    return _sheer_surface(graph, fabric, oil_finish, inputs[SHADOW_GUARD])


_PRESET_ARCH = {
    "BLACK_60D": "MATTE",
    "WHITE_15D": "MATTE",
    "WHITE_60D": "VELVET_WHITE",
    "MATTE_FLESH": "SHEER_MATTE",
    "FISHNET": "FISHNET",
    "PEARL_BLACK": "PEARL",
    "PEARL_FLESH": "PEARL",
    "OIL_BLACK": "OIL",
    "OIL_FLESH": "OIL",
}
_ARCHITECTURES = {
    "MATTE": ("RE_丝袜预设_哑光V24", _MATTE_INPUTS + _WET_EXTRA, _build_matte),
    "SHEER_MATTE": ("RE_丝袜预设_薄哑光V24", _SHEER_MATTE_INPUTS + _WET_EXTRA, _build_sheer_matte),
    "VELVET_WHITE": ("RE_丝袜预设_天鹅绒白V24", _VELVET_WHITE_INPUTS + _WET_EXTRA, _build_velvet_white),
    "FISHNET": ("RE_丝袜预设_渔网V24", _FISHNET_INPUTS + _WET_EXTRA, _build_fishnet),
    "PEARL": ("RE_丝袜预设_珠光V24", _PEARL_INPUTS + _WET_EXTRA, _build_pearl),
    "OIL": ("RE_丝袜预设_马油V24", _OIL_INPUTS + _WET_EXTRA, _build_oil),
}
_V23_GROUP_NAMES = {
    "MATTE": "RE_丝袜预设_哑光V23",
    "SHEER_MATTE": "RE_丝袜预设_薄哑光V23",
    "VELVET_WHITE": "RE_丝袜预设_天鹅绒白V23",
    "FISHNET": "RE_丝袜预设_渔网V23",
    "PEARL": "RE_丝袜预设_珠光V23",
    "OIL": "RE_丝袜预设_马油V23",
}
_REFINED_EFFECTS_KEY = "re_silk_refined_effects"


def uses_metric_uv(preset_id):
    return preset_id in _PRESET_ARCH


def _shader_input_sockets(tree):
    if hasattr(tree, "interface"):
        return (item for item in tree.interface.items_tree if item.item_type == "SOCKET" and item.in_out == "INPUT")
    return tree.inputs


@_section("轻量预览")
def _preview_shader(graph, inputs):
    """Raster approximation independent of full shading and bump chains."""
    op = graph.math
    h = graph.attribute("stocking_h")
    visible = op("LESS_THAN", h, inputs[CUFF_TOP])
    cuff = op("GREATER_THAN", h, op("SUBTRACT", inputs[CUFF_TOP], inputs[CUFF_LENGTH]))
    wet = op("MULTIPLY", inputs[WET_STRENGTH], inputs[WET_GLOSS])
    rough = graph.mix("FLOAT", wet, inputs[ROUGHNESS], 0.18)
    color = inputs[COLOR]
    if FISHNET_DENSITY in inputs:
        axes = graph.node("ShaderNodeSeparateXYZ")
        graph.set(axes.inputs[0], graph.node("ShaderNodeUVMap", uv_map=FISHNET_UV_MAP).outputs[0])
        count = op("ROUND", inputs[FISHNET_DENSITY])
        v = op("MULTIPLY", op("MULTIPLY", axes.outputs[1], inputs["UV纵横比校正"]), count)
        skew = op("DIVIDE", op("SUBTRACT", inputs["网格旋转角度"], 45.0), 180.0)
        u = graph.madd(skew, v, op("MULTIPLY", axes.outputs[0], count))
        a, b = (op("ABSOLUTE", _cord_coordinate(graph, op(sign, u, v))) for sign in ("ADD", "SUBTRACT"))
        alpha = op("LESS_THAN", op("MINIMUM", a, b), inputs[FISHNET_WIDTH])
    else:
        color, denier, _ = _apply_ombre(graph, inputs, h)
        edge = graph.node("ShaderNodeLayerWeight").outputs["Facing"]
        depth = op("MULTIPLY", denier, graph.madd(edge, inputs[GRAZING], 1.0))
        alpha = op("SUBTRACT", 1.0, op("EXPONENT", op("MULTIPLY", depth, -0.019)))
    alpha = op("MULTIPLY", visible, op("MAXIMUM", alpha, cuff))
    values = {"Alpha": alpha, "Base Color": color, "Roughness": rough,
              "Specular IOR Level": inputs[SPECULAR]}
    if "油亮清漆强度" in inputs:
        values["Coat Weight"] = inputs["油亮清漆强度"]
        values["Coat Roughness"] = inputs["油光柔度"]
    return graph.principled(values)


def _add_preview_output(tree, instance):
    # Leave custom routing, volume, displacement and user overrides alone.
    outputs = [n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL']
    if len(outputs) != 1 or outputs[0].target != 'ALL':
        return
    source = outputs[0]
    links = [link for socket in source.inputs for link in socket.links]
    if (len(links) != 1 or links[0].from_node != instance or links[0].is_muted
            or links[0].to_socket != source.inputs['Surface']):
        return
    preview = tree.nodes.new('ShaderNodeOutputMaterial')
    preview.target = 'EEVEE'
    preview.label = _PREVIEW
    preview.location = (source.location.x, source.location.y - 260)
    tree.links.new(instance.outputs[_PREVIEW], preview.inputs['Surface'])
    source.is_active_output = True
    preview.is_active_output = True


def _ensure_shader_group(architecture):
    name, input_specs, build = _ARCHITECTURES[architecture]
    required = {label for label, *_ in input_specs}
    for group in bpy.data.node_groups:
        if ((group.name == name or group.name.startswith(name + "."))
                and group.get("re_silk_builder_ver") == BUILDER_VERSION and group.get(_REFINED_EFFECTS_KEY)):
            if required.issubset(socket.name for socket in _shader_input_sockets(group)):
                return group

    tree = bpy.data.node_groups.new(name, "ShaderNodeTree")
    graph = _ShaderGraph(tree)
    try:
        for label, default, *limits in input_specs:
            socket_type = "NodeSocketColor" if isinstance(default, tuple) else "NodeSocketFloat"
            _group_socket(tree, label, "INPUT", socket_type, default, limits)
        if hasattr(tree, "interface") and hasattr(tree.interface, "move_to_parent"):
            # Panels follow the existing order to keep old animation paths intact.
            sockets = list(_shader_input_sockets(tree))
            sections = {OMBRE_STRENGTH: "渐变", WET_STRENGTH: "湿润与水滴",
                        TEAR_STRENGTH: "破损与抽丝", CUFF_STYLE: "袜口与花纹",
                        OPEN_TOE: "露趾与包边", TEAR_SEED: "破损分布", WET_SPLASH: "局部浸润"}
            panel = None
            for socket in sockets:
                if socket.name in sections:
                    panel = tree.interface.new_panel(sections[socket.name], default_closed=True)
                    position = 0
                if panel is not None:
                    tree.interface.move_to_parent(socket, panel, position)
                    position += 1
        _group_socket(tree, _SHADER_OUTPUT, "OUTPUT", "NodeSocketShader")
        if architecture == "FISHNET":
            _group_socket(tree, _EEVEE_FISHNET_OUTPUT, "OUTPUT", "NodeSocketShader")
        _group_socket(tree, _PREVIEW, "OUTPUT", "NodeSocketShader")
        inputs = graph.node("NodeGroupInput").outputs
        shaders = build(graph, inputs)
        shaders[_PREVIEW] = _preview_shader(graph, inputs)
        graph.bind(graph.node("NodeGroupOutput"), shaders)
        shader_layout.layout(tree)
        tree["re_silk_builder_ver"] = BUILDER_VERSION
        tree[_REFINED_EFFECTS_KEY] = True
    except Exception:
        bpy.data.node_groups.remove(tree)
        for group in graph.created:
            bpy.data.node_groups.remove(group)
        raise
    return tree


def _purge_orphan_shader_groups():
    """Drop generated shader groups that no material or group still uses.

    Blender keeps old node groups after a material is upgraded.  They are
    harmless visually, but every orphan still participates in dependency and
    shader compilation bookkeeping.  Only groups carrying our generated
    markers are eligible, and a live user always protects a group.
    """
    removed = 0
    for group in list(bpy.data.node_groups):
        if group.library or group.users:
            continue
        generated = bool(group.get("re_silk_builder_ver") or group.get("re_silk_mask"))
        legacy_name = group.name.startswith(SHADER_GROUP_PREFIX) or group.name.startswith("RE · ")
        if not (generated or legacy_name):
            continue
        try:
            bpy.data.node_groups.remove(group)
            removed += 1
        except RuntimeError:
            pass
    return removed


def _preset_overrides(preset_id, engine_key, overrides=_PRESET_OVERRIDES, eevee_knit=_EEVEE_KNIT):
    values = dict(overrides.get(preset_id, {}))
    if engine_key == "EEVEE" and preset_id in eevee_knit:
        values.update({KNIT: eevee_knit[preset_id], SHADOW_GUARD: 1.0})
    return values


def get_factory_defaults(preset_id, engine_key):
    architecture = _PRESET_ARCH.get(preset_id)
    if architecture is None:
        return {}
    _, input_specs, _ = _ARCHITECTURES[architecture]
    values = {name: default for name, default, *_ in input_specs}
    values.update(_preset_overrides(preset_id, engine_key))
    return values


def _build_material(name, preset_id, engine_key, architecture):
    shader_group = _ensure_shader_group(architecture)
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
        mat.node_tree.nodes.clear()
        graph = _ShaderGraph(mat.node_tree)
        instance = graph.node("ShaderNodeGroup", node_tree=shader_group)
        instance.width = 290
        graph.bind(instance, get_factory_defaults(preset_id, engine_key))
        mat.diffuse_color = instance.inputs[COLOR].default_value

        output_name = _EEVEE_FISHNET_OUTPUT if preset_id == "FISHNET" and engine_key == "EEVEE" else _SHADER_OUTPUT
        output = graph.node("ShaderNodeOutputMaterial")
        output.location.x = 390
        graph.set(output.inputs["Surface"], instance.outputs[output_name])
        _add_preview_output(mat.node_tree, instance)
    except Exception:
        bpy.data.materials.remove(mat)
        raise
    return mat


def _same_default(value, default, *, rgba_abs_tol=1e-7):
    if isinstance(default, (int, float)):
        return math.isclose(value, default, rel_tol=1e-6, abs_tol=1e-7)
    return all(
        math.isclose(channel, expected, rel_tol=1e-6, abs_tol=rgba_abs_tol)
        for channel, expected in zip(value, default)
    )


def _upgrade_material_shader(mat, preset_id, engine_key, architecture):
    tree = mat.node_tree
    if tree is None:
        return False
    upgraded = False
    new_defaults = get_factory_defaults(preset_id, engine_key)
    group_name = _ARCHITECTURES[architecture][0]
    for node in tree.nodes:
        if node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
            continue
        previous = node.node_tree
        previous_name = previous.name.split(".", 1)[0]
        version = previous.get("re_silk_builder_ver")
        legacy = previous_name == SHADER_GROUP_PREFIX + "V2" and preset_id in {"BLACK_60D", "WHITE_15D"}
        # Preserve V24 edits when adding the seed socket and reorganizing shader groups.
        earlier_group = (
            previous_name == group_name and (version in {"2.9.3", "2.10.0", "2.11.0", "2.12.0", "2.14.1", "2.15.0"} or (
                version == BUILDER_VERSION and (not previous.get(_REFINED_EFFECTS_KEY)
                                                or any(name not in node.inputs for name in new_defaults))))
        )
        if earlier_group:
            old_defaults = {}
        elif legacy:
            overrides = _LEGACY_WHITE_OVERRIDES if preset_id == "WHITE_15D" else _LEGACY_MATTE_OVERRIDES
            old_overrides = overrides[engine_key]
        elif (previous_name in (_V23_GROUP_NAMES[architecture], group_name,
                                _ARCHITECTURES["MATTE"][0] if preset_id == "MATTE_FLESH" else "")
                and version in _V23_MIGRATION_DEFAULTS):
            old_overrides = _preset_overrides(preset_id, engine_key, *_V23_MIGRATION_DEFAULTS[version])
        else:
            continue

        if not earlier_group:
            old_defaults = {socket.name: socket.default_value for socket in _shader_input_sockets(previous)
                            if hasattr(socket, "default_value")}
            old_defaults.update(old_overrides)

        # Refresh factory values and retain edits such as a custom cuff height.
        # Blender 5.2 can slightly convert legacy colors when appending a material.
        color_abs_tol = 0.004 if legacy else 1e-7
        values = new_defaults.copy()
        for socket in node.inputs:
            name = socket.name
            if name not in new_defaults:
                continue
            value = tuple(socket.default_value) if socket.type == "RGBA" else socket.default_value
            if name in old_defaults and _same_default(
                value, old_defaults[name], rgba_abs_tol=color_abs_tol if name == COLOR else 1e-7,
            ):
                value = new_defaults[name]
            values[name] = min(value, 1.0) if name == OPEN_TOE_STYLE else value
        if (preset_id == "FISHNET" and not earlier_group and version != "2.5.0"
                and FISHNET_DENSITY in node.inputs and FISHNET_WIDTH in node.inputs):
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
        update_diffuse = COLOR in old_defaults and _same_default(
            mat.diffuse_color, old_defaults[COLOR], rgba_abs_tol=color_abs_tol,
        )
        if legacy and _same_default(mat.diffuse_color, (0.8, 0.8, 0.8, 1.0), rgba_abs_tol=color_abs_tol):
            update_diffuse = True

        # Saved groups can have different socket identifiers across Blender versions.
        incoming = [link for link in tree.links if link.to_node == node]
        outgoing = [link for link in tree.links if link.from_node == node]
        output_names = (_SHADER_OUTPUT, _EEVEE_FISHNET_OUTPUT) if architecture == "FISHNET" else (_SHADER_OUTPUT,)
        output_names += (_PREVIEW,)
        if (any(link.to_socket.name not in new_defaults for link in incoming)
                or any(link.from_socket.name not in output_names for link in outgoing)):
            continue
        new_group = _ensure_shader_group(architecture)
        sources = [(link.from_socket, link.to_socket.name, getattr(link, "is_muted", False)) for link in incoming]
        targets = [(link.from_socket.name, link.to_socket, getattr(link, "is_muted", False)) for link in outgoing]
        for link in (*incoming, *outgoing):
            tree.links.remove(link)
        node.node_tree = new_group
        node.width = max(node.width, 250)
        _ShaderGraph(tree).bind(node, values)
        restored = [(source, node.inputs[name], muted) for source, name, muted in sources]
        restored.extend((node.outputs[name], target, muted) for name, target, muted in targets)
        for source, target, muted in restored:
            link = tree.links.new(source, target)
            if muted and not link.is_property_readonly("is_muted"):
                link.is_muted = True
        _add_preview_output(tree, node)
        if update_diffuse:
            mat.diffuse_color = values[COLOR]
        upgraded = True
    if upgraded:
        mat[_MATERIAL_SCHEMA_KEY] = BUILDER_VERSION
    elif tree.nodes and any(node.bl_idname == "ShaderNodeOutputMaterial" for node in tree.nodes):
        # A current material loaded from a file may predate the material-level
        # marker.  Mark it after validating that its active group is already
        # current, so subsequent load/timer callbacks are constant-time.
        current = any(
            node.bl_idname == "ShaderNodeGroup" and node.node_tree is not None
            and node.node_tree.get("re_silk_builder_ver") == BUILDER_VERSION
            and node.node_tree.get(_REFINED_EFFECTS_KEY)
            for node in tree.nodes
        )
        if current:
            mat[_MATERIAL_SCHEMA_KEY] = BUILDER_VERSION
    return upgraded


def upgrade_material_shader(mat):
    """Upgrade a recognized local material in place, including numbered copies."""
    if mat is not None and mat.library is None:
        preset_id, engine_key = identify_material(mat)
        architecture = _PRESET_ARCH.get(preset_id)
        if architecture is not None:
            if mat.get(_MATERIAL_SCHEMA_KEY) == BUILDER_VERSION:
                return False
            upgraded = _upgrade_material_shader(mat, preset_id, engine_key, architecture)
            return upgraded
    return False


def ensure_material(preset_id, engine_key, *, current=None):
    name = PRESET_MATERIALS[preset_id, engine_key]
    if current is not None and current.library is None and identify_material(current) == (preset_id, engine_key):
        mat = current
    else:
        mat = bpy.data.materials.get(name)
    architecture = _PRESET_ARCH.get(preset_id)
    if mat is None:
        if architecture is not None:
            mat = _build_material(name, preset_id, engine_key, architecture)
        else:
            _check_preset_file()
            with bpy.data.libraries.load(str(PRESET_BLEND_PATH), link=False) as (data_from, data_to):
                data_to.materials = [name] if name in data_from.materials else []
            mat = next(iter(data_to.materials), None)
        if mat is None:
            raise RuntimeError(f"未能加载材质: {name}")
    elif architecture is not None and mat.library is None:
        if mat.get(_MATERIAL_SCHEMA_KEY) != BUILDER_VERSION:
            _upgrade_material_shader(mat, preset_id, engine_key, architecture)
    configure_material_engine_flags(mat, preset_id, engine_key)
    mat.use_fake_user = True
    mat["re_silk_preset"] = preset_id
    mat["re_silk_engine"] = engine_key
    if architecture is not None:
        mat[_MATERIAL_SCHEMA_KEY] = BUILDER_VERSION
    return mat
