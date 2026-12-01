"""Handwritten circuit window embedded in CircuitBench Desktop."""
import base64
import copy
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import QBuffer, QIODevice, QMimeData, QPointF, QRectF, QSettings, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPainterPath, QPainterPathStroker, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFormLayout, QFrame, QGraphicsItem,
    QGraphicsScene, QGraphicsView, QInputDialog, QLabel, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QSpinBox, QSplitter, QToolBar, QVBoxLayout,
)

from .canvas_sharing import CanvasSharing
from .ink_tools import erase_segments
from .drawing_inputs import annotation_payload, drawing_payload, png
from .image_conversion import IMAGE_FILTER, IMAGE_SUFFIXES, read_image
from .geometry import validate
from .schematic_bridge import ConstructionWindow
from .vision import MODEL, detect_run, trace
from .vector_io import erase_outline, individual, read_svg, MAX_BYTES

INK = QColor("#182d39")
PAPER = QColor("#fcfbf5")
ACCENT = QColor("#146c72")
LEFT = Qt.MouseButton.LeftButton
CLIPBOARD_TYPE = "application/x-circuitbench-vectors+json"
PROJECT_TYPES = "Studio project (*.cbstudio)"
MODES = ("Draw", "Erase", "Select", "Lasso", "Split stroke", "Pan", "Note", "Box", "Terminal")


def pen(color, width):
    result = QPen(color)
    result.setWidthF(width)
    result.setCapStyle(Qt.PenCapStyle.RoundCap)
    result.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return result


def shape(record):
    path = QPainterPath()
    for ring in record["rings"]:
        points = [QPointF(*point) for point in ring]
        if record["kind"] == "component":
            path.addRect(QRectF(*points).normalized())
            continue
        if record["kind"] == "terminal":
            path.addEllipse(points[0], 4, 4)
            continue
        path.moveTo(points[0])
        for point in points[1:]:
            path.lineTo(point)
        if record["kind"] == "outline":
            path.closeSubpath()
    return path


def rasterize_drawing(drawing):
    image = QImage(*drawing["size"], QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for record in drawing["records"]:
            if record["kind"] == "outline":
                painter.fillPath(shape(record), INK)
            elif record["kind"] == "ink" and not record.get("highlight"):
                painter.strokePath(shape(record), pen(INK, record["width"]))
    return image


class Board(QGraphicsView):
    def __init__(self, window):
        super().__init__(QGraphicsScene(window), window)
        self.window = window
        self.mode = "Draw"
        self.points = []
        self.preview = None
        self.fitting = True
        self.pan_point = None
        self.pan_button = None
        self.space_held = False
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#d8e1df"))
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fitting:
            self.fit()

    def update_zoom(self):
        self.window.zoom_label.setText(f"{self.transform().m11():.0%}")

    def fit(self):
        if not self.sceneRect().isEmpty():
            self.fitting = True
            self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            self.update_zoom()

    def fit_selection(self):
        items = self.scene().selectedItems()
        if not items:
            self.fit()
            return
        bounds = QRectF()
        for item in items:
            bounds = bounds.united(item.sceneBoundingRect())
        self.fitting = False
        self.fitInView(bounds.adjusted(-20, -20, 20, 20), Qt.AspectRatioMode.KeepAspectRatio)
        self.update_zoom()

    def zoom(self, factor, anchor=None):
        current = self.transform().m11()
        target = max(0.03, min(24, current * factor))
        if current == target:
            return
        self.fitting = False
        position = self.viewport().rect().center() if anchor is None else anchor
        scene_position = self.mapToScene(position)
        self.scale(target / current, target / current)
        shift = self.mapFromScene(scene_position) - position
        horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
        horizontal.setValue(horizontal.value() + shift.x())
        vertical.setValue(vertical.value() + shift.y())
        self.update_zoom()

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            self.zoom(1.2 ** (max(-480, min(480, delta)) / 120), event.position().toPoint())
            event.accept()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self.space_held = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        directions = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                      Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self.mode == "Select" and event.key() in directions and self.scene().selectedItems():
            dx, dy = directions[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            for item in self.scene().selectedItems():
                item.moveBy(dx * step, dy * step)
            self.window.commit_moves()
            event.accept()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_held = False
            if self.pan_point is None:
                self.window.canvas_cursor()
            event.accept()
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.space_held = False
        if self.pan_point is None:
            self.window.canvas_cursor()
        super().focusOutEvent(event)

    def drop_path(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile():
                path = Path(urls[0].toLocalFile())
                if path.suffix.lower() in (*IMAGE_SUFFIXES, ".svg", ".json", ".cbstudio"):
                    return path
        return None

    def dragEnterEvent(self, event):
        if self.drop_path(event) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        path = self.drop_path(event)
        if path is None:
            event.ignore()
            return
        event.acceptProposedAction()
        if path.suffix.lower() in IMAGE_SUFFIXES:
            self.window.load_image_path(path)
        else:
            self.window.open_path(path)

    def point(self, event):
        point = self.mapToScene(event.position().toPoint())
        w, h = self.window.size_px
        return [min(max(point.x(), 0), w), min(max(point.y(), 0), h)]

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == LEFT and (self.space_held or self.mode == "Pan")
        ):
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.pan_point = event.position().toPoint()
            self.pan_button = event.button()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self.mode in ("Select", "Pan") or event.button() != LEFT:
            super().mousePressEvent(event)
            return
        self.points = [self.point(event)]
        preview_width = self.window.eraser_width.value() if self.mode == "Erase" else 2
        self.preview = self.scene().addPath(QPainterPath(), pen(ACCENT, preview_width))
        if self.mode == "Erase":
            self.preview.setOpacity(0.4)
        self.preview.setZValue(10)

    def mouseMoveEvent(self, event):
        if self.pan_point is not None:
            position = event.position().toPoint()
            delta = position - self.pan_point
            self.pan_point = position
            horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
            horizontal.setValue(horizontal.value() - delta.x())
            vertical.setValue(vertical.value() - delta.y())
            event.accept()
            return
        if not self.points:
            super().mouseMoveEvent(event)
            return
        point = self.point(event)
        if self.mode in ("Draw", "Erase", "Lasso"):
            if point != self.points[-1]:
                self.points.append(point)
            record = {"kind": "ink", "rings": [self.points]}
        elif self.mode == "Box":
            record = {"kind": "component", "rings": [[self.points[0], point]]}
        else:
            record = {"kind": "terminal", "rings": [[point]]}
        self.preview.setPath(shape(record))

    def mouseReleaseEvent(self, event):
        if event.button() == self.pan_button:
            self.pan_point = self.pan_button = None
            self.window.canvas_cursor()
            event.accept()
            return
        if event.button() != LEFT or not self.points:
            super().mouseReleaseEvent(event)
            if self.mode == "Select" and event.button() == LEFT:
                self.window.commit_moves()
            return
        point = self.point(event)
        points, self.points = self.points, []
        self.scene().removeItem(self.preview)
        self.preview = None
        if self.mode in ("Draw", "Erase", "Lasso"):
            if point != points[-1]:
                points.append(point)
            if len(points) == 1:
                points.append([point[0] + 0.01, point[1]])
            path = shape({"kind": "ink", "rings": [points]})
            if self.mode == "Erase":
                self.window.erase(path)
            elif self.mode == "Lasso":
                path.closeSubpath()
                self.scene().setSelectionArea(path, mode=Qt.ItemSelectionMode.IntersectsItemShape)
                self.window.set_mode("Select")
            else:
                self.window.add({"kind": "ink", "rings": [points], "width": self.window.stroke.value()})
        elif self.mode == "Split stroke":
            self.window.split_stroke(QPointF(*point))
        elif self.mode == "Note":
            label, ok = QInputDialog.getText(self, "Text note", "Text")
            if ok and label.strip():
                self.window.add({"kind": "note", "rings": [[point]], "label": label.strip()})
        elif self.mode == "Terminal":
            label, ok = QInputDialog.getText(self, "Terminal", "Electrical net name")
            if ok and label.strip():
                self.window.add({"kind": "terminal", "rings": [[point]], "label": label.strip()})
        elif abs(points[0][0] - point[0]) >= 2 and abs(points[0][1] - point[1]) >= 2:
            if self.window.edit_box is not None:
                self.window.replace_box([points[0], point])
                return
            label, ok = QInputDialog.getText(self, "Component", "Class name")
            if ok and label.strip():
                self.window.add({"kind": "component", "rings": [[points[0], point]],
                                 "label": label.strip()})


class Detection(QThread):
    result = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, image, confidence, origin, parent):
        super().__init__(parent)
        self.image, self.confidence, self.origin = image, confidence, origin

    def run(self):
        try:
            run = detect_run(self.image, self.confidence)
            from .component_values import annotate_text
            annotate_text(self.image,run["predictions"])
            snapshot = png(self.image)
            run.update(id=uuid4().hex, origin=self.origin,
                       image_sha256=hashlib.sha256(snapshot).hexdigest(),
                       snapshot_png=base64.b64encode(snapshot).decode("ascii"))
            self.result.emit(run)
        except Exception as error:
            self.failed.emit(str(error))


class ConstructionJob(QThread):
    result = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, drawing, annotations, source, parent):
        super().__init__(parent)
        self.drawing, self.annotations, self.source = drawing, annotations, source
        self.geometry = rasterize_drawing(drawing)

    def run(self):
        try:
            from .reconstruction import recover_payload
            self.result.emit(recover_payload(
                self.drawing,self.annotations,lambda drawing:self.geometry,
                None if self.source.isNull() else self.source,
            ))
        except Exception as error:
            self.failed.emit(str(error))


class DrawingWindow(CanvasSharing, QMainWindow):
    def __init__(self,host,editor_factory):
        super().__init__(host,Qt.WindowType.Window)
        self.host,self.editor_factory=host,editor_factory
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Handwritten circuit")
        self.resize(1220, 790)
        self.records = []
        self.history = []
        self.redo_history = []
        self.runs = []
        self.edit_box = None
        self.trace_settings = None
        self.source = QImage()
        self.size_px = (1100, 760)
        self.worker = None
        self.construction_job = None
        self.file = None
        self.page_id = uuid4().hex
        self.share = None
        self.share_photo = (None, None)
        self.web_status = ""
        self.review_window = None
        self.settings = QSettings("CircuitBench", "CircuitBench")
        self.share_timer = QTimer(self)
        self.share_timer.setInterval(80)
        self.share_timer.timeout.connect(self.receive_web_edits)
        self.saved = copy.deepcopy(self.project())
        self.zoom_label = QLabel("100%")
        self.zoom_label.setAccessibleName("Canvas zoom")
        self.statusBar().addPermanentWidget(self.zoom_label)
        self.board = Board(self)

        toolbar = QToolBar()
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        for label, callback, shortcut in (
            ("New", self.new, "Ctrl+N"), ("Open", self.open, "Ctrl+O"),
            ("Import image", self.import_image, "Ctrl+I"), ("Save", self.save, "Ctrl+S"),
            ("Undo", self.undo, "Ctrl+Z"),
            ("Redo", self.redo, "Ctrl+Y"), ("Fit page", self.board.fit, "Ctrl+0"),
            ("Delete selection", self.delete, "Delete"),
        ):
            action = QAction(label, self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
            toolbar.addAction(action)

        self.share_action = toolbar.addAction("Share canvas")
        self.share_action.triggered.connect(self.toggle_canvas_share)
        self.pair_action = toolbar.addAction("Pairing code")
        self.pair_action.triggered.connect(self.show_pairing)
        self.pair_action.setEnabled(False)

        panel = QFrame()
        panel.setObjectName("inspector")
        panel.setMinimumWidth(245)
        panel.setMaximumWidth(310)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(9)
        edit = self.menuBar().addMenu("Edit")
        view = self.menuBar().addMenu("View")
        for menu, label, callback, shortcut in (
            (edit, "Select all", self.select_all, "Ctrl+A"),
            (edit, "Cut", self.cut_selection, "Ctrl+X"),
            (edit, "Copy", self.copy_selection, "Ctrl+C"),
            (edit, "Paste", self.paste_selection, "Ctrl+V"),
            (edit, "Duplicate", self.duplicate_selection, "Ctrl+D"),
            (view, "Zoom in", lambda: self.board.zoom(1.2), "Ctrl++"),
            (view, "Zoom out", lambda: self.board.zoom(1 / 1.2), "Ctrl+-"),
            (view, "Actual size", lambda: self.board.zoom(1 / self.board.transform().m11()), "Ctrl+1"),
            (view, "Fit selection", self.board.fit_selection, "Ctrl+Shift+0"),
        ):
            action = menu.addAction(label)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)

        modes = QToolBar("Canvas tools")
        modes.setMovable(False)
        self.addToolBarBreak()
        self.addToolBar(modes)
        for mode in MODES:
            action = modes.addAction(mode)
            action.setCheckable(True)
            action.triggered.connect(lambda checked, selected=mode: self.set_mode(selected))
            setattr(self, f"mode_{mode}", action)
        form = QFormLayout()
        layout.addLayout(form)
        self.stroke = self.spin(form, "Pen width", 1, 30, 4)
        self.eraser_width = self.spin(form, "Eraser width", 2, 100, 12)
        self.threshold = self.spin(form, "Ink threshold", 0, 255, 150)
        self.detail = self.spin(form, "Min. region area", 1, 500, 1)
        self.invert = QCheckBox("Light ink on dark paper")
        self.reference = QCheckBox("Show source image")
        self.annotations = QCheckBox("Show annotations")
        self.reference.setChecked(True)
        self.annotations.setChecked(True)
        self.reference.toggled.connect(self.refresh)
        self.annotations.toggled.connect(self.refresh)
        for check in (self.invert, self.reference, self.annotations):
            layout.addWidget(check)
        self.button(layout, "Trace image", self.vectorize)
        layout.addSpacing(14)
        form = QFormLayout()
        layout.addLayout(form)
        self.confidence = self.spin(form, "Confidence %", 1, 99, 25)
        self.detect_button = self.button(layout, "Detect on canvas", lambda: self.run_detection("canvas"))
        self.construct_button = self.button(layout, "Construct circuit", self.construct_circuit)
        self.model_status = QLabel()
        self.model_status.setWordWrap(True)
        layout.addWidget(self.model_status)
        self.button(layout, "Rename annotation or note", self.rename)
        self.button(layout, "Redraw selected box", self.redraw)
        layout.addStretch()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        split = QSplitter()
        split.addWidget(self.board)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(260)
        scroll.setMaximumWidth(330)
        scroll.setWidget(panel)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        self.setCentralWidget(split)
        self.setStyleSheet("""
            QMainWindow, QFrame#inspector { background: #edf2ef; color: #182d39; }
            QToolBar { background: #e0eae6; padding: 9px; spacing: 8px; }
            QPushButton { background: #fcfbf5; color: #182d39; border: 1px solid #9faeaa;
                          border-radius: 4px; padding: 6px; text-align: left; }
            QPushButton:checked, QPushButton:focus { border: 2px solid #146c72; }
            QPushButton:checked { background: #d0e8df; }
            QPushButton:disabled { color: #566563; }
            QLabel, QCheckBox { color: #182d39; }
        """)
        self.set_mode("Draw")
        self.refresh()
        self.statusBar().showMessage("Draw on the page or import a circuit image.", 6000)

    @staticmethod
    def spin(form, name, low, high, value):
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(value)
        form.addRow(name, box)
        return box

    @staticmethod
    def button(layout, title, action):
        button = QPushButton(title)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def set_mode(self, mode):
        self.board.mode = mode
        if mode != "Box":
            self.edit_box = None
        for name in MODES:
            getattr(self, f"mode_{name}").setChecked(name == mode)
        if mode != "Select":
            self.board.scene().clearSelection()
        drag = {"Select": QGraphicsView.DragMode.RubberBandDrag,
                "Pan": QGraphicsView.DragMode.ScrollHandDrag}
        self.board.setDragMode(drag.get(mode, QGraphicsView.DragMode.NoDrag))
        scene = self.board.scene()
        for item in scene.items():
            if item.data(0) is not None:
                item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, mode == "Select")
        self.canvas_cursor()

    def canvas_cursor(self):
        if self.board.pan_point is not None:
            cursor = Qt.CursorShape.ClosedHandCursor
        elif self.board.space_held or self.board.mode == "Pan":
            cursor = Qt.CursorShape.OpenHandCursor
        elif self.board.mode == "Select":
            cursor = Qt.CursorShape.ArrowCursor
        else:
            cursor = Qt.CursorShape.CrossCursor
        self.board.viewport().setCursor(cursor)

    def snapshot(self):
        return copy.deepcopy(self.records), list(self.runs), self.trace_settings, self.reference.isChecked()

    def restore(self, state):
        self.records, self.runs, self.trace_settings, visible = state
        self.set_reference_visible(visible)
        self.board.scene().clearSelection()
        self.refresh()

    def remember(self):
        self.history.append(self.snapshot())
        del self.history[:-30]
        self.redo_history.clear()

    def add(self, record):
        self.remember()
        self.records.append({"id": uuid4().hex, **record})
        self.refresh()

    def undo(self):
        if self.history:
            self.redo_history.append(self.snapshot())
            self.restore(self.history.pop())

    def redo(self):
        if self.redo_history:
            self.history.append(self.snapshot())
            self.restore(self.redo_history.pop())

    def erase_web_path(self, points, width, partial):
        self.erase(shape({"kind":"ink","rings":[points]}),width,partial)

    def erase(self, path, width=None, partial=None):
        stroker = QPainterPathStroker()
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        width=self.eraser_width.value() if width is None else width
        stroker.setWidth(width)
        area = stroker.createStroke(path)
        fragments = {}
        for item in self.board.scene().items(area):
            index = item.data(0)
            if index is None:
                continue
            record = self.records[index]
            if record["kind"] == "outline" and partial is not False:
                pieces = erase_outline(record, shape(record), area)
                fragments[record["id"]] = [{**piece, "id": uuid4().hex} for piece in pieces]
            elif record["kind"]=="ink" and partial:
                stroker.setWidth(width+record["width"])
                pieces=erase_segments(record["rings"][0],stroker.createStroke(path),max(1,width/8))
                if pieces is not None:
                    fragments[record["id"]]=[{**record,"id":uuid4().hex,"rings":[piece]} for piece in pieces]
            elif record["kind"] in ("ink","outline") or (record["kind"]=="note" and partial is None):
                fragments[record["id"]]=[]
        self.replace_erased_fragments(fragments)

    def replace_erased_fragments(self, fragments):
        if not fragments:
            return
        self.remember()
        records=[]
        for record in self.records:
            if record["id"] in fragments:
                records.extend(fragments[record["id"]])
                continue
            members=record.get("member_ids",[])
            if set(members)&fragments.keys():
                record["member_ids"]=[ident for member in members
                                      for ident in ([item["id"] for item in fragments[member]]
                                                    if member in fragments else [member])]
                record["review"]="pending"
            records.append(record)
        self.records=records
        self.board.scene().clearSelection()
        self.refresh()

    def remove_indices(self, indices):
        if not indices:
            return
        self.remember()
        removed = {self.records[i]["id"] for i in indices}
        retained = []
        for i, record in enumerate(self.records):
            if i in indices:
                if "proposal_id" in record or "recognition" in record:
                    record["review"] = "rejected"
                    retained.append(record)
                continue
            if removed.intersection(record.get("member_ids", [])):
                record["member_ids"] = [x for x in record["member_ids"] if x not in removed]
                record["review"] = "pending"
            retained.append(record)
        self.records = retained
        self.board.scene().clearSelection()
        self.refresh()

    def redraw(self):
        choices = [self.records[i] for i in self.selected() if self.records[i]["kind"] == "component"]
        if len(choices) != 1:
            self.statusBar().showMessage("Select one component box to redraw.", 5000)
            return
        self.edit_box = choices[0]["id"]
        self.set_mode("Box")
        self.statusBar().showMessage("Drag the new bounds for the selected component.", 7000)

    def replace_box(self, bounds):
        record = next((r for r in self.records if r["id"] == self.edit_box), None)
        if record is not None:
            self.remember()
            record["rings"] = [bounds]
            record["review"] = "accepted"
        self.set_mode("Select")
        self.refresh()

    def split_stroke(self, point):
        area = QRectF(point.x() - 8, point.y() - 8, 16, 16)
        for item in self.board.scene().items(area):
            index = item.data(0)
            if index is None or self.records[index]["kind"] != "ink":
                continue
            record = self.records[index]
            points = record["rings"][0]
            if len(points) < 3:
                continue
            cut = min(range(1, len(points) - 1),
                      key=lambda i: (point - QPointF(*points[i])).manhattanLength())
            if (point - QPointF(*points[cut])).manhattanLength() > 16:
                continue
            self.remember()
            tail = {**record, "id": uuid4().hex, "rings": [points[cut:]]}
            record["rings"] = [points[:cut + 1]]
            self.records.insert(index + 1, tail)
            for annotation in self.records:
                members = annotation.get("member_ids", [])
                if record["id"] in members:
                    members.insert(members.index(record["id"]) + 1, tail["id"])
            self.board.scene().clearSelection()
            self.refresh()
            return
        self.statusBar().showMessage("Click near an interior point on a pen stroke.", 5000)

    def selected(self):
        return {item.data(0) for item in self.board.scene().selectedItems()}

    def select_all(self):
        self.set_mode("Select")
        for item in self.board.scene().items():
            if item.data(0) is not None:
                item.setSelected(True)

    def selection_records(self):
        return [self.records[i] for i in sorted(self.selected())]

    def copy_selection(self):
        records = self.selection_records()
        if records:
            mime = QMimeData()
            mime.setData(CLIPBOARD_TYPE, json.dumps(records, ensure_ascii=False).encode("utf-8"))
            QApplication.clipboard().setMimeData(mime)

    def cut_selection(self):
        if self.selected():
            self.copy_selection()
            self.delete()

    def paste_selection(self):
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasFormat(CLIPBOARD_TYPE):
            return
        content = bytes(mime.data(CLIPBOARD_TYPE))
        if len(content) > MAX_BYTES:
            return
        try:
            records = json.loads(content)
            validate(records)
            if any(not isinstance(r.get("id"), str) for r in records):
                raise ValueError("Invalid object identifier.")
            self.insert_copies(records)
        except (ValueError, TypeError, KeyError) as error:
            self.error(f"Cannot paste Studio objects. {error}")

    def duplicate_selection(self):
        self.insert_copies(self.selection_records())

    def insert_copies(self, originals):
        if not originals:
            return
        ids = {r["id"]: uuid4().hex for r in originals}
        copies = []
        for original in originals:
            record = {key: original[key] for key in ("kind", "width", "color", "highlight", "label", "review")
                      if key in original}
            record["id"] = ids[original["id"]]
            record["rings"] = [[[x + 12, y + 12] for x, y in ring] for ring in original["rings"]]
            if "member_ids" in original:
                members = [ids[ident] for ident in original["member_ids"] if ident in ids]
                if members:
                    record["member_ids"] = members
                if len(members) != len(original["member_ids"]):
                    record["review"] = "pending"
            copies.append(record)
        self.insert_objects(copies)

    def delete(self):
        self.remove_indices(self.selected())

    def rename(self):
        indices = self.selected()
        if len(indices) != 1 or self.records[next(iter(indices))]["kind"] not in ("component", "terminal", "note"):
            self.statusBar().showMessage("Select one annotation or note to edit.", 5000)
            return
        record = self.records[next(iter(indices))]
        if record["kind"]=="component" and record["label"].casefold()=="text":
            old=record.get("text_override",record.get("ocr",{}).get("text",""))
            value,ok=QInputDialog.getText(self,"Edit detected text","Text",text=old)
            if ok and value.strip():
                self.remember()
                record["text_override"]=value.strip()
                record["review"]="accepted"
                self.refresh()
            return
        old = record["label"]
        name, ok = QInputDialog.getText(self, "Rename annotation", "Label", text=old)
        if ok and name.strip() and name.strip() != old:
            self.remember()
            record["label"] = name.strip()
            if record["kind"] == "component":
                record["review"] = "accepted"
            self.refresh()

    def commit_moves(self):
        moved = [item for item in self.board.scene().selectedItems() if not item.pos().isNull()]
        if not moved:
            return
        self.remember()
        self.translate_objects([(self.records[item.data(0)],item.x(),item.y()) for item in moved])
        self.refresh()

    def translate_objects(self, moves):
        moved_ids = {record["id"] for record,_,_ in moves}
        for record,dx,dy in moves:
            if record["kind"] == "component" and not record.get("member_ids"):
                record["review"] = "accepted"
            record["rings"] = [[[x+dx,y+dy] for x,y in ring] for ring in record["rings"]]
        for record in self.records:
            if moved_ids.intersection(record.get("member_ids", [])):
                record["review"] = "pending"

    def refresh(self):
        scene = self.board.scene()
        selected = self.selected()
        scene.clear()
        w, h = self.size_px
        scene.setSceneRect(0, 0, w, h)
        scene.addRect(0, 0, w, h, QPen(Qt.PenStyle.NoPen), PAPER)
        if self.reference.isChecked() and not self.source.isNull():
            scene.addPixmap(QPixmap.fromImage(self.source)).setOpacity(0.32)
        for index, record in enumerate(self.records):
            kind = record["kind"]
            if record.get("review") in ("rejected", "superseded"):
                continue
            if kind == "note":
                x, y = record["rings"][0][0]
                text_path = QPainterPath()
                text_path.addText(x, y + 16, self.font(), record["label"])
                item = scene.addPath(text_path, QPen(Qt.PenStyle.NoPen), INK)
            elif kind == "outline":
                item = scene.addPath(shape(record), QPen(Qt.PenStyle.NoPen), INK)
            elif kind == "ink":
                item = scene.addPath(shape(record), pen(QColor(record.get("color",INK)), record["width"]))
                if record.get("highlight"):
                    item.setOpacity(.35)
            elif self.annotations.isChecked():
                pending = record.get("review") == "pending"
                color = QColor("#996122") if pending else ACCENT
                item = scene.addPath(shape(record), pen(color, 2))
                label = record["label"]
                if label.casefold()=="text":
                    label=record.get("text_override") or record.get("ocr",{}).get("text") or "Unread text"
                if pending and "score" in record and record["label"].casefold()!="text":
                    label += f" · {record['score']:.0%}"
                text = scene.addSimpleText(label)
                text.setParentItem(item)
                text.setBrush(color)
                bounds = item.path().boundingRect()
                text.setPos(bounds.left() + 3, bounds.top() + 2)
                item.setZValue(2)
            else:
                continue
            item.setData(0, index)
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, self.board.mode == "Select")
            item.setSelected(index in selected)
        count = sum(record["kind"] in ("component", "terminal") for record in self.records)
        self.summary.setText(f"{w} × {h} px  |  {len(self.records) - count} vectors  |  {count} annotations")
        self.model_status.setText("Model found · models/best.onnx" if MODEL.is_file()
                                  else "Add models/best.onnx to enable detection.")
        if self.share is not None:
            self.publish_canvas()

    def project(self):
        return {"version": 2, "size": list(self.size_px), "records": self.records,
                "inference_runs": self.runs, "trace": self.trace_settings}

    def dirty(self):
        return self.project() != self.saved

    def can_replace(self):
        if self.construction_job is not None:
            self.statusBar().showMessage("Wait for schematic construction to finish.", 5000)
            return False
        if self.worker is not None:
            self.statusBar().showMessage("Wait for component detection to finish.", 5000)
            return False
        if not self.dirty():
            return True
        choice = QMessageBox.question(
            self, "Unsaved project", "Save changes to this project?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel,
        )
        return choice == QMessageBox.StandardButton.Discard or (
            choice == QMessageBox.StandardButton.Save and self.save())

    def closeEvent(self, event):
        if self.can_replace():
            self.stop_sharing()
            event.accept()
        else:
            event.ignore()

    def load(self, size, source, records, filename, runs=None, trace_settings=None):
        self.source, self.file = source, filename
        self.page_id = uuid4().hex
        self.records = [{"id": uuid4().hex, **r} for r in records]
        for record in self.records:
            if "confidence" in record and "review" not in record:
                record.update(review="pending", score=record["confidence"])
        self.runs = runs or []
        self.trace_settings = trace_settings
        self.set_reference_visible(trace_settings is None and not any(
            record["kind"] == "outline" for record in records))
        self.size_px = tuple(size)
        self.history.clear()
        self.redo_history.clear()
        self.edit_box = None
        self.board.scene().clearSelection()
        self.saved = copy.deepcopy(self.project()) if filename or source.isNull() else None
        self.refresh()
        self.board.fit()

    def new(self):
        if self.can_replace():
            self.load((1100, 760), QImage(), [], None)

    def import_image(self):
        name, _ = QFileDialog.getOpenFileName(self, "Import circuit image", "", IMAGE_FILTER)
        if name:
            self.load_image_path(Path(name))

    def load_image_path(self, path):
        if not self.can_replace():
            return
        try:
            source = read_image(path)
        except (OSError, ValueError) as error:
            self.error(str(error))
            return
        self.load((source.width(), source.height()), source, [], None)
        self.statusBar().showMessage("Image imported. Use Trace image to create vectors.", 6000)

    def open(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Open Studio project or vector page", "",
            "Studio projects and drawings (*.cbstudio *.json *.svg);;" + PROJECT_TYPES
            + ";;Circuit drawing JSON (*.json);;Vector page (*.svg)"
        )
        if name:
            self.open_path(Path(name))

    def open_path(self, path, *, via_web=False):
        if not via_web and not self.can_replace():
            return
        if path.suffix.lower() in (".svg", ".json"):
            self.open_vector_page(path,via_web=via_web)
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            size, records = data["size"], data["records"]
            if data["version"] not in (1, 2) or len(size) != 2 or any(
                    type(value) is not int or not 0 < value <= 2200 for value in size):
                raise ValueError("Unsupported project version or page size.")
            source = QImage()
            if data.get("source_png") and not source.loadFromData(base64.b64decode(data["source_png"]), "PNG"):
                raise ValueError("The embedded source image could not be opened.")
            if not source.isNull() and [source.width(), source.height()] != size:
                raise ValueError("The source image and page size differ.")
            validate(records)
            runs = data.get("inference_runs", [])
            if not isinstance(runs, list):
                raise ValueError("Invalid inference history.")
            for run in runs:
                validate(run["predictions"])
                for prediction in run["predictions"]:
                    if not all(key in prediction for key in ("id", "label", "class_id", "confidence")):
                        raise ValueError("Incomplete inference prediction.")
        except (ValueError, OSError, TypeError, KeyError, IndexError) as error:
            if via_web:
                raise
            self.error(str(error))
            return
        self.load(size, source, records, None if via_web else str(path), runs, data.get("trace"))

    def open_vector_page(self, path, *, via_web=False):
        try:
            if path.stat().st_size > MAX_BYTES:
                raise ValueError("The vector page is too large.")
            if path.suffix.lower() == ".json":
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if data.get("format") != "circuitbench-drawing" or data.get("version") != 1:
                    raise ValueError("Choose a CircuitBench drawing JSON file.")
                size, records = data["size"], data["records"]
                if len(size) != 2 or any(type(v) is not int or not 0 < v <= 2200 for v in size):
                    raise ValueError("Invalid drawing page size.")
                validate(records)
                if any(r["kind"] not in ("ink", "outline", "note") for r in records):
                    raise ValueError("The drawing JSON contains unsupported objects.")
            else:
                size, records = read_svg(path.read_bytes(), as_page=True)
        except (OSError, ValueError, AttributeError, TypeError, KeyError) as error:
            if via_web:
                raise
            self.error(str(error))
            return
        pieces = individual(records)
        seen = set()
        for piece in pieces:
            ident = piece.get("id")
            if not isinstance(ident, str) or not ident or ident in seen:
                ident = uuid4().hex
                piece["id"] = ident
            seen.add(ident)
        self.load(size, QImage(), pieces, None)
        if path.suffix.lower()==".json":
            hint = data.get("annotations_file")
            if isinstance(hint,str):
                filename=Path(hint).name
                if filename.endswith(".annotations.json"):
                    candidates=[path.parent / filename]
                    for base in path.parents:
                        if base.name=="drawings":
                            candidates.append(base.parent / "annotations" /
                                              path.parent.relative_to(base) / filename)
                            break
                    for candidate in candidates:
                        if candidate.is_file():
                            try:
                                self.records.extend(self.annotation_records(candidate))
                            except (OSError, ValueError, TypeError, KeyError):
                                self.statusBar().showMessage("Matching annotations could not be opened.", 8000)
                            self.refresh()
                            break
        self.saved = None
        self.set_mode("Select")
        self.statusBar().showMessage("Opened editable vector page. Save to create a Studio project.", 8000)

    def save(self):
        filename = self.file or self.destination("Save Studio project", PROJECT_TYPES, ".cbstudio")
        if not filename:
            return False
        data = self.project()
        if not self.source.isNull():
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if not self.source.save(buffer, "PNG"):
                self.error("The source image could not be encoded.")
                return False
            data["source_png"] = base64.b64encode(bytes(buffer.data())).decode("ascii")
        if self.write(filename, json.dumps(data, ensure_ascii=False).encode("utf-8")):
            self.file = filename
            self.saved = copy.deepcopy(self.project())
            return True
        return False

    def trace_source(self):
        if self.source.isNull():
            self.statusBar().showMessage("Import an image before tracing.", 5000)
            return []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            outlines = trace(self.source, self.threshold.value(), self.detail.value(), self.invert.isChecked())
        finally:
            QApplication.restoreOverrideCursor()
        if not outlines:
            self.statusBar().showMessage("No ink found. Adjust the threshold or polarity and try again.", 7000)
        return outlines

    def current_trace_settings(self):
        return {"threshold": self.threshold.value(), "min_area": self.detail.value(),
                "invert": self.invert.isChecked()}

    def set_reference_visible(self, visible):
        was_blocked = self.reference.blockSignals(True)
        self.reference.setChecked(visible)
        self.reference.blockSignals(was_blocked)

    def vectorize(self):
        outlines = self.trace_source()
        if not outlines:
            return False
        self.remember()
        self.trace_settings = self.current_trace_settings()
        self.records = [{"id": uuid4().hex, **outline} for outline in individual(outlines)] + [
            record for record in self.records if record["kind"] != "outline"]
        self.set_reference_visible(False)
        self.board.scene().clearSelection()
        self.refresh()
        return True

    def reconstruction_drawing(self):
        records=[r for r in self.records if r["kind"] in ("outline","ink","note")]
        return drawing_payload(records,self.size_px)

    def canvas_image(self):
        return rasterize_drawing(self.reconstruction_drawing())

    def annotation_records(self, path, *, size=None):
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("The annotation file is too large.")
        data=json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data,dict) or data.get("size")!=list(self.size_px if size is None else size):
            raise ValueError("The annotation page size must match the drawing.")
        records=[]
        for entry in data["annotations"]:
            a,b,c,d=entry["bbox_xyxy"]
            record={"id":uuid4().hex,"kind":"component","rings":[[[a,b],[c,d]]],
                    "label":entry["class_name"],"review":"pending","origin":"annotation-json"}
            confidence=entry.get("confidence")
            if type(confidence) in (int,float) and 0<=confidence<=1:
                record["score"]=confidence
            records.append(record)
        validate(records)
        return records

    def construct_circuit(self):
        if self.worker is not None or self.construction_job is not None:
            self.statusBar().showMessage("Wait for the active analysis to finish.", 5000)
            return
        if not any(r["kind"] in ("ink","outline") and not r.get("highlight") for r in self.records):
            if self.trace_settings is not None:
                self.statusBar().showMessage("Draw or trace ink before constructing the circuit.", 5000)
                return
            if not self.vectorize():
                return
        if any(r["kind"]=="component" and r.get("review") not in ("rejected","superseded")
               for r in self.records):
            self.start_construction()
        else:
            self.run_detection("canvas", on_result=self.construct_after_detection)

    def construct_after_detection(self, run):
        if self.accept_detections(run):
            self.start_construction()

    def start_construction(self):
        drawing=copy.deepcopy(self.reconstruction_drawing())
        annotations=annotation_payload(self.records,self.size_px)
        self.construction_job=ConstructionJob(drawing,annotations,self.source.copy(),self)
        self.construction_job.result.connect(self.show_construction)
        self.construction_job.failed.connect(self.error)
        self.construction_job.finished.connect(self.finish_construction)
        self.construct_button.setEnabled(False)
        self.statusBar().showMessage("Constructing schematic and tracing nets…")
        self.report_web("Constructing schematic on the desktop…")
        self.construction_job.start()

    def show_construction(self, graph):
        readings={tuple(text["at"]):text for text in graph["texts"] if "readings" in text}
        updates=[]
        for record in self.records:
            if (record["kind"]!="component" or record["label"].casefold()!="text"
                    or "ocr" in record or record.get("text_override")):
                continue
            (a,b),(c,d)=record["rings"][0]
            if (reading:=readings.get((max(0,round(min(a,c))),max(0,round(min(b,d)))))):
                updates.append((record,reading))
        if updates:
            self.remember()
            for record,reading in updates:
                record["ocr"]={key:reading[key] for key in ("text","readings","ohm_reading")
                               if key in reading}
            self.refresh()
        source=(self.construction_job.geometry if self.construction_job.source.isNull()
                else self.construction_job.source)
        try:
            window=ConstructionWindow(source,graph,self.editor_factory,self.insert_in_editor,self)
            window.setWindowModality(Qt.WindowModality.WindowModal)
            window.accepted.connect(self.close_after_insertion)
        except (ImportError,ValueError,OSError,AttributeError) as error:
            self.error(str(error))
            return
        self.review_window=window
        window.finished.connect(self.finish_review)
        window.show()
        self.report_web("Schematic ready for review on the desktop.")
        self.statusBar().showMessage("Schematic draft ready for review.", 6000)

    def finish_review(self):
        self.review_window=None
        self.report_web("")

    def insert_in_editor(self,project):
        if self.host.process is not None:
            self.error("Wait for the main editor simulation to finish.")
            return False
        self.host.replace(project)
        if self.host.project is not project:
            return False
        self.host.fit_view()
        return True

    def close_after_insertion(self):
        self.saved=copy.deepcopy(self.project())
        self.close()

    def finish_construction(self):
        self.construction_job.deleteLater()
        self.construction_job=None
        self.report_web(self.web_status)
        self.construct_button.setEnabled(True)

    def run_detection(self, origin, *, on_result=None):
        if self.worker is not None:
            return
        if not MODEL.is_file() or (origin == "import" and self.source.isNull()):
            self.statusBar().showMessage("Add models/best.onnx and import an image for source detection.", 7000)
            return
        if origin == "canvas" and not any(r["kind"] in ("ink", "outline") and not r.get("highlight") for r in self.records):
            self.statusBar().showMessage("Draw or trace some ink before detecting on canvas.", 7000)
            return
        image = self.source if origin == "import" else self.canvas_image()
        self.worker = Detection(image, self.confidence.value() / 100, origin, self)
        self.worker.result.connect(on_result or self.accept_detections)
        self.worker.failed.connect(self.error)
        self.worker.finished.connect(self.detection_finished)
        self.detect_button.setEnabled(False)
        self.statusBar().showMessage("Detecting components…")
        self.report_web("Detecting components…")
        self.worker.start()

    def accept_detections(self, run):
        if run["origin"] == "canvas" and hashlib.sha256(png(self.canvas_image())).hexdigest() != run["image_sha256"]:
            self.statusBar().showMessage("Canvas changed during detection. Run detection again.", 7000)
            return
        self.remember()
        run["size"] = list(self.size_px)
        for record in self.records:
            if (record.get("review") == "pending" and "proposal_id" in record
                    and record.get("origin") == run["origin"]):
                record["review"] = "superseded"
        for prediction in run["predictions"]:
            prediction["id"] = uuid4().hex
            self.records.append({
                "id": uuid4().hex, "kind": "component", "label": prediction["label"],
                "rings": copy.deepcopy(prediction["rings"]), "proposal_id": prediction["id"],
                "origin": run["origin"], "review": "pending", "score": prediction["confidence"],
                **({"ocr": prediction["ocr"]} if "ocr" in prediction else {}),
            })
        self.runs.append(run)
        self.annotations.setChecked(True)
        self.set_mode("Select")
        self.refresh()
        found = len(run["predictions"])
        self.statusBar().showMessage(f"{found} component proposals found.", 10000)
        self.report_web(f"{found} component proposals found.")
        return True

    def detection_finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.detect_button.setEnabled(True)
        self.report_web(self.web_status)

    def insert_objects(self, incoming):
        self.remember()
        start = len(self.records)
        self.records.extend(incoming)
        self.board.scene().clearSelection()
        self.set_mode("Select")
        self.refresh()
        for item in self.board.scene().items():
            if item.data(0) is not None and item.data(0) >= start:
                item.setSelected(True)

    def destination(self, title, types, extension):
        filename, _ = QFileDialog.getSaveFileName(self, title, "", types)
        if filename and Path(filename).suffix.lower() != extension:
            filename += extension
            if Path(filename).exists():
                choice = QMessageBox.question(self, "Replace file", f"Replace {Path(filename).name}?")
                if choice != QMessageBox.StandardButton.Yes:
                    return ""
        return filename

    def write(self, filename, content):
        from PyQt6.QtCore import QSaveFile
        output = QSaveFile(filename)
        if (not output.open(QIODevice.OpenModeFlag.WriteOnly)
                or output.write(content) != len(content) or not output.commit()):
            self.error(output.errorString())
            return False
        self.statusBar().showMessage(f"Saved {Path(filename).name}", 5000)
        return True

    def error(self, message):
        self.statusBar().clearMessage()
        QMessageBox.warning(self, "CircuitBench Studio", message)
