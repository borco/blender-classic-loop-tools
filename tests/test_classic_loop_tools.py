# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless tests for Classic Loop Tools.

Run them with "make test". They run inside Blender's own Python, without opening a window.

Without a window, Blender can't draw menus or panels. The tests call the add-on's draw functions
with a FakeLayout instead, which records the buttons. click() then runs a recorded button with
the settings it was given, so the tests follow the same path as a real click.

Not covered, so check these by hand: how the menu and panel look, undo, Gstretch along a drawn
annotation, and Flatten with the View plane.
"""

import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import bmesh
import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classic_loop_tools as addon  # noqa: E402  (needs the path set above)

ROWS = 7
"""Rows of vertices in the test grid, which has as many columns."""


class FakeLayout:
    """Stands in for Blender's layout: records buttons and checks that settings exist.

    Each button is recorded as (label, operator name, operator context, operator settings).
    """

    def __init__(self, buttons: list[Any] | None = None) -> None:
        """Share the list of recorded buttons with the parent layout, if there is one."""
        self.buttons = [] if buttons is None else buttons

    def operator(self, idname: str, text: str = "") -> SimpleNamespace:
        """Record a button, and return an object that takes its operator settings."""
        button = SimpleNamespace()
        self.buttons.append((text, idname, self.operator_context, button))
        return button

    def prop(self, data: bpy.types.bpy_struct, name: str, **_options: object) -> None:
        """Fail if the panel shows a setting that doesn't exist."""
        if name not in data.bl_rna.properties:
            raise AssertionError(f"missing setting: {name}")

    def panel(self, _idname: str, *, default_closed: bool = False) -> tuple[Self, Self]:
        """Return the header and body of a foldable section, always open so both get drawn."""
        assert default_closed
        return type(self)(self.buttons), type(self)(self.buttons)

    def column(self, **_options: object) -> Self:
        """Return a nested layout that records into the same list. Also used for rows."""
        return type(self)(self.buttons)

    row = column


def operator(idname: str) -> Any:
    """Return the function that runs an operator, from a name such as "mesh.flatten"."""
    module, name = idname.split(".")
    return getattr(getattr(bpy.ops, module), name)


def expected_labels() -> list[str]:
    """Return the buttons that this Blender version should have."""
    if bpy.app.version < (5, 3, 0):
        return ["Bridge", "Circle", "Flatten", "Loft", "Space"]
    return ["Bridge", "Circle", "Curve", "Flatten", "Gstretch", "Loft", "Relax", "Space"]


def settings() -> Any:
    """Return the add-on's settings."""
    return bpy.context.window_manager.classic_loop_tools


def click(label: str) -> set[str]:
    """Draw the menu and run one of its buttons, as a click would."""
    layout = FakeLayout()
    addon.VIEW3D_MT_classic_loop_tools.draw(SimpleNamespace(layout=layout), bpy.context)
    idname, button = next((b[1], b[3]) for b in layout.buttons if b[0] == label)
    return operator(idname)(**vars(button))


def new_scene() -> None:
    """Delete every object."""
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def edit_bmesh() -> bmesh.types.BMesh:
    """Return the mesh being edited."""
    bm = bmesh.from_edit_mesh(bpy.context.object.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    return bm


def deselect(bm: bmesh.types.BMesh) -> None:
    """Deselect everything."""
    for elements in (bm.faces, bm.edges, bm.verts):
        for element in elements:
            element.select_set(False)


def make(kind: str, select_mode: str = 'EDGE') -> None:
    """Make a distorted mesh in Edit Mode, with its middle loop selected.

    A "grid" is flat, with ROWS open loops of ROWS vertices. Anything else gives a tube, with 5
    closed loops of 8 vertices. The distortion is random, but the same every time.
    """
    new_scene()
    if kind == "grid":
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=ROWS - 1, y_subdivisions=ROWS - 1)
    else:
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, end_fill_type='NOTHING')
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_mode(type='EDGE')
    bm = edit_bmesh()
    if kind == "tube":
        # Cut the edges along the tube, to get 3 more loops between its two ends.
        sides = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.1]
        bmesh.ops.subdivide_edges(bm, edges=sides, cuts=3, use_grid_fill=True)
        bmesh.update_edit_mesh(bpy.context.object.data)
        bm = edit_bmesh()
    # The middle loop lies where Y is 0 on the grid, and where Z is 0 on the tube.
    axis = 1 if kind == "grid" else 2
    deselect(bm)
    for edge in bm.edges:
        if all(abs(v.co[axis]) < 0.01 for v in edge.verts):
            edge.select_set(True)
    random.seed(2)
    for vert in bm.verts:
        vert.co += Vector([random.uniform(-0.08, 0.08) for _ in range(3)])
    bm.select_flush_mode()
    bmesh.update_edit_mesh(bpy.context.object.data)
    bpy.ops.mesh.select_mode(type=select_mode)


def select_verts(indices: list[int]) -> None:
    """Switch to vertex select mode, and select only these vertices."""
    bpy.ops.mesh.select_mode(type='VERT')
    bm = edit_bmesh()
    deselect(bm)
    for index in indices:
        bm.verts[index].select_set(True)
    bm.select_flush_mode()
    bmesh.update_edit_mesh(bpy.context.object.data)


def positions() -> list[Vector]:
    """Return where every vertex is."""
    return [v.co.copy() for v in edit_bmesh().verts]


def selection() -> list[list[int]]:
    """Return the indices of the selected vertices, edges and faces."""
    bm = edit_bmesh()
    return [[e.index for e in elements if e.select] for elements in (bm.verts, bm.edges, bm.faces)]


def moved(before: list[Vector]) -> set[int]:
    """Return the indices of the vertices that have moved since positions() gave this list."""
    return {
        i for i, (a, b) in enumerate(zip(before, positions(), strict=True)) if (a - b).length > 1e-5
    }


class ClassicLoopToolsTest(unittest.TestCase):
    """Every test starts with the add-on enabled and ends with it disabled."""

    def setUp(self) -> None:
        """Enable the add-on, with every setting at its default."""
        addon.register()

    def tearDown(self) -> None:
        """Leave Edit Mode, delete every object and disable the add-on."""
        new_scene()
        addon.unregister()

    def test_register_again(self) -> None:
        """Disabling the add-on removes its settings, and it can be enabled again."""
        addon.unregister()
        self.assertFalse(hasattr(bpy.types.WindowManager, "classic_loop_tools"))
        addon.register()

    def test_moves_above_other_addons(self) -> None:
        """Our entry goes above one that another add-on put on top of the right-click menu.

        Blender only runs the add-on's timer when it has a window, so this calls it directly.
        """

        def other_addon(_self: bpy.types.Menu, _context: bpy.types.Context) -> None:
            """Stand in for the menu entry of another add-on."""

        menu = bpy.types.VIEW3D_MT_edit_mesh_context_menu
        menu.prepend(other_addon)
        try:
            addon.move_to_top()
            order = [
                f for f in menu.draw._draw_funcs if f in (other_addon, addon.draw_context_menu)
            ]
            self.assertEqual(order, [addon.draw_context_menu, other_addon])
        finally:
            menu.remove(other_addon)

    def test_matches_blender(self) -> None:
        """Every operator and property exists in Blender, with the same type, default and choices.

        This fails if a new Blender version renames, removes or changes one of them.
        """
        for tool in addon.TOOLS:
            properties = operator(tool.operator).get_rna_type().properties
            for name in tool.properties:
                with self.subTest(tool=tool.key, property=name):
                    self.assertIn(name, properties)
                    ours = settings().bl_rna.properties[f"{tool.prefix}_{name}"]
                    theirs = properties[name]
                    self.assertEqual(ours.type, theirs.type)
                    self.assertEqual(ours.default, theirs.default)
                    if theirs.type == 'ENUM':
                        self.assertEqual(
                            {i.identifier for i in ours.enum_items},
                            {i.identifier for i in theirs.enum_items},
                        )

    def test_menu_and_panel(self) -> None:
        """The menu and the panel have the same buttons, in the right order."""
        results = []
        for cls in (addon.VIEW3D_MT_classic_loop_tools, addon.VIEW3D_PT_classic_loop_tools):
            layout = FakeLayout()
            cls.draw(SimpleNamespace(layout=layout), bpy.context)
            results.append([(b[0], b[1], b[2]) for b in layout.buttons])
        self.assertEqual(results[0], results[1])
        self.assertEqual(
            [b[0] for b in results[0]],
            expected_labels(),
        )
        # Flatten's View plane needs the main viewport, also when clicked in the sidebar.
        self.assertEqual({b[2] for b in results[0]}, {'EXEC_REGION_WIN'})

    def test_circle_flatten_curve(self) -> None:
        """These tools run and move vertices. Blender decides where to, so that isn't checked."""
        # Grid vertices are numbered row by row: a 3 by 3 block in the center for Circle and
        # Flatten, and the ends and center of the middle row for Curve.
        block = [16, 17, 18, 23, 24, 25, 30, 31, 32]
        for label, indices in (("Circle", block), ("Flatten", block), ("Curve", [21, 24, 27])):
            if label not in expected_labels():
                continue
            with self.subTest(label):
                make("grid")
                select_verts(indices)
                before = positions()
                self.assertEqual(click(label), {'FINISHED'})
                self.assertTrue(moved(before))

    def test_setting_reaches_tool(self) -> None:
        """A setting from the panel is used: with Factor at 0, Flatten moves nothing."""
        make("grid")
        settings().flatten_factor = 0.0
        before = positions()
        click("Flatten")
        self.assertFalse(moved(before))

    def test_relax_and_space(self) -> None:
        """Relax and Space change the selected loop, or every parallel loop with Parallel on.

        Both are tried on open and closed loops, and in vertex and edge select mode. Parallel has
        to leave the selection and the select mode as they were.
        """
        for kind in ("grid", "tube"):
            for label in ("Relax", "Space"):
                if label not in expected_labels():
                    continue
                for mode in ('VERT', 'EDGE'):
                    with self.subTest(kind=kind, tool=label, mode=mode):
                        make(kind, mode)
                        before, selected = positions(), selection()
                        self.assertEqual(click(label), {'FINISHED'})
                        single = moved(before)
                        self.assertTrue(single)
                        # Check the test mesh: a grid row has 6 edges, a tube loop has 8.
                        self.assertEqual(len(selected[1]), 6 if kind == "grid" else 8)
                        self.assertLessEqual(single, set(selected[0]))

                        # The same mesh again, now with Parallel on.
                        make(kind, mode)
                        before, selected = positions(), selection()
                        setattr(settings(), f"{label.lower()}_parallel", True)
                        self.assertEqual(click(label), {'FINISHED'})
                        setattr(settings(), f"{label.lower()}_parallel", False)
                        loops = ROWS if kind == "grid" else 5
                        self.assertEqual(len(moved(before)), len(single) * loops)
                        self.assertEqual(selection(), selected)
                        self.assertEqual(
                            tuple(bpy.context.tool_settings.mesh_select_mode),
                            (mode == 'VERT', mode == 'EDGE', False),
                        )

    def test_bridge_and_loft(self) -> None:
        """Bridge and Loft connect four stacked loops of 8 vertices in different ways.

        Each connection between two loops adds 8 faces. Bridge connects them in pairs, so it makes
        2 connections (16 faces). Loft goes through all four, so it makes 3 (24 faces), and with
        Loop on it also connects the last loop to the first (32 faces).
        """
        for label, loop, faces in (("Bridge", False, 16), ("Loft", False, 24), ("Loft", True, 32)):
            with self.subTest(label, loop=loop):
                new_scene()
                rings = []
                for level in range(4):
                    bpy.ops.mesh.primitive_circle_add(vertices=8, location=(0, 0, 2 * level))
                    rings.append(bpy.context.object)
                for ring in rings:
                    ring.select_set(True)
                bpy.ops.object.join()
                bpy.ops.object.mode_set(mode='EDIT')
                bpy.ops.mesh.select_all(action='SELECT')
                settings().loft_loop = loop
                self.assertEqual(click(label), {'FINISHED'})
                self.assertEqual(len(edit_bmesh().faces), faces)


# Report failures through the exit code, so that "make test" stops with an error.
result = unittest.main(argv=["test"], exit=False, verbosity=2).result
if not result.wasSuccessful():
    raise SystemExit(1)
