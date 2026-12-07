"""Desktop workspace for digital schematics and Verilog simulation."""
from concurrent.futures import ThreadPoolExecutor
import csv
from pathlib import Path
from subprocess import TimeoutExpired

from PyQt6.QtCore import QLineF, Qt, QTimer
from PyQt6.QtGui import QColor, QBrush, QPen
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from circuitbench import digital, hdl

RADICES = {"Binary": 2, "Octal": 8, "Decimal": 10, "Hexadecimal": 16}
COLORS = {"0": "#74839a", "1": "#14805e", "x": "#b84632", "z": "#805bc2"}


def choose(parent, label, items, index=0):
    value, ok = QInputDialog.getItem(parent, parent.windowTitle(), label, list(items), index, False)
    return value if ok else None


def entry(parent, label, initial=""):
    value, ok = QInputDialog.getText(parent, parent.windowTitle(), label, text=initial)
    return value.strip() if ok else None


def button(row, label, action):
    control = QPushButton(label)
    control.clicked.connect(action)
    row.addWidget(control)
    return control


class PinoutView(QGraphicsView):
    """Drag a rendered pin to the nearest side of its chip outline."""

    def __init__(self, parent):
        super().__init__(parent)
        self.pinout = []
        self.widths = {}
        self.drag_pin = None
        self.setScene(QGraphicsScene(self))
        self.setMinimumHeight(260)

    def show_pins(self, name, pinout, widths):
        self.name, self.pinout, self.widths = name, pinout, widths
        scene = self.scene()
        scene.clear()
        scene.addRect(0, 0, 320, 210, QPen(QColor("#8395ad")), QBrush(QColor("#e8effa")))
        title = scene.addText(name)
        title.setPos(120, 92)
        color = QPen(QColor("#35517d"), 2)
        for index,pin in enumerate(pinout):
            x,y = {"left": (0,210*pin.position), "right": (320,210*pin.position),
                   "top": (320*pin.position,0), "bottom": (320*pin.position,210)}[pin.side]
            dx,dy = {"left": (-24,0), "right": (24,0), "top": (0,-24), "bottom": (0,24)}[pin.side]
            scene.addLine(x,y,x+dx,y+dy,color).setData(0,index)
            dot = scene.addEllipse(x+dx-5,y+dy-5,10,10,color,QBrush(QColor("#ffffff")))
            dot.setData(0,index)
            width = widths[pin.net]
            label = f"{pin.number} {pin.name}".strip() + (f" [{width} bits]" if width > 1 else "")
            label += "  ▷" if pin.clock else ""
            if pin.active_low:
                label += "  ○"
            item = scene.addText(label)
            item.setDefaultTextColor(QColor("#172b4d"))
            item.setData(0,index)
            rect = item.boundingRect()
            item.setPos(x+dx-(rect.width() if pin.side=="left" else rect.width()/2 if dx==0 else 0),
                        y+dy-(rect.height() if pin.side=="top" else rect.height()/2 if dy==0 else 0))
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-12,-12,12,12))

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        self.drag_pin = None if item is None else item.data(0)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.drag_pin is not None:
            point = self.mapToScene(event.position().toPoint())
            x,y = point.x(), point.y()
            distances = {"left":abs(x),"right":abs(x-320),"top":abs(y),"bottom":abs(y-210)}
            side = min(distances,key=distances.__getitem__)
            pin = self.pinout[self.drag_pin]
            pin.side = side
            pin.position = max(0,min(1,y/210 if side in ("left","right") else x/320))
            self.drag_pin = None
            self.show_pins(self.name,self.pinout,self.widths)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class DigitalWorkspace(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("CircuitBench Digital")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(1120, 760)
        self.design = digital.Design()
        self.path = None
        self.hdl_values = {}
        self.simulation = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.hdl_result = None
        self.scene = QGraphicsScene(self)
        self.canvas = QGraphicsView(self.scene)
        self.scene.selectionChanged.connect(self.inspect)
        self.scene.changed.connect(self.update_wires)
        self.wires = []
        self.port_anchors = {}
        self.nodes = {}
        self.radix = QComboBox()
        self.radix.addItems(RADICES)
        self.radix.currentTextChanged.connect(self.inspect)
        self.inspector = QLabel("Select a signal to inspect its value.")
        self.inspector.setWordWrap(True)
        self.status = QLabel()
        self.trace = QPlainTextEdit(readOnly=True)
        self.signals = QTableWidget(0, 3)
        self.signals.setHorizontalHeaderLabels(["Time (ps)", "Signal", "Value"])
        self.signals.horizontalHeader().setStretchLastSection(True)

        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        layout.addWidget(self.status)
        page = QWidget()
        body = QVBoxLayout(page)
        row = QHBoxLayout()
        body.addLayout(row)
        for label,action in (("Open", self.open), ("Save", self.save), ("Add input", self.add_input),
                             ("Add gate", self.add_gate), ("Boolean", self.add_boolean), ("Place chip", self.place_chip),
                             ("Place IC", self.place_ic), ("Pinout", self.pinout)):
            button(row,label,lambda _, fn=action: self.check(fn))
        row.addStretch()
        display = QSplitter()
        display.addWidget(self.canvas)
        side = QWidget()
        pane = QVBoxLayout(side)
        pane.addWidget(QLabel("Signal inspector"))
        pane.addWidget(self.radix)
        pane.addWidget(self.inspector)
        button(pane,"Toggle selected bit",lambda: self.check(self.toggle_input))
        button(pane,"Set selected input",lambda: self.check(self.set_input))
        button(pane,"Schedule transition",lambda: self.check(self.add_transition))
        button(pane,"Add clock",lambda: self.check(self.add_clock))
        button(pane,"Import stimulus CSV",lambda: self.check(self.import_stimulus))
        button(pane,"Clear schedule",self.clear_stimulus)
        pane.addStretch()
        display.addWidget(side)
        display.setStretchFactor(0,4)
        body.addWidget(display,3)
        row = QHBoxLayout()
        body.addLayout(row)
        for label,action in (("Run",self.run),("Step",self.step),("Reset",self.reset),("Truth table",self.truth),
                             ("Check outputs",self.verify_outputs),("Waveforms",self.waveforms),("Export VCD",self.export)):
            button(row,label,lambda _, fn=action: self.check(fn))
        row.addStretch()
        body.addWidget(self.signals,1)
        self.tabs.addTab(page,"Digital schematic")
        self.tabs.addTab(self.hdl_page(),"Verilog")
        self.refresh()

    def check(self, action):
        try:
            action()
        except (ValueError, KeyError, OSError, TimeoutExpired) as error:
            self.status.setText(str(error))
            QMessageBox.warning(self,self.windowTitle(),str(error))

    def selected(self):
        return next((item.data(0) for item in self.scene.selectedItems()),None)

    def value(self,name):
        return (self.simulation.values[name] if self.simulation else
                self.hdl_values.get(name,self.design.inputs.get(name, "z"*self.design.nets[name])))

    def inspect(self, *_):
        name = self.selected()
        if name is None or name not in self.design.nets:
            self.inspector.setText("Select a signal to inspect its value.")
            return
        self.inspector.setText(f"{name}  ·  {self.design.nets[name]} bit(s)\n"
                               f"{digital.format_bits(self.value(name),RADICES[self.radix.currentText()])}")

    def refresh(self):
        self.scene.clear()
        self.nodes, self.wires, self.port_anchors = {}, [], {}
        by_output = {gate.output: gate for gate in self.design.gates}
        for index,name in enumerate(self.design.nets):
            value = self.value(name)
            x,y = self.design.positions.get(name,(25+index//4*220,25+index%4*92))
            used = by_output.get(name)
            title = used.kind if used else "INPUT" if name in self.design.inputs else "SIGNAL"
            box = self.scene.addRect(0,0,145,60,QPen(QColor("#7c8ca5")),QBrush(QColor("#e8effa")))
            box.setPos(x,y)
            box.setData(0,name)
            box.setFlags(box.GraphicsItemFlag.ItemIsSelectable | box.GraphicsItemFlag.ItemIsMovable)
            label = self.scene.addText(f"{title}  {name}\n{value}")
            label.setDefaultTextColor(QColor("#172b4d"))
            label.setParentItem(box)
            label.setPos(5,4)
            label.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.nodes[name] = box
        for index,block in enumerate(self.design.hdl_blocks):
            key = f"@{block['instance']}"
            x,y = self.design.positions.get(key,(480,30+index*120))
            chip_width = 180
            chip_height = max(100, len(block["pins"])*18)
            box = self.scene.addRect(0,0,chip_width,chip_height,
                                     QPen(QColor("#6b4fb8")),QBrush(QColor("#ede5ff")))
            box.setFlags(box.GraphicsItemFlag.ItemIsMovable)
            box.setPos(x,y)
            label = self.scene.addText(f"HDL  {block['instance']}\n{block['top']}")
            label.setDefaultTextColor(QColor("#172b4d"))
            label.setParentItem(box)
            label.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            label.setPos(chip_width/3, chip_height/2-15)
            self.nodes[key] = box
            placed = {pin["name"]:pin for pin in block.get("pinout",[])}
            for index,pin in enumerate(block["pins"]):
                net = block["connections"][pin["name"]]
                appearance = placed.get(pin["name"],{})
                side = appearance.get("side","right" if pin["direction"]=="output" else "left")
                fraction = appearance.get("position",(index+1)/(len(block["pins"])+1))
                px,py = {"left":(0,chip_height*fraction),"right":(chip_width,chip_height*fraction),
                         "top":(chip_width*fraction,0),"bottom":(chip_width*fraction,chip_height)}[side]
                port = self.scene.addText(pin["name"]+(f" [{pin['width']}]" if pin["width"]>1 else ""))
                port.setDefaultTextColor(QColor("#172b4d"))
                port.setParentItem(box)
                port.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                size = port.boundingRect()
                port.setPos(px-size.width() if side=="right" else px+3,
                            py-size.height() if side=="bottom" else py-size.height()/2)
                self.port_anchors[(key,pin["name"])] = (px,py)
                endpoints = (key,net) if pin["direction"] == "output" else (net,key)
                line = self.scene.addLine(0,0,0,0,QPen(QColor("#6b4fb8"),2))
                line.setZValue(-1)
                self.wires.append((line,*endpoints,pin["name"]))
        for gate in self.design.gates:
            for source in gate.inputs:
                vector = self.value(source)
                state = vector[0] if len(set(vector)) == 1 else "x" if "x" in vector else "0"
                line = self.scene.addLine(0,0,0,0,QPen(QColor(COLORS[state]),2))
                line.setZValue(-1)
                self.wires.append((line,source,gate.output,None))
        self.update_wires()
        self.inspect()
        issues = self.design.issues()
        self.status.setText("  ·  ".join(issues) or f"{len(self.design.nets)} signals  ·  {len(self.design.gates)} gates")
        if self.simulation:
            self.status.setText(f"{self.simulation.time:,} ps  ·  {len(self.simulation.history)} transitions")

    def update_wires(self, *_):
        for line,source,target,pin in self.wires:
            if source not in self.nodes or target not in self.nodes:
                continue
            a = self.nodes[source].pos()
            b = self.nodes[target].pos()
            ax,ay = self.port_anchors.get((source,pin),(145,30))
            bx,by = self.port_anchors.get((target,pin),(0,30))
            coordinates = (a.x()+ax,a.y()+ay,b.x()+bx,b.y()+by)
            if line.line() != QLineF(*coordinates):
                line.setLine(*coordinates)

    def store_positions(self):
        self.design.positions = {name: [box.x(),box.y()] for name,box in self.nodes.items()}

    def _update(self):
        self.store_positions()
        self.simulation = None
        self.hdl_values = {}
        self.hdl_result = None
        self.write_rows([])
        self.refresh()

    def add_input(self):
        name = entry(self,"Input signal name")
        if name:
            width,ok = QInputDialog.getInt(self,"Digital input","Width (bits)",1,1,256)
            if ok:
                value = entry(self,f"Initial value ({self.radix.currentText()})","0")
                if value is not None:
                    self.design.input(name,width,value,RADICES[self.radix.currentText()])
                    self._update()

    def add_gate(self):
        if not self.design.nets:
            raise ValueError("Add a digital input first.")
        kind = choose(self,"Gate",digital.GATES)
        if kind is None:
            return
        roles = {"DFF":("D","Clock","Reset"),"TFF":("Toggle","Clock","Reset"),
                 "JKFF":("J","K","Clock","Reset"),"COUNTER":("Enable","Clock","Reset"),
                 "LATCH":("D","Enable"),"TRI":("Data","Enable"),"MUX":("A","B","Select")}
        names = []
        for i in range(digital.GATES[kind]):
            role = roles.get(kind,tuple(f"Input {i+1}" for i in range(digital.GATES[kind])))[i]
            signal = choose(self,role,self.design.nets)
            if signal is None:
                return
            names.append(signal)
        output = entry(self,"Output signal name")
        if not output:
            return
        delay = entry(self,"Propagation delay (ps, or use a unit like 1ns)","0ps")
        if delay is None:
            return
        width, offset = None,0
        if kind in ("COUNTER","SLICE"):
            width,ok = QInputDialog.getInt(self,"Digital gate","Output width",4,1,256)
            if not ok:
                return
        if kind == "SLICE":
            offset,ok = QInputDialog.getInt(self,"Digital gate","Offset from least significant bit",0,0,255)
            if not ok:
                return
        self.design.gate(kind,names,output,width,delay=delay,offset=offset)
        self._update()

    def add_boolean(self):
        expr = entry(self,"Boolean expression (e.g. A & ~B)")
        if not expr:
            return
        output = entry(self,"Output name")
        if output:
            try:
                digital.boolean(self.design,expr,output)
            except SyntaxError as error:
                raise ValueError(str(error)) from error
            self._update()

    def set_input(self):
        name = self.selected()
        if name not in self.design.inputs:
            raise ValueError("Select an input block first.")
        value = entry(self,f"{name} ({self.radix.currentText()})",digital.format_bits(
                      self.value(name),RADICES[self.radix.currentText()]))
        if value is not None:
            value = digital.bits(value,self.design.nets[name],RADICES[self.radix.currentText()])
            if self.simulation:
                self.simulation.set(name,value)
                self.simulation.run(self.simulation.time)
                self.display()
            else:
                self.design.inputs[name] = value
                self.run()

    def toggle_input(self):
        name = self.selected()
        if name not in self.design.inputs or self.design.nets[name]!=1:
            raise ValueError("Select a one-bit input to toggle.")
        value = "0" if self.value(name)=="1" else "1"
        if self.simulation is not None:
            self.simulation.set(name,value)
            self.simulation.run(self.simulation.time)
            self.display()
        else:
            self.design.inputs[name] = value
            self.run()

    def import_stimulus(self):
        file,_ = QFileDialog.getOpenFileName(self,"Import stimulus",filter="CSV (*.csv)")
        if not file:
            return
        draft = digital.Design.loads(self.design.dumps())
        with open(file,newline="",encoding="utf-8-sig") as source:
            table = csv.DictReader(source)
            if not {"time","signal","value"} <= set(table.fieldnames or []):
                raise ValueError("Use CSV columns time, signal, value, and optional radix.")
            for row in table:
                draft.schedule(row["signal"],row["time"],row["value"],radix=int(row.get("radix") or 2))
        self.design.stimulus = draft.stimulus
        self.reset()

    def clear_stimulus(self):
        self.design.stimulus.clear()
        self.reset()

    def add_transition(self):
        name = choose(self,"Input",self.design.inputs)
        if name:
            at = entry(self,"Time (e.g. 10ns)","10ns")
            value = entry(self,f"Value ({self.radix.currentText()})","1") if at is not None else None
            if value is not None:
                self.design.schedule(name,at,value,radix=RADICES[self.radix.currentText()])
                self.reset()
                self.status.setText(f"{len(self.design.stimulus)} scheduled transitions")

    def add_clock(self):
        available = [name for name in self.design.inputs if self.design.nets[name]==1]
        if not available:
            raise ValueError("Add a one-bit clock input first.")
        name = choose(self,"Clock input",available)
        if not name:
            return
        period = entry(self,"Clock period","10ns")
        if period is None:
            return
        until = entry(self,"Generate edges through","100ns")
        if until is None:
            return
        duty = entry(self,"Duty cycle as a fraction","0.5")
        if duty is not None:
            if digital.time_ps(until) // max(1,digital.time_ps(period)) > 5000:
                raise ValueError("Choose a shorter clock duration (up to 5,000 cycles).")
            for at,value in digital.clock(
                    period,until,duty=float(duty),start=digital.time_ps(period)//2):
                self.design.schedule(name,at,value)
            self.reset()
            self.status.setText(f"{len(self.design.stimulus)} scheduled transitions")

    def _sim(self, *, fresh=False):
        if self.simulation is None or fresh:
            self.simulation = digital.Simulator(self.design)
        return self.simulation

    def display(self):
        self.store_positions()
        history = self.simulation.history[-2000:]
        self.write_rows(history)
        self.refresh()

    def write_rows(self, rows):
        self.signals.setRowCount(len(rows))
        for index,row in enumerate(rows):
            for column,value in enumerate(row):
                item = QTableWidgetItem(str(value))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.signals.setItem(index,column,item)

    def run(self):
        if self.design.hdl_blocks:
            duration = entry(self,"Run until",self.duration.text())
            if duration is None:
                return
            self.start_hdl(hdl.run_design,digital.Design.loads(self.design.dumps()),
                           duration=duration,schematic=True)
            return
        self._sim(fresh=True).run()
        self.display()

    def step(self):
        self._sim().step()
        self.display()

    def reset(self):
        self._update()

    def truth(self):
        outputs = [pin.net for pin in self.design.pins if pin.direction == "output"]
        outputs = outputs or list(dict.fromkeys(gate.output for gate in self.design.gates))
        self.write_rows((rows := [(index,str(inputs),str(out)) for index,(inputs,out)
                                  in enumerate(self.design.truth_table(outputs,max_input_bits=8))]))
        self.status.setText(f"Truth table  ·  {len(rows)} combinations (inputs in decimal)")

    def verify_outputs(self):
        file,_ = QFileDialog.getOpenFileName(self,"Verify digital outputs",filter="CSV (*.csv)")
        if not file:
            return
        with open(file, newline="", encoding="utf-8-sig") as source:
            checks = [(row["time"],{n:row["expected"]}) for row in csv.DictReader(source)
                      if (n := row["signal"]) in self.design.nets]
        if not checks:
            raise ValueError("Provide CSV columns time, signal, expected and at least one valid check.")
        failures = self._sim(fresh=True).testbench(checks)
        self.display()
        if failures:
            self.write_rows([(at,name,f"Expected {expected}, got {actual}")
                             for at,name,expected,actual in failures])
        self.status.setText(f"{len(checks)-len(failures)} / {len(checks)} checks passed")

    def export(self):
        if self.simulation is None:
            raise ValueError("Run or step the circuit first.")
        file,_ = QFileDialog.getSaveFileName(self,"Export VCD","waveforms.vcd","VCD (*.vcd)")
        if file:
            self.simulation.export_vcd(file)

    def waveforms(self):
        if self.simulation is not None:
            traces = {name: [] for name in self.design.nets}
            for at,name,value in self.simulation.history:
                traces[name].append((at,value))
            stop = self.simulation.time
        elif getattr(self,"hdl_result",None) and self.hdl_result.vcd:
            traces = self.hdl_result.vcd
            stop = max((events[-1][0] for events in traces.values() if events),default=0)
        else:
            raise ValueError("Run a circuit or HDL testbench to capture waveforms.")
        dialog = QDialog(self)
        dialog.setWindowTitle("Digital waveforms")
        dialog.resize(960,520)
        layout = QVBoxLayout(dialog)
        scene = QGraphicsScene(dialog)
        view = QGraphicsView(scene)
        layout.addWidget(view)
        origin, span = 200,700
        label = scene.addText(f"0 ps to {stop:,} ps")
        label.setPos(origin,0)
        faint = QPen(QColor("#aab7ca"))
        for index,(name,events) in enumerate(traces.items()):
            y = 35+index*46
            scene.addText(name).setPos(0,y)
            previous = None
            for at,value in events[-3000:]:
                x = origin + (span*at/stop if stop else 0)
                height = y + (6 if value=="1" else 29 if value=="0" else 18)
                color = QPen(QColor(COLORS.get(value,"#35517d")),2)
                if previous:
                    old_x,old_y,old_pen = previous
                    scene.addLine(old_x,old_y,x,old_y,old_pen)
                    scene.addLine(x,old_y,x,height,faint)
                if len(value)>1 or value in ("x","z"):
                    scene.addText(digital.format_bits(value,RADICES[self.radix.currentText()])).setPos(x,y+18)
                previous = x,height,color
            if previous:
                old_x,old_y,old_pen = previous
                scene.addLine(old_x,old_y,origin+span,old_y,old_pen)
        dialog.exec()

    def open(self):
        file,_ = QFileDialog.getOpenFileName(self,"Open digital design",filter="Digital design (*.cbd)")
        if not file:
            return
        candidate = digital.Design.load(file)
        if self.design.nets and QMessageBox.question(self,self.windowTitle(),
                "Replace the current digital canvas? Save it first if you want to keep it.") != QMessageBox.StandardButton.Yes:
            return
        self.design,self.path,self.simulation = candidate,file,None
        self.hdl_values = {}
        self.hdl_result = None
        self.write_rows([])
        self.refresh()

    def save(self):
        file,_ = QFileDialog.getSaveFileName(self,"Save digital design",self.path or "digital.cbd","Digital design (*.cbd)")
        if file:
            self.store_positions()
            self.design.save(file)
            self.path = file
            self.status.setText(f"Saved {file}")

    def pinout(self):
        if not self.design.nets:
            raise ValueError("Add signals before defining pins.")
        dialog = QDialog(self)
        dialog.setWindowTitle("Chip pinout")
        dialog.resize(670,420)
        layout = QVBoxLayout(dialog)
        name = QLineEdit(self.design.name)
        name.editingFinished.connect(lambda: self._rename_chip(name,view))
        layout.addWidget(name)
        view = PinoutView(dialog)
        layout.addWidget(view)
        view.show_pins(self.design.name,self.design.pins,self.design.nets)
        row = QHBoxLayout()
        layout.addLayout(row)
        button(row,"Add pin",lambda: self.check(lambda: self.add_pin(view)))
        button(row,"Remove pin",lambda: self.check(lambda: self.remove_pin(view)))
        button(row,"Done",dialog.accept)
        dialog.exec()

    def _rename_chip(self, name, view):
        self.design.name = name.text().strip() or "Digital design"
        view.show_pins(self.design.name,self.design.pins,self.design.nets)

    def add_pin(self, view):
        net = choose(self,"Internal signal",self.design.nets)
        if not net:
            return
        direction = choose(self,"Direction",("input","output","inout") if net in self.design.inputs else ("output",))
        if direction is None:
            return
        name = entry(self,"Pin name",net)
        if not name:
            return
        number = entry(self,"Package pin number (optional)")
        if number is None:
            return
        side = "left" if direction=="input" else "right"
        count = sum(pin.side==side for pin in self.design.pins)
        pin = self.design.port(name,net,direction,side=side,number=number)
        placed = [item for item in self.design.pins if item.side == pin.side]
        for index,item in enumerate(placed):
            item.position = (index+1)/(count+2)
        view.show_pins(self.design.name,self.design.pins,self.design.nets)

    def remove_pin(self, view):
        name = choose(self,"Pin to remove",[pin.name for pin in self.design.pins])
        if name:
            self.design.pins = [pin for pin in self.design.pins if pin.name!=name]
            view.show_pins(self.design.name,self.design.pins,self.design.nets)

    def _place(self, chip):
        if not chip.pins:
            raise ValueError("Define chip pins before placing it.")
        instance = entry(self,"Instance name","U1")
        if not instance:
            return
        mapping = {}
        for pin in chip.pins:
            default = pin.net if pin.direction=="input" and pin.net in self.design.nets else f"{instance}.{pin.name}"
            signal = entry(self,f"{pin.name} ({pin.direction}, {chip.nets[pin.net]} bits)",default)
            if not signal:
                return
            mapping[pin.name] = signal
        draft = digital.Design.loads(self.design.dumps())
        for pin in chip.pins:
            signal = mapping[pin.name]
            if pin.direction!="output" and signal not in draft.nets:
                draft.input(signal,chip.nets[pin.net],chip.inputs[pin.net])
        draft.place_chip(chip,instance,mapping)
        self.store_positions()
        draft.positions = self.design.positions
        self.design = draft
        self._update()

    def place_chip(self):
        file,_ = QFileDialog.getOpenFileName(self,"Place reusable chip",filter="Digital design (*.cbd)")
        if file:
            self._place(digital.Design.load(file))

    def place_ic(self):
        family = choose(self,"Functional IC model",digital.IC_LIBRARY)
        if not family:
            return
        kind,sections,_ = digital.IC_LIBRARY[family]
        chip = digital.Design(family)
        for section in sections:
            for number in section[:-1]:
                net = f"P{number}"
                chip.input(net)
                chip.port(net,net,"input",number=str(number))
            output = chip.gate(kind,[f"P{n}" for n in section[:-1]],f"P{section[-1]}")
            chip.port(output,output,"output",number=str(section[-1]))
        self._place(chip)

    def hdl_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        layout.addLayout(form)
        self.source = QLineEdit(placeholderText="Verilog or SystemVerilog source file")
        self.top = QLineEdit(placeholderText="Top module name")
        self.bench = QLineEdit(placeholderText="Optional .v/.sv testbench file")
        self.duration = QLineEdit("100ns")
        form.addRow("Source",self.source)
        form.addRow("Top module",self.top)
        form.addRow("Testbench",self.bench)
        form.addRow("Duration",self.duration)
        row = QHBoxLayout()
        layout.addLayout(row)
        button(row,"Choose source…",lambda: self.choose_hdl(self.source))
        button(row,"Choose testbench…",lambda: self.choose_hdl(self.bench))
        button(row,"Generate chip pinout",lambda: self.check(self.hdl_pins))
        button(row,"Place on schematic",lambda: self.check(self.place_hdl))
        self.hdl_run = button(row,"Compile and run",lambda: self.check(self.run_hdl))
        button(row,"Waveforms",lambda: self.check(self.waveforms))
        layout.addWidget(QLabel("Generated stimulus CSV rows use pin, time, value, radix. For a testbench, enter its top module."))
        self.hdl_stimulus = QPlainTextEdit(placeholderText="clk,5ns,1,2\nreset,20ns,0,2\ndata,25ns,FF,16")
        self.hdl_stimulus.setMaximumHeight(100)
        layout.addWidget(self.hdl_stimulus)
        self.hdl_view = PinoutView(page)
        layout.addWidget(self.hdl_view,2)
        layout.addWidget(self.trace,1)
        return page

    def choose_hdl(self, field):
        file,_ = QFileDialog.getOpenFileName(self,"Choose HDL file",filter="HDL (*.v *.sv)")
        if file:
            field.setText(file)

    def hdl_pins(self):
        pins = hdl.ports(self.source.text(),self.top.text())
        sides = {direction: [pin for pin in pins if pin.direction==direction]
                 for direction in ("input","output","inout")}
        layout = []
        for side,group in zip(("left","right","bottom"),sides.values()):
            for index,pin in enumerate(group):
                layout.append(digital.Pin(pin.name,pin.name,pin.direction,side,(index+1)/(len(group)+1)))
        self.hdl_view.show_pins(self.top.text(),layout,{pin.name:pin.width for pin in pins})
        return pins

    def place_hdl(self):
        if getattr(self.hdl_view,"name",None) != self.top.text() or not self.hdl_view.pinout:
            self.hdl_pins()
        pins = hdl.ports(self.source.text(),self.top.text())
        instance = entry(self,"Verilog instance","U1")
        if not instance:
            return
        draft = digital.Design.loads(self.design.dumps())
        connections = {}
        for pin in pins:
            initial = pin.name if pin.name in draft.nets else f"{instance}.{pin.name}"
            name = entry(self,f"{pin.name} ({pin.direction}, {pin.width} bits)",initial)
            if not name:
                return
            if name not in draft.nets and pin.direction != "output":
                draft.input(name,pin.width,"z" if pin.direction=="inout" else 0)
            connections[pin.name] = name
        hdl.place_module(draft,[self.source.text()],self.top.text(),instance,connections,
                         pinout=self.hdl_view.pinout)
        self.store_positions()
        draft.positions = self.design.positions
        self.design = draft
        self._update()
        self.tabs.setCurrentIndex(0)

    def run_hdl(self):
        path, top, bench = self.source.text(),self.top.text(),self.bench.text().strip()
        stimulus = None
        if not bench:
            pins = {pin.name:pin for pin in self.hdl_pins()}
            stimulus = {}
            for line in self.hdl_stimulus.toPlainText().splitlines():
                if line.strip():
                    name,at,value,radix = (item.strip() for item in line.split(","))
                    if name not in pins:
                        raise ValueError(f"Unknown pin {name}.")
                    stimulus.setdefault(name,[]).append((at,digital.bits(value,pins[name].width,int(radix))))
        self.start_hdl(hdl.run,[path],top,testbench=bench or None,
                       stimulus=stimulus,duration=self.duration.text())

    def start_hdl(self, operation, *args, schematic=False, **kwargs):
        if self.future is not None and not self.future.done():
            raise ValueError("A Verilog run is already in progress.")
        self.hdl_run.setEnabled(False)
        self.trace.setPlainText("Compiling and running…")
        self.status.setText("Compiling and running with Icarus Verilog…")
        self.hdl_schematic = schematic
        self.hdl_revision = self.design.dumps()
        self.future = self.pool.submit(operation,*args,**kwargs)
        QTimer.singleShot(50,self.poll_hdl)

    def poll_hdl(self):
        if not self.future.done():
            QTimer.singleShot(50,self.poll_hdl)
            return
        self.hdl_run.setEnabled(True)
        try:
            result = self.future.result()
        except (ValueError,OSError,TimeoutExpired) as error:
            self.trace.setPlainText(str(error))
            self.status.setText(str(error))
            return
        traces = [f"{name}: {len(events)} transitions" for name,events in result.vcd.items()]
        self.trace.setPlainText("\n".join([f"Exit status {result.returncode}",
                                          result.compile_log,result.run_log,*traces]))
        self.hdl_result = result
        self.status.setText(f"Icarus Verilog exited with status {result.returncode}")
        if result.returncode:
            self.tabs.setCurrentIndex(1)
        elif self.hdl_schematic:
            if self.design.dumps() != self.hdl_revision:
                self.status.setText("HDL completed for the earlier schematic revision. See Waveforms.")
                return
            self.store_positions()
            self.hdl_values = {name: events[-1][1] for name,events in result.vcd.items() if events}
            self.refresh()
            self.write_rows(sorted((at,name,value) for name,events in result.vcd.items()
                                   for at,value in events)[-2000:])
            self.status.setText(f"HDL complete  ·  {len(result.vcd)} captured signals")

    def done(self, result):
        self.pool.shutdown(wait=False,cancel_futures=True)
        super().done(result)
