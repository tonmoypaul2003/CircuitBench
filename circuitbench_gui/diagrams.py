"""CircuitBench document figures and focused engineering diagrams."""

from html import escape
from pathlib import Path

from PyQt6.QtCore import QByteArray, QPointF, Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QInputDialog, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from circuitbench.digital_schematic import pinout
from circuitbench.electrical import capture
from circuitbench.model import connectivity, schematic_bounds
from circuitbench.state_diagram import observed_transitions

from .desktop_theme import desktop_colors
from .subcircuit_designer import SourcePreview


def schematic_image(project):
    """Paint circuit objects directly onto a white document figure."""
    bounds = schematic_bounds(project) or (-4, -2, 4, 2)
    left, top, right, bottom = bounds
    width = max(1, right - left) + 10
    height = max(1, bottom - top) + 6
    scale = min(68, 2200 / max(width, height))
    image = QImage(round(width * scale), round(height * scale), QImage.Format.Format_RGB32)
    image.fill(0xFFFFFFFF)
    preview = SourcePreview(project, connectivity(project))
    preview.editor.dark_theme = False
    preview.label_hits = []
    preview.cell = scale / 3
    painter = QPainter(image)
    try:
        painter.scale(3, 3)
        preview.paint_schematic(painter, QPointF((5-left)*preview.cell, (3-top)*preview.cell))
    finally:
        painter.end()
        preview.deleteLater()
    return image


def diagram_svg(title, rows):
    """Use the desktop light palette and a compact two-column reading order."""
    colors = desktop_colors(False)
    ink = colors["ink"]
    accent = colors["highlight"]
    width = 800
    height = 68 + max(1, len(rows)) * 48
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" font-family="Segoe UI, sans-serif">',
           f'<title>{escape(title)}</title><rect width="100%" height="100%" fill="#ffffff"/>',
           f'<text x="24" y="38" font-size="22" fill="{ink}">{escape(title)}</text>']
    for index, (label, detail) in enumerate(rows):
        y = 56 + 48 * index
        svg.append(f"<g><title>{escape(label)} · {escape(detail)}</title>")
        label = label if len(label) <= 30 else label[:29] + "…"
        detail = detail if len(detail) <= 71 else detail[:70] + "…"
        svg.append(f'<rect x="24" y="{y}" width="752" height="39" rx="5" fill="{colors["panel"]}"/>')
        if " → " in label:
            source, target = label.split(" → ", 1)
            for x, state in ((36, source), (132, target)):
                svg.append(f'<rect x="{x}" y="{y+7}" width="63" height="25" rx="4" '
                           f'fill="#ffffff" stroke="{accent}"/>'
                           f'<text x="{x+31}" y="{y+25}" text-anchor="middle" '
                           f'font-size="14" fill="{ink}">{escape(state)}</text>')
            svg.append(f'<path d="M99 {y+20}h33m-5 -4 5 4 -5 4" fill="none" stroke="{accent}"/>')
        else:
            svg.append(f'<text x="36" y="{y+25}" font-size="14" fill="{accent}">{escape(label)}</text>')
        svg.append(f'<text x="220" y="{y+25}" font-size="14" fill="{ink}">{escape(detail)}</text></g>')
    return "".join(svg) + "</svg>"


def flow_svg(title, steps, *, feedback=None):
    """Draw a top-to-bottom flow with an optional feedback connection."""
    colors = desktop_colors(False)
    ink, accent, panel = (colors[key] for key in ("ink", "highlight", "panel"))
    height = 70 + 78 * len(steps)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{height}" '
           f'viewBox="0 0 800 {height}" font-family="Segoe UI, sans-serif">',
           f'<title>{escape(title)}</title><rect width="100%" height="100%" fill="#ffffff"/>',
           f'<text x="24" y="38" font-size="22" fill="{ink}">{escape(title)}</text>']
    for i, (name, detail) in enumerate(steps):
        y = 58 + 78 * i
        svg.append(f'<rect x="24" y="{y}" width="625" height="55" rx="6" fill="{panel}"/>'
                   f'<text x="40" y="{y+22}" font-weight="bold" font-size="15" fill="{ink}">{escape(name)}</text>'
                   f'<text x="40" y="{y+43}" font-size="14" fill="{ink}">{escape(detail)}</text>')
        if i+1 < len(steps):
            svg.append(f'<path d="M336 {y+55}v22m-5 -5 5 5 5 -5" fill="none" stroke="{accent}"/>')
    if feedback is not None:
        out = 85 + (len(steps)-1)*78
        incoming = 85 + feedback*78
        svg.append(f'<path d="M649 {out}h83V{incoming}h-83m6 -5 -6 5 6 5" '
                   f'fill="none" stroke="{accent}" stroke-width="2"/>')
    return "".join(svg) + "</svg>"


def show_diagram(editor, title, rows, actions=(), *, svg=None):
    svg = svg or diagram_svg(title, rows)
    dialog = QDialog(editor)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    scroll = QScrollArea()
    view = QSvgWidget()
    view.load(QByteArray(svg.encode("utf8")))
    view.resize(view.sizeHint())
    scroll.setWidget(view)
    layout.addWidget(scroll)
    def action(callback):
        dialog.accept()
        callback()

    for label, callback in actions:
        button = QPushButton(label)
        button.clicked.connect(lambda _, run=callback: action(run))
        layout.addWidget(button)
    export = QPushButton("Export SVG…")
    export.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    layout.addWidget(export)

    def save():
        path, _ = QFileDialog.getSaveFileName(dialog, "Export diagram", "diagram.svg", "SVG (*.svg)")
        if path:
            try:
                Path(path).write_text(svg, encoding="utf8")
            except OSError as error:
                QMessageBox.warning(dialog, "Export diagram", str(error))

    export.clicked.connect(save)
    dialog.resize(850, min(720, max(270, view.height()+85)))
    dialog.exec()


def terminal_labels(project, part):
    if part.kind == "DL":
        if part.value == "HDL":
            return [(pin["name"], f'{pin["direction"]} · {pin["width"]} bit')
                    for pin in part.digital["pins"]]
        names, sides = pinout(part.value, part.digital)
        return [(name, ("input" if sides[i] == "Left" else "output") if sides else
                 ("output" if i == len(names)-1 else "input")) for i, name in enumerate(names)]
    interfaces = project.subcircuits.get(part.value, {}).get("source", {}).get("subcircuit_design") or {}
    metadata = {port["name"]: port for port in interfaces.get("ports", ())}
    return [(name, f'{metadata[name].get("direction", "passive")} · {metadata[name].get("width", 1)} bit'
             if name in metadata else "electrical") for name in part.port_names]


def pinout_svg(title, pins):
    """Draw one pin per row with a connector to the package body."""
    colors = desktop_colors(False)
    ink, accent, panel = (colors[key] for key in ("ink", "highlight", "panel"))
    height = 90 + 40 * max(1, len(pins))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{height}" '
           f'viewBox="0 0 800 {height}" font-family="Segoe UI, sans-serif">',
           f'<title>{escape(title)}</title><rect width="100%" height="100%" fill="#ffffff"/>',
           f'<text x="24" y="38" font-size="22" fill="{ink}">{escape(title)}</text>',
           f'<rect x="24" y="57" width="230" height="{height-76}" rx="6" '
           f'fill="{panel}" stroke="{ink}"/>']
    for index, (name, detail) in enumerate(pins):
        y = 88 + index * 40
        svg.append(f'<text x="40" y="{y+5}" font-size="15" fill="{ink}">{escape(name)}</text>'
                   f'<path d="M254 {y}h50" fill="none" stroke="{accent}" stroke-width="2"/>'
                   f'<circle cx="304" cy="{y}" r="3" fill="{accent}"/>'
                   f'<text x="320" y="{y+5}" font-size="14" fill="{ink}">{escape(detail)}</text>')
    return "".join(svg) + "</svg>"

def pinout_sheet(editor, part):
    nodes = connectivity(editor.project)
    rows = [(name, f"{role} · net {nodes.get(point, '—')}")
            for point, (name, role) in zip(part.pins(), terminal_labels(editor.project, part))]
    title = f"{part.ref} · {part.value} pinout"
    show_diagram(editor, title, (), svg=pinout_svg(title, rows))


def signal_path(editor, net):
    try:
        snapshot = capture(editor.project)
    except ValueError as error:
        QMessageBox.warning(editor, "Signal path", str(error))
        return
    parts = {part.ref: (i, part) for i, part in enumerate(editor.project.parts)}
    rows = [(net, "Selected electrical net")]
    options = {}
    for device in snapshot.devices:
        if net not in device.terminals:
            continue
        index, part = parts[device.ref]
        labels = terminal_labels(editor.project, part)
        for pin, terminal in enumerate(device.terminals):
            if terminal == net:
                label, role = labels[pin] if pin < len(labels) else (f"Pin {pin+1}", "electrical")
                connection = device.ref
                if role.startswith("output"):
                    connection = f"{device.ref} → Net"
                elif role.startswith("input"):
                    connection = f"Net → {device.ref}"
                boundary = " · subsystem port" if part.kind == "X" else ""
                rows.append((connection, f"{device.value} · {label} · {role}{boundary}"))
        options[device.ref] = index

    def locate():
        ref, ok = QInputDialog.getItem(editor, "Locate component", "Reference", list(options), 0, False)
        if ok:
            editor.set_selection({options[ref]}, set(), set())

    actions = (("Select connected component…", locate),) if options else ()
    show_diagram(editor, f"Signal path · {net}", rows, actions)


def state_machine(editor):
    traces = getattr(editor, "digital_traces", {})
    if not traces:
        QMessageBox.information(editor, "State machine", "Run digital timing or interactive simulation first.")
        return
    names, ok = QInputDialog.getText(
        editor, "Observed state machine",
        "State signals in order, separated by commas:\n" + ", ".join(sorted(traces)[:20]))
    if not ok:
        return
    try:
        states, edges, first = observed_transitions(traces, [name.strip() for name in names.split(",")])
    except ValueError as error:
        QMessageBox.warning(editor, "State machine", str(error))
        return
    if not states:
        QMessageBox.information(editor, "State machine", "The selected signals never had a fully known state.")
        return
    ids = {state: f"S{i}" for i, state in enumerate(states)}
    rows = [(ids[state], f"{' / '.join(state)} · first observed at {time} ps")
            for state, time in states.items()]
    rows.extend((f"{ids[a]} → {ids[b]}", f"{count} observed · first at {first[a, b]} ps")
                for (a, b), count in edges.items())
    show_diagram(editor, "Observed state machine",
                 [("State signals", names), ("Coverage", "Transitions from this run only")] + rows)


def controller(editor):
    title = "Feedback controller · design reference"
    steps = [
        ("Reference", "Target voltage"),
        ("Summing junction", "Reference − measured voltage"),
        ("PI controller", "Proportional and integral response at the controller sample rate"),
        ("Actuator", "Controlled source drives the electrical circuit"),
        ("RC plant", "Continuous electrical response"),
        ("Voltage sensor and sample hold", "Feed sampled voltage back to the summing junction"),
    ]
    show_diagram(editor, title, (), svg=flow_svg(title, steps, feedback=1))


def architecture(editor):
    title = "CircuitBench architecture"
    steps = [
        ("Desktop workspace or Python", "Schematic, Analysis Setup or a headless script"),
        ("CB-API", "Shared editing and simulation interface"),
        ("CB-Engine", "Project → electrical snapshot → circuit compiler"),
        ("Simulation backends", "ngspice, native digital events, or Icarus Verilog"),
        ("Run data", "Measurements, traces, testbench results and reports"),
    ]
    show_diagram(editor, title, (), svg=flow_svg(title, steps))
