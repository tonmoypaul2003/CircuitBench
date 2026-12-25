"""Inspect the active sheet's electrical topology without editing the schematic."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout
from circuitbench.electrical import capture
from circuitbench.motifs import recognize
from .subcircuit_designer import SourcePreview
from .diagrams import terminal_labels
from circuitbench.model import connectivity


class MotifInspector(QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.setWindowTitle("Motifs and nets")
        self.resize(1040,620)
        project = editor.project
        snapshot = capture(project)
        self.preview = SourcePreview(project,connectivity(project))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Stage or net", "Connections"])
        self.tree.setColumnWidth(0,175)
        self.tree.setMinimumWidth(410)
        self.tree.currentItemChanged.connect(self.highlight)
        self.search = QLineEdit(placeholderText="Filter by net, part or stage…")
        self.search.textChanged.connect(self.filter)
        self.summary = QLabel("Select a stage, terminal or net to trace it on the sheet.")
        self.summary.setWordWrap(True)
        controls = QVBoxLayout()
        controls.addWidget(self.search)
        controls.addWidget(self.tree)
        controls.addWidget(self.summary)
        body = QHBoxLayout(self)
        body.addLayout(controls)
        body.addWidget(self.preview,1)
        self.indices = {p.ref:i for i,p in enumerate(project.parts)}
        stages = QTreeWidgetItem(self.tree,["Analog motifs","Topology matches"])
        for motif in recognize(snapshot):
            row = QTreeWidgetItem(stages,[motif.title,", ".join(motif.devices)])
            row.setData(0,Qt.ItemDataRole.UserRole,(motif.devices,None))
            for role, net in motif.connections:
                entry = QTreeWidgetItem(row,[role,net])
                entry.setData(0,Qt.ItemDataRole.UserRole,(motif.devices,net))
        if not stages.childCount():
            stages.setText(1,"No recognized stages")
        nets = QTreeWidgetItem(self.tree,["Electrical nets",str(len(snapshot.nets))])
        children = {}
        for net in sorted(snapshot.nets):
            row = QTreeWidgetItem(nets,[net,""])
            children[net] = row
            row.setData(0,Qt.ItemDataRole.UserRole,((),net))
        for device in snapshot.devices:
            part = project.parts[self.indices[device.ref]]
            labels = terminal_labels(project,part)
            for index, net in enumerate(device.terminals):
                label = labels[index][0] if index < len(labels) else ""
                row = children[net]
                entry = QTreeWidgetItem(row,[device.ref,f"Pin {index+1}  {label}"])
                entry.setData(0,Qt.ItemDataRole.UserRole,((device.ref,),net))
                row.setText(1,", ".join(row.child(i).text(0) for i in range(row.childCount())))
        stages.setExpanded(True)
        nets.setExpanded(True)
        if stages.childCount():
            self.tree.setCurrentItem(stages.child(0))

    def highlight(self, item, previous):
        refs,net = (item.data(0,Qt.ItemDataRole.UserRole) if item else None) or ((),None)
        self.preview.editor.selected_parts = {self.indices[ref] for ref in refs}
        self.preview.highlight(net)
        if item:
            self.summary.setText(f"{item.text(0)}  ·  {item.text(1)}")

    def filter(self, text):
        query = text.casefold()
        def match(item):
            own = query in (item.text(0)+" "+item.text(1)).casefold()
            children = [match(item.child(i)) for i in range(item.childCount())]
            item.setHidden(not own and not any(children))
            if query and any(children):
                item.setExpanded(True)
            return own or any(children)
        for i in range(self.tree.topLevelItemCount()):
            match(self.tree.topLevelItem(i))
