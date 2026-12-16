# SPDX-License-Identifier: GPL-3.0-or-later
"""The LoopTools menu and sidebar panel, for the loop tools built into Blender 5.3."""

from typing import NamedTuple

import bmesh
import bpy
from bpy.props import (
    BoolProperty,
    BoolVectorProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
)

# ---------------------------------------------------------------------------
# Property definitions. Names and defaults follow Blender's own operators.
# ---------------------------------------------------------------------------


def _factor():
    return FloatProperty(
        name="Factor", description="Strength of the effect",
        default=1.0, min=0.0, max=1.0, subtype='FACTOR',
    )


def _lock():
    return BoolVectorProperty(
        name="Lock", description="Don't move vertices along this axis",
        size=3, default=(False, False, False), subtype='XYZ',
    )


def _even():
    return BoolProperty(
        name="Space Evenly", description="Put the vertices at equal distances", default=True,
    )


def _interpolation():
    return EnumProperty(
        name="Interpolation",
        items=(
            ('CUBIC', "Cubic", "Natural cubic spline, smooth results"),
            ('LINEAR', "Linear", "Simple and fast linear algorithm"),
        ),
        default='CUBIC',
    )


def _iterations():
    return IntProperty(
        name="Iterations", description="Number of times the loop is relaxed",
        default=1, min=1, soft_max=25,
    )


def _parallel():
    return BoolProperty(
        name="Parallel",
        description="Also change the loops parallel to the selected ones, across connected quads",
        default=False,
    )


# ---------------------------------------------------------------------------
# Parallel loops for Relax and Space
# ---------------------------------------------------------------------------


def parallel_edges(bm):
    """Return the unselected edges reached from the selected ones by crossing quads."""
    stack = [edge for edge in bm.edges if edge.select and not edge.hide]
    selected = set(stack)
    seen = set(stack)
    while stack:
        for loop in stack.pop().link_loops:
            if loop.face.hide or len(loop.face.verts) != 4:
                continue
            opposite = loop.link_loop_next.link_loop_next.edge
            if opposite not in seen:
                seen.add(opposite)
                stack.append(opposite)
    return seen - selected


def _selected_indices(elements):
    return [element.index for element in elements if element.select]


def run_on_parallel_loops(context, run):
    """Call run() with the parallel loops selected too, then restore the selection."""
    tool_settings = context.tool_settings
    select_mode = tuple(tool_settings.mesh_select_mode)
    saved = []
    for obj in context.objects_in_mode_unique_data:
        bm = bmesh.from_edit_mesh(obj.data)
        for elements in (bm.verts, bm.edges, bm.faces):
            elements.index_update()
        saved.append((
            obj.data,
            _selected_indices(bm.verts),
            _selected_indices(bm.edges),
            _selected_indices(bm.faces),
            [edge.index for edge in parallel_edges(bm)],
        ))

    # In vertex mode, the edges between neighboring loops would get selected too.
    tool_settings.mesh_select_mode = (False, True, False)
    try:
        for mesh, _verts, edges, _faces, parallel in saved:
            bm = bmesh.from_edit_mesh(mesh)
            bm.edges.ensure_lookup_table()
            for index in edges + parallel:
                bm.edges[index].select_set(True)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
        return run()
    finally:
        tool_settings.mesh_select_mode = select_mode
        for mesh, verts, edges, faces, _parallel_edges in saved:
            bm = bmesh.from_edit_mesh(mesh)
            # Deselecting the vertices alone would leave edges and faces selected.
            for elements in (bm.faces, bm.edges, bm.verts):
                elements.ensure_lookup_table()
                for element in elements:
                    element.select_set(False)
            for elements, indices in ((bm.verts, verts), (bm.edges, edges), (bm.faces, faces)):
                for index in indices:
                    elements[index].select_set(True)
            bm.select_flush_mode()
            bmesh.update_edit_mesh(mesh, loop_triangles=True, destructive=False)


class _ParallelLoopOperator:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH'

    def execute(self, context):
        try:
            if self.parallel:
                return run_on_parallel_loops(context, self.run)
            return self.run()
        except RuntimeError as error:  # Blender's tool reported an error.
            self.report({'WARNING'}, str(error).strip())
            return {'CANCELLED'}


class MESH_OT_classic_loop_relax(_ParallelLoopOperator, bpy.types.Operator):
    """Smooth the selected loops"""
    bl_idname = "mesh.classic_loop_relax"
    bl_label = "Relax"

    interpolation: _interpolation()
    iterations: _iterations()
    even_spacing: _even()
    parallel: _parallel()

    def run(self):
        return bpy.ops.mesh.relax_edge_loops(
            interpolation=self.interpolation,
            iterations=self.iterations,
            even_spacing=self.even_spacing,
        )


class MESH_OT_classic_loop_space(_ParallelLoopOperator, bpy.types.Operator):
    """Put the vertices of the selected loops at equal distances"""
    bl_idname = "mesh.classic_loop_space"
    bl_label = "Space"

    interpolation: _interpolation()
    factor: _factor()
    lock: _lock()
    parallel: _parallel()

    def run(self):
        return bpy.ops.mesh.space_edge_loops_evenly(
            interpolation=self.interpolation, factor=self.factor, lock=self.lock,
        )


# ---------------------------------------------------------------------------
# Settings shared by the menu and the panel. They reset when Blender restarts.
# ---------------------------------------------------------------------------


class ClassicLoopSettings(bpy.types.PropertyGroup):
    # Bridge and Loft
    bridge_number_cuts: IntProperty(
        name="Cuts", description="Number of cuts across the new faces",
        default=0, min=0, soft_max=64,
    )
    bridge_interpolation: EnumProperty(
        name="Interpolation",
        items=(
            ('LINEAR', "Linear", "Straight"),
            ('PATH', "Blend Path", "Curve along the path between the loops"),
            ('SURFACE', "Blend Surface", "Continue the surrounding surface"),
        ),
        default='PATH',
    )
    bridge_smoothness: FloatProperty(
        name="Smoothness", description="Smoothness of the curve between the loops",
        default=1.0, min=0.0, soft_max=2.0,
    )
    bridge_twist_offset: IntProperty(
        name="Twist", description="Shift how the vertices of the loops are paired", default=0,
    )
    loft_loop: BoolProperty(
        name="Loop", description="Also connect the last loop to the first", default=False,
    )

    circle_fit_method: EnumProperty(
        name="Fit",
        items=(
            ('LEAST_SQUARE', "Best Fit", "Best-fitting circle"),
            ('CONTRACT', "Interior Fit", "Only move vertices toward the center"),
        ),
        default='LEAST_SQUARE',
    )
    circle_flatten: FloatProperty(
        name="Flatten", description="Flatten the circle instead of projecting it on the mesh",
        default=1.0, min=0.0, max=1.0, subtype='FACTOR',
    )
    circle_use_custom_radius: BoolProperty(
        name="Custom Radius", description="Set the radius yourself", default=False,
    )
    circle_custom_radius: FloatProperty(
        name="Radius", description="Radius of the circle",
        default=1.0, min=0.0, soft_max=1000.0, subtype='DISTANCE',
    )
    circle_angle: FloatProperty(
        name="Rotation", description="Rotate the circle", default=0.0, subtype='ANGLE',
    )
    circle_regular: _even()
    circle_factor: _factor()
    circle_lock: _lock()

    curve_interpolation: _interpolation()
    curve_clamp_elevation: EnumProperty(
        name="Clamp",
        items=(
            ('NONE', "None", "No limit on how vertices move"),
            ('RAISE', "Only Raise", "Only move vertices outward"),
            ('LOWER', "Only Lower", "Only move vertices inward"),
        ),
        default='NONE',
    )
    curve_extend_loop: BoolProperty(
        name="Extend Loop", description="Continue past the ends of the selection", default=False,
    )
    curve_regular: _even()
    curve_factor: _factor()
    curve_lock: _lock()

    flatten_method: EnumProperty(
        name="Plane",
        items=(
            ('BEST_FIT', "Best Fit", "Best-fitting plane"),
            ('NORMAL', "Normal", "Plane from the average of the face normals"),
            ('VIEW', "View", "Plane facing the view"),
        ),
        default='BEST_FIT',
    )
    flatten_factor: _factor()
    flatten_lock: _lock()

    gstretch_method: EnumProperty(
        name="Method",
        items=(
            ('SPREAD', "Spread", "Along the whole stroke, keeping relative distances"),
            ('SPREAD_EVENLY', "Spread Evenly", "Along the whole stroke, at equal distances"),
            ('PROJECT', "Project", "Project the vertices onto the stroke"),
        ),
        default='SPREAD',
    )
    gstretch_delete_strokes: BoolProperty(
        name="Delete Strokes", description="Remove the annotation strokes after use", default=False,
    )
    gstretch_factor: _factor()
    gstretch_lock: _lock()

    relax_interpolation: _interpolation()
    relax_iterations: _iterations()
    relax_even_spacing: _even()
    relax_parallel: _parallel()

    space_interpolation: _interpolation()
    space_factor: _factor()
    space_lock: _lock()
    space_parallel: _parallel()


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


class Tool(NamedTuple):
    key: str
    label: str
    operator: str
    prefix: str  # Setting "<prefix>_<name>" goes to the operator property "<name>".
    properties: tuple


_BRIDGE = ("number_cuts", "interpolation", "smoothness", "twist_offset")

TOOLS = (
    Tool("bridge", "Bridge", "mesh.bridge_edge_loops", "bridge", _BRIDGE),
    Tool("circle", "Circle", "mesh.circularize", "circle", (
        "fit_method", "flatten", "use_custom_radius", "custom_radius", "angle", "regular",
        "factor", "lock")),
    Tool("curve", "Curve", "mesh.curve_edge_loops_between_selected", "curve", (
        "interpolation", "clamp_elevation", "extend_loop", "regular", "factor", "lock")),
    Tool("flatten", "Flatten", "mesh.flatten", "flatten", ("method", "factor", "lock")),
    Tool("gstretch", "Gstretch", "mesh.fit_edge_loops_to_annotation", "gstretch", (
        "method", "delete_strokes", "factor", "lock")),
    Tool("loft", "Loft", "mesh.bridge_edge_loops", "bridge", _BRIDGE),
    Tool("relax", "Relax", MESH_OT_classic_loop_relax.bl_idname, "relax", (
        "interpolation", "iterations", "even_spacing", "parallel")),
    Tool("space", "Space", MESH_OT_classic_loop_space.bl_idname, "space", (
        "interpolation", "factor", "lock", "parallel")),
)


def draw_button(layout, tool, settings):
    # Run at once with the main viewport region, also from the sidebar:
    # Flatten's View plane needs it.
    layout.operator_context = 'EXEC_REGION_WIN'
    button = layout.operator(tool.operator, text=tool.label)
    for name in tool.properties:
        setattr(button, name, getattr(settings, f"{tool.prefix}_{name}"))
    if tool.key == "bridge":
        button.type = 'PAIRS'
    elif tool.key == "loft":
        button.type = 'CLOSED' if settings.loft_loop else 'SINGLE'


def draw_settings(layout, tool, settings):
    column = layout.column()
    if tool.key == "loft":
        column.prop(settings, "loft_loop")
    for name in tool.properties:
        setting = f"{tool.prefix}_{name}"
        if name == "lock":
            row = column.row(align=True)
            for axis, text in enumerate("XYZ"):
                icon = 'LOCKED' if getattr(settings, setting)[axis] else 'UNLOCKED'
                row.prop(settings, setting, index=axis, text=text, icon=icon, toggle=True)
            continue
        row = column.row()
        if name == "custom_radius":
            row.active = settings.circle_use_custom_radius
        elif tool.prefix == "bridge" and name in {"interpolation", "smoothness"}:
            row.active = settings.bridge_number_cuts > 0
        row.prop(settings, setting)


class VIEW3D_MT_classic_loop_tools(bpy.types.Menu):
    bl_label = "Classic Loop Tools"

    def draw(self, context):
        for tool in TOOLS:
            draw_button(self.layout, tool, context.window_manager.classic_loop_tools)


class VIEW3D_PT_classic_loop_tools(bpy.types.Panel):
    bl_label = "Classic Loop Tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Edit"
    bl_context = "mesh_edit"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        settings = context.window_manager.classic_loop_tools
        for tool in TOOLS:
            header, body = self.layout.panel(f"classic_loop_tools_{tool.key}", default_closed=True)
            draw_button(header, tool, settings)
            if body is not None:
                draw_settings(body, tool, settings)


def draw_context_menu(self, _context):
    self.layout.menu(VIEW3D_MT_classic_loop_tools.__name__)
    self.layout.separator()


def move_to_top():
    """Put our entry above those of other add-ons, such as the original LoopTools."""
    menu = bpy.types.VIEW3D_MT_edit_mesh_context_menu
    menu.remove(draw_context_menu)
    menu.prepend(draw_context_menu)


classes = (
    MESH_OT_classic_loop_relax,
    MESH_OT_classic_loop_space,
    ClassicLoopSettings,
    VIEW3D_MT_classic_loop_tools,
    VIEW3D_PT_classic_loop_tools,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.classic_loop_tools = PointerProperty(type=ClassicLoopSettings)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.prepend(draw_context_menu)
    # Add-ons that load after this one would end up above it, so move up once all are loaded.
    bpy.app.timers.register(move_to_top, first_interval=0.0)


def unregister():
    if bpy.app.timers.is_registered(move_to_top):
        bpy.app.timers.unregister(move_to_top)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.remove(draw_context_menu)
    del bpy.types.WindowManager.classic_loop_tools
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
