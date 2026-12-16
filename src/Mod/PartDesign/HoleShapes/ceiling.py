# SPDX-License-Identifier: LGPL-2.1-or-later
"""Construct nested, convex, full-bore bridge openings in local cutter coordinates."""
from math import cos, sin, pi, tan, hypot
from typing import NamedTuple

EPS = 1e-7


def polygon_points(p):
    n = int(p["sides"])
    a = p["flats"]/2
    r = a/cos(pi/n)
    pts = [(r*sin((1-2*i)*pi/n), r*cos((1-2*i)*pi/n)) for i in range(n)]
    lift = p.get("wall_lift", 0)
    if lift:
        half = a*tan(pi/n) - lift*cos(2*pi/n)/sin(2*pi/n)
        if half <= 1e-6:
            half = a*tan(pi/n)
        pts[:2] = [(half, a+lift), (-half, a+lift)]
    return pts


def pocket_points(p):
    pts = polygon_points(p)
    reach = p.get("side_entry", 0)
    if reach:
        # Extend the full slot height to the part edge, including an odd lower vertex.
        end = (len(pts)+1)//2
        pts = [(abs(reach), pts[1][1]), *pts[1:end+1], (abs(reach), pts[end][1])]
        if reach < 0:
            pts = [(-x, y) for x,y in reversed(pts)]
    return pts


def clip(vertices, normal, radius):
    """Intersect a convex opening with the inward side of a tangent bore line."""
    nx, ny = normal
    result = []
    a = vertices[-1]
    da = nx*a[0] + ny*a[1] - radius
    for b in vertices:
        db = nx*b[0] + ny*b[1] - radius
        if (da > EPS and db < -EPS) or (db > EPS and da < -EPS):
            t = da/(da-db)
            result.append((a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])))
        if db <= EPS:
            result.append(b)
        a, da = b, db
    return result


class Plan(NamedTuple):
    openings: tuple
    final_gap: float
    span_bound: float


def plan(p):
    """Each stage is one print layer. No slicer or FreeCAD dependency."""
    r = p["diameter"]/2
    layers = p["bridge_layers"]
    if type(layers) is not int or layers not in (2, 3, 4):
        raise ValueError("Choose 2, 3 or 4 bridge layers")
    if r <= 0 or p["layer"] <= 0:
        raise ValueError("Diameter and layer height must be positive")
    if "flats" in p:
        points = pocket_points(p)
        bound = max(y for x,y in points) - min(y for x,y in points)
    else:
        # Clip these straight-edged masks to the actual circular recess in make_tool.
        bound = p["head_diameter"]
        points = [(bound,bound), (-bound,bound), (-bound,-bound), (bound,-bound)]
    # Across the slot first, never along its open direction. Later spans are
    # inside the strip (2r), then the square (longest diagonal 2r*sqrt(2)).
    openings = []
    for normal in ((1,0), (0,1)):
        nx, ny = normal
        points = clip(clip(points, normal, r), (-nx,-ny), r)
        openings.append(points)
    # Optional third and fourth layers trim the corners to 8 and 16 tangents.
    for count in (4, 8)[:layers-2]:
        for k in range(count):
            angle = (2*k+1)*pi/count
            points = clip(points, (cos(angle),sin(angle)), r)
        openings.append(points)
    gap = max(hypot(x,y) for x,y in points)-r
    end = (p["pocket"] if "flats" in p else p["head_depth"]) + layers*p["layer"]
    if end >= p["depth"]-EPS:
        raise ValueError(f"Allow {len(openings)} bridge layers. Total depth must exceed {end:g} mm")
    return Plan(tuple(openings), gap, bound)
