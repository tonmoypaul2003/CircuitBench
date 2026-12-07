"""Main-canvas digital symbols, part settings and simulation presentation."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import TimeoutExpired

from PyQt6.QtCore import QPointF, QRectF, QTimer
from PyQt6.QtGui import QPainterPath, QPen
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGraphicsScene,
    QGraphicsView, QInputDialog, QLineEdit, QPlainTextEdit, QVBoxLayout,
)

from circuitbench import digital, hdl
from circuitbench.digital_schematic import NAMES, SHAPED, run_schematic
from circuitbench.model import Project, connectivity


def draw(canvas, painter, part, selected):
    if part.value not in SHAPED:
        canvas.draw_subcircuit(painter,part,selected)
        return
    kind = part.value
    color = canvas.ink("#d46127" if selected else "#173d37")
    painter.setPen(QPen(color,.09))
    body = QPainterPath()
    if kind in ("NOT","BUF"):
        body.moveTo(-1.65,-1.45)
        body.lineTo(1.26,0)
        body.lineTo(-1.65,1.45)
        painter.drawLine(QPointF(-3,0),QPointF(-1.65,0))
    elif kind in ("AND","NAND"):
        body.moveTo(-1.65,-1.55)
        body.lineTo(-.1,-1.55)
        body.cubicTo(2,-1.55,2,1.55,-.1,1.55)
        body.lineTo(-1.65,1.55)
    else:
        body.moveTo(-1.7,-1.55)
        body.cubicTo(.15,-1.55,.95,-1.05,1.5,0)
        body.cubicTo(.95,1.05,.15,1.55,-1.7,1.55)
        body.quadTo(-.6,0,-1.7,-1.55)
        if kind in ("XOR","XNOR"):
            extra = QPainterPath(QPointF(-2.02,-1.55))
            extra.quadTo(-.92,0,-2.02,1.55)
            painter.drawPath(extra)
    body.closeSubpath()
    painter.drawPath(body)
    if kind not in ("NOT","BUF"):
        left = -1.65 if kind in ("AND","NAND") else -1.39 if kind in ("OR","NOR") else -1.7
        for y in (-1,1):
            painter.drawLine(QPointF(-3,y),QPointF(left,y))
    edge = 1.26 if kind in ("NOT","BUF") else 1.47 if kind in ("AND","NAND") else 1.5
    if kind in ("NOT","NOR","NAND","XNOR"):
        painter.drawEllipse(QRectF(edge,-.2,.4,.4))
        edge += .4
    painter.drawLine(QPointF(edge,0),QPointF(3,0))


def import_module(editor):
    files,_ = QFileDialog.getOpenFileNames(editor,"Import Verilog subcircuit",filter="Verilog (*.v *.sv)")
    if not files:
        return
    try:
        choices = {f"{Path(file).name}  ·  {name}": (file,name)
                   for file in files for name in hdl.modules(file)}
        if not choices:
            raise ValueError("No Verilog module declaration found.")
        choice,ok = QInputDialog.getItem(editor,"Verilog subcircuit","Top module",list(choices),0,False)
        if not ok:
            return
        source,top = choices[choice]
        ports = hdl.ports(source,top)
        if not ports:
            raise ValueError("The top module must expose at least one port.")
        from .digital_workspace import PinoutView
        dialog = QDialog(editor)
        dialog.setWindowTitle(f"{top} pinout")
        layout = QVBoxLayout(dialog)
        view = PinoutView(dialog)
        layout.addWidget(view)
        pins = []
        layout_pins = []
        for direction, side in (("input","left"),("output","right"),("inout","bottom")):
            group = [port for port in ports if port.direction==direction]
            for index,port in enumerate(group):
                pins.append(port)
                layout_pins.append(digital.Pin(port.name,port.name,direction,side,(index+1)/(len(group)+1)))
        view.show_pins(top,layout_pins,{port.name:port.width for port in pins})
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        controls.button(QDialogButtonBox.StandardButton.Ok).setText("Add to library and place")
        controls.accepted.connect(dialog.accept)
        controls.rejected.connect(dialog.reject)
        layout.addWidget(controls)
        dialog.resize(650,400)
        if not dialog.exec():
            return
        by_name = {port.name: port for port in pins}
        pins = sorted(layout_pins,key=lambda item:(item.side,item.position))
        options = dict(top=top,sources=files,pins=[
            dict(name=pin.name,width=by_name[pin.name].width,side=pin.side.title()) for pin in pins])
        name = top
        index = 2
        while name in editor.project.digital_models:
            name = f"{top}_{index}"
            index += 1
        editor.checkpoint()
        editor.project.digital_models[name] = options
        editor.refresh()
        editor.set_mode("DL")
        editor.placement_value = "@" + name
        editor.statusBar().showMessage(f"Click the main canvas to place {top}")
    except (OSError,ValueError) as error:
        editor.error(str(error))


def edit_part(editor, part):
    if part.value in digital.IC_LIBRARY:
        editor.statusBar().showMessage(f"{part.value} functional IC · ideal logic · supply pins omitted",5000)
        return
    if part.value=="HDL":
        editor.statusBar().showMessage(f"{part.digital['top']} · {len(part.port_names)} ports",4000)
        return
    dialog = QDialog(editor)
    dialog.setWindowTitle(f"{part.ref} · {NAMES[part.value]}")
    layout = QFormLayout(dialog)
    fields = {}
    options = part.digital

    def field(key,label,default):
        control = QLineEdit(str(options.get(key,default)))
        fields[key] = control
        layout.addRow(label,control)

    kind = part.value
    if kind not in ("CLOCK","PROBE"):
        field("width","Bus width",1)
    if kind in ("INPUT","STIMULUS"):
        field("initial","Initial value","0")
        field("radix","Base (2, 8, 10 or 16)",2)
    if kind=="CLOCK":
        field("period","Period","10ns")
        field("duty","Duty cycle (0 to 1)",.5)
    if kind=="SLICE":
        field("out_width","Output width",1)
        field("offset","Offset from low bit",0)
    if kind in digital.GATES:
        field("delay","Delay","0ps")
    transitions = None
    if kind=="STIMULUS":
        transitions = QPlainTextEdit("\n".join(f"{at}, {value}" for at,value in options.get("transitions",[])))
        transitions.setPlaceholderText("10ns, 1\n20ns, 0")
        layout.addRow("Time, value",transitions)
    if not fields and transitions is None:
        return
    controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    controls.accepted.connect(dialog.accept)
    controls.rejected.connect(dialog.reject)
    layout.addRow(controls)
    if not dialog.exec():
        return
    try:
        draft = {key: edit.text().strip() for key,edit in fields.items()}
        for key in ("width","radix","out_width","offset"):
            if key in draft:
                draft[key] = int(draft[key])
        width, radix = draft.get("width",1),draft.get("radix",2)
        digital.bits(0,width,radix)
        if "initial" in draft:
            digital.bits(draft["initial"],width,radix)
        if "delay" in draft:
            digital.time_ps(draft["delay"])
        if "period" in draft:
            draft["duty"] = float(draft["duty"])
            period = digital.time_ps(draft["period"])
            next(digital.clock(period,period,duty=draft["duty"]))
        if "offset" in draft and not 0 <= draft["offset"] <= width-draft["out_width"]:
            raise ValueError("The slice must fit inside the input bus.")
        if transitions is not None:
            draft["transitions"] = []
            for line in transitions.toPlainText().splitlines():
                if line.strip():
                    at,value = map(str.strip,line.split(","))
                    digital.time_ps(at)
                    digital.bits(value,width,radix)
                    draft["transitions"].append([at,value])
        editor.checkpoint()
        part.digital = draft
        editor.refresh()
    except ValueError as error:
        editor.error(str(error))


def toggle(editor, part):
    if part.value!="INPUT" or part.digital.get("width",1)!=1:
        edit_part(editor,part)
        return
    editor.checkpoint()
    part.digital.update(initial="0" if digital.bits(part.digital.get("initial","0"),1,
                                                   part.digital.get("radix",2))=="1" else "1")
    editor.refresh()
    run(editor,show=False)


def run(editor, *, show=True):
    if editor.process is not None or getattr(editor,"digital_running",False):
        return
    duration = getattr(editor,"digital_duration","100ns")
    try:
        snapshot = Project.load(editor.project.dump())
    except ValueError as error:
        editor.error(str(error))
        return
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(run_schematic,snapshot,duration=duration)
    executor.shutdown(wait=False)
    editor.digital_running = True
    editor.statusBar().showMessage("Running digital simulation…")

    def collect():
        editor.digital_running = False
        try:
            traces, log = future.result()
        except (OSError,ValueError,TimeoutExpired) as error:
            editor.error(str(error))
            return
        if editor.project.dump()!=snapshot.dump():
            editor.statusBar().showMessage("Digital run finished for an earlier revision.",5000)
            return
        editor.digital_traces = traces
        editor.digital_nodes = connectivity(snapshot)
        editor.digital_values = {name: events[-1][1] for name,events in traces.items() if events}
        editor.digital_revision = snapshot.dump()
        editor.digital_shown_until = digital.time_ps(duration)
        if log.strip():
            editor.log.appendPlainText(log.strip())
        editor.canvas.update()
        editor.statusBar().showMessage(f"Digital simulation complete · {len(traces)} signals",5000)
        if show:
            waveforms(editor)
    # Keep the timer owned by the editor so closing the sheet stops polling.
    timer = QTimer(editor)
    timer.setInterval(40)
    def poll():
        if future.done():
            timer.stop()
            timer.deleteLater()
            collect()
    timer.timeout.connect(poll)
    timer.start()


def waveforms(editor):
    traces = getattr(editor,"digital_traces",{})
    if not traces:
        editor.statusBar().showMessage("Run the digital circuit first.",4000)
        return
    dialog = QDialog(editor)
    dialog.setWindowTitle("Digital waveforms")
    dialog.resize(1000,560)
    layout = QVBoxLayout(dialog)
    scene = QGraphicsScene(dialog)
    layout.addWidget(QGraphicsView(scene))
    duration = max(1,editor.digital_shown_until)
    scene.addText(f"0 to {duration:,} ps").setPos(160,0)
    from PyQt6.QtGui import QColor
    colors = {"1":"#14805e","0":"#64748b","x":"#c34538","z":"#8158b8"}
    for row,(name,events) in enumerate(traces.items()):
        y = row*48+32
        scene.addText(name).setPos(0,y)
        cursor = None
        for at,value in [*events, (duration,None)]:
            x = 160+760*at/duration
            height = y + (4 if value=="1" else 29 if value=="0" else 15)
            if cursor:
                last_x,last_height,color,last_value = cursor
                scene.addLine(last_x,last_height,x,last_height,QPen(QColor(color),2))
                if value is not None:
                    scene.addLine(x,last_height,x,height,QPen(QColor(color)))
                if last_value is not None and len(last_value)>1 and x-last_x>35:
                    scene.addText(last_value).setPos(last_x,y+14)
            cursor = (x,height,colors.get(value,"#3d629f"),value)
    dialog.show()
    from PyQt6.QtCore import Qt
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
