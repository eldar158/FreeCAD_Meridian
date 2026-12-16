# SPDX-License-Identifier: LGPL-2.1-or-later
"""Editable dimensions flanking the section and end views of a library Hole."""

from math import atan2, cos, radians, sin, pi, tan

import FreeCAD as App
from PySide import QtCore as C, QtGui as G, QtWidgets as W

from .ceiling import pocket_points
from .hole_specs import head_depth
from .print_holes import roof_top

Point = C.QPointF


def tr(text):
    return App.Qt.translate("PartDesignGui::TaskHoleParameters", text)


def clamp(value, low, high):
    return max(low, min(value, high))


def roof_outline(kind, values, radius):
    """Sample the lower circular arc and close it with the same roof as the tool."""
    x, y, corners = roof_top(kind, values, radius)
    start = atan2(y, x)
    angles = (start - (pi + 2 * start) * i / 72 for i in range(73))
    return [(radius * cos(a), radius * sin(a)) for a in angles] + corners[::-1]


def pocket_preview(values, points):
    """Show both ends of a long slot with a matching pair of break lines."""
    reach = values.get("side_entry", 0)
    width = values["flats"]
    if abs(reach) <= width:
        return points, ()
    # The first and last points are the mouth corners. Keep the cut clear
    # of the bore and rotate both pieces together in the profile view.
    unit = width if reach > 0 else -width
    y0, y1 = points[0][1], points[-1][1]
    zigzag = [(0, 0), (0.05, 0.18), (-0.05, 0.32), (0.05, 0.68), (-0.05, 0.82), (0, 1)]
    edge = [((0.59 + dx) * unit, y1 + (y0 - y1) * t) for dx, t in zigzag]
    mouth = [
        (0.96 * unit, y0),
        *((x + 0.15 * unit, y) for x, y in reversed(edge)),
        (0.96 * unit, y1),
    ]
    return [*points[1:-1], *edge], mouth


class StandardSidesDiagram(W.QWidget):
    """Section between the existing native Hole dimension editors."""

    def __init__(self, standard, feature, sides):
        super().__init__(standard)
        self.hide()
        self.setObjectName("HoleSidesDiagram")
        self.feature = feature
        self.original = standard.findChild(W.QWidget, "cutDiagram")
        self.sink = standard.findChild(W.QWidget, "HoleCutCountersinkAngle")
        self.editors = {
            name: standard.findChild(W.QWidget, name)
            for name in (
                "Depth",
                "Depth2",
                "Diameter",
                "HoleCutDiameter",
                "HoleCutDepth",
                "DrillPointAngle",
            )
        }
        row = next(
            row for row in standard.findChildren(W.QHBoxLayout) if row.indexOf(self.original) >= 0
        )
        em = self.fontMetrics().height()
        self.setFixedWidth(round(5.4 * em))
        self.setMinimumHeight(9 * em)
        for control in standard.findChildren(W.QComboBox):
            control.currentIndexChanged.connect(self.update)
        for control in standard.findChildren(W.QCheckBox):
            control.toggled.connect(self.update)
        for control in standard.findChildren(W.QLineEdit):
            control.textChanged.connect(self.update)
        sides.currentIndexChanged.connect(self.set_side)
        row.insertWidget(row.indexOf(self.original), self)
        self.set_side(sides.currentIndex())

    def set_side(self, index):
        self.original.setVisible(index == 0)
        self.setVisible(index != 0)
        self.update()

    def paintEvent(self, event):
        h = self.feature
        painter = G.QPainter(self)
        try:
            painter.setRenderHint(G.QPainter.Antialiasing)
            w, bottom = self.width() / 2, self.height() - 16
            painter.translate(w, 0)
            top = 7
            total = bottom - top
            sym = h.SideType == "Symmetric"
            through = h.DepthType == "ThroughAll"
            fraction = 0.5 if sym else h.Depth2.Value / max(0.01, h.Depth2.Value + h.Depth.Value)
            start = top + total * clamp(fraction, 0.26, 0.54)
            head = h.HoleCutType != "None"
            sink = head and not self.sink.isHidden()
            r = w * (0.24 if head else 0.32)
            rim = w * 0.60
            tip = r * 0.65 if h.DrillPoint == "Angled" and not through else 0
            taper = clamp((h.TaperedAngle.Value - 90) / 30, -0.55, 0.4) if h.Tapered else 0
            end = r * (1 + taper)
            wall = [(0, top), (end, top + tip), (r, start)]
            if head:
                cut = start + (bottom - start) * 0.24
                wall.append((rim, start))
                if not sink or h.HoleCutType == "Counterdrill":
                    wall.append((rim, cut))
                wall.append((r, cut + (8 if h.HoleCutType == "Counterdrill" else 0)))
            wall.extend([(end, bottom - tip), (0, bottom)])
            painter.setPen(C.Qt.NoPen)
            painter.setBrush(self.palette().windowText().color())
            painter.setOpacity(0.68)
            painter.drawPolygon(
                G.QPolygonF(
                    [Point(x, y) for x, y in wall] + [Point(-x, y) for x, y in reversed(wall)]
                )
            )
            painter.setOpacity(1)
            painter.setPen(G.QPen(self.palette().highlight().color(), 1.5, C.Qt.DashLine))
            painter.drawLine(Point(-0.74 * w, start), Point(0.74 * w, start))

            def guide(name, points):
                editor = self.editors[name]
                color = self.palette().highlight() if editor.hasFocus() else self.palette().mid()
                painter.setPen(G.QPen(color, 1.4))
                painter.drawPolyline(G.QPolygonF([Point(x, y) for x, y in points]))

            def depth(name, y0, y1):
                x = 0.76 * w
                guide(name, [(x - 5, y0), (x, y0), (x, y1), (x - 5, y1)])
                guide(name, [(x, (y0 + y1) / 2), (w, (y0 + y1) / 2)])

            allowance = 0 if h.DrillForDepth else tip
            if not sym:
                depth("Depth2", top + allowance, start)
            if not through:
                depth("Depth", top + allowance if sym else start, bottom - allowance)
            guide(
                "Diameter",
                [
                    (-r, bottom + 3),
                    (-r, bottom + 8),
                    (r, bottom + 8),
                    (r, bottom + 3),
                    (r, bottom + 8),
                    (w, bottom + 8),
                ],
            )
            if head:
                guide(
                    "HoleCutDiameter",
                    [
                        (-w, start - 6),
                        (-rim, start - 6),
                        (-rim, start - 2),
                        (-rim, start - 6),
                        (rim, start - 6),
                        (rim, start - 2),
                    ],
                )
                if not sink or h.HoleCutType == "Counterdrill":
                    guide(
                        "HoleCutDepth",
                        [(-rim - 2, start), (-0.80 * w, start), (-0.80 * w, cut), (-rim - 2, cut)],
                    )
            if tip:
                guide("DrillPointAngle", [(-w, bottom - 2 * tip), (-end - 2, bottom - tip)])
        finally:
            painter.end()


class DimensionView(W.QWidget):
    """Each control is the actual parameter editor. Leaders follow its position."""

    @classmethod
    def create(cls, recipe, operation, editors):
        # Assign each available dimension once, leaving additional settings in the form.
        left = [
            k
            for k in ("boss_diameter", "head_diameter", "flats", "head_depth", "included", "pocket")
            if k in editors
        ]
        right = [k for k in ("depth2", "boss_height", "depth", "diameter") if k in editors]
        if not left and "diameter" in right:
            left.append("diameter")
            right.remove("diameter")
        if left or "diameter" in editors or "depth2" in editors:
            yield cls(recipe, operation, editors, left, right, "Section")

        left = [k for k in ("wall_lift", "lift", "chord", "sides", "width") if k in editors]
        right = [k for k in ("slope", "height") if k in editors]
        if (left or right) and "angle" in editors:
            if not left:
                left.append("angle")
            elif not right:
                right.append("angle")
        if "side_entry" in editors:
            right.append("side_entry")
        if left or right:
            yield cls(recipe, operation, editors, left, right, "Profile")

    def __init__(self, recipe, operation, editors, left, right, view):
        super().__init__()
        self.setObjectName("Hole" + view + "Diagram")
        self.setToolTip(
            tr("Section through the axis") if view == "Section" else tr("View from the entry face")
        )
        self.recipe, self.operation, self.view = recipe, operation, view
        self.values = {}
        self.controls = {}
        layout = W.QGridLayout(self)
        layout.setContentsMargins(0, 1, 0, 1)
        layout.setSpacing(0)
        em = self.fontMetrics().height()
        layout.setColumnMinimumWidth(1, max(88, round(6.2 * em)))
        polygon = view == "Profile" and "sides" in editors
        layout.setColumnStretch(1, 7 if polygon else 5)
        for column, keys in ((0, left), (2, right)):
            layout.setColumnStretch(column, 4)
            stack = W.QVBoxLayout()
            stack.setSpacing(0)
            stack.addStretch(1)
            for key in keys:
                editor = editors[key]
                label = W.QLabel(editor.accessibleName())
                label.setBuddy(editor)
                # Leave room for the native expression icon as well as the arrows.
                editor.setMinimumWidth(self.fontMetrics().horizontalAdvance("00.00 mm") + 46)
                editor.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
                self.controls[key] = editor
                stack.addWidget(label)
                stack.addSpacing(2)
                if key == "side_entry":
                    direction = editors["entry_direction"]
                    label.setBuddy(direction)
                    stack.addWidget(direction)
                    stack.addSpacing(2)
                stack.addWidget(editor)
                stack.addStretch(2)
                editor.installEventFilter(self)
            layout.addLayout(stack, 0, column)
        rows = max(len(left), len(right))
        self.setMinimumHeight(round(em * max(9 if polygon else 5.8, 4.2 * rows)))
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Minimum)

    def eventFilter(self, obj, event):
        if event.type() in (C.QEvent.FocusIn, C.QEvent.FocusOut):
            self.update()
        return False

    def set_values(self, values):
        self.values = values
        self.update()

    def paintEvent(self, event):
        if not self.values:
            return
        painter = G.QPainter(self)
        try:
            painter.setRenderHint(G.QPainter.Antialiasing)
            box = self.layout().cellRect(0, 1)
            if box.width() < 10:
                return
            self.cx = box.center().x()
            self.half = (box.width() - 8) / 2
            painter.translate(self.cx, 0)
            dark = self.palette().window().color().lightness() < 125
            self.ink = G.QColor("#d4d9de" if dark else "#4d5155")
            self.edge = self.palette().window().color()
            self.guide = G.QColor("#acb6be" if dark else "#747f89")
            self.accent = self.palette().highlight().color()
            self.boss = G.QColor("#628f9f" if dark else "#a0c6d2")
            if self.view == "Section":
                self.section(painter)
            else:
                self.profile(painter)
        except (ValueError, ZeroDivisionError, OverflowError):
            # A dimension can temporarily be invalid while editing.
            # The task panel displays the actual validation message.
            pass
        finally:
            painter.end()

    def line(self, painter, key, *points):
        editor = self.controls.get(key)
        focused = editor is not None and editor.hasFocus()
        painter.setPen(G.QPen(self.accent if focused else self.guide, 1.8 if focused else 1.15))
        painter.drawPolyline(G.QPolygonF([Point(*p) for p in points]))

    def connect_to(self, painter, key, x, y):
        editor = self.controls[key]
        left = editor.x() < self.cx
        endpoint = (editor.geometry().right() + 2 if left else editor.x() - 2) - self.cx
        target = editor.geometry().center().y()
        sign = -1 if left else 1
        # Keep the outer track free for the longest leaders on a stepped section.
        track = 0.81
        if key in ("head_diameter", "flats", "diameter", "included"):
            track = 0.85 if "boss_height" not in self.controls else 0.79
        if key == "boss_diameter":
            track = 0.89
        bend = sign * max(abs(x), self.half * track)
        self.line(
            painter, key, (x, y), (bend, y), (endpoint - sign * 3, target), (endpoint, target)
        )

    def entry_leader(self, painter, corners, extent, slope):
        """Point to the outer edge of the slot, past either break line."""
        editor = self.controls["side_entry"]
        end = editor.x() - self.cx - 2
        height = editor.geometry().center().y()
        (x0, y0), (x1, y1) = corners
        # The mouth runs top to bottom on screen when facing right.
        # Route around the outside when it faces away from the editor.
        if y1 < y0 - 1:
            above = x1 > x0 + 1
            x, y = (x1, y1) if above else (x0, y0)
            track = min(extent) - 5 if above else max(extent) + 5
            self.line(
                painter,
                "side_entry",
                (x, y),
                (x, track),
                (self.half * 0.88, track),
                (end - 3, height),
                (end, height),
            )
        else:
            if y1 - y0 > 1:
                t = clamp((height - y0) / (y1 - y0), 0.2, 0.8)
                # Keep the entry marker clear of the roof's horizontal leader.
                if slope and abs(y0 + t * (y1 - y0) - slope[1]) < 8:
                    t = clamp((slope[1] + 9 - y0) / (y1 - y0), 0.1, 0.94)
            else:
                t = 0.75 if x1 > x0 else 0.25
            x, y = x0 + t * (x1 - x0), y0 + t * (y1 - y0)
            self.connect_to(painter, "side_entry", x, y)
        painter.setBrush(painter.pen().color())
        painter.setPen(G.QPen(self.edge, 1))
        painter.drawEllipse(Point(x, y), 3, 3)
        painter.setBrush(C.Qt.NoBrush)

    def span(self, painter, key, radius, y, sign):
        # Width with two extension marks and a leader running to the editor.
        self.line(
            painter, key, (-radius, y + sign * 4), (-radius, y), (radius, y), (radius, y + sign * 4)
        )
        self.connect_to(painter, key, 0, y)

    def vertical(self, painter, key, x, y0, y1):
        tick = 3 if x < 0 else -3
        if key == "depth" and "boss_height" in self.controls:
            gap = self.controls["boss_height"].geometry().center().y()
            self.line(painter, key, (x + tick, y0), (x, y0), (x, gap - 3))
            self.line(painter, key, (x, gap + 3), (x, y1), (x + tick, y1))
        else:
            self.line(painter, key, (x + tick, y0), (x, y0), (x, y1), (x + tick, y1))
        self.connect_to(
            painter, key, x, clamp(self.controls[key].geometry().center().y(), y0 + 1, y1 - 1)
        )

    def solid(self, painter, points, color):
        painter.setPen(G.QPen(self.edge, 1.35))
        painter.setBrush(color)
        painter.drawPolygon(G.QPolygonF([Point(*p) for p in points]))
        painter.setBrush(C.Qt.NoBrush)

    def axis(self, painter, top, bottom, x=0):
        pen = G.QPen(self.palette().windowText().color(), 1)
        pen.setDashPattern([6, 3, 1, 3])
        painter.setPen(pen)
        painter.drawLine(Point(x, top), Point(x, bottom))

    def section(self, painter):
        v = self.values
        boss = "boss_height" in v
        head = "head_diameter" in v or "flats" in v
        top = 22 if boss and head else 13
        bottom = self.height() - 14
        depth = max(v["depth"], 0.001)
        start = top
        symmetric = v.get("side_type") == "Symmetric"
        if symmetric:
            depth *= 0.5
            top = (start + bottom) / 2
        elif "depth2" in self.controls:
            top += (bottom - start) * clamp(v["depth2"] / (v["depth2"] + depth), 0.25, 0.60)
        height = bottom - top
        diameter = v.get("diameter", v.get("width", 1))
        outer = max(v.get("head_diameter", v.get("flats", diameter)), 0.001)
        width = self.half
        if boss:
            rim = width * clamp(0.68 * outer / max(v["boss_diameter"], 0.001), 0.15, 0.56)
        elif head:
            rim = width * 0.60
        else:
            rim = width * clamp(height * diameter / (2 * depth * width), 0.22, 0.58)
        bore = rim * clamp(diameter / outer, 0.23, 0.78) if head else rim

        if boss:
            base = top + height * clamp(v["boss_height"] / depth, 0.18, 0.85)
            extent = width * 0.68
            self.solid(
                painter, [(-extent, top), (extent, top), (extent, base), (-extent, base)], self.boss
            )
            self.line(painter, None, (-extent - 4, base), (extent + 4, base))
            self.span(painter, "boss_diameter", extent, 5, 1)
            self.vertical(painter, "boss_height", width * 0.76, top, base)
        wall = [(bore, start), (bore, top)] if top > start else []
        wall.append((rim, top))
        if head:
            cut = v["pocket"] if "pocket" in v else head_depth(v)
            shoulder = recess = top + height * clamp(cut / depth, 0.20, 0.72)
            if "included" in v:
                shoulder = top + clamp(
                    (rim - bore) / tan(radians(v["included"] / 2)), 9, height * 0.65
                )
            else:
                wall.append((rim, shoulder))
            if "layer" in v:
                count = v["bridge_layers"]
                step = min(4, (bottom - shoulder) * 0.6 / count)
                for i in range(count):
                    x = rim - (i + 1) * (rim - bore) / (count + 1)
                    wall.extend([(x, shoulder), (x, shoulder + step)])
                    shoulder += step
            wall.append((bore, shoulder))
        wall.append((bore, bottom))
        self.solid(
            painter,
            wall + [(-x, y) for x, y in reversed(wall)],
            self.boss if self.operation == "Union" else self.ink,
        )
        self.axis(painter, 2, self.height() - 2)
        if top > start:
            painter.setPen(G.QPen(self.accent, 1.3, C.Qt.DashLine))
            painter.drawLine(Point(-width * 0.72, top), Point(width * 0.72, top))
            if not symmetric:
                self.vertical(painter, "depth2", width * 0.79, start, top)
        if head:
            self.span(painter, "flats" if "flats" in v else "head_diameter", rim, top - 7, 1)
            if "included" in v:
                # Mark the two sloping sides of the countersink.
                y = (top + shoulder) / 2
                side = (rim + bore) / 2
                path = G.QPainterPath(Point(-side, y))
                path.quadTo(Point(0, y + min(side, shoulder - top)), Point(side, y))
                painter.setPen(
                    G.QPen(self.accent if self.controls["included"].hasFocus() else self.edge, 1.5)
                )
                painter.drawPath(path)
                self.connect_to(painter, "included", -side, y)
            else:
                self.vertical(
                    painter, "pocket" if "pocket" in v else "head_depth", -width * 0.76, top, recess
                )
        self.vertical(
            painter, "depth", width * (0.90 if boss else 0.79), start if symmetric else top, bottom
        )
        if "diameter" in self.controls:
            self.span(painter, "diameter", bore, bottom + 7, -1)

    def profile(self, painter):
        v = self.values
        kind = self.recipe["profile"]
        r = v.get("head_diameter", v.get("diameter", 0)) / 2
        mouth = ()
        if kind == "outline":
            points = [(x * v["width"] / 2, y * v["height"] / 2) for x, y in self.recipe["points"]]
        elif "sides" in v:
            pocket = pocket_points(v)
            points, mouth = pocket_preview(v, pocket)
        else:
            points = roof_outline(kind, v, r)
        theta = radians(v.get("angle", 0))

        def turn(x, y):
            return (x * cos(theta) - y * sin(theta), -x * sin(theta) - y * cos(theta))

        rotated = [turn(x, y) for x, y in (*points, *mouth)]
        mid = self.height() / 2
        ox, oy = 0, mid
        if v.get("side_entry"):
            xs, ys = zip(*rotated)
            scale = min(
                self.half * 1.66 / (max(xs) - min(xs)), (self.height() - 18) / (max(ys) - min(ys))
            )
            ox = -(max(xs) + min(xs)) * scale / 2
            oy -= (max(ys) + min(ys)) * scale / 2
        else:
            scale = min(
                self.half * 0.72 / max(abs(x) for x, y in rotated),
                (mid - 10) / max(abs(y) for x, y in rotated),
            )

        def screen(x, y):
            a, b = turn(x, y)
            return (ox + a * scale, oy + b * scale)

        outline = [screen(*p) for p in points]
        bore = points
        color = self.boss if self.operation == "Union" else self.ink
        self.solid(painter, outline, color)
        if mouth:
            self.solid(painter, [screen(*p) for p in mouth], color)
        if "sides" in v or "head_diameter" in v:
            painter.setPen(G.QPen(self.edge, 1.4))
            painter.setBrush(self.edge)
            if kind == "round" or self.recipe.get("round_stem"):
                radius = v["diameter"] * scale / 2
                painter.drawEllipse(Point(ox, oy), radius, radius)
            else:
                bore = roof_outline(kind, v, v["diameter"] / 2)
                self.solid(painter, [screen(*p) for p in bore], self.edge)
        self.axis(painter, 2, self.height() - 2, ox)
        if "width" in v:
            self.span(
                painter, "width", max(abs(x) for x, y in outline), min(y for x, y in outline) - 5, 1
            )
            self.vertical(
                painter,
                "height",
                self.half * 0.83,
                min(y for x, y in outline),
                max(y for x, y in outline),
            )
        slope = None
        if "slope" in self.controls:
            slope = screen((bore[0][0] + bore[-1][0]) / 2, (bore[0][1] + bore[-1][1]) / 2)
        for key in self.controls:
            if key in ("width", "height"):
                continue
            if key == "side_entry":
                if v[key]:
                    end = mouth or points
                    self.entry_leader(
                        painter,
                        (screen(*end[0]), screen(*end[-1])),
                        [oy + b * scale for a, b in rotated],
                        slope,
                    )
                continue
            if key == "chord" and not theta and "head_diameter" not in v and "sides" not in v:
                self.span(painter, key, v["chord"] * scale / 2, outline[0][1] - 5, 1)
                continue
            if key == "wall_lift":
                target = screen(0, max(y for x, y in points))
            elif key in ("lift", "chord"):
                target = screen(0, max(y for x, y in bore))
            elif key == "slope":
                target = slope
            elif key == "angle":
                # Rotation is about the bore axis, independent of the roof angle.
                sign = -1 if self.controls[key].x() < self.cx else 1
                # Leave the lower track clear for the side entry dimension.
                above = "side_entry" in self.controls
                dy = -1 if above else 1
                radius = min(
                    (oy if above else self.height() - oy) - 4, self.half * 0.90 - sign * ox
                )
                if v.get("side_entry"):
                    radius = min(radius, 0.7 * v["flats"] * scale)
                arc = [
                    (ox + sign * radius * sin(i * pi / 48), oy + dy * radius * cos(i * pi / 48))
                    for i in range(3, 20)
                ]
                self.line(painter, key, *arc)
                x, y = arc[-1]
                self.line(painter, key, (x - sign * 4, y + dy * 3), (x, y), (x + sign, y + dy * 5))
                target = arc[9]
            elif key == "sides" and v.get("side_entry"):
                # Use a polygon vertex near the editor, excluding both
                # mouth corners and all the points of the break line.
                vertices = [screen(*p) for p in pocket[1:-1]]
                height = self.controls[key].geometry().center().y()
                target = min(vertices, key=lambda p: p[0] + 0.45 * abs(p[1] - height))
            else:
                target = min(outline, key=lambda p: p[0])
            self.connect_to(painter, key, *target)
