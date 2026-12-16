# SPDX-License-Identifier: LGPL-2.1-or-later
"""Shape library controls embedded in the standard PartDesign Hole task."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import (
    apply_recipe,
    catalog,
    configure,
    ensure_dimension,
    feature_recipe,
    fields,
    settings,
    side_settings,
    user_directory,
    prop,
)
from .diagram import DimensionView, StandardSidesDiagram
from .hole_specs import HEAD_PROFILES, HEAD_TYPES, ORIENTATIONS, COUNTERBORES, head_depth, with_head
from .print_holes import split_depth, validate


def tr(text):
    return App.Qt.translate("PartDesignGui::TaskHoleParameters", text)


def editor_value(editor):
    return editor.value() if isinstance(editor, W.QSpinBox) else editor.property("rawValue")


def set_editor_value(editor, value):
    with QtCore.QSignalBlocker(editor):
        editor.setProperty("value" if isinstance(editor, W.QSpinBox) else "rawValue", value)


def install(parent, feature, task):
    panel = ShapePanel(parent, feature, task.previewLibraryHole)
    # Keep the native Profile and Placement group first in both modes.
    layout = parent.layout()
    layout.insertWidget(layout.indexOf(panel.standard), panel)
    # Extra space in a tall task pane belongs below the controls.
    layout.setAlignment(QtCore.Qt.AlignTop)


class ShapePanel(W.QWidget):
    def __init__(self, parent, feature, preview):
        super().__init__(parent)
        self.setObjectName("HoleShapePanel")
        self.feature = feature
        self.preview = preview
        self.loader = Gui.UiLoader()
        self.standard = parent.findChild(W.QWidget, "StandardHoleControls")
        self.reversed = parent.findChild(W.QCheckBox, "Reversed")
        self.sides = parent.findChild(W.QComboBox, "SideType")
        # Check both native modules before replacing the standard drawing. An
        # older task has no selector and must keep its original cut diagram.
        if self.sides is not None and {"SideType", "Depth2"}.issubset(feature.PropertiesList):
            self.standard_diagram = StandardSidesDiagram(self.standard, feature, self.sides)
        else:
            self.sides = None
        self.items = catalog()
        # Existing additions keep their saved operation while editing the same shape.
        # New choices use the catalog's operation without a separate user control.
        self.operation = feature.Operation
        for name in ("labelOperation", "comboOperation"):
            widget = parent.findChild(W.QWidget, name)
            if widget is not None:
                widget.hide()
        feature.setEditorMode("Operation", 2)
        for retired in ("LibraryBridgeLimit", "LibraryLineWidth"):
            if retired in feature.PropertiesList:
                feature.setEditorMode(retired, 2)
        self.editors = {}
        self.depth2 = None
        self.views = []
        self.active_key = None
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = W.QFormLayout()
        layout.addLayout(header)
        self.selector = W.QComboBox()
        self.selector.setObjectName("LibraryShape")
        self.selector.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setMinimumContentsLength(14)
        self.orientation = W.QComboBox()
        self.orientation.setObjectName("LibraryOrientation")
        self.orientation.addItem(tr("Standard hole"), "")
        for name, profiles in ORIENTATIONS.items():
            if any(item["profile"] in profiles for item in self.items.values()):
                self.orientation.addItem(tr(name.capitalize()), name)
        key = feature.ShapeId or ("round" if feature.Operation in ("Union", "Add and cut") else "")
        self.recipe = None
        if key:
            try:
                self.recipe = feature_recipe(feature)
                key = self.recipe["id"]
            except ValueError:
                pass  # Keep the missing ID visible so the user can restore its catalog.
        if self.recipe:
            self.orientation.setCurrentIndex(self.orientation.findData(self.recipe["orientation"]))
        elif key:
            self.orientation.addItem(tr("Missing shape") + " · " + key, "missing")
            self.orientation.setCurrentIndex(self.orientation.count() - 1)
        self.populate_shapes(key)
        folder = W.QToolButton()
        folder.setObjectName("LibraryFolder")
        folder.setIcon(self.style().standardIcon(W.QStyle.SP_DirOpenIcon))
        folder.setToolTip(
            tr("Open user shape folder. Reopen Hole after editing JSON files.")
            + "\n"
            + str(user_directory())
        )
        folder.clicked.connect(self.open_folder)
        row = W.QHBoxLayout()
        row.addWidget(self.orientation, 1)
        row.addWidget(folder)
        header.addRow(tr("Orientation"), row)
        self.options = W.QWidget()
        layout.addWidget(self.options)
        settings_layout = W.QVBoxLayout(self.options)
        settings_layout.setContentsMargins(0, 0, 0, 0)
        options = W.QFormLayout()
        self.options_form = options
        settings_layout.addLayout(options)
        options.addRow(tr("Bore shape"), self.selector)
        self.head = W.QComboBox()
        self.head.setObjectName("LibraryHeadType")
        self.head.addItem(tr("None"), "")
        for head in HEAD_TYPES:
            self.head.addItem(tr(head.capitalize()), head)
        options.addRow(tr("Head type"), self.head)
        self.counterbore = W.QComboBox()
        self.counterbore.setObjectName("LibraryCounterboreStyle")
        for style in COUNTERBORES:
            self.counterbore.addItem(tr(style.capitalize()), style)
        self.counterbore.setToolTip(
            tr("Offset enlarges the bore outline. Polygon adds a nut pocket.")
        )
        options.addRow(tr("Counterbore"), self.counterbore)
        self.stem = W.QCheckBox(tr("Round stem"))
        self.stem.setObjectName("LibraryRoundStem")
        options.addRow("", self.stem)
        self.dimensions = W.QFormLayout()
        settings_layout.addLayout(self.dimensions)
        self.reverse = W.QCheckBox(tr("Reverse direction"))
        self.reverse.setChecked(feature.Reversed)
        settings_layout.addWidget(self.reverse)
        self.status = W.QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.PlainText)
        settings_layout.addWidget(self.status)
        self.refresh(initial=True)
        if self.sides is not None:
            self.sides.currentIndexChanged.connect(self.side_changed)
        self.orientation.currentIndexChanged.connect(self.orientation_changed)
        self.selector.currentIndexChanged.connect(self.refresh)
        self.head.currentIndexChanged.connect(self.refresh)
        self.counterbore.currentIndexChanged.connect(self.refresh)
        self.stem.toggled.connect(self.refresh)
        self.reverse.toggled.connect(self.reverse_changed)

    def populate_shapes(self, key):
        orientation = self.orientation.currentData()
        self.selector.blockSignals(True)
        self.selector.clear()
        if orientation == "missing":
            self.selector.addItem(key, key)
        for profile in ORIENTATIONS.get(orientation, ()):
            for name, item in self.items.items():
                if item["profile"] == profile:
                    self.selector.addItem(tr(item["label"]), name)
        if self.selector.count():
            self.selector.setCurrentIndex(max(0, self.selector.findData(key)))
        self.selector.setEnabled(self.selector.count() > 1)
        self.selector.blockSignals(False)

    def orientation_changed(self, *_):
        self.populate_shapes(self.active_key)
        self.refresh()

    def side_changed(self, *_):
        # The native task already changed SideType and calculated the preview.
        if self.active_key:
            self.refresh(side_only=True)

    def open_folder(self):
        path = user_directory()
        try:
            path.mkdir(parents=True, exist_ok=True)
            if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path))):
                raise OSError(str(path))
        except OSError as error:
            W.QMessageBox.warning(self, tr("Cannot open shape folder"), str(error))

    def reverse_changed(self, state):
        if self.reversed is not None:
            self.reversed.setChecked(state)
        else:
            self.feature.Reversed = state
            self.preview()

    def dimension_editor(self, key, path, kind, value, label):
        integer = kind == "Integer"
        editor = self.loader.createWidget(
            "Gui::IntSpinBox" if integer else "Gui::PrefQuantitySpinBox"
        )
        editor.setObjectName("LibraryDepth2" if path == "Depth2" else path)
        editor.setAccessibleName(label)
        editor.setToolTip(label)
        editor.setKeyboardTracking(False)
        if integer:
            if key == "bridge_layers":
                editor.setRange(2, 4)
            else:
                editor.setRange(3 if key == "sides" else 0, 1000)
        else:
            editor.setProperty("unit", "deg" if kind == "Angle" else "mm")
            editor.setProperty("minimum", -1e5 if key in ("angle", "side_entry") else 0.0)
            editor.setProperty("maximum", 1e5)
            editor.setProperty("singleStep", 1.0 if kind == "Angle" else 0.1)
        binding = Gui.ExpressionBinding(editor)
        binding.bind(self.feature, path)
        if binding.hasExpression():
            current = getattr(self.feature, path)
            value = getattr(current, "Value", current)
        set_editor_value(editor, value)
        return editor

    def refresh(self, *_, initial=False, side_only=False):
        key = self.selector.currentData() or ""
        orientation = self.orientation.currentData()
        self.standard.setVisible(not key)
        self.options.setVisible(bool(key))
        old = self.active_key
        self.active_key = key
        base = self.items.get(key)
        if not initial and old != key:
            self.operation = base["operation"] if base else "Subtraction"
        op = self.operation
        supports_head = bool(base and base["profile"] in HEAD_PROFILES)
        self.options_form.setRowVisible(self.head, supports_head)
        if initial or not old or not key or (old != key and base and base.get("head")):
            preset = self.recipe if initial else base
            self.head.blockSignals(True)
            self.counterbore.blockSignals(True)
            self.stem.blockSignals(True)
            self.head.setCurrentIndex(self.head.findData((preset or {}).get("head") or ""))
            self.counterbore.setCurrentIndex(
                self.counterbore.findData((preset or {}).get("counterbore", "offset"))
            )
            self.stem.setChecked(bool((preset or {}).get("round_stem")))
            self.head.blockSignals(False)
            self.counterbore.blockSignals(False)
            self.stem.blockSignals(False)
        head = self.head.currentData() if supports_head else None
        self.options_form.setRowVisible(self.counterbore, head == "counterbore")
        style = self.counterbore.currentData() if head == "counterbore" else "offset"
        can_use_stem = head == "counterbore" and style == "offset" and base["profile"] != "round"
        self.options_form.setRowVisible(self.stem, can_use_stem)
        # FreeCAD invalidates its PySide wrappers on a deferred delete. Keep
        # the old spin boxes alive until then so new ones cannot reuse their
        # addresses while the previous wrappers are still registered.
        for editor in (*self.editors.values(), self.depth2):
            if editor is not None:
                editor.blockSignals(True)
                editor.setParent(None)
                editor.deleteLater()
        self.depth2 = None
        self.views.clear()
        while self.dimensions.rowCount():
            self.dimensions.removeRow(0)
        self.editors.clear()
        if not key:
            if not initial:
                configure(self.feature, "")
                self.preview()
            return
        if key not in self.items:
            self.status.setText(tr("Restore the missing catalog in") + " " + str(user_directory()))
            self.status.show()
            return
        recipe = with_head(
            base,
            head or None,
            can_use_stem and self.stem.isChecked(),
            orientation=orientation,
            counterbore=style,
        )
        previous = self.recipe
        self.recipe = recipe
        values = settings(self.feature, recipe, op)
        if not initial and old != key:
            # Keep edited shared dimensions, including the signed side reach,
            # when changing only the bore inside a configured counterbore.
            for name, default in recipe["params"].items():
                if (
                    not old
                    or not previous
                    or name not in previous["params"]
                    or values[name] == previous["params"][name]
                ):
                    values[name] = default
        schema = fields(recipe, op)
        if self.sides is not None and self.feature.SideType == "Two sides":
            self.depth2 = self.dimension_editor(
                "depth2", "Depth2", "Length", self.feature.Depth2.Value, tr("Side 2 depth")
            )
            self.depth2.setToolTip(tr("Depth opposite the main hole direction"))
            QtCore.QObject.connect(
                self.depth2, QtCore.SIGNAL("valueChanged(double)"), self.change_depth2
            )
        for name, field in schema.items():
            ensure_dimension(self.feature, field, values[name])
            editor = self.dimension_editor(
                name, prop(field), field.kind, values[name], tr(field.label)
            )
            if name == "depth" and self.depth2 is not None:
                editor.setAccessibleName(tr("Side 1 depth"))
                editor.setToolTip(tr("Depth from the start plane, including the head"))
            self.editors[name] = editor
        placed = set()
        controls = dict(self.editors)
        if self.depth2 is not None:
            controls["depth2"] = self.depth2
        if "side_entry" in schema:
            self.entry = W.QComboBox()
            self.entry.setObjectName("LibraryEntry")
            self.entry.setAccessibleName(tr("Side entry direction"))
            self.entry.addItems([tr("Closed"), tr("Right (+X)"), tr("Left (−X)")])
            reach = values["side_entry"]
            self.entry.setCurrentIndex(1 if reach > 0 else 2 if reach < 0 else 0)
            controls["entry_direction"] = self.entry
        for view in DimensionView.create(recipe, op, controls):
            self.views.append(view)
            self.dimensions.addRow(view)
            placed.update(view.controls)
        for name, field in schema.items():
            editor = self.editors[name]
            if name == "side_entry":
                if not Gui.ExpressionBinding(editor).hasExpression():
                    set_editor_value(editor, abs(values[name]) or values["flats"] + 2)
                editor.setToolTip(tr("Side entry reach. A negative expression opens to the left."))
                QtCore.QObject.connect(
                    editor, QtCore.SIGNAL("showFormulaDialog(bool)"), self.entry_formula_dialog
                )
                self.entry.currentIndexChanged.connect(self.update_values)
            elif name not in placed:
                self.dimensions.addRow(tr(field.label), editor)
            if field.kind == "Integer":
                editor.valueChanged.connect(self.update_values)
            else:
                # PySide exposes only the Base::Quantity overload by attribute.
                QtCore.QObject.connect(
                    editor, QtCore.SIGNAL("valueChanged(double)"), self.update_values
                )
        self.update_values(initial=initial or side_only)

    def entry_formula_dialog(self, opened):
        # Discarding a formula or binding one with the same value does not
        # necessarily emit valueChanged. Restore manual direction in that case.
        if opened:
            return
        editor = self.editors["side_entry"]
        linked = Gui.ExpressionBinding(editor).hasExpression()
        if linked == self.entry.isEnabled():
            if not linked:
                set_editor_value(editor, abs(editor_value(editor)))
            self.update_values()

    def change_depth2(self, value):
        if not Gui.ExpressionBinding(self.depth2).hasExpression():
            self.feature.Depth2 = value
        self.preview()
        self.update_values(initial=True)

    def update_values(self, *_, initial=False):
        recipe = self.recipe
        op = self.operation
        values = {k: editor_value(box) for k, box in self.editors.items()}
        if "side_entry" in values:
            editor = self.editors["side_entry"]
            if not Gui.ExpressionBinding(editor).hasExpression():
                magnitude = max(0.001, abs(values["side_entry"]))
                if values["side_entry"] != magnitude:
                    set_editor_value(editor, magnitude)
                values["side_entry"] = magnitude * (0, 1, -1)[self.entry.currentIndex()]
        try:
            if not initial:
                apply_recipe(self.feature, recipe, op, values)
                self.preview()
            # A single edit can also change other dimensions through expressions.
            for key, editor in self.editors.items():
                if Gui.ExpressionBinding(editor).hasExpression():
                    value = getattr(self.feature, editor.objectName())
                    values[key] = getattr(value, "Value", value)
                    set_editor_value(editor, values[key])
            if "side_entry" in values:
                editor = self.editors["side_entry"]
                linked = Gui.ExpressionBinding(editor).hasExpression()
                self.entry.setEnabled(not linked)
                if linked:
                    reach = values["side_entry"]
                    with QtCore.QSignalBlocker(self.entry):
                        self.entry.setCurrentIndex(1 if reach > 0 else 2 if reach < 0 else 0)
                editor.setEnabled(linked or bool(self.entry.currentIndex()))
            mode, back = side_settings(self.feature)
            if self.depth2 is not None:
                set_editor_value(self.depth2, back)
            for view in self.views:
                view.set_values(dict(values, side_type=mode, depth2=back))
            p = {k: values[k] for k in recipe["params"]}
            p["depth"], _ = split_depth(p["depth"], mode, back)
            validate(recipe, p)
            notes = []
            if op == "Add and cut":
                notes.append(tr("Depth is measured from the top of the boss."))
            elif op == "Union":
                notes.append(tr("The profile grows outward from the sketch."))
            if "included" in p:
                notes.append(tr("Countersink depth %.3f mm") % head_depth(p))
            if not self.feature.isValid():
                notes.append(self.feature.getStatusString())
            self.status.setText("\n".join(notes))
        except Exception as exc:
            self.status.setText(str(exc))
        self.status.setVisible(bool(self.status.text()))
