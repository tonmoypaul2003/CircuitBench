"""Publication drawings in grid coordinates, independent of viewport and selection."""
from dataclasses import dataclass
from pathlib import Path
import re

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPdfWriter, QPen, QPolygonF
from PyQt6.QtSvg import QSvgGenerator
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                             QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from circuitbench.model import schematic_bounds
from .engineering_notes import caption

STYLES = {
    "Textbook color": ("#172538", "#007ea4", "#dceff6", False),
    "Analog CMOS": ("#182333", "#374d87", "#e8eaf5", True),
    "Monochrome · IEEE": ("#111111", "#111111", "#eeeeee", False),
}


@dataclass(frozen=True)
class Options:
    style: str = "Textbook color"
    iec: bool = False
    values: bool = True
    notes: bool = True
    grid: bool = False
    weight: float = 1.0
    readings: bool = False


def escape(text):
    substitutions = {"\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
                     "Ω": r"\ensuremath{\Omega}", "µ": r"\ensuremath{\mu}", "−": "-",
                     "°": r"\ensuremath{^\circ}", "π": r"\ensuremath{\pi}", "→": r"\ensuremath{\to}"}
    return "".join(substitutions.get(ch, "\\" + ch if ch in "#$%&_{}" else ch) for ch in text)


def typeset(text):
    match = re.fullmatch(r"([A-Za-z]+)_?([A-Za-z0-9]+)", text)
    if match and ("_" in text or match[2].isdigit()):
        return "$" + match[1] + "_{" + match[2] + "}$"
    return escape(text)


def value_label(part):
    value = part.value
    if part.kind in "QMJ":
        return value.removeprefix("GENERIC_")
    if part.kind in "VI":
        dc = re.fullmatch(r"(?:DC\s+)?([+-]?[0-9.]+[pnumkg]?)", value, re.I)
        if dc:
            return dc[1] + (" V" if part.kind == "V" else " A")
    match = re.fullmatch(r"([+-]?[0-9.]+)(meg|[tgkmunpf]?)", value, re.I)
    if part.kind in "RCL" and match:
        suffix = {"meg": "M", "u": "µ"}.get(match[2].lower(), match[2])
        return match[1] + " " + suffix + {"R": "Ω", "C": "F", "L": "H"}[part.kind]
    return value


class Drawing:
    """A short list of vector operations used by print preview and both exporters."""
    def __init__(self, project, options, readings=None):
        self.options = options
        self.ink, self.accent, self.shade, self.rails = STYLES[options.style]
        self.items = []
        self.labels = []
        self.left, self.top, self.right, self.bottom = schematic_bounds(project) or (-4,-3,4,3)
        self.left -= 2
        self.top -= 2
        self.right += 2
        self.bottom += 2
        if options.notes:
            for note in project.annotations:
                self.annotation(note)
        for wire in project.wires:
            self.line(*wire)
        for point in project.junctions:
            self.items.append(("dot", point, self.ink))
        for part in project.parts:
            if part.kind != "N":
                self.device(part, project)
        for part in project.parts:
            if part.kind == "N":
                self.device(part, project)
        if options.readings:
            for point, text in (readings or {}).items():
                self.label((point[0]+.4,point[1]-.5), text, self.accent)
        self.width = self.right-self.left
        self.height = self.bottom-self.top

    def line(self, *points, color=None, arrow=False):
        self.items.append(("arrow" if arrow else "line", points, color or self.ink))

    def label(self, point, text, color=None, math=False, align="left"):
        length = max(1, len(text)*.48)
        if align == "center":
            length = max(1, len(text)*.27)
        self.labels.append((point, text, color or self.ink, math, align))
        self.left = min(self.left, point[0] - (length if align != "left" else 1))
        self.right = max(self.right, point[0] + (length if align != "right" else 1))
        self.top = min(self.top, point[1]-1)
        self.bottom = max(self.bottom, point[1]+1)

    def annotation(self, note):
        x,y,text = note[:3]
        style = note[3] if len(note)>3 else {}
        kind = style.get("engineering")
        dx,dy = style.get("span", (0,0))
        a,b = (x,y),(x+dx,y+dy)
        pos = (x+dx/2+.3, y+dy/2-.55)
        if kind == "stage":
            self.items.append(("shade", (a,b), self.accent))
            pos = (min(x,x+dx)+.25,min(y,y+dy)-.5)
        elif kind == "voltage":
            self.label(a, "+", self.accent)
            self.label(b, "−", self.accent)
        elif kind in ("current","resistance"):
            self.line(a,b, color=self.accent, arrow=True)
            if kind == "resistance":
                size = .32 / (dx**2+dy**2)**.5
                self.line((x-dy*size,y+dx*size),(x+dy*size,y-dx*size),color=self.accent)
        else:
            pos = a
        self.label(pos, text, self.accent, bool(kind and kind != "stage"))

    def device(self, part, project):
        kind = part.kind
        pins = part.pins()
        x,y = part.x,part.y

        def local(px,py):
            for _ in range(part.rotation % 4):
                px,py = -py,px
            return x+px,y+py

        def path(*points, arrow=False):
            self.line(*(local(*point) for point in points), arrow=arrow)

        if kind == "N":
            self.items.append(("dot", pins[0], self.accent))
            if self.rails and part.value.lower() in ("vcc","vdd","vee","vss"):
                sign = -1 if part.value.lower() in ("vcc","vdd") else 1
                self.line((x,y),(x,y+sign*1.2),arrow=True)
                y += sign*1.2
            self.label((x+.4,y-.7),part.value,self.accent,True)
            return
        if kind == "G":
            path((0,0),(0,.45))
            for offset,half in ((.45,.62),(.67,.38),(.89,.16)):
                path((-half,offset),(half,offset))
            return
        if kind in "VI":
            path((-2,0),(-.8,0))
            path((.8,0),(2,0))
            self.items.append(("circle",(x,y),self.ink))
            if kind == "V":
                path((-.53,0),(-.21,0))
                path((-.37,-.16),(-.37,.16))
                path((.21,0),(.53,0))
            else:
                path((-.45,0),(.45,0),arrow=True)
        elif part.opamp_symbol:
            path((-3,-1),(-1.4,-1))
            path((-3,1),(-1.4,1))
            path((-1.4,-1.8),(-1.4,1.8),(1.8,0),(-1.4,-1.8))
            path((1.8,0),(3,0))
            for sign in (-1,1):
                path((0,sign*3),(0,sign*1.01))
                path((-1.2,sign),(-.8,sign))
            path((-1,-1.2),(-1,-.8))
        elif kind in "RCLD":
            self.items.append(("component", (kind, pins), self.ink))
        elif kind in "QMJ" and not part.legacy_pin_layout and not part.port_sides:
            family = project.device_models.get(part.value.upper(),{}).get("type","")
            if kind == "Q":
                path((-2,0),(-.35,0))
                path((-.35,-.85),(-.35,.85))
                path((-.35,-.43),(1,-1.13),(1,-2))
                path((-.35,.43),(1,1.13),(1,2))
                tail, tip = (-.03,.59),(.84,1.04)
                path(*( (tip,tail) if family=="PNP" else (tail,tip)),arrow=True)
            else:
                path((-2,0),(-.45,0))
                path((-.45,-.88),(-.45,.88))
                path((1,-2),(1,-.74),(-.08,-.74))
                path((1,2),(1,.74),(-.08,.74))
                if kind == "J":
                    path((-.08,-.74),(-.08,.74))
                    path((-.45,0),(-.08,0),arrow=True)
                else:
                    for center in (-.74,0,.74):
                        path((-.08,center-.22),(-.08,center+.22))
                    body = (3,0) if len(pins)==4 else (1,0)
                    path((-.08,0),body)
                    if len(pins)==3:
                        path(body,(1,.74))
                    path(*(((-.04,0),(.65,0)) if family.startswith("P") else ((.65,0),(-.04,0))),arrow=True)
        else:
            # Preserve exact terminal positions for custom, digital and hierarchical symbols.
            sx = max(1, max(abs(px-x) for px,py in pins)-1)
            sy = max(1, max(abs(py-y) for px,py in pins)-1)
            self.items.append(("box", ((x-sx,y-sy),(x+sx,y+sy)), self.ink))
            for index, (px,py) in enumerate(pins):
                edge = (max(x-sx,min(x+sx,px)),max(y-sy,min(y+sy,py)))
                self.line((px,py),edge)
                if index < len(part.port_names):
                    self.label((edge[0]+(.2 if px<x else -.2),edge[1]-.35),
                               part.port_names[index],self.accent,align="left" if px<x else "right")
            self.label((x,y),part.value,self.ink,align="center")
        vertical = part.rotation % 2
        right = max(px for px,py in pins)
        top = min(py for px,py in pins)
        pos = (right+1.25,y-.4) if vertical or kind in "QMJ" else (x,top-1.2)
        if part.opamp_symbol:
            pos = (right+1.25,y-.4)
        if kind in "QMJ" and part.rotation == 2:
            pos = (min(px for px,py in pins)-1.25,y-.4)
        align = "left" if vertical or kind in "QMJ" or part.opamp_symbol else "center"
        if kind in "QMJ" and part.rotation == 2:
            align = "right"
        if part.label_style.get("name",True):
            self.label(pos,part.ref,math=True,align=align)
        if self.options.values and part.label_style.get("value",True) and (kind in "RCLDVIQMJ" or part.opamp_symbol):
            self.label((pos[0],pos[1]+.95 if align!="center" else y+1.2),value_label(part),align=align)

    def paint(self, painter, width, height):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(QRectF(0,0,width,height), QColor("white"))
        scale = min(width/self.width, height/self.height)
        painter.translate((width-self.width*scale)/2,(height-self.height*scale)/2)
        painter.scale(scale,scale)
        painter.translate(-self.left,-self.top)
        if self.options.grid and self.width*self.height < 30000:
            painter.setPen(QPen(QColor("#d5dce1"),.055))
            for x in range(int(self.left),int(self.right)+1):
                for y in range(int(self.top),int(self.bottom)+1):
                    painter.drawPoint(QPointF(x,y))
        for kind, data, color in self.items:
            painter.setPen(QPen(QColor(color), .065*self.options.weight))
            if kind == "component":
                self.paint_component(painter,*data)
            elif kind == "circle":
                painter.drawEllipse(QPointF(*data),.8,.8)
            elif kind == "dot":
                painter.setBrush(QColor(color))
                painter.drawEllipse(QPointF(*data),.13,.13)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif kind in ("shade","box"):
                box = QRectF(*[QPointF(*p) for p in data]).normalized()
                if kind == "shade":
                    painter.fillRect(box,QColor(self.shade))
                painter.drawRect(box)
            else:
                points = [QPointF(*p) for p in data]
                painter.drawPolyline(QPolygonF(points))
                if kind == "arrow":
                    a,b = points[-2:]
                    delta = b-a
                    length = (delta.x()**2+delta.y()**2)**.5
                    if length:
                        unit = delta/length
                        perpendicular = QPointF(-unit.y(),unit.x())
                        base = b-unit*.4
                        painter.setBrush(QColor(color))
                        painter.drawPolygon(QPolygonF([b,base+perpendicular*.14,base-perpendicular*.14]))
                        painter.setBrush(Qt.BrushStyle.NoBrush)
        font = QFont("Times New Roman")
        font.setPixelSize(20)
        for (x,y),text,color,math,align in self.labels:
            painter.save()
            painter.translate(x,y)
            painter.scale(.039,.039)
            font.setItalic(math)
            painter.setFont(font)
            painter.setPen(QColor(color))
            label = caption(text) if math else text
            if math and re.fullmatch(r"[A-Za-z]+[0-9]+",text):
                label = caption(re.sub(r"([0-9]+)$", r"_\1",text))
            offset = painter.fontMetrics().horizontalAdvance(label)*{"center":.5,"left":0,"right":1}[align]
            painter.drawText(QPointF(-offset,6),label)
            painter.restore()

    def paint_component(self,painter,kind,pins):
        a,b = (QPointF(*p) for p in pins)
        painter.save()
        painter.translate((a+b)*.5)
        from math import atan2, degrees
        painter.rotate(degrees(atan2((b-a).y(),(b-a).x())))
        def path(*points):
            painter.drawPolyline(QPolygonF([QPointF(*p) for p in points]))
        path((-2,0),(-.8,0))
        path((.8,0),(2,0))
        if kind=="R":
            if self.options.iec:
                painter.drawRect(QRectF(-.8,-.32,1.6,.64))
            else:
                path((-.8,0),(-.6,-.3),(-.35,.3),(-.1,-.3),(.15,.3),(.4,-.3),(.65,.3),(.8,0))
        elif kind=="C":
            for sign in (-1,1):
                path((sign*.8,0),(sign*.17,0))
                path((sign*.17,-.55),(sign*.17,.55))
        elif kind=="L":
            for i in range(4):
                painter.drawArc(QRectF(-.8+i*.4,-.36,.4,.72),0,180*16)
        elif kind=="D":
            path((-.8,0),(-.48,0),(-.48,.44),(.44,0),(-.48,-.44),(-.48,0))
            path((.44,-.44),(.44,.44))
            path((.44,0),(.8,0))
        painter.restore()

    def latex(self):
        """Return an input-ready fragment with editable CircuitikZ devices and TikZ paths."""
        def point(p):
            return f"({p[0]:g},{-p[1]:g})"
        colors = {self.ink:"cbink",self.accent:"cbaccent"}
        lines = [r"% Preamble: \usepackage{graphicx,circuitikz}",r"\begingroup",
                 rf"\definecolor{{cbink}}{{HTML}}{{{self.ink[1:]}}}",
                 rf"\definecolor{{cbaccent}}{{HTML}}{{{self.accent[1:]}}}",
                 rf"\definecolor{{cbshade}}{{HTML}}{{{self.shade[1:]}}}",
                 r"\resizebox{\linewidth}{!}{%",
                 rf"\begin{{circuitikz}}[x=3mm,y=3mm,line width={self.options.weight*.55:g}pt,"
                 + ("european resistors" if self.options.iec else "american resistors") + "]",
                 r"\ctikzset{bipoles/length=11mm}"]
        if self.options.grid:
            lines.append(rf"\draw[gray!18,step=3mm] {point((self.left,self.bottom))} grid {point((self.right,self.top))};")
        for kind, data, color in self.items:
            ink = colors[color]
            if kind == "component":
                symbol,pins = data
                device = symbol
                lines.append(rf"\draw[cbink] {point(pins[0])} to[{device}] {point(pins[1])};")
            elif kind == "circle":
                lines.append(rf"\draw[{ink}] {point(data)} circle[radius=2.4mm];")
            elif kind == "dot":
                lines.append(rf"\fill[{ink}] {point(data)} circle[radius=0.4mm];")
            elif kind in ("box","shade"):
                fill = ",fill=cbshade" if kind=="shade" else ""
                lines.append(rf"\draw[{ink}{fill}] {point(data[0])} rectangle {point(data[1])};")
            else:
                arrow = ",->" if kind=="arrow" else ""
                lines.append(rf"\draw[{ink}{arrow}] " + " -- ".join(map(point,data)) + ";")
        for pos,text,color,math,align in self.labels:
            anchor = {"left":"west","right":"east","center":"center"}[align]
            label = typeset(text) if math else escape(text)
            lines.append(rf"\node[anchor={anchor},inner sep=0pt,font=\small,text={colors[color]}] at {point(pos)} {{{label}}};")
        lines.extend([r"\end{circuitikz}%",r"}",r"\endgroup",""])
        return "\n".join(lines)

    def export(self, path):
        path = Path(path)
        extension = path.suffix.lower()
        if extension==".tex":
            path.write_text(self.latex(),encoding="utf8")
            return
        scale = min(40, 4000/max(self.width,self.height))
        size = QSize(max(1,round(self.width*scale)),max(1,round(self.height*scale)))
        if extension==".svg":
            target = QSvgGenerator()
            target.setFileName(str(path))
            target.setSize(size)
            target.setViewBox(QRectF(0,0,size.width(),size.height()))
            target.setTitle("CircuitBench schematic")
        elif extension==".pdf":
            target = QPdfWriter(str(path))
            size = QSize(target.width(),target.height())
        elif extension==".png":
            target = QImage(size,QImage.Format.Format_RGB32)
        else:
            raise ValueError("Choose .tex, .svg, .pdf or .png.")
        painter = QPainter(target)
        if not painter.isActive():
            raise OSError("Cannot open the selected export file.")
        try:
            self.paint(painter,size.width(),size.height())
        finally:
            painter.end()
        if extension==".png" and not target.save(str(path),"PNG"):
            raise OSError("Unable to save PNG.")

class Preview(QWidget):
    drawing = None

    def paintEvent(self, event):
        if self.drawing:
            painter = QPainter(self)
            self.drawing.paint(painter,self.width(),self.height())
            painter.end()


class PublicationDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        from .canvas import engineering
        self.setWindowTitle("Schematic publication preview")
        self.resize(980,640)
        self.editor = editor
        self.readings = {}
        if editor.active_readings:
            voltages = {n["net"]:n["value"] for n in editor.active_readings["nodes"]}
            for point, net in editor.reading_nets.items():
                if net in voltages and net != "0":
                    self.readings.setdefault(net,(point,engineering(voltages[net],"V")))
        form = QFormLayout()
        self.style = QComboBox()
        self.style.addItems(STYLES)
        form.addRow("Style",self.style)
        self.resistor = QComboBox()
        self.resistor.addItems(["IEEE zigzag","IEC rectangle"])
        form.addRow("Resistors",self.resistor)
        self.weight = QSpinBox()
        self.weight.setRange(50,200)
        self.weight.setSuffix("%")
        self.weight.setValue(100)
        form.addRow("Line weight",self.weight)
        self.values = QCheckBox("Component values")
        self.values.setChecked(True)
        self.notes = QCheckBox("Annotations")
        self.notes.setChecked(True)
        self.grid = QCheckBox("Grid")
        self.volts = QCheckBox("Operating-point voltages")
        self.volts.setEnabled(bool(self.readings))
        for box in (self.values,self.notes,self.grid,self.volts):
            form.addRow(box)
            box.toggled.connect(self.redraw)
        self.preview = Preview()
        self.preview.setMinimumSize(390,280)
        body = QHBoxLayout()
        body.addLayout(form)
        body.addWidget(self.preview,1)
        layout = QVBoxLayout(self)
        layout.addLayout(body,1)
        self.style.currentTextChanged.connect(self.redraw)
        self.resistor.currentIndexChanged.connect(self.redraw)
        self.weight.valueChanged.connect(self.redraw)
        self.redraw()
        buttons = QHBoxLayout()
        self.export_status = QLabel("LaTeX requires graphicx and circuitikz.")
        buttons.addWidget(self.export_status)
        buttons.addStretch()
        self.copy_button = QPushButton("Copy LaTeX")
        self.copy_button.setToolTip("Copy the current CircuitikZ figure as plain text.")
        self.copy_button.clicked.connect(self.copy_latex)
        buttons.addWidget(self.copy_button)
        for label, extension in (("LaTeX", "tex"),("SVG","svg"),("PDF","pdf"),("PNG","png")):
            button = QPushButton("Export "+label)
            button.clicked.connect(lambda checked=False, ext=extension: self.save(ext))
            buttons.addWidget(button)
        layout.addLayout(buttons)

    def redraw(self):
        options = Options(self.style.currentText(),self.resistor.currentIndex()==1,
                          self.values.isChecked(),self.notes.isChecked(),self.grid.isChecked(),
                          self.weight.value()/100,self.volts.isChecked())
        self.preview.drawing = Drawing(self.editor.project,options,dict(self.readings.values()))
        if hasattr(self, "export_status"):
            self.export_status.setText("LaTeX requires graphicx and circuitikz.")
        self.preview.update()

    def copy_latex(self):
        QApplication.clipboard().setText(self.preview.drawing.latex())
        self.export_status.setText("LaTeX copied · Requires graphicx and circuitikz.")

    def save(self, extension):
        from .preferences import folder
        root = Path(folder("export_folder"))
        name = self.editor.path.stem if self.editor.path else "Schematic"
        path,_ = QFileDialog.getSaveFileName(self,"Export schematic",str(root/f"{name}.{extension}"),
                                             f"{extension.upper()} (*.{extension})")
        if path:
            target = Path(path)
            if not target.suffix:
                target = target.with_suffix("."+extension)
            try:
                self.preview.drawing.export(target)
            except (OSError,ValueError) as error:
                self.editor.error(str(error))
                return
            self.editor.statusBar().showMessage(f"Exported {target}",5000)
