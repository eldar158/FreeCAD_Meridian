# SPDX-License-Identifier: LGPL-2.1-or-later
"""Shared parameter declarations for the Hole catalog and task panel."""

from math import radians, tan
from typing import NamedTuple


class Field(NamedTuple):
    label: str
    property: str
    kind: str
    default: float


FIELDS = {
    "angle": Field("Rotation", "Rotation", "Angle", 0),
    "boss_diameter": Field("Boss diameter", "BossDiameter", "Length", 16),
    "boss_height": Field("Boss height", "BossHeight", "Length", 4),
    "boss_sides": Field("Boss sides (0 round)", "BossSides", "Integer", 0),
    "diameter": Field("Bore diameter", "BoreDiameter", "Length", 4.6),
    "depth": Field("Total depth", "TotalDepth", "Length", 16),
    "flats": Field("Inscribed diameter", "InscribedDiameter", "Length", 10.3),
    "sides": Field("Sides", "Sides", "Integer", 6),
    "pocket": Field("Pocket depth", "PocketDepth", "Length", 4),
    "lift": Field("Roof lift", "RoofLift", "Length", 0.2),
    "wall_lift": Field("Pocket lift", "PocketLift", "Length", 0.2),
    "layer": Field("Layer height", "LayerHeight", "Length", 0.2),
    "bridge_layers": Field("Bridge layers", "BridgeLayers", "Integer", 2),
    "side_entry": Field("Side entry", "EntryReach", "Distance", 0),
    "slope": Field("Slope from horizontal", "RoofSlope", "Angle", 45),
    "chord": Field("Flat width", "ChordWidth", "Length", 2.8),
    "head_diameter": Field("Head diameter", "HeadDiameter", "Length", 7.8),
    "head_depth": Field("Head depth", "HeadDepth", "Length", 4.8),
    "included": Field("Included angle", "IncludedAngle", "Angle", 90),
    "width": Field("Width", "OutlineWidth", "Length", 10),
    "height": Field("Height", "OutlineHeight", "Length", 10),
}


class Component(NamedTuple):
    requires: tuple = ()
    fields: tuple = ()
    angle: bool = False


# Dependencies can be shared. A counterbore and a roof both need the same bore.
COMPONENTS = {
    "bore": Component((), ("diameter", "depth")),
    "polygon": Component(("bore",), ("sides", "flats", "pocket"), True),
    "entry": Component(("polygon",), ("side_entry",), True),
    "bridge": Component((), ("layer", "bridge_layers")),
    "wall_lift": Component((), ("wall_lift",)),
    "lift": Component((), ("lift",)),
    "roof": Component(("bore",), ("slope",), True),
    "round": Component(("bore",)),
    "flat": Component(("roof", "lift")),
    "tear": Component(("roof",)),
    "chord": Component(("bore",), ("chord",), True),
    "outline": Component((), ("width", "height", "depth"), True),
    "head": Component(("bore",), ("head_diameter",)),
    "counterbore": Component(("head",), ("head_depth",)),
    "countersink": Component(("head",), ("included",)),
}
HEAD_PROFILES = ("round", "tear", "flat", "chord")
ORIENTATIONS = {
    "ceiling": ("round",),
    "wall": HEAD_PROFILES,
    "floor": ("round",),
    "custom": ("outline",),
}
HEAD_TYPES = ("counterbore", "countersink")
COUNTERBORES = ("offset", "polygon")


def components(recipe):
    """Expand a supported profile and its options in dependency order."""
    profile, head = recipe["profile"], recipe.get("head")
    orientation = recipe["orientation"]
    if profile not in ORIENTATIONS.get(orientation, ()):
        raise ValueError(f"Unsupported {profile} bore on {orientation}")
    if head is not None and (head not in HEAD_TYPES or profile not in HEAD_PROFILES):
        raise ValueError("Unsupported head/profile combination")
    style = recipe.get("counterbore", "offset")
    if style not in COUNTERBORES:
        raise ValueError("Unknown counterbore style")
    if recipe.get("round_stem") and (head != "counterbore" or style != "offset"):
        raise ValueError("A round stem requires an offset counterbore")
    result = {}

    def add(name):
        if name not in result:
            part = COMPONENTS[name]
            for dependency in part.requires:
                add(dependency)
            result[name] = part

    add(profile)
    if head == "counterbore" and style == "polygon":
        add("entry")
        if orientation == "wall":
            add("wall_lift")
    elif head:
        add(head)
    if head == "counterbore" and orientation == "ceiling":
        add("bridge")
    return result


def parameter_fields(parts):
    return {key: FIELDS[key] for part in parts.values() for key in part.fields}


def with_head(base, head, round_stem=False, *, orientation=None, counterbore="offset"):
    """Compose a head with the profile, discarding dimensions of inactive components."""
    recipe = dict(
        base,
        head=head,
        round_stem=round_stem,
        orientation=orientation or base["orientation"],
        counterbore=counterbore,
    )
    schema = parameter_fields(components(recipe))
    params = {k: v for k, v in base["params"].items() if k in schema}
    option = "polygon" if head == "counterbore" and counterbore == "polygon" else head
    params.update(base.get("head_defaults", {}).get(option, {}))
    return resolve(dict(recipe, params=params))


def expand_presets(items):
    """Variants inherit the profile's settings before component defaults are filled."""
    for item in items:
        base = dict(item)
        variants = base.pop("variants", [])
        yield base
        for variant in variants:
            if "id" not in variant or "label" not in variant:
                raise ValueError("Each variant needs an id and label")
            params = {**base.get("params", {}), **variant.get("params", {})}
            yield {**base, **variant, "params": params}


def resolve(recipe):
    """Overlay only the preset's custom values. Do not accept unused dimensions."""
    recipe = dict(recipe)
    profile = recipe["profile"]
    if profile in ("floor", "wall", "ceiling"):  # Legacy polygon presets
        recipe.update(
            profile="round", orientation=profile, head="counterbore", counterbore="polygon"
        )
    recipe.setdefault(
        "orientation",
        "custom" if profile == "outline" else "floor" if profile == "round" else "wall",
    )
    recipe.setdefault("counterbore", "offset")
    operation = recipe.get("operation", "Subtraction")
    if operation not in ("Subtraction", "Union", "Add and cut", "Common"):
        raise ValueError(f"Invalid shape operation {operation}")
    parts = components(recipe)
    schema = parameter_fields(parts)
    overrides = dict(recipe.get("params", {}))
    if profile == "wall" and "lift" in overrides:
        overrides["wall_lift"] = overrides.pop("lift")
    if recipe["orientation"] == "ceiling":
        overrides.pop("span_limit", None)  # Retired option in older catalogs.
        overrides.pop("line_width", None)
    extra = overrides.keys() - schema.keys()
    if extra:
        raise ValueError(f"Unused parameters: {sorted(extra)}")
    params = {k: overrides.get(k, field.default) for k, field in schema.items()}
    placement = ["position"]
    if any(part.angle for part in parts.values()) or "angle" in recipe.get("placement", []):
        placement.append("angle")
    return {**recipe, "params": params, "placement": placement, "operation": operation}


def head_depth(p):
    if "head_depth" in p:
        return p["head_depth"]
    return (p["head_diameter"] - p["diameter"]) / (2 * tan(radians(p["included"] / 2)))
