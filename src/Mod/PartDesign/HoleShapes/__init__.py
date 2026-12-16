# SPDX-License-Identifier: LGPL-2.1-or-later
"""Data-only catalog for PartDesign::Hole. Dimensions belong to the instance."""

from functools import lru_cache
import json
from pathlib import Path

import FreeCAD as App
import Part

from .ceiling import validate_layers
from .hole_specs import (
    FIELDS,
    HEAD_PROFILES,
    HEAD_TYPES,
    COUNTERBORES,
    ORIENTATIONS,
    expand_presets,
    resolve,
    with_head,
)
from .print_holes import frame, make_tool, polygon, prism, split_depth, validate

SHAPES = Path(__file__).resolve().parent / "shapes"


def user_directory():
    return Path(App.getUserAppDataDir()) / "HoleShapes"


@lru_cache(maxsize=4)
def _load(files):
    result = {}
    aliases = {}
    for path, _, _ in files:
        pending = {}
        legacy = {}
        try:
            items = json.loads(path.read_text(encoding="utf-8-sig"))
            for item in expand_presets(items):
                key = item["id"]
                if (
                    not isinstance(key, str)
                    or not key
                    or any(key in table for table in (result, pending, aliases, legacy))
                ):
                    raise ValueError(f"Invalid or duplicate ID {key}")
                if "alias_of" in item:
                    alias = resolve(dict(item, id=item["alias_of"]))
                    validate(alias, alias["params"])
                    legacy[key] = alias
                    continue
                if not isinstance(item.get("label"), str) or not item["label"]:
                    raise ValueError(f"Missing label for {key}")
                recipe = resolve(item)
                validate(recipe, recipe["params"])
                pending[key] = recipe
                for head in recipe.get("head_defaults", {}):
                    option = (
                        with_head(recipe, "counterbore", counterbore="polygon")
                        if head == "polygon"
                        else with_head(recipe, head)
                    )
                    validate(option, option["params"])
                for old_id, options in recipe.get("legacy_heads", {}).items():
                    if any(old_id in table for table in (result, pending, aliases, legacy)):
                        raise ValueError(f"Duplicate ID {old_id}")
                    legacy[old_id] = with_head(recipe, **options)
            result.update(pending)
            aliases.update(legacy)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError) as error:
            if path.parent == SHAPES:
                raise ValueError(f"Invalid shape catalog {path.name}: {error}") from error
            App.Console.PrintError(f"Skipped Hole catalog {path}: {error}\n")
    return result, aliases


def _catalogs():
    """Refresh on file changes. Never import code from a user catalog."""
    files = []
    for folder in (SHAPES, user_directory()):
        for path in sorted(folder.glob("*.json")):
            try:
                stat = path.stat()
            except FileNotFoundError:
                # A user catalog can be replaced while the folder is scanned.
                continue
            files.append((path, stat.st_mtime_ns, stat.st_size))
    return _load(tuple(files))


def catalog():
    return _catalogs()[0]


def lookup(key):
    shapes, aliases = _catalogs()
    try:
        return shapes[key] if key in shapes else aliases[key]
    except KeyError as error:
        raise ValueError(
            f"Missing Hole shape '{key}'. Restore its JSON file in {user_directory()}"
        ) from error


def fields(recipe, operation):
    result = {k: FIELDS[k] for k in recipe["params"]}
    if operation == "Add and cut":
        for name in ("boss_diameter", "boss_height", "boss_sides"):
            result[name] = FIELDS[name]
    if "angle" in recipe["placement"] or operation == "Add and cut":
        result["angle"] = FIELDS["angle"]
    return result


def prop(field):
    return "Library" + field.property


def ensure_dimension(feature, field, value):
    """Create the typed property before a native expression editor binds to it."""
    name = prop(field)
    if hasattr(feature, name):
        return False
    feature.addProperty("App::Property" + field.kind, name, "Shape dimensions", field.label)
    setattr(feature, name, value)
    return True


def field_default(feature, recipe, key, field):
    # Preserve the original four-layer samples until an explicit count is saved.
    if (
        key == "bridge_layers"
        and feature.ShapeId in (recipe["id"], "ceiling")
        and hasattr(feature, "LibraryLineWidth")
    ):
        return 4
    if key == "wall_lift" and feature.ShapeId == "wall" and hasattr(feature, "LibraryRoofLift"):
        return feature.LibraryRoofLift.Value
    return recipe["params"].get(key, field.default)


def settings(feature, recipe, operation):
    result = {}
    for key, field in fields(recipe, operation).items():
        default = field_default(feature, recipe, key, field)
        value = getattr(feature, prop(field), default)
        result[key] = getattr(value, "Value", value)
    return result


def feature_recipe(feature):
    """Old IDs carry the head implicitly until the user edits that Hole."""
    base = lookup(feature.ShapeId or "round")
    if (
        base["id"] != feature.ShapeId
        or base["profile"] not in HEAD_PROFILES
        or not hasattr(feature, "LibraryHeadType")
    ):
        return base
    head = feature.LibraryHeadType.lower()
    orientation = getattr(feature, "LibraryOrientation", base["orientation"]).lower()
    style = getattr(feature, "LibraryCounterboreStyle", base["counterbore"]).lower()
    stem = (
        head == "counterbore"
        and style == "offset"
        and base["profile"] != "round"
        and getattr(feature, "LibraryRoundStem", False)
    )
    return with_head(
        base, None if head == "none" else head, stem, orientation=orientation, counterbore=style
    )


def configure(
    feature,
    key,
    operation=None,
    *,
    orientation=None,
    head=None,
    counterbore=None,
    round_stem=None,
    **changes,
):
    """Use from the task panel or scripts. Do not modify the document in execute()."""
    recipe = None
    if key:
        recipe = feature_recipe(feature) if key == feature.ShapeId else lookup(key)
    if operation is None:
        operation = recipe["operation"] if recipe else "Subtraction"
    if operation not in feature.getEnumerationsOfProperty("Operation"):
        raise ValueError(f"Invalid Hole operation {operation}")
    if recipe:
        if any(v is not None for v in (head, round_stem, orientation, counterbore)):
            selected = recipe.get("head") if head is None else head.lower()
            selected = None if selected in ("", "none") else selected
            style = counterbore or recipe["counterbore"]
            if round_stem is None:
                round_stem = (
                    selected == "counterbore"
                    and style == "offset"
                    and recipe.get("round_stem", False)
                )
            recipe = with_head(
                recipe, selected, round_stem, orientation=orientation, counterbore=style
            )
        if "wall_lift" in recipe["params"] and "lift" in changes and recipe["profile"] == "round":
            changes["wall_lift"] = changes.pop("lift")
    apply_recipe(feature, recipe, operation, changes)


def apply_recipe(feature, recipe, operation, changes):
    """Apply a resolved selection without re-reading the catalog for each dimension."""
    key = recipe["id"] if recipe else ""
    schema = fields(recipe, operation) if recipe else {}
    properties = set(feature.PropertiesList)
    expressions = {path for path, _ in feature.ExpressionEngine}

    def assign(name, value):
        if name in expressions:
            return
        current = getattr(feature, name)
        if getattr(current, "Value", current) != value:
            setattr(feature, name, value)

    if "bridge_layers" in schema and "bridge_layers" in changes:
        validate_layers(changes["bridge_layers"])
    if changes.keys() - schema.keys():
        raise ValueError(f"Unexpected shape parameters {changes.keys() - schema.keys()}")
    names = {prop(f) for f in schema.values()}
    if recipe and recipe["profile"] in HEAD_PROFILES:
        for name, label, choices, value in (
            ("LibraryHeadType", "Head type", ("none", *HEAD_TYPES), recipe.get("head") or "none"),
            ("LibraryOrientation", "Orientation", ORIENTATIONS, recipe["orientation"]),
            ("LibraryCounterboreStyle", "Counterbore", COUNTERBORES, recipe["counterbore"]),
        ):
            if name not in properties:
                feature.addProperty("App::PropertyEnumeration", name, "Shape dimensions", label)
                setattr(feature, name, [s.capitalize() for s in choices if s != "custom"])
            assign(name, value.capitalize())
            if name != "LibraryCounterboreStyle" or recipe.get("head") == "counterbore":
                names.add(name)
        if (
            recipe.get("head") == "counterbore"
            and recipe["counterbore"] == "offset"
            and recipe["profile"] != "round"
        ):
            if "LibraryRoundStem" not in properties:
                feature.addProperty(
                    "App::PropertyBool", "LibraryRoundStem", "Shape dimensions", "Round stem"
                )
            assign("LibraryRoundStem", recipe.get("round_stem", False))
            names.add("LibraryRoundStem")
    for name in feature.PropertiesList:
        if name.startswith("Library") and feature.getGroupOfProperty(name) == "Shape dimensions":
            hidden = name not in names
            if hidden != ("Hidden" in feature.getEditorMode(name)):
                feature.setEditorMode(name, 2 if hidden else 0)
    for k, field in schema.items():
        name = prop(field)
        value = changes.get(k, field_default(feature, recipe, k, field))
        if ensure_dimension(feature, field, value):
            continue
        if key != feature.ShapeId or k in changes:
            assign(name, value)
    assign("Operation", operation)
    assign("ShapeId", key)
    if "Hidden" not in feature.getEditorMode("Operation"):
        feature.setEditorMode("Operation", 2)


def build(recipe, operation, values, *, side_type="One side", depth2=0):
    """The sketch plane is the seating face. Positive Z points out of the body."""
    params = {k: values[k] for k in recipe["params"]}
    params["depth"], back = split_depth(params["depth"], side_type, depth2)
    tool = make_tool(recipe, params, back_depth=back)
    if operation == "Union":
        return tool.mirror(App.Vector(), App.Vector(0, 0, 1)), None
    if operation != "Add and cut":
        return None, tool
    height = values["boss_height"]
    diameter = values["boss_diameter"]
    sides = int(values["boss_sides"])
    if not (
        height > 0 and diameter > params.get("diameter", 0) and (sides == 0 or 3 <= sides <= 1000)
    ):
        raise ValueError("Use a positive boss height, a wider boss and either 0 or 3–1000 sides")
    if sides:
        wire = polygon({"sides": sides, "flats": diameter})
        boss = prism(wire, height)
        boss.translate(App.Vector(0, 0, height))
    else:
        boss = Part.makeCylinder(diameter / 2, height)
    tool.translate(App.Vector(0, 0, height))
    return boss, tool


def side_settings(feature):
    """Older loaded Hole modules expose only the forward depth."""
    mode = getattr(feature, "SideType", "One side")
    return mode, feature.Depth2.Value if mode == "Two sides" else 0.0


def prototypes(feature, nx, ny, nz):
    """Return oriented, unplaced tools to Hole::findHoles."""
    operation = feature.Operation
    recipe = feature_recipe(feature)
    values = settings(feature, recipe, operation)
    if not feature.ShapeId:
        values.update(diameter=feature.Diameter.Value, depth=feature.Depth.Value)
    rotation = frame((0, 0, 0), (nx, ny, nz), values.get("angle", 0))
    mode, back = side_settings(feature)
    tools = build(recipe, operation, values, side_type=mode, depth2=back)
    for tool in tools:
        if tool is not None:
            tool.Placement = rotation.multiply(tool.Placement)
    return tools
