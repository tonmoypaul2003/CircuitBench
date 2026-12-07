"""Edit an embedded definition with the normal schematic editor."""

from pathlib import Path

from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel,
                             QVBoxLayout)

from circuitbench.hierarchy import child_project, import_definition, new_definition, update_definition
from circuitbench.model import Project
from .subcircuit_designer import SubcircuitDesigner


def begin_placement(editor, name):
    editor.refresh()
    editor.set_mode("X")
    editor.placement_value = name
    editor.statusBar().showMessage(f"Click the canvas to place {name}")


def create(editor):
    editor.checkpoint()
    begin_placement(editor,new_definition(editor.project))


def import_cwb(editor):
    source,_ = QFileDialog.getOpenFileName(editor,"Import schematic as a subcircuit",
                                          filter="CircuitBench (*.cwb *.cbs)")
    if not source:
        return
    try:
        path = Path(source)
        child = Project.load(path.read_text(encoding="utf-8-sig"))
        if child.subcircuit_design is None:
            dialog = SubcircuitDesigner(editor,child,path,embedded=True)
            if not dialog.exec():
                return
        # Checkpoint only after the complete draft validates.
        draft = Project.load(editor.project.dump())
        name = import_definition(draft,child)
        editor.checkpoint()
        editor.project.subcircuits[name] = draft.subcircuits[name]
        begin_placement(editor,name)
    except (OSError,ValueError) as error:
        editor.error(str(error))


def open_child(editor, part):
    from .app import Editor

    parent = editor.project
    child = child_project(parent,part)
    dialog = QDialog(editor)
    breadcrumb = getattr(editor,"hierarchy_breadcrumb","Main") + f" / {part.ref}"
    dialog.setWindowTitle(f"{breadcrumb} · {part.value}")
    dialog.resize(1100,780)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(f"{breadcrumb}   ·   Changes apply to every instance of {part.value}."))
    sheet = Editor(editorial_only=True)
    sheet.hierarchy_breadcrumb = breadcrumb
    sheet.replace(child)
    layout.addWidget(sheet,1)
    sheet.fit_view()
    message = QLabel()
    message.setWordWrap(True)
    layout.addWidget(message)
    controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    ports = controls.addButton("Edit ports…",QDialogButtonBox.ButtonRole.ActionRole)
    export = controls.addButton("Export CWB…",QDialogButtonBox.ButtonRole.ActionRole)
    layout.addWidget(controls)

    def edit_ports():
        draft = Project.load(sheet.project.dump())
        if SubcircuitDesigner(dialog,draft,Path(part.value+".cwb"),embedded=True).exec():
            sheet.checkpoint()
            sheet.project.subcircuit_design = draft.subcircuit_design
            sheet.refresh()

    def export_child():
        file,_ = QFileDialog.getSaveFileName(dialog,"Export child schematic",part.value+".cwb",
                                             "CircuitBench (*.cwb)")
        if file:
            try:
                sheet.project.save(Path(file))
            except OSError as error:
                message.setText(str(error))

    def commit():
        try:
            draft = Project.load(parent.dump())
            update_definition(draft,part.value,sheet.project)
            editor.checkpoint()
            update_definition(parent,part.value,sheet.project)
        except (ValueError,KeyError) as error:
            message.setText(str(error))
            return
        editor.refresh()
        dialog.accept()

    ports.clicked.connect(edit_ports)
    export.clicked.connect(export_child)
    controls.accepted.connect(commit)
    controls.rejected.connect(dialog.reject)
    dialog.exec()
