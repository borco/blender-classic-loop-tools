# SPDX-License-Identifier: GPL-3.0-or-later
"""The LoopTools menu and sidebar panel, for the loop tools built into Blender 5.2 and later."""

from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, Self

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


def _factor_property() -> Any:
    """Return the strength setting that most tools share."""
    return FloatProperty(
        name="Factor",
        description="Strength of the effect",
        default=1.0,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
    )


def _lock_property() -> Any:
    """Return the X, Y and Z axis locks."""
    return BoolVectorProperty(
        name="Lock",
        description="Don't move vertices along this axis",
        size=3,
        default=(False, False, False),
        subtype='XYZ',
    )


def _even_spacing_property() -> Any:
    """Return the switch for equal distances between vertices."""
    return BoolProperty(
        name="Space Evenly",
        description="Put the vertices at equal distances",
        default=True,
    )


def _interpolation_property() -> Any:
    """Return the choice between a smooth and a straight curve."""
    return EnumProperty(
        name="Interpolation",
        items=(
            ('CUBIC', "Cubic", "Natural cubic spline, smooth results"),
            ('LINEAR', "Linear", "Simple and fast linear algorithm"),
        ),
        default='CUBIC',
    )


def _iterations_property() -> Any:
    """Return the number of times to relax a loop."""
    return IntProperty(
        name="Iterations",
        description="Number of times the loop is relaxed",
        default=1,
        min=1,
        soft_max=25,
    )


def _parallel_property() -> Any:
    """Return the switch for also changing the parallel loops."""
    return BoolProperty(
        name="Parallel",
        description="Also change the loops parallel to the selected ones, across connected quads",
        default=False,
    )


# ---------------------------------------------------------------------------
# Parallel loops for Relax and Space
# ---------------------------------------------------------------------------


def _parallel_edges(bm: bmesh.types.BMesh) -> set[bmesh.types.BMEdge]:
    """Return the unselected edges reached from the selected ones by crossing quads."""
    selected = {edge for edge in bm.edges if edge.select and not edge.hide}
    seen = set(selected)
    stack = list(selected)
    while stack:
        for loop in stack.pop().link_loops:
            if loop.face.hide or len(loop.face.verts) != 4:
                continue
            opposite = loop.link_loop_next.link_loop_next.edge
            if opposite not in seen:
                seen.add(opposite)
                stack.append(opposite)
    return seen - selected


class _SavedSelection(NamedTuple):
    """The selected elements of one mesh in Edit Mode, by index."""

    mesh: bpy.types.Mesh
    verts: list[int]
    edges: list[int]
    faces: list[int]

    @classmethod
    def save(cls, mesh: bpy.types.Mesh) -> Self:
        """Remember what is selected now."""
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.index_update()
        bm.edges.index_update()
        bm.faces.index_update()
        return cls(
            mesh,
            [vert.index for vert in bm.verts if vert.select],
            [edge.index for edge in bm.edges if edge.select],
            [face.index for face in bm.faces if face.select],
        )

    def restore(self) -> None:
        """Select the saved elements again, and nothing else."""
        bm = bmesh.from_edit_mesh(self.mesh)
        # Deselecting the vertices alone would leave edges and faces selected.
        for elements in (bm.faces, bm.edges, bm.verts):
            elements.ensure_lookup_table()
            for element in elements:
                element.select_set(False)
        for index in self.verts:
            bm.verts[index].select_set(True)
        for index in self.edges:
            bm.edges[index].select_set(True)
        for index in self.faces:
            bm.faces[index].select_set(True)
        bm.select_flush_mode()
        bmesh.update_edit_mesh(self.mesh, loop_triangles=True, destructive=False)


def _select_parallel_loops(mesh: bpy.types.Mesh, edges: Sequence[int]) -> None:
    """Select the given edges and the ones parallel to them. Needs edge select mode."""
    bm = bmesh.from_edit_mesh(mesh)
    bm.edges.ensure_lookup_table()
    # Changing the select mode can drop edges from the selection.
    for index in edges:
        bm.edges[index].select_set(True)
    for edge in _parallel_edges(bm):
        edge.select_set(True)
    bm.select_flush_mode()
    bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)


def _run_on_parallel_loops(context: bpy.types.Context, run: Callable[[], set[str]]) -> set[str]:
    """Call run() with the parallel loops selected too, then restore the selection."""
    tool_settings = context.tool_settings
    select_mode = tuple(tool_settings.mesh_select_mode)
    saved = [_SavedSelection.save(obj.data) for obj in context.objects_in_mode_unique_data]

    # In vertex mode, the edges between neighboring loops would get selected too.
    tool_settings.mesh_select_mode = (False, True, False)
    try:
        for selection in saved:
            _select_parallel_loops(selection.mesh, selection.edges)
        return run()
    finally:
        tool_settings.mesh_select_mode = select_mode
        for selection in saved:
            selection.restore()


def _run_tool(
    operator: bpy.types.Operator,
    context: bpy.types.Context,
    run: Callable[[], set[str]],
    *,
    parallel: bool,
) -> set[str]:
    """Run one of Blender's tools for our operator, and pass on its error message if it fails."""
    try:
        return _run_on_parallel_loops(context, run) if parallel else run()
    except RuntimeError as error:
        operator.report({'WARNING'}, str(error).strip())
        return {'CANCELLED'}


# Blender shows the docstrings of these two classes as tooltips.


class MESH_OT_classic_loop_relax(bpy.types.Operator):
    """Smooth the selected loops"""  # noqa: D400

    bl_idname = "mesh.classic_loop_relax"
    bl_label = "Relax"
    bl_options = {'REGISTER', 'UNDO'}

    interpolation: _interpolation_property()
    iterations: _iterations_property()
    even_spacing: _even_spacing_property()
    parallel: _parallel_property()

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        """Only allow the tool in Edit Mode of a mesh."""
        return context.mode == 'EDIT_MESH'

    def execute(self, context: bpy.types.Context) -> set[str]:
        """Run Blender's Relax Edge Loops."""

        def run() -> set[str]:
            return bpy.ops.mesh.relax_edge_loops(
                interpolation=self.interpolation,
                iterations=self.iterations,
                even_spacing=self.even_spacing,
            )

        return _run_tool(self, context, run, parallel=self.parallel)


class MESH_OT_classic_loop_space(bpy.types.Operator):
    """Put the vertices of the selected loops at equal distances"""  # noqa: D400

    bl_idname = "mesh.classic_loop_space"
    bl_label = "Space"
    bl_options = {'REGISTER', 'UNDO'}

    interpolation: _interpolation_property()
    factor: _factor_property()
    lock: _lock_property()
    parallel: _parallel_property()

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        """Only allow the tool in Edit Mode of a mesh."""
        return context.mode == 'EDIT_MESH'

    def execute(self, context: bpy.types.Context) -> set[str]:
        """Run Blender's Space Edge Loops Evenly."""

        def run() -> set[str]:
            return bpy.ops.mesh.space_edge_loops_evenly(
                interpolation=self.interpolation,
                factor=self.factor,
                lock=self.lock,
            )

        return _run_tool(self, context, run, parallel=self.parallel)


# ---------------------------------------------------------------------------
# Settings shared by the menu and the panel. They reset when Blender restarts.
# ---------------------------------------------------------------------------


class ClassicLoopSettings(bpy.types.PropertyGroup):
    """The settings of every tool, named "<tool>_<operator property>"."""

    # Bridge and Loft
    bridge_number_cuts: IntProperty(
        name="Cuts",
        description="Number of cuts across the new faces",
        default=0,
        min=0,
        soft_max=64,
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
        name="Smoothness",
        description="Smoothness of the curve between the loops",
        default=1.0,
        min=0.0,
        soft_max=2.0,
    )
    bridge_twist_offset: IntProperty(
        name="Twist",
        description="Shift how the vertices of the loops are paired",
        default=0,
    )
    loft_loop: BoolProperty(
        name="Loop",
        description="Also connect the last loop to the first",
        default=False,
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
        name="Flatten",
        description="Flatten the circle instead of projecting it on the mesh",
        default=1.0,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
    )
    circle_use_custom_radius: BoolProperty(
        name="Custom Radius",
        description="Set the radius yourself",
        default=False,
    )
    circle_custom_radius: FloatProperty(
        name="Radius",
        description="Radius of the circle",
        default=1.0,
        min=0.0,
        soft_max=1000.0,
        subtype='DISTANCE',
    )
    circle_angle: FloatProperty(
        name="Rotation",
        description="Rotate the circle",
        default=0.0,
        subtype='ANGLE',
    )
    circle_regular: _even_spacing_property()
    circle_factor: _factor_property()
    circle_lock: _lock_property()

    curve_interpolation: _interpolation_property()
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
        name="Extend Loop",
        description="Continue past the ends of the selection",
        default=False,
    )
    curve_regular: _even_spacing_property()
    curve_factor: _factor_property()
    curve_lock: _lock_property()

    flatten_method: EnumProperty(
        name="Plane",
        items=(
            ('BEST_FIT', "Best Fit", "Best-fitting plane"),
            ('NORMAL', "Normal", "Plane from the average of the face normals"),
            ('VIEW', "View", "Plane facing the view"),
        ),
        default='BEST_FIT',
    )
    flatten_factor: _factor_property()
    flatten_lock: _lock_property()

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
        name="Delete Strokes",
        description="Remove the annotation strokes after use",
        default=False,
    )
    gstretch_factor: _factor_property()
    gstretch_lock: _lock_property()

    relax_interpolation: _interpolation_property()
    relax_iterations: _iterations_property()
    relax_even_spacing: _even_spacing_property()
    relax_parallel: _parallel_property()

    space_interpolation: _interpolation_property()
    space_factor: _factor_property()
    space_lock: _lock_property()
    space_parallel: _parallel_property()


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


class _Tool(NamedTuple):
    """One button, and the operator it runs."""

    key: str
    label: str
    operator: str
    prefix: str
    """Setting "<prefix>_<name>" goes to the operator property "<name>"."""
    properties: tuple[str, ...]
    runs: str = ""
    """Blender's own tool, when the operator is one of ours."""


_BRIDGE_PROPERTIES = ("number_cuts", "interpolation", "smoothness", "twist_offset")

_ALL_TOOLS = (
    _Tool("bridge", "Bridge", "mesh.bridge_edge_loops", "bridge", _BRIDGE_PROPERTIES),
    _Tool(
        "circle",
        "Circle",
        "mesh.circularize",
        "circle",
        (
            "fit_method",
            "flatten",
            "use_custom_radius",
            "custom_radius",
            "angle",
            "regular",
            "factor",
            "lock",
        ),
    ),
    _Tool(
        "curve",
        "Curve",
        "mesh.curve_edge_loops_between_selected",
        "curve",
        ("interpolation", "clamp_elevation", "extend_loop", "regular", "factor", "lock"),
    ),
    _Tool("flatten", "Flatten", "mesh.flatten", "flatten", ("method", "factor", "lock")),
    _Tool(
        "gstretch",
        "Gstretch",
        "mesh.fit_edge_loops_to_annotation",
        "gstretch",
        ("method", "delete_strokes", "factor", "lock"),
    ),
    _Tool("loft", "Loft", "mesh.bridge_edge_loops", "bridge", _BRIDGE_PROPERTIES),
    _Tool(
        "relax",
        "Relax",
        MESH_OT_classic_loop_relax.bl_idname,
        "relax",
        ("interpolation", "iterations", "even_spacing", "parallel"),
        "mesh.relax_edge_loops",
    ),
    _Tool(
        "space",
        "Space",
        MESH_OT_classic_loop_space.bl_idname,
        "space",
        ("interpolation", "factor", "lock", "parallel"),
        "mesh.space_edge_loops_evenly",
    ),
)


def _is_available(tool: _Tool) -> bool:
    """Return whether this Blender version has the tool. Blender 5.2 lacks three of them."""
    _module, name = (tool.runs or tool.operator).split(".")
    return name in dir(bpy.ops.mesh)


_TOOLS = tuple(tool for tool in _ALL_TOOLS if _is_available(tool))


def _draw_button(layout: bpy.types.UILayout, tool: _Tool, settings: ClassicLoopSettings) -> None:
    """Draw the button of a tool, with the current settings."""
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


def _draw_settings(layout: bpy.types.UILayout, tool: _Tool, settings: ClassicLoopSettings) -> None:
    """Draw the settings of a tool."""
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
    """The submenu in the right-click menu of Edit Mode."""

    bl_label = "Classic Loop Tools"

    def draw(self, context: bpy.types.Context) -> None:
        """Draw a button for every tool."""
        for tool in _TOOLS:
            _draw_button(self.layout, tool, context.window_manager.classic_loop_tools)


class VIEW3D_PT_classic_loop_tools(bpy.types.Panel):
    """The panel in the Edit tab of the sidebar."""

    bl_label = "Classic Loop Tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Edit"
    bl_context = "mesh_edit"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context: bpy.types.Context) -> None:
        """Draw every tool, each with settings that can be folded out."""
        settings = context.window_manager.classic_loop_tools
        for tool in _TOOLS:
            header, body = self.layout.panel(f"classic_loop_tools_{tool.key}", default_closed=True)
            _draw_button(header, tool, settings)
            if body is not None:
                _draw_settings(body, tool, settings)


def _draw_context_menu(self: bpy.types.Menu, _context: bpy.types.Context) -> None:
    """Add our submenu to the right-click menu."""
    self.layout.menu(VIEW3D_MT_classic_loop_tools.__name__)
    self.layout.separator()


def _move_to_top() -> None:
    """Put our entry above those of other add-ons, such as the original LoopTools."""
    menu = bpy.types.VIEW3D_MT_edit_mesh_context_menu
    menu.remove(_draw_context_menu)
    menu.prepend(_draw_context_menu)


_CLASSES = (
    MESH_OT_classic_loop_relax,
    MESH_OT_classic_loop_space,
    ClassicLoopSettings,
    VIEW3D_MT_classic_loop_tools,
    VIEW3D_PT_classic_loop_tools,
)


def register() -> None:
    """Add everything to Blender. Called when the add-on is enabled."""
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.classic_loop_tools = PointerProperty(type=ClassicLoopSettings)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.prepend(_draw_context_menu)
    # Add-ons that load after this one would end up above it, so move up once all are loaded.
    bpy.app.timers.register(_move_to_top, first_interval=0.0)


def unregister() -> None:
    """Remove everything again. Called when the add-on is disabled."""
    if bpy.app.timers.is_registered(_move_to_top):
        bpy.app.timers.unregister(_move_to_top)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.remove(_draw_context_menu)
    del bpy.types.WindowManager.classic_loop_tools
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
