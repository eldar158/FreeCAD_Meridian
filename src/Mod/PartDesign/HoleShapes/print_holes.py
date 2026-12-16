# SPDX-License-Identifier: LGPL-2.1-or-later
"""Hole prototypes. Local +Y points up and -Z cuts into the part."""

from math import cos, sin, tan, radians, sqrt, isfinite

import FreeCAD as App
import Part
from .hole_specs import FIELDS, head_depth
from .ceiling import EPS, bridge_openings, polygon_points, pocket_points, validate_layers

V = App.Vector


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def validate(recipe, p):
    kind = recipe["profile"]
    head = recipe.get("head")
    required = set(recipe["params"])
    require(set(p) == required, f"Check parameter names: {sorted(set(p) ^ required)}")
    for key, value in p.items():
        require(
            type(value) in (int, float)
            and isfinite(value)
            and (
                key == "side_entry" or (value >= 0 if key in ("lift", "wall_lift") else value > 0)
            ),
            f"Invalid {FIELDS[key].label}",
        )
    if "flats" in p:
        n = p["sides"]
        require(int(n) == n and 3 <= n <= 1000, "Use an integer side count of 3–1000")
        require(p["diameter"] < p["flats"], "Bore must fit inside the polygon")
        require(p["pocket"] < p["depth"], "Increase total depth")
        if p.get("side_entry"):
            limit = max(x for x, y in polygon_points(p))
            require(
                abs(p["side_entry"]) > limit + 1e-6,
                f"Side reach must exceed {limit:.3f} mm and reach the outside edge",
            )
    if "layer" in p:
        count = p["bridge_layers"]
        validate_layers(count)
        end = (p["pocket"] if "flats" in p else p["head_depth"]) + count * p["layer"]
        require(
            end < p["depth"] - EPS,
            f"Allow {count} bridge layers. Total depth must exceed {end:g} mm",
        )
    if kind in ("tear", "flat"):
        require(0 < p["slope"] < 90, "Slope must be between 0 and 90 degrees")
        if kind == "flat":
            require(
                p["lift"] < p["diameter"] / 2 * (1 / cos(radians(p["slope"])) - 1),
                "Lift reaches the point. Reduce lift or increase slope",
            )
    if kind == "chord":
        require(p["chord"] < p["diameter"], "Flat width must be smaller than diameter")
    if kind == "outline":
        pts = recipe["points"]
        require(
            len(pts) >= 3 and all(len(xy) == 2 and all(isfinite(v) for v in xy) for xy in pts),
            "Supply at least three finite XY pairs",
        )
    if head and "head_diameter" in p:
        require(p["head_diameter"] > p["diameter"], "Head must be wider than bore")
        require(0 < p.get("included", 90) < 180, "Included angle must be between 0 and 180")
        require(head_depth(p) < p["depth"], "Head consumes the full depth")


def outline(points, z=0):
    pts = [V(x, y, z) for x, y in points]
    return Part.makePolygon(pts + pts[:1])


def polygon(p):
    return outline(pocket_points(p))


def roof_top(kind, p, r):
    """Return the right arc endpoint and roof corners for the solid and diagram."""
    if kind == "chord":
        x = p["chord"] / 2
        bore = p["diameter"] / 2
        y = sqrt(bore * bore - x * x) + (r - bore)
        x = sqrt(max(0, r * r - y * y))
        cap = []
    else:
        a = radians(p["slope"])
        x, y = r * sin(a), r * cos(a)
        peak = r / cos(a)
        if kind == "flat":
            h = r + p["lift"]
            w = (peak - h) / tan(a)
            cap = [(w, h), (-w, h)]
        else:
            cap = [(0, peak)]
    return x, y, cap


def roof(kind, p, r, z=0):
    if kind == "round":
        return Part.Wire([Part.makeCircle(r, V(0, 0, z))])
    x, y, cap = roof_top(kind, p, r)
    left, right = V(-x, y, z), V(x, y, z)
    arc = Part.Arc(left, V(0, -r, z), right).toShape()
    path = [right, *(V(u, v, z) for u, v in cap), left]
    return Part.Wire([arc] + [Part.makeLine(u, v) for u, v in zip(path, path[1:])])


def prism(wire, depth):
    face = Part.Face(wire)
    require(face.isValid(), "Invalid outline. Check for crossing edges")
    return face.extrude(V(0, 0, -depth))


def split_depth(depth, side_type, depth2):
    if side_type == "Symmetric":
        return depth / 2, depth / 2
    if side_type == "Two sides":
        require(depth2 > 0 and isfinite(depth2), "Side 2 depth must be positive")
        return depth, depth2
    return depth, 0


def make_tool(recipe, p, *, back_depth=0):
    validate(recipe, p)
    kind = recipe["profile"]
    depth = p["depth"]
    if not recipe.get("head"):
        # A straight bore needs only one extrusion, even across the sketch plane.
        if kind == "outline":
            wire = outline(
                [(x * p["width"] / 2, y * p["height"] / 2) for x, y in recipe["points"]], back_depth
            )
        else:
            wire = roof(kind, p, p["diameter"] / 2, back_depth)
        tool = prism(wire, depth + back_depth)
    elif recipe["head"] == "counterbore":
        poly = "flats" in p
        shoulder = p["pocket"] if poly else p["head_depth"]
        wire = polygon(p) if poly else roof(kind, p, p["head_diameter"] / 2)
        pocket = prism(wire, shoulder)
        pieces = []
        if "layer" in p:
            for points in bridge_openings(p):
                layer = prism(outline(points, -shoulder), p["layer"])
                if not poly:
                    limit = Part.makeCylinder(
                        p["head_diameter"] / 2, p["layer"], V(0, 0, -shoulder), V(0, 0, -1)
                    )
                    layer = layer.common(limit)
                pieces.append(layer)
                shoulder += p["layer"]
        stem = "round" if recipe.get("round_stem") else kind
        if stem == "round":
            # Start at the shared face to leave the straight bridge edges intact.
            bore = Part.makeCylinder(
                p["diameter"] / 2, depth - shoulder, V(0, 0, -shoulder), V(0, 0, -1)
            )
        else:
            # Continue the full bore through the pocket even when the roof
            # protrudes beyond a polygon flat.
            bore = prism(roof(stem, p, p["diameter"] / 2), depth)
        pieces.append(bore)
        if back_depth:
            pieces.append(prism(roof(stem, p, p["diameter"] / 2), -back_depth))
        tool = pocket.fuse(pieces)
    else:
        r = p["diameter"] / 2
        d = head_depth(p)
        inner = roof(kind, p, r, -d)
        outer = roof(kind, p, p["head_diameter"] / 2)
        recess = Part.makeLoft([outer, inner], True, True)
        pieces = [prism(inner, depth - d)]
        if back_depth:
            pieces.append(prism(roof(kind, p, r), -back_depth))
        tool = recess.fuse(pieces)
    solids = tool.removeSplitter().Solids
    require(len(solids) == 1 and solids[0].isValid() and solids[0].Volume > 0, "Invalid cutter")
    return solids[0]


def frame(position, normal, angle=0):
    # Keep the roof pointing along projected world Z on walls. Use Y on a horizontal face.
    z = V(*normal)
    require(z.Length > 1e-9, "Missing face normal")
    z.normalize()
    up = V(0, 0, 1) if abs(z.z) < 1 - 1e-9 else V(0, 1, 0)
    rot = App.Rotation(V(), up, z, "ZYX").multiply(App.Rotation(V(0, 0, 1), angle))
    return App.Placement(V(*position), rot)
