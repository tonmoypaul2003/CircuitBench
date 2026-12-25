"""Schematic canvas using integer model coordinates."""
from collections import Counter
from dataclasses import replace
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QPolygonF, QColor, QFontMetrics, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QLineEdit, QWidget

from circuitbench.commands import add_wire, wire_bend
from circuitbench.connectivity import wire_contacts
from circuitbench.model import schematic_bounds, MODELED_SYMBOLS, Part, COMPONENT_SYMBOLS as SYMBOLS, connectivity, on_wire, part_parameters
from .desktop_theme import desktop_colors
from .preferences import pref
from .device_symbols import draw_device
from circuitbench.spice_library import MODEL_PORTS


SCHEMATIC_COLORS = {
    "#edf2f0": "panel", "#fcfdfc": "sheet", "#cbd9d1": "grid", "#86a49b": "boundary",
    "#0f766e": "net", "#157c72": "net", "#173d37": "ink", "#162e29": "ink",
    "#d46127": "selection", "#80469c": "marker", "#1d56b3": "highlight", "#b34b1d": "current",
}


SOURCE_LABELS = {
    "dc": "DC", "ac": "AC", "ac_phase": "AC φ",
    "SIN:0": "Offset", "SIN:1": "Amp", "SIN:2": "f", "SIN:3": "Delay",
    "SIN:4": "Damp", "SIN:5": "φ",
    "PULSE:3": "Rise", "PULSE:4": "Fall", "PULSE:5": "Width", "PULSE:6": "Period",
    "EXP:0": "Init", "EXP:1": "Pulse", "EXP:2": "Rise delay", "EXP:3": "Rise τ",
    "EXP:4": "Fall delay", "EXP:5": "Fall τ",
}


def parameter_label(key,name,value):
    if key=="waveform":
        return value
    if key=="PWL:0":
        return f"{len(value.split())//2} PWL pairs"
    caption,_,unit = name.partition(" (")
    name = SOURCE_LABELS.get(key,caption)
    if key in ("ac_phase","SIN:5"):
        return f"{name} {value}°"
    return f"{name} {value} {unit[:-1]}" if unit else f"{name} {value}"


def engineering(value, unit):
    for scale, prefix in ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1, ""),
                          (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
        if abs(value) >= scale or value == 0:
            return f"{value/scale:.4g} {prefix if value else ''}{unit}"
    return f"{value:.3g} {unit}"


class Canvas(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.cell = float(pref("canvas_cell", 18))
        self.offset = QPointF()
        self.begin = None
        self.drag = None
        self.move_preview = None
        self.group_offset = (0, 0)
        self.library_drag = False
        self.setAcceptDrops(True)
        self.pointer = (0, 0)
        self.setMouseTracking(True)
        self.flow_currents = ()
        self.flow_phase = 0.0
        self._junction_geometry = None
        self._painted_junctions = ()
        self.annotation_editor = None
        self.annotation_draft = None
        self.annotation_index = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def vertical_wires(self):
        return pref("vertical_wire_first", False, getattr(self.editor, "theme_settings", None))

    def origin(self):
        return QPointF(self.width()/2, self.height()/2) + self.offset

    def grid(self, pos):
        p = (pos - self.origin()) / self.cell
        return round(p.x()), round(p.y())

    def ink(self, light):
        if getattr(self,"glow_ink",None) is not None:
            return self.glow_ink
        if light=="#173d37" and getattr(self,"symbol_color",None):
            return QColor(self.symbol_color)
        colors = desktop_colors(self.editor.dark_theme)
        return QColor(colors.get(SCHEMATIC_COLORS.get(light), light))

    def paintEvent(self, event):
        self.label_hits = []
        tools = getattr(self.editor, "workbench_tools", None)
        if tools is not None:
            tools.sync_canvas()
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.ink("#edf2f0"))
        origin = self.origin()
        bounds = schematic_bounds(self.editor.project)
        left, top, right, bottom = -26, -17, 26, 17
        if bounds:
            x0, y0, x1, y1 = bounds
            left, top = min(left,x0-4), min(top,y0-3)
            right, bottom = max(right,x1+4), max(bottom,y1+3)
        sheet = QRectF(origin.x()+left*self.cell, origin.y()+top*self.cell,
                       (right-left)*self.cell, (bottom-top)*self.cell)
        painter.fillRect(sheet, self.ink("#fcfdfc"))
        painter.setPen(self.ink("#cbd9d1"))
        x = origin.x() % self.cell
        while getattr(self.editor,'show_dots',True) and x < self.width():
            y = origin.y() % self.cell
            while y < self.height():
                painter.drawPoint(QPointF(x, y))
                y += self.cell
            x += self.cell
        painter.setPen(self.ink("#86a49b"))
        painter.drawRect(sheet)
        for column in range(4):
            center = sheet.left() + sheet.width()*(column+.5)/4
            painter.drawText(QPointF(center-4, sheet.top()-6), str(column+1))
        for row in range(3):
            center = sheet.top() + sheet.height()*(row+.5)/3
            painter.drawText(QPointF(sheet.left()-16, center+4), "ABC"[row])
        self.paint_schematic(painter, origin)

    def paint_schematic(self, painter, origin):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(origin)
        painter.scale(self.cell, self.cell)
        project = self.editor.project
        settings = getattr(self.editor, "theme_settings", None)
        self.label_scale = pref("canvas_label_scale", 100, settings) if settings is not None else 100
        from .engineering_notes import paint
        for i,note in enumerate(project.annotations):
            if self.annotation_draft is not None and i == self.annotation_draft[1]:
                continue
            x,y,text = note[:3]
            style = note[3] if len(note)>3 else {}
            if style.get("engineering"):
                paint(painter, note, self.cell, self.ink("#1d56b3"), i == self.annotation_index)
                continue
            painter.save()
            painter.translate(x,y)
            painter.scale(1/self.cell,1/self.cell)
            font = painter.font()
            font.setPixelSize(style.get("size",12))
            font.setBold(style.get("bold",False))
            font.setItalic(style.get("italic",False))
            painter.setFont(font)
            color = style.get("color",project.element_colors.get(f"text:{i}"))
            painter.setPen(QColor(color) if color else self.ink("#173d37"))
            painter.drawText(QPointF(0,0),text)
            if i==getattr(self,"annotation_index",None):
                painter.drawLine(0,3,painter.fontMetrics().horizontalAdvance(text),3)
            painter.restore()
        reading = self.editor.bias_list.selectedItems()
        net, terminal = reading[0].data(Qt.ItemDataRole.UserRole) if reading else (None, None)
        highlighted = {point for point, name in self.editor.reading_nets.items()
                       if name == net or name.casefold() == getattr(self.editor, "probed_net", None)}
        highlight_ink = self.ink("#1d56b3")
        live = getattr(self.editor, "live_action", None)
        live_values = {}
        if live and live.isChecked() and self.editor.active_readings is self.editor.live_readings and self.editor.live_readings:
            live_values = {node["net"]: node["value"] for node in self.editor.live_readings["nodes"]}
        trace_values = getattr(self.editor,"digital_values",{})
        digital_nodes = getattr(self.editor,"digital_nodes",{})
        for index, (a, b) in enumerate(project.wires):
            wire_ink = self.ink("#d46127" if index in self.editor.selected_wires else "#0f766e")
            logic = trace_values.get(digital_nodes.get(a))
            if logic is not None and index not in self.editor.selected_wires:
                wire_ink = self.ink({"0":"#64748b","1":"#14805e","x":"#c34538","z":"#8158b8"}.get(logic,"#3d629f"))
            voltage = live_values.get(self.editor.reading_nets.get(a))
            if voltage is not None and index not in self.editor.selected_wires:
                wire_ink = self.ink("#64748b" if abs(voltage) < .001 else
                                    "#2563eb" if voltage > 0 else "#9333ea")
            painter.setPen(QPen(highlight_ink if a in highlighted else wire_ink,
                               .20 if a in highlighted else .09))
            painter.drawLine(QPointF(*a), QPointF(*b))
        painter.setPen(QPen(self.ink("#0f766e"), .09))
        if self.begin is not None:
            bend = wire_bend(self.begin, self.pointer, vertical_first=self.vertical_wires())
            painter.drawLine(QPointF(*self.begin), QPointF(*bend))
            painter.drawLine(QPointF(*bend), QPointF(*self.pointer))
        if self.editor.mode == "Wire" and self.underMouse():
            self.draw_wire_target(painter)
        geometry = (tuple(project.wires), tuple(project.junctions))
        if geometry != self._junction_geometry:
            wires, junctions = geometry
            points = {point for wire in wires for point in wire} | set(junctions)
            counts = Counter()
            for wire, contacts in wire_contacts(wires, points):
                for point in contacts:
                    counts[point] += 1 if point in wire else 2
            self._painted_junctions = tuple(sorted({point for point, count in counts.items() if count >= 3}
                                                   | set(junctions)))
            self._junction_geometry = geometry
        selected_junctions = {project.junctions[i] for i in self.editor.selected_junctions}
        for p in self._painted_junctions:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(highlight_ink if p in highlighted else
                             self.ink("#d46127" if p in selected_junctions else "#0f766e"))
            painter.drawEllipse(QPointF(*p), .13, .13)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index, part in enumerate(project.parts):
            selected = index in self.editor.selected_parts
            painter.save()
            painter.translate(part.x, part.y)
            painter.rotate(part.rotation * 90)
            self.symbol_color = part.label_style.get("symbol_color",project.element_colors.get(part.ref))

            def draw_component():
                if part.kind == "DL":
                    from .digital_canvas import draw
                    draw(self,painter,part,selected)
                elif part.kind == "X":
                    self.draw_subcircuit(painter, part, selected)
                elif part.kind in MODELED_SYMBOLS:
                    self.draw_modeled_symbol(painter, part, selected)
                else:
                    self.draw_symbol(painter, part.kind, selected)

            if part is getattr(self.editor,"component_highlight",None):
                self.glow_ink = QColor(highlight_ink)
                self.glow_ink.setAlpha(65)
                for dx,dy in ((-.10,0),(.10,0),(0,-.10),(0,.10)):
                    painter.save()
                    painter.translate(dx,dy)
                    draw_component()
                    painter.restore()
                self.glow_ink = highlight_ink
            draw_component()
            self.glow_ink = None
            self.symbol_color = None
            painter.restore()
            if selected and part.kind in MODELED_SYMBOLS:
                self.draw_pin_targets(painter, part)
            painter.save()
            painter.translate(part.x, part.y)
            painter.scale(1/self.cell, 1/self.cell)
            color = project.element_colors.get(part.ref)
            painter.setPen(QColor(color) if color else self.ink("#162e29"))
            powers = getattr(self.editor, "part_powers", {})
            if getattr(self.editor, "power_visible", False) and self.editor.active_readings and index in powers:
                painter.drawText(QPointF(8, 38), engineering(powers[index], "W"))
            if part.kind != "G":
                style = part.label_style
                left = -max(self.cell*.9+5,(part.x-min((x for x,_ in part.pins()),default=part.x))*self.cell+5)
                fields = []
                if part.kind!="N" and style.get("name",True):
                    fields.append(("name",part.ref))
                if style.get("value",True):
                    if "hidden_parameters" in style:
                        hidden = set(style["hidden_parameters"])
                        fields.extend((f"param:{key}", parameter_label(key,name,value))
                                      for key,name,value in part_parameters(project,part) if key not in hidden)
                    elif part.kind!="DL":
                        fields.append(("value",part.value))
                for line,(field,text) in enumerate(fields):
                    self.draw_label(painter,("part",index,field),(part.x,part.y),text,style,
                                    default_x=left,line=line)
            if part.kind=="DL":
                from .digital_canvas import reading
                value = reading(self.editor,part)
                if value is not None:
                    painter.drawText(QPointF(0, max(1.1,self.cell*1.25)+12),value)
            painter.restore()
        if highlighted:
            painter.setPen(QPen(highlight_ink, .09))
            for point in {pin for part in project.parts for pin in part.pins()} & highlighted:
                radius = .30 if point == terminal else .18
                painter.drawEllipse(QPointF(*point), radius, radius)
        bias = getattr(self.editor,"bias_action",None)
        if bias and bias.isChecked():
            if self.editor.active_readings:
                self.draw_bias(painter)
            else:
                painter.save()
                painter.scale(1/self.cell,1/self.cell)
                painter.setPen(self.ink("#0f766e"))
                seen = set()
                nodes = connectivity(project)
                if any(part.kind == "DL" for part in project.parts):
                    from circuitbench.digital_schematic import digital_net_names
                    nodes = digital_net_names(project, nodes)
                for (x,y),net in nodes.items():
                    if net not in seen:
                        painter.drawText(QPointF(x*self.cell+4,y*self.cell-5),net)
                        seen.add(net)
                painter.restore()
        self.draw_current_flow(painter)
        if self.editor.markers_visible:
            self.draw_markers(painter)
        if (self.underMouse() or self.library_drag) and self.editor.mode in SYMBOLS:
            self.draw_placement(painter)
        if self.drag and self.drag[0] in ("box", "group"):
            self.draw_selection_preview(painter)
        self.draw_resize_handles(painter)

    def resizable_subcircuit(self):
        part = getattr(self.editor, "selected", None)
        if (part and self.editor.mode == "Select" and part.kind == "X"
                and not part.opamp_symbol and len(self.editor.selected_parts) == 1):
            return part
        return None

    @staticmethod
    def resize_geometry(part):
        width, height, _ = part.box_geometry()
        minimum_width, minimum_height, _ = part.default_box_geometry()
        if part.rotation % 2:
            return height, width, minimum_height, minimum_width
        return width, height, minimum_width, minimum_height

    def resize_handles(self, part):
        width, height, _, _ = self.resize_geometry(part)
        for sx, sy in ((-1,-1), (0,-1), (1,-1), (-1,0), (1,0),
                       (-1,1), (0,1), (1,1)):
            yield sx, sy, QPointF(part.x + sx*width, part.y + sy*height)

    def resize_handle_at(self, position):
        part = self.resizable_subcircuit()
        if part is not None:
            location = (position-self.origin())/self.cell
            for sx, sy, handle in self.resize_handles(part):
                if (location-handle).manhattanLength() <= 8/self.cell:
                    return sx, sy
        return None

    def resize_target(self, part, position, modifiers):
        _, start, (sx, sy) = self.drag
        width, height, min_width, min_height = self.resize_geometry(part)
        delta = (position - start)/self.cell
        centered = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        divisor = 1 if centered else 2
        dw, dh = sx*delta.x()/divisor, sy*delta.y()/divisor
        if sx and sy and modifiers & Qt.KeyboardModifier.ShiftModifier:
            factor = max((dw/width, dh/height), key=abs)
            factor = max(factor, min_width/width - 1, min_height/height - 1)
            dw, dh = factor*width, factor*height
        new_width = max(min_width, width + round(dw))
        new_height = max(min_height, height + round(dh))
        x = part.x if centered else part.x + sx*(new_width-width)
        y = part.y if centered else part.y + sy*(new_height-height)
        return x, y, new_width, new_height

    def draw_resize_handles(self, painter):
        part = self.resizable_subcircuit()
        if part is None:
            return
        painter.save()
        color = self.ink("#157c72")
        painter.setPen(QPen(color, 1/self.cell))
        if self.drag and self.drag[0] == "resize":
            x, y, width, height = self.resize_preview
            painter.setPen(QPen(color, 1/self.cell, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(x-width, y-height, 2*width, 2*height))
        elif not self.drag:
            radius = 3/self.cell
            painter.setBrush(self.ink("#fcfdfc"))
            for _, _, point in self.resize_handles(part):
                painter.drawRect(QRectF(point.x()-radius, point.y()-radius, 2*radius, 2*radius))
        painter.restore()

    def draw_selection_preview(self, painter):
        mode, start, _ = self.drag
        edge = self.ink("#157c72")
        painter.setPen(QPen(edge, .07, Qt.PenStyle.DashLine))
        if mode == "box":
            fill = QColor(edge)
            fill.setAlpha(32)
            painter.setBrush(fill)
            painter.drawRect(QRectF(QPointF(*start), QPointF(*self.pointer)).normalized())
            return
        dx, dy = self.group_offset
        if not (dx or dy):
            return
        editor = self.editor
        delta = dx, dy
        if self.move_preview is None or self.move_preview[0] != delta:
            self.move_preview = delta, editor.routed_move(*delta)[0]
        ghost = self.move_preview[1]
        if ghost is None:
            painter.setPen(QPen(self.ink("#d46127"), .1, Qt.PenStyle.DashLine))
        else:
            original = set(editor.project.wires)
            for a, b in ghost.wires:
                if (a, b) not in original:
                    painter.drawLine(QPointF(*a), QPointF(*b))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for i in editor.selected_parts:
            part = editor.project.parts[i]
            center = QPointF(part.x+dx, part.y+dy)
            painter.drawRect(QRectF(center.x()-1.1, center.y()-1.1, 2.2, 2.2))
            if ghost is None:
                continue
            painter.save()
            painter.translate(center)
            painter.rotate(part.rotation*90)
            if part.kind == "DL":
                from .digital_canvas import draw
                draw(self,painter,part,True)
            elif part.kind == "X":
                self.draw_subcircuit(painter, part, True)
            elif part.kind in MODELED_SYMBOLS:
                self.draw_modeled_symbol(painter, part, True)
            else:
                self.draw_symbol(painter, part.kind, True)
            painter.restore()
            self.draw_alignment_guides(painter, (part.x + dx, part.y + dy), editor.selected_parts)

    def symbol_thumbnail(self, part):
        image = QPixmap(104, 60)
        part = replace(part, rotation=0)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(52, 30)
        pins = part.pins()
        horizontal = max((abs(x - part.x) for x, _ in pins), default=0)
        vertical = max((abs(y - part.y) for _, y in pins), default=0)
        scale = min(45 / max(horizontal, 2), 24 / max(vertical, 1.4), 17)
        painter.scale(scale, scale)
        if part.kind == "DL":
            from .digital_canvas import draw
            draw(self,painter,part,False)
        elif part.kind == "X":
            self.draw_subcircuit(painter, part)
        elif part.kind in MODELED_SYMBOLS:
            self.draw_modeled_symbol(painter, part, False)
        else:
            self.draw_symbol(painter, part.kind, False)
        painter.end()
        return image

    def draw_wire_target(self, painter):
        point = self.pointer
        project = self.editor.project
        terminals = self.editor.reading_nets
        on_segment = any(on_wire(point, wire) for wire in project.wires)
        if point not in terminals and not on_segment:
            return
        painter.save()
        painter.setPen(QPen(self.ink("#1d56b3"), .13))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        center = QPointF(*point)
        painter.drawEllipse(center, .27, .27)
        if point in terminals:
            painter.drawEllipse(center, .40, .40)
        painter.restore()

    def draw_alignment_guides(self, painter, point, excluded=()):
        x, y = point
        candidates = [part for index, part in enumerate(self.editor.project.parts)
                      if index not in excluded and (part.x, part.y) != point]
        painter.save()
        painter.setPen(QPen(self.ink("#1d56b3"), .065, Qt.PenStyle.DashLine))
        for align, distance in ((lambda p: p.x == x, lambda p: abs(p.y - y)),
                                (lambda p: p.y == y, lambda p: abs(p.x - x))):
            match = min((p for p in candidates if align(p)), key=distance, default=None)
            if match is not None and distance(match) <= 24:
                painter.drawLine(QPointF(x, y), QPointF(match.x, match.y))
        painter.restore()

    def draw_placement(self, painter):
        self.draw_alignment_guides(painter, self.pointer)
        painter.save()
        painter.translate(*self.pointer)
        if self.library_drag and self.editor.mode in ("R", "C", "L", "V", "I", "D"):
            wire = next((wire for wire in self.editor.project.wires if on_wire(self.pointer, wire)), None)
            if wire and wire[0][0] == wire[1][0]:
                painter.rotate(90)
        painter.setOpacity(.6)
        kind = self.editor.mode
        if kind=="DL":
            from .digital_canvas import draw
            preview = self.editor.digital_placement(Part("",kind,0,0,"AND"))
            draw(self,painter,preview,True)
        elif kind == "X" or kind in MODELED_SYMBOLS:
            models = self.editor.project.subcircuits if kind == "X" else self.editor.project.device_models
            model = (self.editor.placement_subcircuit() if kind == "X" else
                     models.get(self.editor.placement_value))
            if model:
                ports = model["ports"] if kind == "X" else list(MODEL_PORTS[model["type"]][1])
                preview = Part("", kind, 0, 0, self.editor.placement_value, port_names=ports)
                if kind == "X":
                    preview.port_sides = model.get("sides", [])
                    preview.opamp_symbol = preview.is_op07() and not preview.port_sides
                    self.draw_subcircuit(painter, preview, True)
                else:
                    self.draw_modeled_symbol(painter, preview, True)
        else:
            self.draw_symbol(painter, kind, True)
        painter.setOpacity(1)
        painter.setPen(QPen(self.ink("#d46127"), .06))
        painter.drawEllipse(QPointF(0, 0), .22, .22)
        painter.drawLine(QPointF(-.36, 0), QPointF(.36, 0))
        painter.drawLine(QPointF(0, -.36), QPointF(0, .36))
        painter.restore()

    def enterEvent(self, event):
        self.pointer = self.grid(event.position())
        self.editor.coordinates.setText(f"X {self.pointer[0]}   Y {self.pointer[1]}")
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def marker_positions(self):
        by_ref = {part.ref.upper(): part for part in self.editor.project.parts}
        for index, marker in enumerate(self.editor.project.markers):
            unit = "W" if marker.get("power") else "A" if marker["kind"]=="I" else "V"
            code = "p" if marker.get("power") else marker["kind"]
            name = marker.get("name") or f"{code}{index+1}"
            values = getattr(self.editor,"marker_values",{})
            reading = values.get(index) if self.editor.active_readings else None
            detail = engineering(reading,unit) if reading is not None else unit
            if marker["kind"] == "I":
                part = by_ref.get(marker["ref"].upper())
                if part and marker["pin"] < len(part.pins()):
                    yield index, part.pins()[marker["pin"]], f"{name} · {detail}"
            else:
                for point, suffix in zip(marker["points"], ("+", "−") if marker["kind"] == "VD" else ("",)):
                    yield index, point, f"{name}{suffix} · {detail}"

    def draw_markers(self, painter):
        markers = list(self.marker_positions())
        if self.editor.marker_start is not None:
            markers.append((-1, self.editor.marker_start, "+"))
        for index, point, text in markers:
            active = index in self.editor.selected_markers
            color = self.ink("#d46127" if active else "#80469c")
            style = self.editor.project.markers[index].get("label_style",{}) if index>=0 else {}
            point_color = QColor(style["point_color"]) if style.get("point_color") else color
            painter.setPen(QPen(point_color, .08))
            painter.setBrush(point_color if style.get("fill",True) else Qt.BrushStyle.NoBrush)
            radius = (6 if active else 4) / self.cell
            painter.save()
            painter.translate(*point)
            painter.rotate(90*style.get("rotation",0))
            painter.scale(-1 if style.get("mirror") else 1,1)
            painter.drawPolygon(QPolygonF([QPointF(0,0),QPointF(radius*1.4,-radius*.65),
                                          QPointF(radius*1.0,-radius*1.65)]))
            painter.restore()
            painter.save()
            painter.translate(*point)
            painter.scale(1/self.cell, 1/self.cell)
            name,separator,value = text.partition(" · ")
            visible = [name if style.get("name",True) else "",value if style.get("value",True) else ""]
            painter.setPen(color)
            self.draw_label(painter,("marker",index),point," · ".join(filter(None,visible)),style)
            painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def draw_label(self,painter,key,anchor,text,style,default_x=-9,line=0):
        if not text:
            return
        painter.save()
        font = painter.font()
        font.setPixelSize(round(style.get("size", 12) * getattr(self, "label_scale", 100) / 100))
        painter.setFont(font)
        if style.get("color"):
            painter.setPen(QColor(style["color"]))
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text)
        baseline = QPointF(default_x-width,-7+line*metrics.height())
        baseline += QPointF(*self.label_offset(style,key))*self.cell
        if getattr(self,"label_drag",None) and self.label_drag[0]==key:
            baseline += self.label_drag[2]
        painter.drawText(baseline,text)
        top = self.origin()+QPointF(*anchor)*self.cell+baseline-QPointF(2,metrics.ascent())
        self.label_hits.append((key,QRectF(top.x(),top.y(),width+4,metrics.height())))
        painter.restore()

    @staticmethod
    def label_offset(style,key):
        field = key[2] if len(key)>2 else ""
        legacy = style.get("offset",(0,0))
        if field.startswith("param:"):
            return style.get("parameter_offsets",{}).get(field,style.get("value_offset",legacy))
        return style.get(f"{field}_offset",legacy) if field else legacy

    def marker_hit(self, position):
        if self.editor.markers_visible:
            hits = []
            for index, point, _ in self.marker_positions():
                distance = (position - self.origin() - QPointF(*point)*self.cell).manhattanLength()
                if distance <= 9:
                    hits.append((distance, -index))
            if hits:
                return -min(hits)[1]
        return None

    def draw_bias(self, painter):
        readings = self.editor.active_readings
        voltage_ink = self.ink("#0f766e")
        current_ink = self.ink("#b34b1d")
        painter.save()
        painter.scale(1/self.cell, 1/self.cell)
        font = painter.font()
        voltage_font = painter.font()
        voltage_font.setBold(True)
        styles = self.editor.project.voltage_labels
        default = styles.get("*", {"color": None, "size": 12, "x": 0, "y": 0})
        for node in readings["nodes"]:
            point = QPointF(*node["point"])*self.cell
            style = styles.get(node["net"], default)
            ink = QColor(style["color"]) if style["color"] else voltage_ink
            voltage_font.setPixelSize(style["size"])
            painter.setFont(voltage_font)
            target = point + QPointF(7 + style["x"], -10 + style["y"])
            painter.setPen(QPen(ink, 1))
            if style["x"] or style["y"]:
                painter.drawLine(point, target)
            text = engineering(node["value"], "V")
            bounds = painter.fontMetrics().boundingRect(text).translated(round(target.x()), round(target.y()))
            painter.fillRect(bounds.adjusted(-2, -1, 2, 1), self.ink("#fcfdfc"))
            painter.drawText(target, text)
        painter.setFont(font)
        for current in readings["currents"]:
            part = self.editor.project.parts[current["part"]]
            pin = QPointF(*part.pins()[current["pin"]])*self.cell
            center = QPointF(part.x, part.y)*self.cell
            inward = center - pin
            length = math.hypot(inward.x(), inward.y())
            if not length:
                continue
            inward /= length
            normal = QPointF(-inward.y(), inward.x())
            value = current["value"]
            painter.setPen(QPen(current_ink, 1.5))
            start, end = pin + normal*6 - inward*5, pin + normal*6 + inward*7
            if value < 0:
                start, end = end, start
            if value:
                painter.drawLine(start, end)
                for wing in (normal, -normal):
                    painter.drawLine(end, end - (end-start)/3 + wing*3)
            painter.drawText(pin + QPointF(7, 16), engineering(abs(value), "A"))
        painter.restore()

    def advance_current_flow(self):
        self.flow_phase = (self.flow_phase + .045) % 1.0
        self.update()

    def draw_current_flow(self, painter):
        if not self.flow_currents:
            return
        parts = self.editor.project.parts
        measured = {(entry["part"], entry["pin"]): entry["value"] for entry in self.flow_currents}
        for index, pin in tuple(measured):
            part = parts[index]
            if len(part.pins()) == 2 and (index, 1 - pin) not in measured:
                measured[index, 1 - pin] = -measured[index, pin]
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.ink("#b34b1d"))
        for (index, pin), value in measured.items():
            if value == 0:
                continue
            part = parts[index]
            terminal = QPointF(*part.pins()[pin])
            vector = QPointF(part.x, part.y) - terminal
            distance = math.hypot(vector.x(), vector.y())
            if not distance:
                continue
            fraction = self.flow_phase if value > 0 else 1 - self.flow_phase
            radius = .13 + .045 * math.atan(abs(value) * 1000)
            point = terminal + vector / distance * (fraction - .35)
            painter.drawEllipse(point, radius, radius)
        painter.restore()

    def draw_opamp(self, painter, selected):
        color = self.ink("#d46127" if selected else "#173d37")
        painter.setPen(QPen(color, .09))
        left, tip, height = -1.75, 1.75, 1.85
        painter.drawLine(QPointF(left, -height), QPointF(tip, 0))
        painter.drawLine(QPointF(tip, 0), QPointF(left, height))
        painter.drawLine(QPointF(left, height), QPointF(left, -height))
        for y in (-1, 1):
            painter.drawLine(QPointF(-3, y), QPointF(left, y))
        for sign in (-1, 1):
            painter.drawLine(QPointF(0, sign*height/2), QPointF(0, sign*3))
        painter.drawLine(QPointF(tip, 0), QPointF(3, 0))
        painter.setPen(QPen(color, .075, cap=Qt.PenCapStyle.RoundCap))
        for y in (-1, 1):
            painter.drawLine(QPointF(-1.43, y), QPointF(-1.06, y))
        painter.drawLine(QPointF(-1.245, -1.19), QPointF(-1.245, -.81))
        for y, label in ((-2.2, "V+"), (2.5, "V−")):
            painter.save()
            painter.translate(.16, y)
            painter.scale(1/self.cell, 1/self.cell)
            painter.drawText(QPointF(1, 0), label)
            painter.restore()

    def draw_subcircuit(self, painter, part, selected=False):
        if part.opamp_symbol:
            self.draw_opamp(painter, selected)
            return
        if part.port_sides:
            width, height, ports = part.box_geometry()
            color = self.ink("#d46127" if selected else "#173d37")
            painter.setPen(QPen(color, .09))
            painter.drawRect(QRectF(-width, -height, 2*width, 2*height))
            for (x, y), name, side in zip(ports, part.port_names, part.port_sides):
                edge = max(-width, min(width, x)), max(-height, min(height, y))
                painter.drawLine(QPointF(x, y), QPointF(*edge))
                painter.save()
                painter.translate(*edge)
                painter.scale(1/self.cell, 1/self.cell)
                text_width = painter.fontMetrics().horizontalAdvance(name)
                shifts = {"Left": (5, -5), "Right": (-text_width-5, -5),
                          "Top": (-text_width/2, 13), "Bottom": (-text_width/2, -4)}
                painter.drawText(QPointF(*shifts[side]), name)
                painter.restore()
            return
        half_width, height, ports = part.box_geometry()
        color = self.ink("#d46127" if selected else "#173d37")
        painter.setPen(QPen(color, .09))
        painter.drawRect(QRectF(-half_width, -height, 2*half_width, 2*height))
        labels = part.port_names
        if part.value == "OP07" and labels == ["3", "2", "7", "4", "6"]:
            labels = ("IN+", "IN−", "V+", "V−", "OUT")
        for (x, y), name in zip(ports, labels):
            edge = -half_width if x < 0 else half_width
            painter.drawLine(QPointF(x, y), QPointF(edge, y))
            painter.save()
            painter.translate(edge, y)
            painter.scale(1/self.cell, 1/self.cell)
            width = painter.fontMetrics().horizontalAdvance(name)
            painter.setPen(color)
            painter.drawText(QPointF(3 if x < 0 else -width-3, -3), name)
            painter.restore()

    def draw_modeled_symbol(self, painter, part, selected):
        model = self.editor.project.device_models[part.value.upper()]
        family = model["type"]
        if family == "VDMOS" and "PCHAN" in model["flags"]:
            family = "PVDMOS"
        draw_device(painter, part, family, selected,self.ink("#173d37").name(),self.ink("#d46127").name())

    def draw_pin_targets(self, painter, part):
        painter.save()
        color = self.ink("#b34b1d")
        painter.setPen(QPen(color, .067))
        for (x, y), name in zip(part.pins(), part.port_names):
            painter.drawEllipse(QPointF(x, y), .11, .11)
            painter.save()
            painter.translate(x, y)
            painter.scale(1/self.cell, 1/self.cell)
            painter.setPen(color)
            left = x < part.x
            width = painter.fontMetrics().horizontalAdvance(name)
            painter.drawText(QPointF(-width-4 if left else 4, -4), name)
            painter.restore()
        painter.restore()

    def draw_symbol(self, painter, kind, selected):
        painter.setPen(QPen(self.ink("#d46127" if selected else "#173d37"), .09))

        def path(points):
            for a, b in zip(points, points[1:]):
                painter.drawLine(QPointF(*a), QPointF(*b))

        if kind == "G":
            path([(0, 0), (0, .4)])
            for y, half in ((.4, .55), (.57, .35), (.74, .17)):
                path([(-half, y), (half, y)])
        elif kind=="Y":
            path([(-2,-1),(-.75,-1),(-.75,1),(-2,1)])
            path([(-.75,-1),(.65,-1),(1.1,0),(.65,1),(-.75,1)])
            path([(1.1,0),(2,0)])
        elif kind=="Z":
            path([(-2,0),(-.8,0),(-.8,-.7),(.52,0),(-.8,.7),(-.8,0)])
            painter.drawEllipse(QPointF(.7,0),.18,.18)
            path([(.88,0),(2,0)])
        elif kind in "EUFHB":
            path([(-.8,0),(0,-.65),(.8,0),(0,.65),(-.8,0)])
            if kind in "EH":
                path([(-.50,0),(-.23,0)])
                path([(-.365,-.135),(-.365,.135)])
                path([(.23,0),(.50,0)])
            elif kind in "UF":
                path([(-.45,0),(.46,0)])
                path([(.21,-.18),(.46,0),(.21,.18)])
            if kind not in "EU":
                path([(-2,0),(-.8,0)])
                path([(.8,0),(2,0)])
            if kind in "EU":
                for x,y in ((-2,-1),(2,-1),(-1,2),(1,2)):
                    p = QPointF(x,y)
                    painter.drawEllipse(p,.13,.13)
                path([(-2,-1),(-.8,-1),(-.8,0)])
                path([(2,-1),(.8,-1),(.8,0)])
                path([(-1,2),(-1,1.25),(-.45,1.25)])
                path([(1,2),(1,1.25),(.45,1.25)])
                path([(-.43,1.25),(-.15,1.25)])
                path([(-.29,1.10),(-.29,1.40)])
                path([(.15,1.25),(.43,1.25)])
            if kind in "EUFH":
                painter.save()
                painter.scale(1/self.cell, 1/self.cell)
                label = {"E": "VCVS", "U": "VCCS", "F": "CCCS", "H": "CCVS"}[kind]
                width = painter.fontMetrics().horizontalAdvance(label)
                painter.drawText(QPointF(-width/2, -.80*self.cell), label)
                painter.restore()
        elif kind == "N":
            painter.drawEllipse(QPointF(0, 0), .16, .16)
        else:
            path([(-2, 0), (-.8, 0)])
            path([(.8, 0), (2, 0)])
            if kind == "R":
                path([(-.8, 0), (-.6, -.3), (-.35, .3), (-.1, -.3),
                      (.15, .3), (.4, -.3), (.65, .3), (.8, 0)])
            elif kind == "C":
                path([(-.8, 0), (-.2, 0)])
                path([(.2, 0), (.8, 0)])
                for x in (-.2, .2):
                    path([(x, -.55), (x, .55)])
            elif kind == "L":
                for index in range(4):
                    painter.drawArc(QRectF(-.8 + index*.4, -.34, .4, .68), 0, 180*16)
            elif kind == "D":
                path([(-.8, 0), (-.5, 0)])
                path([(-.5, -.45), (.44, 0), (-.5, .45), (-.5, -.45)])
                path([(.44, -.47), (.44, .47)])
                path([(.44, 0), (.8, 0)])
            else:
                painter.drawEllipse(QPointF(0, 0), .8, .8)
                path([(-.36, 0), (.35, 0)] if kind == "I" else [(-.52, 0), (-.22, 0)])
                if kind == "I":
                    path([(.12, -.22), (.35, 0), (.12, .22)])
                else:
                    path([(-.37, -.15), (-.37, .15)])
                    path([(.22, 0), (.52, 0)])

    def dragEnterEvent(self, event):
        library = self.editor.library
        if event.source() is library and library.currentItem() is not None:
            self.editor.choose_part(library.currentItem())
            self.library_drag = True
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self.library_drag:
            self.pointer = self.grid(event.position())
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.library_drag = False
        self.editor.set_mode("Select")
        self.update()
        event.accept()

    def dropEvent(self, event):
        if self.library_drag:
            self.library_drag = False
            placed = self.editor.drop_part(self.grid(event.position()))
            self.editor.set_mode("Select")
            if placed:
                event.acceptProposedAction()

    def mousePressEvent(self, event):
        self.editor.bias_list.clearSelection()
        self.editor.probed_net = None
        self.editor.component_highlight = None
        self.update()
        self.setFocus()
        pos = event.position()
        point = self.grid(pos)
        self.pointer = point
        modifiers = event.modifiers()
        if (event.button() == Qt.MouseButton.MiddleButton
                or (event.button() == Qt.MouseButton.LeftButton and modifiers & Qt.KeyboardModifier.AltModifier)):
            self.drag = ("pan", pos, self.offset)
            return
        if event.button() == Qt.MouseButton.RightButton:
            if self.editor.mode != "Select":
                self.editor.cancel_placement()
                return
            menu = self.editor.schematic_context_menu(point, pos)
            menu.aboutToHide.connect(menu.deleteLater)
            menu.popup(event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        editor = self.editor
        handle = self.resize_handle_at(pos)
        if handle is not None:
            part = self.resizable_subcircuit()
            self.drag = ("resize", pos, handle)
            self.resize_preview = self.resize_target(part, pos, modifiers)
            self.update()
            return
        if editor.mode == "Engineering":
            from .engineering_notes import place
            place(editor, point)
            return
        if editor.mode == "Text":
            self.begin_annotation(point)
            return
        self.annotation_index = None
        editor.update_inspector_heading()
        if editor.mode=="Select":
            for key, hit in reversed(getattr(self,"label_hits",[])):
                if key[1]>=0 and hit.contains(pos):
                    kind,index = key[:2]
                    if kind=="part":
                        editor.set_selection({index},set(),set())
                    else:
                        editor.select_marker(index,False)
                    self.label_drag = key,pos,QPointF()
                    self.update()
                    return
            index = self.annotation_at(pos)
            if index is not None:
                editor.select(None)
                self.annotation_index = index
                editor.update_inspector_heading()
                editor.properties_dock.show()
                self.drag = ("annotation", point, tuple(editor.project.annotations[index][:2]))
                self.update()
                return
        if editor.mode.startswith("Mark "):
            editor.add_marker(point)
        elif editor.mode == "Wire":
            if self.begin is not None and self.begin != point:
                editor.checkpoint()
                add_wire(editor.project, self.begin, point, vertical_first=self.vertical_wires())
                editor.refresh()
                self.begin = None
            else:
                self.begin = point
        elif editor.mode == "Junction":
            editor.add_context_junction(point)
        elif editor.mode != "Select":
            editor.place_part(point)
        else:
            extend = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
            marker = self.marker_hit(pos)
            if marker is not None:
                editor.select_marker(marker, extend)
                return
            hit = self.selection_hit(point)
            if extend or not any(hit):
                self.drag = ("box", point, extend)
            else:
                groups = (editor.selected_parts, editor.selected_wires, editor.selected_junctions)
                if not any(existing & incoming for existing, incoming in zip(groups, hit)):
                    editor.set_selection(*hit)
                self.move_preview = None
                self.group_offset = (0, 0)
                self.drag = ("group", point, event.globalPosition())
        self.update()

    def selection_hit(self, point):
        project = self.editor.project
        for index in reversed(range(len(project.parts))):
            part = project.parts[index]
            width = height = 1
            if part.kind == "X" and not part.opamp_symbol:
                width, height, _, _ = self.resize_geometry(part)
            if abs(point[0]-part.x) <= width and abs(point[1]-part.y) <= height:
                return {index}, set(), set()
        for index, junction in enumerate(project.junctions):
            if point == junction:
                return set(), set(), {index}
        for index, wire in enumerate(project.wires):
            if on_wire(point, wire):
                return set(), {index}, set()
        return set(), set(), set()

    def group_delta(self, event):
        movement = event.globalPosition() - self.drag[2]
        if movement.manhattanLength() < QApplication.startDragDistance():
            return 0, 0
        return round(movement.x()/self.cell), round(movement.y()/self.cell)

    def mouseMoveEvent(self, event):
        if getattr(self,"label_drag",None):
            key,origin,_ = self.label_drag
            self.label_drag = key,origin,event.position()-origin
            self.update()
            return
        self.pointer = self.grid(event.position())
        if self.drag and self.drag[0] == "pan":
            self.offset = self.drag[2] + event.position() - self.drag[1]
        elif self.drag and self.drag[0] == "resize":
            part = self.resizable_subcircuit()
            if part is not None:
                self.resize_preview = self.resize_target(part, event.position(), event.modifiers())
        elif self.drag and self.drag[0] == "group":
            self.group_offset = self.group_delta(event)
        if not self.drag and self.editor.mode == "Select":
            handle = self.resize_handle_at(event.position())
            if handle:
                sx, sy = handle
                cursors = Qt.CursorShape
                shape = ({0: cursors.SizeVerCursor, 1: cursors.SizeFDiagCursor,
                          -1: cursors.SizeBDiagCursor}[sx*sy] if sy else cursors.SizeHorCursor)
                self.setCursor(shape)
            else:
                self.unsetCursor()
        self.editor.coordinates.setText(f"X {self.pointer[0]}   Y {self.pointer[1]}")
        self.update()

    def annotation_at(self, position):
        for index, note in reversed(list(enumerate(self.editor.project.annotations))):
            x, y, text = note[:3]
            style = note[3] if len(note) > 3 else {}
            anchor = self.origin() + QPointF(x, y) * self.cell
            if style.get("engineering"):
                dx, dy = style["span"]
                end = anchor + QPointF(dx,dy)*self.cell
                box = QRectF(anchor, end).normalized()
                if style["engineering"] == "stage":
                    if box.adjusted(-6,-6,6,6).contains(position) and not box.adjusted(6,6,-6,-6).contains(position):
                        return index
                elif box.adjusted(-7,-20, max(12, len(text)*7), 7).contains(position):
                    return index
                continue
            font = self.font()
            font.setPixelSize(style.get("size", 12))
            font.setBold(style.get("bold", False))
            font.setItalic(style.get("italic", False))
            metrics = QFontMetrics(font)
            if QRectF(anchor.x(), anchor.y() - metrics.ascent(),
                      metrics.horizontalAdvance(text) + 5, metrics.height() + 3).contains(position):
                return index
        return None

    def begin_annotation(self, point, index=None):
        self.finish_annotation(save=True)
        self.editor.select(None)
        self.annotation_index = index
        self.annotation_draft = point, index
        self.drag = None
        self.editor.update_inspector_heading()
        field = QLineEdit(self)
        field.setObjectName("inlineAnnotation")
        field.setAccessibleName("Schematic annotation text")
        field.setPlaceholderText("Type annotation")
        if index is not None:
            field.setText(self.editor.project.annotations[index][2])
        self.annotation_editor = field
        field.textChanged.connect(self.position_annotation_editor)
        field.editingFinished.connect(lambda: self.finish_annotation(save=True))
        self.position_annotation_editor()
        field.show()
        field.setFocus()
        field.selectAll()
        self.update()

    def position_annotation_editor(self):
        field = self.annotation_editor
        if field is None:
            return
        point, _ = self.annotation_draft
        anchor = self.origin() + QPointF(*point) * self.cell
        width = min(max(125, field.fontMetrics().horizontalAdvance(field.text()) + 32), max(125, self.width()))
        height = field.sizeHint().height()
        field.setGeometry(max(0, min(round(anchor.x()), self.width() - width)),
                          max(0, min(round(anchor.y()) - height + 5, self.height() - height)),
                          width, height)

    def finish_annotation(self, save):
        field = self.annotation_editor
        if field is None:
            return
        point, index = self.annotation_draft
        self.annotation_editor = self.annotation_draft = None
        text = field.text().strip()
        field.hide()
        field.deleteLater()
        project = self.editor.project
        if save and text and (index is None or project.annotations[index][2] != text):
            self.editor.checkpoint()
            if index is None:
                index = len(project.annotations)
                project.annotations.append([*point, text])
            else:
                project.annotations[index][2] = text
        self.annotation_index = index
        self.editor.set_mode("Select")
        self.editor.update_inspector_heading()
        self.editor.refresh()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.editor.mode == "Select":
            self.drag = None
            if self.marker_hit(event.position()) is not None:
                return
            point = self.grid(event.position())
            index = self.annotation_at(event.position())
            if index is not None:
                note = self.editor.project.annotations[index]
                if len(note) > 3 and note[3].get("engineering"):
                    from .engineering_notes import configure
                    configure(self.editor, note[3]["engineering"], index)
                else:
                    self.begin_annotation(tuple(note[:2]), index)
                return
            hit = self.selection_hit(point)
            if not any(hit) and point not in self.editor.reading_nets:
                self.begin_annotation(point)
                return
            self.editor.set_selection(*hit)
            part = self.editor.selected
            if part is not None and part.kind=="DL":
                from .digital_canvas import toggle
                toggle(self.editor,part)
                return
            from .studies import inspect_selected
            if not inspect_selected(self.editor):
                self.editor.edit_selection()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        if getattr(self,"label_drag",None) and event.button()==Qt.MouseButton.LeftButton:
            key,origin,_ = self.label_drag
            kind,index = key[:2]
            self.label_drag = None
            delta = (event.position()-origin)/self.cell
            if (event.position()-origin).manhattanLength() >= QApplication.startDragDistance():
                self.editor.checkpoint()
                project = self.editor.project
                style = project.parts[index].label_style if kind=="part" else project.markers[index].setdefault("label_style",{})
                x,y = self.label_offset(style,key)
                offset = [x+delta.x(),y+delta.y()]
                if kind=="part" and key[2].startswith("param:"):
                    style.setdefault("parameter_offsets",{})[key[2]] = offset
                else:
                    style[f"{key[2]}_offset" if kind=="part" else "offset"] = offset
                self.editor.refresh()
            self.update()
            return
        if self.drag and event.button() == Qt.MouseButton.LeftButton:
            mode, start, extend = self.drag
            end = self.grid(event.position())
            if mode == "resize":
                part = self.resizable_subcircuit()
                if part is not None:
                    x, y, width, height = self.resize_target(part, event.position(), event.modifiers())
                    if (x, y, width, height) != (part.x, part.y, *self.resize_geometry(part)[:2]):
                        size = (height, width) if part.rotation % 2 else (width, height)
                        self.editor.transform_selected(x, y, part.rotation, box_size=size)
            elif mode=="annotation":
                if end!=start:
                    self.editor.checkpoint()
                    item = self.editor.project.annotations[self.annotation_index]
                    item[:2] = [extend[0]+end[0]-start[0],extend[1]+end[1]-start[1]]
                    self.editor.refresh()
            elif mode == "box":
                if extend and start == end:
                    groups = (self.editor.selected_parts, self.editor.selected_wires, self.editor.selected_junctions)
                    self.editor.set_selection(*(existing ^ incoming for existing, incoming
                                                in zip(groups, self.selection_hit(start))), markers=self.editor.selected_markers)
                else:
                    self.editor.select_box(start, end, extend)
            elif mode == "group":
                self.editor.move_group(*self.group_delta(event))
        self.drag = None
        self.update()

    def keyPressEvent(self, event):
        directions = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                      Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        editor = self.editor
        if event.key()==Qt.Key.Key_Escape and getattr(self,"label_drag",None):
            self.label_drag = None
            self.update()
            return
        if event.key() == Qt.Key.Key_Escape and self.drag is not None:
            self.drag = None
            self.move_preview = None
            self.update()
            return
        delta = directions.get(event.key())
        if (delta is not None and editor.mode == "Select"
                and (editor.selected_parts or editor.selected_wires or editor.selected_junctions)):
            editor.move_group(*delta)
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        pos = event.position()
        before = (pos - self.origin()) / self.cell
        step = 1 + pref("canvas_zoom_step", 15, getattr(self.editor, "theme_settings", None)) / 100
        self.cell = max(9., min(78., self.cell * (step if event.angleDelta().y() > 0 else 1/step)))
        self.offset = pos - QPointF(self.width()/2, self.height()/2) - before*self.cell
        self.update()
