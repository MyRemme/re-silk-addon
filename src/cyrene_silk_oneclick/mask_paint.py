"""Shared vertex-color painting tools for wetness and tear masks."""

from array import array
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TypedDict

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty
from bpy.types import Attribute, Context, Mesh, Object, Operator

from .materials import SHADER_GROUP_PREFIX


WET_MASK_ATTR = "RE_Wet_Mask"
TEAR_MASK_ATTR = "RE_Tear_Mask"


class _MaskChannel(TypedDict):
    attr_name: str
    label: str
    trigger_socket: str
    auto_strength: float
    weight_socket: str | None
    default_radius: int
    default_strength: float


MASK_CHANNELS: dict[str, _MaskChannel] = {
    "WET": {
        "attr_name": WET_MASK_ATTR,
        "label": "水渍遮罩",
        "trigger_socket": "水渍总强度",
        "auto_strength": 0.85,
        "weight_socket": "手绘水渍权重",
        "default_radius": 48,
        "default_strength": 0.65,
    },
    "TEAR": {
        "attr_name": TEAR_MASK_ATTR,
        "label": "破损遮罩",
        "trigger_socket": "破损总强度",
        "auto_strength": 0.90,
        "weight_socket": None,
        "default_radius": 28,
        "default_strength": 0.85,
    },
}

_CHANNEL_ITEMS = (("WET", "水渍", ""), ("TEAR", "破洞", ""))
_MASK_ATTR_NAMES = frozenset(channel["attr_name"] for channel in MASK_CHANNELS.values())


@dataclass
class _PaintSession:
    prev_color_attr_name: str | None
    prev_color_attr_index: int
    prev_mode: str
    erase: bool


_PAINT_SESSIONS: dict[str, _PaintSession] = {}


def _find_mask_attribute(mesh: Mesh, attr_name: str) -> Attribute | None:
    attribute = mesh.color_attributes.get(attr_name)
    if attribute is None:
        attribute = mesh.attributes.get(attr_name)
    return attribute


def _reset_colors(attribute: Attribute) -> None:
    count = len(attribute.data)
    if count:
        attribute.data.foreach_set("color", array("f", (0.0, 0.0, 0.0, 1.0)) * count)


def ensure_mask_attribute(mesh: Mesh, attr_name: str) -> Attribute:
    """Return the named attribute, or create a black per-vertex color layer."""
    attribute = _find_mask_attribute(mesh, attr_name)
    if attribute is None:
        attribute = mesh.color_attributes.new(name=attr_name, type="BYTE_COLOR", domain="POINT")
        _reset_colors(attribute)
    return attribute


def _try_set_rna(owner: object, field: str, value: object) -> bool:
    try:
        if hasattr(owner, field):
            setattr(owner, field, value)
            return True
    except (AttributeError, TypeError, RuntimeError):
        pass
    return False


def set_active_color_attribute(mesh: Mesh, attr_name: str) -> bool:
    """Select the attribute for editing and keep any existing render color layer."""
    colors = mesh.color_attributes
    index = colors.find(attr_name)
    if index < 0:
        return False

    activated = _try_set_rna(colors, "active_color_index", index)
    if getattr(getattr(colors, "active_color", None), "name", None) != attr_name:
        activated = _try_set_rna(colors, "active_color", colors[index]) or activated
    if activated and getattr(colors, "render_color_index", 0) < 0:
        _try_set_rna(colors, "render_color_index", index)
    return activated


def _active_color_name(mesh: Mesh) -> str | None:
    colors = mesh.color_attributes
    attribute = getattr(colors, "active_color", None)
    if attribute is not None:
        return attribute.name
    index = getattr(colors, "active_color_index", -1)
    return colors[index].name if 0 <= index < len(colors) else None


def is_painting_mask(context: Context, channel: str | None = None, erase: bool | None = None) -> bool:
    """Return whether the active object is vertex painting the requested mask."""
    obj = context.active_object
    if obj is None or obj.type != "MESH" or obj.mode != "VERTEX_PAINT":
        return False

    name = _active_color_name(obj.data)
    if channel is None:
        if name not in _MASK_ATTR_NAMES:
            return False
    else:
        config = MASK_CHANNELS.get(channel)
        if config is None or name != config["attr_name"]:
            return False

    session = _PAINT_SESSIONS.get(obj.name)
    return erase is None or (session is not None and session.erase == erase)


def has_mask_attribute(obj: Object | None, channel: str) -> bool:
    config = MASK_CHANNELS.get(channel)
    return (
        obj is not None and obj.type == "MESH" and config is not None
        and _find_mask_attribute(obj.data, config["attr_name"]) is not None
    )


def _configure_vertex_paint_brush(context: Context, erase: bool, radius: int, strength: float) -> None:
    tool_settings = getattr(context, "tool_settings", None)
    paint = getattr(tool_settings, "vertex_paint", None)
    brush = getattr(paint, "brush", None)
    unified = getattr(paint, "unified_paint_settings", None)
    if unified is None:
        unified = getattr(tool_settings, "unified_paint_settings", None)

    color = (0.0, 0.0, 0.0) if erase else (1.0, 1.0, 1.0)
    # Blender 5.0 changed the size property from radius to diameter.
    version = getattr(getattr(bpy, "app", None), "version", (3, 6, 0))
    size = 2 * radius if version >= (5, 0, 0) else radius
    for field, value in (("color", color), ("size", size), ("strength", strength)):
        brush_set = _try_set_rna(brush, field, value)
        if _try_set_rna(unified, field, value) and not brush_set:
            flag = f"use_unified_{field}"
            if not _try_set_rna(brush, flag, True):
                _try_set_rna(unified, flag, True)

    _try_set_rna(brush, "blend", "MIX")
    if not _try_set_rna(brush, "curve_distance_falloff_preset", "SMOOTH"):
        _try_set_rna(brush, "curve_preset", "SMOOTH")


def _enable_mask_shader(obj: Object, config: _MaskChannel) -> None:
    tree = getattr(obj.active_material, "node_tree", None)
    if tree is None:
        return
    for node in tree.nodes:
        if (
            node.bl_idname == "ShaderNodeGroup" and node.node_tree is not None
            and node.node_tree.name.startswith(SHADER_GROUP_PREFIX)
        ):
            trigger = node.inputs.get(config["trigger_socket"])
            if trigger is not None and trigger.default_value <= 1e-4:
                _try_set_rna(trigger, "default_value", config["auto_strength"])
            weight_name = config["weight_socket"]
            if weight_name is not None:
                weight = node.inputs.get(weight_name)
                if weight is not None and weight.default_value <= 1e-4:
                    _try_set_rna(weight, "default_value", 1.0)
            return


def _set_mode(obj: Object, mode: str) -> None:
    if obj.mode != mode and "FINISHED" not in bpy.ops.object.mode_set(mode=mode):
        raise RuntimeError(f"无法切换到 {mode} 模式")


def _restore_active_color(mesh: Mesh, session: _PaintSession) -> None:
    name = session.prev_color_attr_name
    if name is not None and set_active_color_attribute(mesh, name):
        return
    colors = mesh.color_attributes
    index = session.prev_color_attr_index
    if 0 <= index < len(colors):
        set_active_color_attribute(mesh, colors[index].name)


@contextmanager
def _editable_mask(obj: Object, config: _MaskChannel) -> Iterator[Attribute]:
    mesh = obj.data
    original_mode = obj.mode
    _set_mode(obj, "OBJECT")
    try:
        attribute = mesh.color_attributes.get(config["attr_name"])
        if attribute is None:
            raise ValueError(f"未找到可编辑的{config['label']}")
        yield attribute
        mesh.update()
    finally:
        _set_mode(obj, original_mode)


def _smooth_colors(mesh: Mesh, attribute: Attribute, iterations: int) -> None:
    if attribute.domain != "POINT":
        raise ValueError("平滑遮罩需要顶点域颜色属性")
    count = len(attribute.data)
    if not count:
        return

    adjacency: list[tuple[int, ...]] = [()] * count
    bm = bmesh.new(use_operators=False)
    try:
        bm.from_mesh(mesh)
        bm.verts.index_update()
        for vertex in bm.verts:
            adjacency[vertex.index] = tuple(edge.other_vert(vertex).index for edge in vertex.link_edges)
    finally:
        bm.free()

    colors = array("f", [0.0]) * (4 * count)
    attribute.data.foreach_get("color", colors)
    values = [
        (colors[offset] + colors[offset + 1] + colors[offset + 2]) / 3.0
        for offset in range(0, len(colors), 4)
    ]
    for _ in range(iterations):
        values = [
            0.5 * value + 0.5 * sum(values[index] for index in neighbors) / len(neighbors)
            if neighbors else value
            for value, neighbors in zip(values, adjacency)
        ]

    for index, value in enumerate(values):
        offset = 4 * index
        gray = min(1.0, max(0.0, value))
        colors[offset] = colors[offset + 1] = colors[offset + 2] = gray
        colors[offset + 3] = 1.0
    attribute.data.foreach_set("color", colors)


class CYRENE_SILK_OT_paint_mask(Operator):
    bl_idname = "cyrene_silk.paint_mask"
    bl_label = "手绘遮罩"
    bl_options = {"REGISTER", "UNDO"}

    channel: EnumProperty(items=_CHANNEL_ITEMS, default="WET")
    erase: BoolProperty(name="擦除模式", default=False)

    @classmethod
    def poll(cls, context: Context) -> bool:
        obj = context.active_object
        return obj is not None and obj.type == "MESH"

    def execute(self, context: Context) -> set[str]:
        obj = context.active_object
        mesh = obj.data
        config = MASK_CHANNELS[self.channel]
        continuing_session = _PAINT_SESSIONS.get(obj.name) if is_painting_mask(context) else None
        session = continuing_session
        if continuing_session is None:
            session = _PaintSession(
                prev_color_attr_name=_active_color_name(mesh),
                prev_color_attr_index=getattr(mesh.color_attributes, "active_color_index", -1),
                prev_mode=obj.mode,
                erase=self.erase,
            )

        shading = None
        try:
            if obj.mode == "EDIT":
                _set_mode(obj, "OBJECT")
            attribute = ensure_mask_attribute(mesh, config["attr_name"])
            if not set_active_color_attribute(mesh, attribute.name):
                raise ValueError(f"{config['label']}需要可编辑的颜色属性")
            _enable_mask_shader(obj, config)

            space = getattr(context, "space_data", None)
            if getattr(space, "type", None) == "VIEW_3D" and space.shading.type == "SOLID":
                if _try_set_rna(space.shading, "type", "MATERIAL"):
                    shading = space.shading
            _set_mode(obj, "VERTEX_PAINT")
        except (RuntimeError, TypeError, ValueError) as exc:
            if shading is not None:
                _try_set_rna(shading, "type", "SOLID")
            if continuing_session is None:
                _restore_active_color(mesh, session)
                try:
                    _set_mode(obj, session.prev_mode)
                except RuntimeError as restore_error:
                    self.report({"WARNING"}, str(restore_error))
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        _configure_vertex_paint_brush(context, self.erase, config["default_radius"], config["default_strength"])
        session.erase = self.erase
        _PAINT_SESSIONS[obj.name] = session
        action = "擦除" if self.erase else "绘制"
        self.report({"INFO"}, f"已进入{action}{config['label']}模式")
        return {"FINISHED"}


class CYRENE_SILK_OT_finish_paint_mask(Operator):
    bl_idname = "cyrene_silk.finish_paint_mask"
    bl_label = "完成遮罩绘制"

    @classmethod
    def poll(cls, context: Context) -> bool:
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and context.mode == "PAINT_VERTEX"

    def execute(self, context: Context) -> set[str]:
        obj = context.active_object
        try:
            _set_mode(obj, "OBJECT")
        except RuntimeError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        session = _PAINT_SESSIONS.pop(obj.name, None)
        if session is not None:
            _restore_active_color(obj.data, session)
        return {"FINISHED"}


class CYRENE_SILK_OT_smooth_mask(Operator):
    bl_idname = "cyrene_silk.smooth_mask"
    bl_label = "平滑遮罩"
    bl_options = {"REGISTER", "UNDO"}

    channel: EnumProperty(items=_CHANNEL_ITEMS, default="WET")
    iterations: IntProperty(name="平滑次数", default=2, min=1, max=10)

    @classmethod
    def poll(cls, context: Context) -> bool:
        # Blender only supplies operator properties to execute, so poll checks both channels.
        return any(has_mask_attribute(context.active_object, channel) for channel in MASK_CHANNELS)

    def execute(self, context: Context) -> set[str]:
        obj = context.active_object
        try:
            with _editable_mask(obj, MASK_CHANNELS[self.channel]) as attribute:
                _smooth_colors(obj.data, attribute, self.iterations)
        except (RuntimeError, TypeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class CYRENE_SILK_OT_clear_mask(Operator):
    bl_idname = "cyrene_silk.clear_mask"
    bl_label = "清空遮罩"
    bl_options = {"REGISTER", "UNDO"}

    channel: EnumProperty(items=_CHANNEL_ITEMS, default="WET")

    @classmethod
    def poll(cls, context: Context) -> bool:
        return any(has_mask_attribute(context.active_object, channel) for channel in MASK_CHANNELS)

    def execute(self, context: Context) -> set[str]:
        try:
            with _editable_mask(context.active_object, MASK_CHANNELS[self.channel]) as attribute:
                _reset_colors(attribute)
                from .toe_web import clear_brush
                clear_brush(context.active_object, attribute.name)
        except (RuntimeError, TypeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


CLASSES = (
    CYRENE_SILK_OT_paint_mask,
    CYRENE_SILK_OT_finish_paint_mask,
    CYRENE_SILK_OT_smooth_mask,
    CYRENE_SILK_OT_clear_mask,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    _PAINT_SESSIONS.clear()
