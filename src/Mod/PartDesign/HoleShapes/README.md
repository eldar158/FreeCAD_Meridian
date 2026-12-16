# External shapes for PartDesign Hole

Select a sketch with circles or points and start **Part Design → Hole**. Choose an orientation below **Profile and Placement**. The folder button opens the user's `HoleShapes` directory under `App.getUserAppDataDir()`. Place UTF-8 JSON files there, then reopen the task panel. Shipped definitions live in [shapes/meridian.json](shapes/meridian.json).

The document retains the shape ID, operation, instance dimensions, sketch, and FreeCAD's usual generated geometry and pattern tools. It contains no JSON recipe or catalog path. Recomputing a touched Hole resolves the ID again. Changing the external outline can therefore update existing models. Changing a default leaves existing instance dimensions intact. Give incompatible revisions different IDs and share custom JSON files with the model. Missing IDs raise an error on recompute. A cached solid may still be visible until then.

## Side type

In **Profile and Placement**, choose **One side** for the original behavior, **Symmetric** for a total depth split evenly about the start plane, or **Two sides** for independent depths. For example, 16 mm symmetric cuts 8 mm in each direction. A sketch offset or reference moves the plane for both directions. Reverse direction swaps the two directions.

Only the main hole continues behind the plane. The head, polygon pocket, side entry and bridge layers start on side 1 and must fit within its depth. On an internal plane this creates an internal recess. Standard hole uses its drill point and taper on both ends and models threads on side 1.

For scripts, set `hole.SideType` to the corresponding English option. Set `hole.Depth2` for **Two sides**. The first depth is `hole.Depth` for standard holes or `hole.LibraryTotalDepth` for catalog shapes.

## Dimensions and expressions

Select a dimension and press `=`, or click its formula button, to open FreeCAD's expression editor. For example, set **Inscribed diameter** to `LibraryBoreDiameter + 4 mm`. Whole-number fields such as polygon sides also accept expressions.

An expression on **Side entry** sets both reach and direction. Positive values open right, negative values open left and zero closes the slot. Remove the expression to use the direction selector again. A zigzag in the drawing shortens the displayed slot only. The cutter uses the full reach.

## Head type

**Ceiling** and **Floor** use round bores. **Wall** offers Round, Pointed, Flat top and Chord. These are print orientations. The sketch plane still positions the feature. Choose **None**, **Counterbore** or **Countersink** under **Head type**.

- **Offset** enlarges the bore outline to the head diameter. **Round stem** keeps a shaped recess over a round bore.
- **Polygon** adds sides, inscribed diameter, pocket depth and side entry. Wall pockets have their own top lift, independent of the bore's roof lift.
- **Countersink** uses head diameter and included angle. The panel calculates the depth.

The head is an option on the selected shape. Switching it preserves the bore dimensions. The old flat and pointed head IDs still resolve for existing documents. User shapes based on these three profiles automatically get the same choices. Optional `head_defaults` in a catalog provide initial values for the head dimensions.

## Example user catalog

Save the following as `shop.json` in the user shape folder. IDs must be unique across files. Each file contains an array. A malformed file or duplicate ID skips that user file and reports the error in Report view.

```json
[
  {
    "id": "shop.square.entry.v1",
    "label": "Square with left entry",
    "profile": "floor",
    "params": {"sides": 4, "diameter": 4.4, "flats": 8, "side_entry": -12}
  },
  {
    "id": "shop.flat.v1",
    "label": "Shop flat roof",
    "profile": "flat",
    "params": {"slope": 40, "lift": 0.2},
    "head_defaults": {
      "counterbore": {"head_diameter": 9, "head_depth": 3},
      "countersink": {"head_diameter": 10, "included": 82}
    }
  },
  {
    "id": "shop.tab.v1",
    "label": "Chamfered tab",
    "profile": "outline",
    "points": [[-1,-1], [1,-1], [1,0.5], [0.5,1], [-1,1]],
    "params": {"width": 10, "height": 5, "depth": 3}
  }
]
```

Each outline point is multiplied by half the width and half the height. The last point connects back to the first. Use simple polygons without crossed edges. Shape files contain data only. To add a new parametric geometry algorithm, declare its component dependencies in `hole_specs.py` and its geometry in `print_holes.py`.

## Dimensions and placement

Edit the values beside the drawing. The section shows bore and recess sizes, depth, the countersink angle and any raised boss. For polygon pockets, choose the side entry direction and reach beside the entry profile. The marker points to the outer end of the slot, beyond the break on long entries. Select an editor to highlight its dimension line. The drawings are schematic, with small transitions enlarged for readability. Check the solid preview for exact proportions. Printing settings and any remaining dimensions appear below the drawings.

- Lengths use millimetres and angles use degrees. The task panel merges the fields required by the profile, head, entry and operation. The sketch locates each center. Rotation turns the profile about its axis. On a vertical wall the default roof points toward body-local +Z. On horizontal faces it points toward +Y.
- All currently shipped shapes cut into the body. The catalog specifies the operation. It defaults to `Subtraction`. Future profiles can declare `"operation": "Union"` or `"operation": "Add and cut"`. Existing additive or combined features keep their operation when you edit dimensions. Selecting another shape uses that shape's operation.
- Polygon pockets keep the selected center bore. Set side reach past the outside edge to open the slot. Positive reach goes right and negative goes left before rotation. Zero keeps the pocket closed.
- Both ceiling counterbores have 2 bridge layers by default. The first two form a strip and then a square around the bore. Choose 3 or 4 to trim the corners to eight or sixteen sides. Each adds one layer height above the recess. Existing native ceiling holes without a saved count use 4 to match the original samples. Inspect the surrounding material and bridge direction in the slicer.
- Select Standard hole for the original drill, thread and depth settings. Library shapes use their own total depth.

## Python

```python
from PartDesign import HoleShapes
HoleShapes.configure(hole, "tear", orientation="wall", head="counterbore",
                     counterbore="polygon", diameter=5, sides=6, flats=10,
                     pocket=4, side_entry=-14, depth=18)
hole.Document.recompute()

HoleShapes.configure(hole, "round", orientation="ceiling", head="counterbore",
                     counterbore="offset", diameter=5, head_diameter=9,
                     head_depth=3, layer=0.2, bridge_layers=2, depth=18)
hole.Document.recompute()
```
