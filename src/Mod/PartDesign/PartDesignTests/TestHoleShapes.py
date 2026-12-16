# SPDX-License-Identifier: LGPL-2.1-or-later
import json
from math import pi
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import FreeCAD as App
import Part
import Sketcher
from PartDesign import HoleShapes as library


class TestHoleShapes(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument()
        self.body = self.doc.addObject("PartDesign::Body", "Body")
        self.base = self.body.newObject("PartDesign::AdditiveBox", "Plate")
        self.base.Length, self.base.Width, self.base.Height = 80, 30, 10
        self.sketch = self.body.newObject("Sketcher::SketchObject", "Sketch")
        self.sketch.Placement = App.Placement(App.Vector(15, 15, 10), App.Rotation())
        self.sketch.addGeometry(Part.Circle(App.Vector(), App.Vector(0, 0, 1), 2))
        self.doc.recompute()
        self.hole = self.body.newObject("PartDesign::Hole", "Hole")
        self.hole.Profile = self.sketch

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def apply(self, key, op="Subtraction", **params):
        library.configure(self.hole, key, op, **params)
        self.doc.recompute()
        self.assertTrue(self.hole.isValid(), self.hole.getStatusString())
        self.assertTrue(self.hole.Shape.isValid())
        self.assertEqual(len(self.hole.Shape.Solids), 1)
        return self.hole.Shape.Volume

    def testLegacyNativeHole(self):
        # The Python catalog can be updated while the original C++ module
        # remains loaded. Exercise its execution path without side properties.
        self.apply("round", diameter=4, depth=8)

        class LegacyHole:
            def __getattr__(self, name):
                if name in ("SideType", "Depth2"):
                    raise AttributeError(name)
                return getattr(hole, name)

        hole = self.hole
        add, cut = library.prototypes(LegacyHole(), 0, 0, 1)
        self.assertIsNone(add)
        self.assertAlmostEqual(cut.BoundBox.ZMax, 0, places=6)
        self.assertAlmostEqual(cut.BoundBox.ZMin, -8, places=6)

    def testStandardSides(self):
        self.sketch.Placement = App.Placement(App.Vector(15, 15, 5), App.Rotation())
        hole = self.hole
        hole.Diameter = 4
        hole.Depth = 6
        hole.DrillPoint = "Flat"
        self.assertEqual(hole.SideType, "One side")
        hole.SideType = "Symmetric"
        self.doc.recompute()
        self.assertTrue(hole.isValid(), hole.getStatusString())
        self.assertAlmostEqual(hole.AddSubShape.BoundBox.ZMin, 2, places=5)
        self.assertAlmostEqual(hole.AddSubShape.BoundBox.ZMax, 8, places=5)
        self.assertAlmostEqual(self.base.Shape.Volume - hole.Shape.Volume, 24 * pi)
        hole.SideType = "Two sides"
        hole.Depth = 4
        hole.Depth2 = 2
        hole.HoleCutType = "Counterbore"
        hole.HoleCutDiameter = 8
        hole.HoleCutDepth = 1
        self.doc.recompute()
        self.assertTrue(hole.isValid(), hole.getStatusString())
        self.assertAlmostEqual(self.base.Shape.Volume - hole.Shape.Volume, 36 * pi)
        for rev in (True, False):
            hole.Reversed = rev
            self.doc.recompute()
            sign = -1 if rev else 1
            self.assertTrue(hole.Shape.isInside(App.Vector(18, 15, 5 + 0.5 * sign), 1e-6, False))
            self.assertFalse(hole.Shape.isInside(App.Vector(18, 15, 5 - 0.5 * sign), 1e-6, False))
        hole.HoleCutType = "Countersink"
        hole.HoleCutDiameter = 8
        hole.HoleCutCountersinkAngle = 90
        self.doc.recompute()
        self.assertTrue(hole.isValid(), hole.getStatusString())
        self.assertAlmostEqual(self.base.Shape.Volume - hole.Shape.Volume, (24 + 32 / 3) * pi)
        hole.HoleCutType = "None"
        hole.SideType = "Symmetric"
        hole.DrillPoint = "Angled"
        for include in (False, True):
            hole.DrillForDepth = include
            self.doc.recompute()
            self.assertTrue(hole.isValid(), hole.getStatusString())
            bounds = hole.AddSubShape.BoundBox
            self.assertAlmostEqual(bounds.ZMin + bounds.ZMax, 10, places=5)
        hole.DepthType = "ThroughAll"
        self.doc.recompute()
        self.assertAlmostEqual(self.base.Shape.Volume - hole.Shape.Volume, 40 * pi)

    def testLibrarySides(self):
        self.sketch.Placement = App.Placement(App.Vector(15, 15, 5), App.Rotation())
        hole = self.hole
        hole.SideType = "Two sides"
        hole.Depth2 = 2
        for profile in ("round", "tear", "flat", "chord"):
            for head in ("counterbore", "countersink"):
                with self.subTest(profile=profile, head=head):
                    extra = dict(head_depth=1.5) if head == "counterbore" else dict(included=90)
                    self.apply(
                        profile,
                        orientation="wall",
                        head=head,
                        diameter=5,
                        depth=4,
                        head_diameter=8,
                        **extra
                    )
                    tool = hole.AddSubShape
                    self.assertAlmostEqual(tool.BoundBox.ZMin, 1, places=5)
                    self.assertAlmostEqual(tool.BoundBox.ZMax, 7, places=5)
                    sections = [
                        Part.Face(tool.slice(App.Vector(0, 0, 1), z)[0]).Area for z in (2, 4.75, 6)
                    ]
                    self.assertAlmostEqual(sections[0], sections[2], places=5)
                    self.assertGreater(sections[1], sections[2])
        hole.SideType = "Symmetric"
        self.apply(
            "round",
            orientation="ceiling",
            head="counterbore",
            counterbore="polygon",
            depth=8,
            pocket=2,
            bridge_layers=3,
            diameter=4,
            sides=6,
            side_entry=15,
        )
        bounds = hole.AddSubShape.BoundBox
        self.assertAlmostEqual(bounds.ZMin, 1, places=5)
        self.assertAlmostEqual(bounds.ZMax, 9, places=5)
        (back,) = hole.AddSubShape.slice(App.Vector(0, 0, 1), 6)
        self.assertAlmostEqual(Part.Face(back).Area, 4 * pi)
        hole.LibraryTotalDepth = 4.5
        self.doc.recompute()
        self.assertFalse(hole.isValid())

    def testSidePersistence(self):
        self.hole.SideType = "Two sides"
        self.hole.Depth2 = 3.75
        self.hole.StartType = "Offset"
        self.hole.StartOffset = 4
        volume = self.apply("round", head="none", diameter=4, depth=3)
        self.assertAlmostEqual(self.base.Shape.Volume - volume, 27 * pi)
        with tempfile.TemporaryDirectory() as directory:
            name = str(Path(directory) / "Sides.FCStd")
            self.doc.saveAs(name)
            App.closeDocument(self.doc.Name)
            self.doc = App.openDocument(name)
            hole = self.doc.Hole
            hole.touch()
            self.doc.recompute()
            self.assertEqual(hole.SideType, "Two sides")
            self.assertEqual(hole.Depth2.Value, 3.75)
            self.assertAlmostEqual(hole.Shape.Volume, volume)

    def testLinkedShapeDimensions(self):
        hole = self.hole
        self.apply(
            "flat",
            orientation="wall",
            head="counterbore",
            counterbore="polygon",
            diameter=5,
            flats=9,
            side_entry=-36,
        )
        expressions = {
            "LibraryInscribedDiameter": "LibraryBoreDiameter + 4 mm",
            "LibraryEntryReach": "-4 * LibraryInscribedDiameter",
            "LibraryRoofSlope": "90 deg / 2",
            "LibrarySides": "3 + 3",
        }
        for prop, expression in expressions.items():
            hole.setExpression(prop, expression)
        self.doc.recompute()
        self.apply("flat", diameter=7, flats=12, side_entry=15, sides=8, slope=30)
        self.assertEqual(hole.LibrarySides, 6)
        self.assertAlmostEqual(hole.LibraryRoofSlope.Value, 45)
        self.assertAlmostEqual(hole.LibraryInscribedDiameter.Value, 11)
        self.assertAlmostEqual(hole.LibraryEntryReach.Value, -44)
        self.assertAlmostEqual(hole.AddSubShape.BoundBox.XMin, 15 - 44, places=5)
        self.assertEqual(set(dict(hole.ExpressionEngine)), set(expressions))

    def testUnchangedConfiguration(self):
        options = dict(
            orientation="ceiling",
            head="counterbore",
            counterbore="polygon",
            diameter=5,
            depth=16,
            flats=10,
            pocket=3,
            bridge_layers=4,
        )
        self.apply("round", **options)
        library.configure(self.hole, "round", **options)
        self.assertNotIn("Touched", self.hole.State)

    def testOperations(self):
        base = self.base.Shape.Volume
        self.assertAlmostEqual(self.apply("round", diameter=4), base - 40 * pi)
        self.assertAlmostEqual(self.apply("round", "Union", diameter=4, depth=6), base + 24 * pi)
        volume = self.apply(
            "round", "Add and cut", diameter=4, depth=18, boss_diameter=10, boss_height=6
        )
        self.assertAlmostEqual(volume, base + (150 - 64) * pi)
        self.hole.LibraryBoreDiameter = 6
        self.doc.recompute()
        self.assertAlmostEqual(self.hole.Shape.Volume, base + (150 - 144) * pi)

    def testPattern(self):
        base = self.base.Shape.Volume
        delta = (
            self.apply(
                "round", "Add and cut", diameter=4, depth=18, boss_diameter=10, boss_height=6
            )
            - base
        )
        pattern = self.body.newObject("PartDesign::LinearPattern", "Pattern")
        pattern.Originals = [self.hole]
        pattern.Direction = (self.body.Origin.OriginFeatures[0], [""])
        pattern.Length, pattern.Occurrences = 45, 3
        self.doc.recompute()
        self.assertAlmostEqual(pattern.Shape.Volume, base + 3 * delta)
        pattern.SuppressedIndices = [0]
        self.doc.recompute()
        self.assertAlmostEqual(pattern.Shape.Volume, base + 2 * delta)

    def testInvalidCatalogDoesNotShadowBuiltins(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            library, "user_directory", return_value=Path(directory)
        ):
            path = Path(directory) / "shop.json"
            entry = {"id": "local", "label": "Local", "profile": "round"}
            path.write_text(json.dumps([entry, dict(entry, id="round")]))
            self.assertNotIn("local", library.catalog())
            self.assertEqual(library.lookup("round")["label"], "Round")
            path.write_text(json.dumps([entry]))
            self.assertIn("local", library.catalog())

    def testExternalOutline(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            library, "user_directory", return_value=Path(directory)
        ):
            catalog = Path(directory) / "test.json"
            recipe = {
                "id": "demo-slot",
                "label": "Custom test outline",
                "profile": "outline",
                "points": [[-1, -1], [1, -1], [1, 1], [-1, 1]],
            }
            catalog.write_text(json.dumps([recipe]))
            base = self.base.Shape.Volume
            self.assertAlmostEqual(self.apply("demo-slot", width=8, height=4), base - 320)
            filename = str(Path(directory) / "External.FCStd")
            self.doc.saveAs(filename)
            with zipfile.ZipFile(filename) as archive:
                xml = archive.read("Document.xml")
                self.assertIn(b"demo-slot", xml)
                self.assertNotIn(b"Custom test outline", xml)
                self.assertNotIn(b"ShapeRecipe", xml)
            App.closeDocument(self.doc.Name)
            recipe["points"].pop()
            catalog.write_text(json.dumps([recipe]))
            self.doc = App.openDocument(filename)
            hole = self.doc.Hole
            hole.touch()
            self.doc.recompute()
            self.assertAlmostEqual(hole.Shape.Volume, base - 160)
            catalog.unlink()
            with self.assertRaisesRegex(ValueError, "Missing Hole shape"):
                library.lookup(hole.ShapeId)
            hole.touch()
            self.doc.recompute()
            self.assertFalse(hole.isValid())
            self.assertIn("demo-slot", hole.getStatusString())

    def testCeilingPlacement(self):
        base = self.base.Shape.Volume
        self.assertLess(self.apply("ceiling", diameter=9.5), base)
        self.assertLess(self.apply("ceiling", pocket=9.6), base)
        self.sketch.Placement = App.Placement(App.Vector(15, 5.25, 10), App.Rotation())
        self.doc.recompute()
        self.assertLess(self.apply("ceiling", diameter=6.4, pocket=6.8), base)

    def testOverlappingPositions(self):
        # The two cutters intersect each other. The overlap must be removed once.
        self.sketch.addGeometry(Part.Circle(App.Vector(3, 0, 0), App.Vector(0, 0, 1), 2))
        self.doc.recompute()
        first = Part.makeCylinder(2, 10, App.Vector(15, 15, 0))
        second = Part.makeCylinder(2, 10, App.Vector(18, 15, 0))
        expected = self.base.Shape.Volume - first.fuse(second).Volume
        self.assertAlmostEqual(self.apply("round", diameter=4, depth=12), expected, places=5)

    def testWallAndMultiplePositions(self):
        self.sketch.Placement = App.Placement(
            App.Vector(15, 0, 5), App.Rotation(App.Vector(1, 0, 0), 90)
        )
        self.sketch.addGeometry(Part.Circle(App.Vector(20, 0, 0), App.Vector(0, 0, 1), 2))
        self.doc.recompute()
        self.assertAlmostEqual(
            self.apply(
                "round", "Add and cut", diameter=4, boss_diameter=8, boss_height=3, depth=10
            ),
            self.base.Shape.Volume + 2 * (48 - 40) * pi,
        )
        self.assertAlmostEqual(self.hole.Shape.BoundBox.YMin, -3)
        self.assertFalse(self.hole.Shape.isInside(App.Vector(35, 4, 5), 1e-6, False))

    def testCeiling(self):
        for n, reach in ((4, -17), (6, 0), (8, 17)):
            with self.subTest(n=n):
                self.assertLess(
                    self.apply("ceiling", sides=n, side_entry=reach), self.base.Shape.Volume
                )
                self.assertFalse(self.hole.Shape.isInside(App.Vector(15, 15, 1), 1e-6, False))

    def testBridgeLayers(self):
        self.apply("ceiling")
        self.assertEqual(self.hole.LibraryBridgeLayers, 2)
        self.assertNotIn("LibraryLineWidth", self.hole.PropertiesList)
        volumes = []
        for count in (2, 3, 4):
            volumes.append(self.apply("ceiling", bridge_layers=count))
            self.assertEqual(self.hole.LibraryBridgeLayers, count)
            tool = self.hole.AddSubShape
            # The pocket starts on the top of the 10 mm plate. Section the last
            # transition and then the first round layer through its center.
            end = 10 - 6.8 - count * 0.2
            (last,) = tool.slice(App.Vector(0, 0, 1), end + 0.1)
            (bore,) = tool.slice(App.Vector(0, 0, 1), end - 0.1)
            self.assertEqual(len(last.Edges), 2**count)
            self.assertAlmostEqual(Part.Face(bore).Area, pi * 3.2**2, places=5)
        self.assertGreater(volumes[0], volumes[1])
        self.assertGreater(volumes[1], volumes[2])
        for invalid in (1, 2.5, 5):
            with self.assertRaises(ValueError):
                library.configure(self.hole, "ceiling", bridge_layers=invalid)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "Layers.FCStd")
            self.doc.saveAs(path)
            App.closeDocument(self.doc.Name)
            self.doc = App.openDocument(path)
            self.doc.Hole.touch()
            self.doc.recompute()
            self.assertEqual(self.doc.Hole.LibraryBridgeLayers, 4)
            self.assertAlmostEqual(self.doc.Hole.Shape.Volume, volumes[-1])

    def testShapeOperation(self):
        self.apply("ceiling")
        self.assertEqual(self.hole.Operation, "Subtraction")
        self.assertNotIn("LibraryBridgeLimit", self.hole.PropertiesList)
        self.assertIn("Hidden", self.hole.getEditorMode("Operation"))
        with tempfile.TemporaryDirectory() as directory, patch.object(
            library, "user_directory", return_value=Path(directory)
        ):
            definition = {
                "id": "test-post",
                "label": "Test post",
                "operation": "Union",
                "profile": "round",
            }
            (Path(directory) / "post.json").write_text(json.dumps([definition]))
            library.configure(self.hole, "test-post")
            self.doc.recompute()
            self.assertTrue(self.hole.isValid(), self.hole.getStatusString())
            self.assertEqual(self.hole.Operation, "Union")
            self.assertGreater(self.hole.Shape.Volume, self.base.Shape.Volume)
            library.configure(self.hole, "flat")
            self.doc.recompute()
            self.assertEqual(self.hole.Operation, "Subtraction")
            self.assertLess(self.hole.Shape.Volume, self.base.Shape.Volume)

    def testOrientationAndHeadComposition(self):
        for orientation in ("floor", "ceiling"):
            for profile in ("flat", "tear", "chord"):
                with self.assertRaises(ValueError):
                    library.configure(self.hole, profile, orientation=orientation)
        for profile in ("round", "tear", "flat", "chord"):
            for style in ("offset", "polygon"):
                with self.subTest(profile=profile, style=style):
                    options = (
                        dict(sides=5, side_entry=-18, wall_lift=0.35, flats=12)
                        if style == "polygon"
                        else dict(head_diameter=10)
                    )
                    self.apply(
                        profile,
                        orientation="wall",
                        head="counterbore",
                        counterbore=style,
                        diameter=5,
                        **options
                    )
                    self.assertEqual(self.hole.ShapeId, profile)
                    recipe = library.feature_recipe(self.hole)
                    self.assertEqual(recipe["orientation"], "wall")
                    self.assertEqual(recipe["counterbore"], style)
                    self.assertEqual("side_entry" in recipe["params"], style == "polygon")
                    self.assertNotIn("bridge_layers", recipe["params"])
                    self.assertFalse(self.hole.Shape.isInside(App.Vector(15, 15, 1), 1e-6, False))

    def testCeilingCounterbores(self):
        for style in ("offset", "polygon"):
            for count in (2, 3, 4):
                with self.subTest(style=style, count=count):
                    params = (
                        dict(head_diameter=8, head_depth=4)
                        if style == "offset"
                        else dict(sides=8, flats=10, pocket=4)
                    )
                    self.apply(
                        "round",
                        orientation="ceiling",
                        head="counterbore",
                        counterbore=style,
                        diameter=4,
                        bridge_layers=count,
                        **params
                    )
                    end = 6 - count * 0.2
                    (before,) = self.hole.AddSubShape.slice(App.Vector(0, 0, 1), end + 0.1)
                    (after,) = self.hole.AddSubShape.slice(App.Vector(0, 0, 1), end - 0.1)
                    self.assertEqual(len(before.Edges), 2**count)
                    self.assertAlmostEqual(Part.Face(after).Area, 4 * pi, places=5)
        self.apply("round", orientation="floor", head="counterbore", counterbore="offset")
        self.assertNotIn("bridge_layers", library.feature_recipe(self.hole)["params"])

    def testComposedFields(self):
        self.apply("flat_cs", "Add and cut", boss_sides=6)
        for name in (
            "LibraryBossSides",
            "LibraryRoofLift",
            "LibraryRoofSlope",
            "LibraryIncludedAngle",
            "LibraryBoreDiameter",
        ):
            self.assertIn(name, self.hole.PropertiesList)

    def testSelectableHeads(self):
        for profile in ("flat", "tear", "round"):
            with self.subTest(profile=profile):
                plain = self.apply(profile, diameter=4, head="none")
                bored = self.apply(profile, head="counterbore", head_diameter=8, head_depth=3)
                self.assertLess(bored, plain)
                sunk = self.apply(profile, head="countersink", included=90)
                self.assertLess(sunk, plain)
                self.assertGreater(sunk, bored)
                self.assertEqual(self.hole.ShapeId, profile)
                self.assertEqual(self.hole.LibraryHeadType, "Countersink")
                self.assertAlmostEqual(self.hole.LibraryBoreDiameter.Value, 4)
                self.assertAlmostEqual(self.apply(profile, head="none"), plain)
                self.assertAlmostEqual(self.apply(profile, head="counterbore"), bored)

    def testHeadPersistence(self):
        volume = self.apply(
            "tear",
            "Add and cut",
            head="counterbore",
            round_stem=True,
            head_diameter=9,
            head_depth=2.5,
            slope=38,
        )
        with tempfile.TemporaryDirectory() as directory:
            name = str(Path(directory) / "Head.FCStd")
            self.doc.saveAs(name)
            App.closeDocument(self.doc.Name)
            self.doc = App.openDocument(name)
            hole = self.doc.Hole
            hole.touch()
            self.doc.recompute()
            self.assertTrue(hole.isValid(), hole.getStatusString())
            self.assertEqual(hole.ShapeId, "tear")
            self.assertEqual(hole.LibraryHeadType, "Counterbore")
            self.assertTrue(hole.LibraryRoundStem)
            self.assertAlmostEqual(hole.Shape.Volume, volume)

    def testLegacyShape(self):
        self.assertNotIn("flat_round", library.catalog())
        self.hole.ShapeId = "flat_round"
        self.doc.recompute()
        self.assertTrue(self.hole.isValid(), self.hole.getStatusString())
        expected = self.hole.Shape.Volume
        self.assertAlmostEqual(self.apply("flat", head="counterbore", round_stem=True), expected)
        self.assertEqual(self.hole.ShapeId, "flat")
