"""Use the existing CircuitBench schematic editor for reviewed reconstruction."""
from collections import defaultdict
from bisect import bisect_right
import re
from statistics import median

from .schematic_router import route_nets

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QGraphicsScene, QGraphicsView, QLabel, QPlainTextEdit, QSplitter,
    QVBoxLayout, QWidget,
)


import circuit


def placement_lanes(components, axis):
    if not components:
        return {}
    # Group nearby source coordinates, then remove empty space between lanes.
    ordered=sorted(components,key=lambda component:component["at"][axis])
    span=median(c["bbox"][axis+2]-c["bbox"][axis] for c in components)
    separation=max(7,span*(.72 if axis==1 else 1))
    centers=[]
    lanes={}
    for component in ordered:
        position=component["at"][axis]
        if not centers or position-centers[-1]>separation:
            centers.append(position)
        lanes[component["ref"]]=len(centers)-1
    return lanes


def trace_guides(graph,placement):
    """Project traced wire coordinates onto the compact schematic lanes."""
    axes=[]
    for dimension in range(2):
        samples=defaultdict(list)
        for symbol in graph["components"]:
            samples[placement[symbol["ref"]][dimension]].append(symbol["at"][dimension])
        anchors=sorted((median(values),position) for position,values in samples.items())
        axes.append(anchors)

    def convert(value,anchors):
        if len(anchors)<2:
            return round(anchors[0][1]+(value-anchors[0][0])*.12) if anchors else 0
        index=max(1,min(len(anchors)-1,bisect_right(anchors,(value,float("inf")))))
        x0,y0=anchors[index-1]
        x1,y1=anchors[index]
        if x1==x0:
            return y0
        # Bound extrapolation for sketch wires outside the symbol centers.
        fraction=max(-.65,min(1.65,(value-x0)/(x1-x0)))
        return round(y0+(y1-y0)*fraction)

    return {net:{(convert(x,axes[0]),convert(y,axes[1])) for x,y in points}
            for net,points in graph.get("trace_points",{}).items()}


def build_project(graph):
    project = circuit.Project()
    timer_ports = ["GND","TRIG","OUT","RST","VCC","DIS","THR","CV"]
    columns=placement_lanes(graph["components"],0)
    rows=placement_lanes(graph["components"],1)
    occupied = set()
    pitch_x,pitch_y=(22,22) if any(c["kind"]=="X" for c in graph["components"]) else (9,8)
    endpoints = defaultdict(list)
    part_boxes = []
    placement = {}
    for component in graph["components"]:
        kind, label = component["kind"], component["class"]
        col,row=columns[component["ref"]],rows[component["ref"]]
        while (col,row) in occupied:
            col += 1
        occupied.add((col,row))
        value = component.get("value") or circuit.COMPONENT_SYMBOLS[kind][1]
        rotation = component["rotation"]
        params = {}
        if kind=="Q":
            value="GENERIC_NPN"
            params["port_names"]=["C","B","E"]
        elif kind=="Y":
            value=f"{label.upper()} 5 1 3 1n"
        elif kind=="X":
            sides=component.get("sides")
            if sides:
                ports=[pin["name"] for pin in component["pins"]][:16]
                sides=sides[:len(ports)]
                slug=re.sub("[^A-Z0-9]+","_",label.upper())[:21]
                value=f"SYMBOL_{slug}_{component['ref']}"
                body=[f"RPLACEHOLDER {ports[0]} {ports[1] if len(ports)>1 else '0'} 1t"]
            else:
                value="NE555_SYMBOL_ONLY"
                ports,sides=timer_ports,["Left"]*4+["Right"]*4
                body=["RPLACEHOLDER VCC GND 1t"]
            model=project.subcircuits.setdefault(value, {"ports":ports,"sides":sides,"body":body})
            params.update(port_names=model["ports"],port_sides=model["sides"])
        part=circuit.Part(component["ref"],kind,col*pitch_x,row*pitch_y,value,rotation,**params)
        project.parts.append(part)
        placement[part.ref]=(part.x,part.y)
        pins=part.pins()
        xs,ys=zip((part.x,part.y),*pins)
        left,top,right,bottom=min(xs),min(ys),max(xs),max(ys)
        if kind=="X":
            half_width,half_height,_=circuit.symbol_geometry(params["port_sides"])
            if rotation%2:
                half_width,half_height=half_height,half_width
            left,top=min(left,part.x-half_width),min(top,part.y-half_height)
            right,bottom=max(right,part.x+half_width),max(bottom,part.y+half_height)
        part_boxes.append((left,top,right,bottom))
        for index,(pin,found) in enumerate(zip(pins,component["pins"])):
            net=found["net"]
            if not net or len(graph["nets"][net])<2:
                continue
            if kind=="G":
                endpoints[net].append((pin,pin,True))
                continue
            dx,dy=pin[0]-part.x,pin[1]-part.y
            if kind=="X":
                change={"Left":(-1,0),"Right":(1,0),"Top":(0,-1),"Bottom":(0,1)}[
                    params["port_sides"][index]]
                for _ in range(rotation%4):
                    change=(-change[1],change[0])
            elif kind in ("Q","Y"):
                original=circuit.Part(part.ref,kind,0,0,part.value,0,**params)
                change=(1 if original.pins()[index][0]>0 else -1,0)
                for _ in range(rotation%4):
                    change=(-change[1],change[0])
            elif dx:
                change=(1 if dx>0 else -1,0)
            else:
                change=(0,1 if dy>0 else -1)
            escape=(right+1 if change[0]>0 else left-1 if change[0]<0 else pin[0],
                    bottom+1 if change[1]>0 else top-1 if change[1]<0 else pin[1])
            endpoints[net].append((pin,escape,False))

    def label_part(net,point):
        designation="G" if net=="0" else "N"
        project.parts.append(circuit.Part(f"{designation}NET{len(project.parts)+1}",designation,
                                         *point,"" if net=="0" else net))

    route_nets(project,endpoints,part_boxes,label_part,trace_guides(graph,placement))
    return project


class SourceView(QGraphicsView):
    def __init__(self,image,graph,parent=None):
        super().__init__(QGraphicsScene(parent),parent)
        self.scene().addPixmap(QPixmap.fromImage(image))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        colors=("#166f72","#6d459b","#314ca6","#7b5220","#256e45")
        palette={name:QColor(colors[i%len(colors)]) for i,name in enumerate(graph["nets"])}
        for component in graph["components"]:
            for pin in component["pins"]:
                if pin["at"] is None or pin["net"] is None:
                    continue
                x,y=pin["at"]
                mark=self.scene().addEllipse(x-3,y-3,6,6,QPen(palette[pin["net"]],2))
                mark.setToolTip(f"{component['ref']}.{pin['name']} · {pin['net']}")
        for issue in graph["issues"]:
            x,y=issue["at"]
            item=self.scene().addEllipse(x-4,y-4,8,8,QPen(QColor("#af5117"),2))
            item.setToolTip(issue["message"])

    def showEvent(self,event):
        super().showEvent(event)
        self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self,event):
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        if delta:=event.angleDelta().y():
            factor=1.2 if delta>0 else 1/1.2
            if .05 < self.transform().m11()*factor < 15:
                self.scale(factor,factor)
            event.accept()


class ConstructionWindow(QDialog):
    def __init__(self,image,graph,editor_factory,apply_project,parent=None):
        super().__init__(parent)
        self.graph=graph
        self.setWindowTitle("Construct circuit")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(1450,870)
        layout=QVBoxLayout(self)
        summary=QLabel(f"{len(graph['components'])} components · {len(graph['nets'])} proposed nets · "
                       f"{len(graph['issues'])} review items")
        layout.addWidget(summary)
        self.netlist_status=QLabel()
        self.netlist_status.setWordWrap(True)
        layout.addWidget(self.netlist_status)
        split=QSplitter(self)
        layout.addWidget(split,1)
        source=QWidget()
        source_layout=QVBoxLayout(source)
        source_layout.addWidget(QLabel("Handwritten source"))
        source_layout.addWidget(SourceView(image,graph,source),1)
        issues=QPlainTextEdit()
        issues.setReadOnly(True)
        issues.setAccessibleName("Connectivity review")
        issues.setMaximumHeight(150)
        lines=[f"{name}: {', '.join(pins)}" for name,pins in graph["nets"].items()]
        lines.extend(f"{item['message']} ({item['at'][0]:.0f}, {item['at'][1]:.0f})"
                     for item in graph["issues"])
        issues.setPlainText("\n".join(lines) or "No circuit connections were recovered.")
        source_layout.addWidget(issues)
        split.addWidget(source)
        self.apply_project=apply_project
        self.editor=editor_factory()
        self.editor.setParent(split,Qt.WindowType.Widget)
        split.addWidget(self.editor)
        self.editor.replace(build_project(graph))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                 QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.insert_schematic)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.editor.project.parts))
        layout.addWidget(buttons)
        split.setStretchFactor(0,1)
        split.setStretchFactor(1,2)
        split.setSizes([440,950])
        self.initial_fit=True
        self.check_netlist()

    def showEvent(self,event):
        super().showEvent(event)
        if self.initial_fit:
            self.initial_fit=False
            QTimer.singleShot(0,self.editor.fit_view)


    def check_netlist(self):
        try:
            circuit.netlist(self.editor.project)
        except (ValueError, KeyError) as error:
            self.netlist_status.setText(f"Netlist blocked: {error}")
        else:
            self.netlist_status.setText(
                "Netlist generated. Verify component values, placeholder models, and any inferred connections."
            )

    def insert_schematic(self):
        if self.editor.process is not None:
            self.netlist_status.setText("Wait for the current simulation to finish.")
            return
        snapshot=circuit.Project.load(self.editor.project.dump())
        if snapshot.parts and self.apply_project(snapshot):
            self.accept()

    def reject(self):
        if self.editor.process is None:
            super().reject()

    def closeEvent(self,event):
        if self.editor.process is None:
            event.accept()
        else:
            event.ignore()
