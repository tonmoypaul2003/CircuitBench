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
from circuitbench.model import Project
from circuitbench.vcd import picoseconds


RADIX_NAMES = {"Binary":2,"Octal":8,"Decimal":10,"Hexadecimal":16}
SEGMENTS = ("abcdef","bc","abdeg","abcdg","bcfg","acdfg","acdefg",
            "abc","abcdefg","abcdfg","abcefg","cdefg","adef","bcdeg","adefg","aefg")


def reading(editor, part):
    bias = getattr(editor, "bias_action", None)
    if bias is None or not bias.isChecked() or not part.pins():
        return None
    if part.value in ("INPUT","PROBE","DISPLAY7","CLOCK","STIMULUS"):
        pin = part.pins()[0]
    elif part.value in SHAPED or part.value in digital.GATES:
        pin = part.pins()[-1]
    else:
        return None
    value = getattr(editor,"digital_values",{}).get(getattr(editor,"digital_nodes",{}).get(pin))
    if value is None and part.value=="INPUT":
        value = digital.bits(part.digital.get("initial","0"),part.digital.get("width",1),
                             part.digital.get("radix",2))
    return digital.format_bits(value,part.digital.get("radix",2)).upper() if value is not None else None


def draw_display(canvas, painter, part, selected):
    from PyQt6.QtCore import Qt
    ink = canvas.ink("#d46127" if selected else "#173d37")
    painter.setPen(QPen(ink,.09))
    painter.drawRect(QRectF(-1.03,-1.48,2.06,2.96))
    painter.drawLine(QPointF(-3,0),QPointF(-1.03,0))
    pin = part.pins()[0]
    logic = (getattr(canvas.editor,"digital_values",{}).get(
        getattr(canvas.editor,"digital_nodes",{}).get(pin)) if canvas.editor.bias_action.isChecked() else None)
    active = SEGMENTS[int(logic,2)] if logic and set(logic)<=set("01") and len(logic)==4 else ""
    segments = [(-.5,-1,.49,-1),(.55,-.92,.55,-.08),(.55,.08,.55,.92),
                (-.5,1,.49,1),(-.55,.08,-.55,.92),(-.55,-.92,-.55,-.08),(-.5,0,.49,0)]
    for name,(x,y,a,b) in zip("abcdefg",segments):
        color = canvas.ink("#ce3121" if name in active else "#a0aeb0")
        pen = QPen(color,.16)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(x,y),QPointF(a,b))


def draw(canvas, painter, part, selected):
    if part.value not in ("INPUT","CLOCK","STIMULUS","PROBE","HDL"):
        scale = part.digital.get("size",85)/100
        painter.save()
        painter.scale(scale,scale)
        _draw(canvas,painter,part,selected)
        painter.restore()
        painter.setPen(QPen(canvas.ink("#d46127" if selected else "#173d37"),.09))
        for point in part.pins():
            # The symbol preview and rotated canvas use local, unrotated coordinates.
            x,y = point[0]-part.x,point[1]-part.y
            for _ in range(part.rotation%4):
                x,y = y,-x
            painter.drawLine(QPointF(x,y),QPointF(x*scale,y*scale))
        return
    _draw(canvas,painter,part,selected)


def _draw(canvas, painter, part, selected):
    if part.value=="DISPLAY7":
        draw_display(canvas,painter,part,selected)
        return
    if part.value in ("INPUT","CLOCK","STIMULUS","PROBE"):
        ink = canvas.ink("#d46127" if selected else "#173d37")
        painter.setPen(QPen(ink,.09))
        size = part.digital.get("size",70)/100
        painter.drawRoundedRect(QRectF(-1.32*size,-.86*size,2.64*size,1.72*size),.18,.18)
        direction = -1 if part.value=="PROBE" else 1
        painter.drawLine(QPointF(direction*1.32*size,0),QPointF(direction*3,0))
        if part.value in ("CLOCK","STIMULUS"):
            points = [(-.95,.39),(-.55,.39),(-.55,-.39),(0,-.39),(0,.39),(.5,.39),(.5,-.39),(.96,-.39)]
            for a,b in zip(points,points[1:]):
                painter.drawLine(QPointF(a[0]*size,a[1]*size),QPointF(b[0]*size,b[1]*size))
        elif part.value=="INPUT":
            painter.drawLine(QPointF(-.66*size,.29*size),QPointF(.58*size,-.34*size))
            painter.drawEllipse(QPointF(-.7*size,.31*size),.12,.12)
            painter.drawEllipse(QPointF(.71*size,.31*size),.12,.12)
        else:
            painter.drawEllipse(QPointF(0,0),.49*size,.49*size)
            painter.drawEllipse(QPointF(0,0),.11,.11)
        return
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
    files,_ = QFileDialog.getOpenFileNames(editor,"Import Verilog subcircuit",filter="Verilog (*.v *.sv *.vh *.svh)")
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
        from .pinout_view import PinoutView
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
        embedded = {Path(file).name:Path(file).read_text(encoding="utf-8-sig") for file in files}
        if len(embedded)!=len(files):
            raise ValueError("Source filenames must be unique within the IC.")
        options = dict(top=top,embedded=embedded,pins=[
            dict(name=pin.name,width=by_name[pin.name].width,direction=by_name[pin.name].direction,side=pin.side.title()) for pin in pins])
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
        edit_hdl(editor,part)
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
    if kind not in ("CLOCK","PROBE","DISPLAY7"):
        field("width","Bus width",1)
    if kind in ("INPUT","STIMULUS"):
        field("initial","Initial value","0")
        from PyQt6.QtWidgets import QComboBox
        radix = QComboBox()
        for label,base in RADIX_NAMES.items():
            radix.addItem(label,base)
        radix.setCurrentIndex(max(0,radix.findData(options.get("radix",2))))
        layout.addRow("Base",radix)
    else:
        radix = None
    field("size","Symbol size (%)",70 if kind in ("INPUT","CLOCK","STIMULUS","PROBE") else 85)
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
        if radix is not None:
            draft["radix"] = radix.currentData()
        for key in ("width","size","out_width","offset"):
            if key in draft:
                draft[key] = int(draft[key])
        if "size" in draft and not 40<=draft["size"]<=100:
            raise ValueError("Choose a symbol size between 40 and 100 percent.")
        width,base = draft.get("width",1),draft.get("radix",2)
        digital.bits(0,width,base)
        if "initial" in draft:
            digital.bits(draft["initial"],width,base)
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
                    digital.bits(value,width,base)
                    draft["transitions"].append([at,value])
        editor.checkpoint()
        part.digital = draft
        editor.refresh()
    except ValueError as error:
        editor.error(str(error))


def toggle(editor, part):
    session = getattr(editor,"canvas_digital_session",None)
    if session is None and getattr(editor,"digital_controls",None) is not None:
        editor.statusBar().showMessage("Wait for the interactive backend to initialize.",4000)
        return
    if session is not None and editor.project.dump()==session.snapshot and part.value=="INPUT":
        try:
            net, = session.pin_nets[part.ref]
            value = session.values[net]
            radix = part.digital.get("radix",2)
            if len(value)==1:
                editor.apply_live_input(lambda: session.set_input(
                    part.ref,"0" if session.values[net]=="1" else "1"))
                return
            else:
                choice, ok = QInputDialog.getText(editor,"Live bus input",f"Value (base {radix})",
                                                  text=digital.format_bits(value,radix))
                if not ok:
                    return
            editor.apply_live_input(lambda: session.set_input(part.ref,choice,radix=radix))
        except ValueError as error:
            editor.error(str(error))
        return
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
    config = editor.project.analysis_plan.get("digital",{})
    duration = getattr(editor,"digital_duration",config.get("duration","100ns"))
    if config.get("mode")=="interactive":
        interactive(editor,duration)
        return
    if config.get("mode")=="truth":
        truth_table(editor)
        return
    try:
        snapshot = Project.load(editor.project.dump())
    except ValueError as error:
        editor.error(str(error))
        return
    executor = ThreadPoolExecutor(max_workers=1)
    if config.get("mode")=="testbench":
        from circuitbench.digital_testbench import run_testbench
        operation = run_testbench
    else:
        operation = run_schematic
    future = executor.submit(operation,snapshot,duration=duration)
    executor.shutdown(wait=False)
    editor.digital_running = True
    editor.statusBar().showMessage("Running digital simulation…")

    def collect():
        editor.digital_running = False
        try:
            result = future.result()
            testbench = config.get("mode")=="testbench"
            traces,log = (result.traces,result.log) if testbench else result
        except (OSError,ValueError,TimeoutExpired) as error:
            editor.error(str(error))
            return
        if editor.project.dump()!=snapshot.dump():
            editor.statusBar().showMessage("Digital run finished for an earlier revision.",5000)
            return
        editor.digital_traces = traces
        present_state(editor,snapshot.dump(),{name: events[-1][1] for name,events in traces.items() if events},
                      digital.time_ps(duration))
        editor.digital_revision = snapshot.dump()
        editor.digital_shown_until = digital.time_ps(duration)
        if log.strip():
            editor.log.appendPlainText(log.strip())
        editor.canvas.update()
        editor.statusBar().showMessage(f"Digital simulation complete · {len(traces)} signals",5000)
        if testbench:
            waveforms(editor, show=False)
            from .digital_testbench import publish

            def open_result_waveforms(time_ps=None):
                # Use this report even if another run has since replaced the viewer.
                editor.digital_traces = result.traces
                editor.digital_shown_until = result.duration_ps
                waveforms(editor)
                if time_ps is not None and (page := getattr(editor, "digital_waveform_page", None)):
                    editor.digital_waveform_filter.clear()
                    page.zoom = 1
                    page.position.setEnabled(False)
                    page.lane_view.cursor = time_ps
                    update_waveforms(editor)

            publish(editor,result,open_result_waveforms)
        else:
            editor.notify("Digital simulation complete", "Open the plot to inspect the waveform.",
                          level="success", action=("Show plot", editor.open_plots))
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


def waveforms(editor, *, show=True):
    if not getattr(editor,"digital_traces",{}):
        editor.statusBar().showMessage("Run the digital circuit first.",4000)
        return
    page = getattr(editor,"digital_waveform_page",None)
    if page is None or editor.plot_pages.indexOf(page)<0:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QComboBox,QHBoxLayout,QLabel,QPushButton,QSlider,QWidget
        from .digital_lanes import SignalLaneView
        page = QWidget()
        page.title = "Digital waveforms"
        page.revision = editor.project.dump(include_label_styles=False)
        layout = QVBoxLayout(page)
        editor.digital_waveform_scene = QGraphicsScene(page)
        editor.digital_waveform_filter = QLineEdit(placeholderText="Filter by net, instance or signal")
        editor.digital_waveform_filter.textChanged.connect(lambda _: update_waveforms(editor))
        toolbar = QHBoxLayout()
        toolbar.addWidget(editor.digital_waveform_filter,1)
        analyze = QPushButton("Open plot tools")
        analyze.setToolTip("Use the standard plot tools on numerical logic levels and buses. X and Z appear as gaps.")
        analyze.clicked.connect(lambda: open_numeric_plot(editor))
        page.radix = QComboBox()
        page.radix.setAccessibleName("Bus radix")
        for label,base in RADIX_NAMES.items():
            page.radix.addItem(label,base)
        from .preferences import pref

        page.radix.setCurrentText(pref("wave_radix", "Hexadecimal", getattr(editor, "theme_settings", None)))
        page.radix.currentIndexChanged.connect(lambda _: update_waveforms(editor))
        toolbar.addWidget(page.radix)
        page.zoom = 1
        page.position = QSlider(Qt.Orientation.Horizontal)
        page.position.setAccessibleName("Pan digital time axis")
        page.position.setRange(0,1000)
        page.position.setEnabled(False)
        page.position.valueChanged.connect(lambda _: update_waveforms(editor))

        def zoom(factor):
            page.zoom = min(256,max(1,page.zoom*factor)) if factor else 1
            page.position.setEnabled(page.zoom>1)
            update_waveforms(editor)

        for name,factor in (("Fit",0),("Zoom −",.5),("Zoom +",2)):
            button = QPushButton(name)
            button.clicked.connect(lambda _, multiplier=factor: zoom(multiplier))
            toolbar.addWidget(button)
        toolbar.addWidget(analyze)
        layout.addLayout(toolbar)
        page.lane_view = SignalLaneView(editor.digital_waveform_scene,editor,lambda: update_waveforms(editor))
        layout.addWidget(page.lane_view,1)
        footer = QHBoxLayout()
        page.readout = QLabel()
        from .digital_lanes import time_text
        page.lane_view.cursor_changed = lambda cursor: page.readout.setText(
            f"Cursor {time_text(cursor)}" if cursor is not None
            else "Click a lane to inspect values · Right-click to clear")
        footer.addWidget(page.readout,1)
        footer.addWidget(page.position,1)
        layout.addLayout(footer)
        editor.digital_waveform_page = page
        editor.plot_pages.addTab(page,page.title)

        def closed():
            if getattr(editor,"digital_waveform_page",None) is page:
                editor.digital_waveform_page = None
                editor.digital_waveform_scene = None
                editor.digital_waveform_dialog = None

        page.destroyed.connect(closed)
    editor.plot_pages.setCurrentWidget(page)
    editor.digital_waveform_dialog = editor.plot_window
    update_waveforms(editor)
    if show:
        editor.open_plots()


def open_numeric_plot(editor):
    from circuitbench.waveforms import Plot
    import math

    query = editor.digital_waveform_filter.text().strip().casefold()
    traces = {name:events for name,events in editor.digital_traces.items() if query in name.casefold()}
    if not traces:
        editor.statusBar().showMessage("No matching digital signals.",4000)
        return
    changes = {}
    end = editor.digital_shown_until
    for index,events in enumerate(traces.values()):
        for at,value in events:
            if at<=end:
                changes.setdefault(at,{})[index] = int(value,2) if set(value)<=set("01") else math.nan
    if max(1,len(changes))*len(traces)>2_000_000:
        editor.error("Filter to fewer signals before opening the numerical plot.")
        return
    state = [math.nan]*len(traces)
    rows = []
    for at in sorted(set(changes)|{0,end}):
        for index,value in changes.get(at,{}).items():
            state[index] = value
        rows.append([at*1e-12,*state])
    plot = Plot("Digital · plot tools",["time",*traces],["time",*(["logic"]*len(traces))],rows)
    editor.add_plot_page(plot,editor.project.dump(include_label_styles=False))
    editor.open_plots()


def update_waveforms(editor):
    page = getattr(editor,"digital_waveform_page",None)
    if page is None or editor.plot_pages.indexOf(page)<0:
        return
    page.lane_view.draw(getattr(editor,"digital_traces",{}),
                        editor.digital_waveform_filter.text().strip().casefold(),
                        editor.digital_shown_until,radix=page.radix.currentData(),
                        zoom=page.zoom,position=page.position.value())


def present_state(editor, revision, values, at):
    editor.digital_revision = revision
    from circuitbench.digital_schematic import digital_net_names
    editor.digital_nodes = digital_net_names(editor.project)
    editor.digital_values = values
    editor.canvas.update()
    editor.statusBar().showMessage(f"Digital simulation · {at:,} ps")


def truth_table(editor):
    from circuitbench.digital_schematic import compile_design

    try:
        design,_ = compile_design(editor.project)
        outputs = list(dict.fromkeys(gate.output for gate in design.gates))
        rows = list(design.truth_table(outputs,max_input_bits=8))
    except ValueError as error:
        editor.error(str(error))
        return
    editor.notify("Truth table ready", "Open Results to inspect the table.", level="success",
                  action=("Show results", lambda: editor.show_output_tab("Results")))
    text = getattr(editor,"results_log",editor.log)
    text.setPlainText("Truth table\n" + "\n".join(
        f"{inputs} → {outputs}" for inputs,outputs in rows))


def interactive(editor, duration):
    from collections import deque
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QLabel, QHBoxLayout, QPushButton
    from circuitbench import DigitalSession
    from circuitbench.hierarchy import domains

    old = getattr(editor,"digital_controls",None)
    if old is not None:
        old.raise_()
        return
    snapshot = Project.load(editor.project.dump())
    worker = ThreadPoolExecutor(max_workers=1) if "hdl" in domains(snapshot) else None
    session = None
    pending = None
    input_updates = deque()
    controls = QDialog(editor)
    controls.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    controls.setWindowTitle("Interactive digital simulation")
    editor.digital_controls = controls
    editor.canvas_digital_session = None
    layout = QVBoxLayout(controls)
    layout.addWidget(QLabel("Double-click a logic input on the main canvas."))
    backend_label = QLabel("Preparing interactive simulation…")
    layout.addWidget(backend_label)
    time = QLabel()
    layout.addWidget(time)
    row = QHBoxLayout()
    layout.addLayout(row)
    timer = QTimer(controls)
    timer.setInterval(80)
    results_timer = QTimer(controls)
    results_timer.setInterval(30)
    buttons = []
    trace_cursor = 0

    def render():
        nonlocal trace_cursor
        if editor.project.dump()!=session.snapshot:
            controls.close()
            return
        time.setText(f"{session.time:,} ps / {session.limit:,} ps")
        present_state(editor,session.snapshot,session.values,session.time)
        if session.capabilities.live_trace:
            trace_cursor,changes = session.trace_since(trace_cursor)
            editor.digital_shown_until = max([session.time, *(picoseconds(event.time_fs) for event in changes)])
            for event in changes:
                editor.digital_traces.setdefault(event.signal,[]).append((picoseconds(event.time_fs),event.value))
            update_waveforms(editor)
        if session.time>=session.limit:
            timer.stop()

    def initialize(value):
        nonlocal session
        session = value
        editor.canvas_digital_session = value
        capability = session.capabilities
        backend_label.setText(f"{capability.backend} · Step by {capability.event_step}")
        backend_label.setToolTip(capability.observation)
        if capability.live_trace:
            editor.digital_traces = {}
            trace_button = QPushButton("Live waveforms")
            trace_button.clicked.connect(lambda: waveforms(editor))
            row.addWidget(trace_button)
        for button in buttons:
            button.setEnabled(True)
        render()

    def update(step, *, input_change=False):
        nonlocal pending
        if session is None:
            return
        if editor.project.dump()!=session.snapshot:
            controls.close()
            return
        if pending is not None:
            if input_change and len(input_updates)<64:
                input_updates.append(step)
            elif input_change:
                time.setText("The live input queue is full. Pause playback before adding inputs.")
            return
        if worker is not None:
            pending = worker.submit(step)
            results_timer.start()
            return
        try:
            step()
            render()
        except ValueError as error:
            timer.stop()
            time.setText(str(error))

    def poll():
        nonlocal pending
        if pending is None or not pending.done():
            return
        future,pending = pending,None
        results_timer.stop()
        try:
            result = future.result()
            if session is None:
                initialize(result)
            else:
                render()
                if editor.digital_controls is controls and input_updates:
                    update(input_updates.popleft(),input_change=True)
        except ValueError as error:
            timer.stop()
            input_updates.clear()
            backend_label.setText(str(error))

    for title,fn in (("Run / Resume",timer.start),("Pause",timer.stop),
                     ("Step event",lambda: update(session.step_event)),("Stop",controls.close)):
        action = QPushButton(title)
        action.clicked.connect(lambda _, run=fn: run())
        row.addWidget(action)
        if title!="Stop":
            action.setEnabled(False)
            buttons.append(action)

    def advance():
        if session is not None:
            update(lambda: session.advance(max(1,session.limit//100)))

    timer.timeout.connect(advance)
    results_timer.timeout.connect(poll)

    def finished(_):
        timer.stop()
        results_timer.stop()
        editor.canvas_digital_session = None
        editor.digital_controls = None
        editor.apply_live_input = None
        if worker is not None:
            def shutdown():
                active = session
                if active is None and pending is not None:
                    try:
                        active = pending.result()
                    except ValueError:
                        return
                if active is not None:
                    active.close()
            worker.submit(shutdown)
            worker.shutdown(wait=False)
        elif session is not None:
            session.close()

    controls.finished.connect(finished)
    editor.apply_live_input = lambda change: update(change,input_change=True)
    controls.show()
    if worker is None:
        try:
            initialize(DigitalSession(snapshot,duration=duration))
        except ValueError as error:
            backend_label.setText(str(error))
    else:
        pending = worker.submit(DigitalSession,snapshot,duration=duration)
        results_timer.start()


def hdl_sources(options):
    return options.get("embedded") or {
        Path(file).name: Path(file).read_text(encoding="utf-8-sig") for file in options["sources"]
    }


def apply_hdl_sources(editor, part, content):
    from tempfile import TemporaryDirectory

    options = part.digital
    with TemporaryDirectory(prefix="cb-ic-edit-") as directory:
        paths = hdl.write_embedded(content,Path(directory))
        path = next((item for item in paths if options["top"] in hdl.modules(item)),None)
        if path is None:
            raise ValueError("The configured top module was removed.")
        interface = {pin.name:(pin.width,pin.direction) for pin in hdl.ports(path,options["top"])}
    expected = {pin["name"]:(pin["width"],pin.get("direction",interface.get(pin["name"],(0,None))[1]))
                for pin in options["pins"]}
    if interface!=expected:
        raise ValueError("The port names, widths or directions changed. Reimport the IC to place the new interface.")
    editor.checkpoint()
    part.digital = {key:value for key,value in options.items() if key!="sources"}
    part.digital["embedded"] = content
    editor.refresh()


def edit_hdl(editor, part):
    from PyQt6.QtWidgets import QLabel, QTabWidget

    options = part.digital
    try:
        workspace = getattr(editor,"workspace",None)
        if workspace is not None:
            workspace.edit_hdl(editor,part)
            return
        sources = hdl_sources(options)
    except OSError as error:
        editor.error(str(error))
        return
    dialog = QDialog(editor)
    dialog.setWindowTitle(f"SubCircuit-IC · {part.ref} · {options['top']}")
    dialog.resize(780,540)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Edits apply to this placed IC. The project library definition is retained."))
    tabs = QTabWidget()
    editors = {}
    for file,source in sources.items():
        editors[file] = QPlainTextEdit(source)
        tabs.addTab(editors[file],file)
    layout.addWidget(tabs)
    message = QLabel()
    message.setWordWrap(True)
    layout.addWidget(message)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    layout.addWidget(buttons)

    def save():
        content = {file: widget.toPlainText() for file,widget in editors.items()}
        try:
            apply_hdl_sources(editor,part,content)
        except (OSError,ValueError) as error:
            message.setText(str(error))
            return
        dialog.accept()

    buttons.accepted.connect(save)
    buttons.rejected.connect(dialog.reject)
    dialog.exec()
