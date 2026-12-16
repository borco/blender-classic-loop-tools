# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless test. Run from the repository root:

blender --background --factory-startup --python-exit-code 1 --python tests/test_classic_loop_tools.py
"""

import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import bmesh
import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classic_loop_tools as addon  # noqa: E402

ROWS = 7


class FakeLayout:
    """Stands in for Blender's layout: records buttons and checks that settings exist."""

    def __init__(self, buttons=None):
        self.buttons = [] if buttons is None else buttons

    def operator(self, idname, text=""):
        button = SimpleNamespace()
        self.buttons.append((text, idname, self.operator_context, button))
        return button

    def prop(self, data, name, **_options):
        if name not in data.bl_rna.properties:
            raise AssertionError(f"missing setting: {name}")

    def panel(self, _idname, default_closed=False):
        return FakeLayout(self.buttons), FakeLayout(self.buttons)

    def column(self, **_options):
        return FakeLayout(self.buttons)

    row = column


def operator(idname):
    module, name = idname.split(".")
    return getattr(getattr(bpy.ops, module), name)


def settings():
    return bpy.context.window_manager.classic_loop_tools


def click(label):
    """Draw the menu and run one of its buttons, as a click would."""
    layout = FakeLayout()
    addon.VIEW3D_MT_classic_loop_tools.draw(SimpleNamespace(layout=layout), bpy.context)
    idname, button = next((b[1], b[3]) for b in layout.buttons if b[0] == label)
    return operator(idname)(**vars(button))


def new_scene():
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def edit_bmesh():
    bm = bmesh.from_edit_mesh(bpy.context.object.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    return bm


def deselect(bm):
    for elements in (bm.faces, bm.edges, bm.verts):
        for element in elements:
            element.select_set(False)


def make(kind, select_mode='EDGE'):
    """A distorted grid or tube with its middle loop selected."""
    new_scene()
    if kind == "grid":
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=ROWS - 1, y_subdivisions=ROWS - 1)
    else:
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, end_fill_type='NOTHING')
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_mode(type='EDGE')
    bm = edit_bmesh()
    if kind == "tube":
        sides = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.1]
        bmesh.ops.subdivide_edges(bm, edges=sides, cuts=3, use_grid_fill=True)
        bmesh.update_edit_mesh(bpy.context.object.data)
        bm = edit_bmesh()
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


def select_verts(indices):
    bpy.ops.mesh.select_mode(type='VERT')
    bm = edit_bmesh()
    deselect(bm)
    for index in indices:
        bm.verts[index].select_set(True)
    bm.select_flush_mode()
    bmesh.update_edit_mesh(bpy.context.object.data)


def positions():
    return [v.co.copy() for v in edit_bmesh().verts]


def selection():
    bm = edit_bmesh()
    return [[e.index for e in elements if e.select] for elements in (bm.verts, bm.edges, bm.faces)]


def moved(before):
    return {i for i, (a, b) in enumerate(zip(before, positions())) if (a - b).length > 1e-5}


class ClassicLoopToolsTest(unittest.TestCase):
    def setUp(self):
        addon.register()

    def tearDown(self):
        new_scene()
        addon.unregister()

    def test_register_again(self):
        addon.unregister()
        self.assertFalse(hasattr(bpy.types.WindowManager, "classic_loop_tools"))
        addon.register()

    def test_moves_above_other_addons(self):
        def other_addon(_self, _context):
            pass

        menu = bpy.types.VIEW3D_MT_edit_mesh_context_menu
        menu.prepend(other_addon)
        try:
            addon.move_to_top()
            order = [f for f in menu.draw._draw_funcs if f in (other_addon, addon.draw_context_menu)]
            self.assertEqual(order, [addon.draw_context_menu, other_addon])
        finally:
            menu.remove(other_addon)

    def test_matches_blender(self):
        """Every operator and property exists, with the same default."""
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
                            {i.identifier for i in theirs.enum_items})

    def test_menu_and_panel(self):
        results = []
        for cls in (addon.VIEW3D_MT_classic_loop_tools, addon.VIEW3D_PT_classic_loop_tools):
            layout = FakeLayout()
            cls.draw(SimpleNamespace(layout=layout), bpy.context)
            results.append([(b[0], b[1], b[2]) for b in layout.buttons])
        self.assertEqual(results[0], results[1])
        self.assertEqual(
            [b[0] for b in results[0]],
            ["Bridge", "Circle", "Curve", "Flatten", "Gstretch", "Loft", "Relax", "Space"])
        self.assertEqual({b[2] for b in results[0]}, {'EXEC_REGION_WIN'})

    def test_circle_flatten_curve(self):
        block = [16, 17, 18, 23, 24, 25, 30, 31, 32]
        for label, indices in (("Circle", block), ("Flatten", block), ("Curve", [21, 24, 27])):
            with self.subTest(label):
                make("grid")
                select_verts(indices)
                before = positions()
                self.assertEqual(click(label), {'FINISHED'})
                self.assertTrue(moved(before))

    def test_setting_reaches_tool(self):
        make("grid")
        settings().flatten_factor = 0.0
        before = positions()
        click("Flatten")
        self.assertFalse(moved(before))

    def test_relax_and_space(self):
        for kind in ("grid", "tube"):
            for label in ("Relax", "Space"):
                for mode in ('VERT', 'EDGE'):
                    with self.subTest(kind=kind, tool=label, mode=mode):
                        make(kind, mode)
                        before, selected = positions(), selection()
                        self.assertEqual(click(label), {'FINISHED'})
                        single = moved(before)
                        self.assertTrue(single)
                        self.assertEqual(len(selected[1]), 6 if kind == "grid" else 8)
                        self.assertLessEqual(single, set(selected[0]))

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
                            (mode == 'VERT', mode == 'EDGE', False))

    def test_bridge_and_loft(self):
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


result = unittest.main(argv=["test"], exit=False, verbosity=2).result
if not result.wasSuccessful():
    raise SystemExit(1)
