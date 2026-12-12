"""Desktop analysis selection, batch preparation and diagram export."""
import math
import re
from pathlib import Path
from PyQt6.QtWidgets import (QDialog,QFormLayout,QCheckBox,QPushButton,QDialogButtonBox,
                             QComboBox,QLabel,QLineEdit,QInputDialog,QFileDialog,QMessageBox)
from PyQt6.QtGui import QPdfWriter,QPainter
from PyQt6.QtCore import Qt
from circuitbench.model import Project,Profile,number,resolve_design


from circuitbench.analysis import (ANALYSIS_NAMES, ANALYSIS_FIELDS, allocate_run, targets,
                                   set_target, assignments, jobs)


def setup(editor):
    project = editor.project
    draft = Project.load(project.dump())
    for mode,name in ANALYSIS_NAMES.items():
        if not any(p.mode==mode for p in draft.profiles.values()):
            draft.profiles.setdefault(name,Profile(mode))
    dialog = QDialog(editor)
    dialog.setWindowTitle("Analysis Setup")
    form = QFormLayout(dialog)
    checks = {}
    from circuitbench.digital import time_ps
    config = project.analysis_plan.get("digital",{})
    backend = QComboBox()
    for label,key in (("Auto detect","auto"),("Digital Logic","digital"),("Analog / XSPICE","analog")):
        backend.addItem(label,key)
    backend.setCurrentIndex(max(0,backend.findData(config.get("backend","auto"))))
    digital_mode = QComboBox()
    for label,key in (("Timing simulation","timing"),("Truth table","truth"),("Interactive","interactive"),("Testbench","testbench")):
        digital_mode.addItem(label,key)
    digital_mode.setCurrentIndex(max(0,digital_mode.findData(config.get("mode","timing"))))
    duration = QLineEdit(config.get("duration","100ns"))
    form.addRow("Simulation domain",backend)
    form.addRow("Digital mode",digital_mode)
    form.addRow("Digital duration",duration)
    saved_testbench = config.get("testbench",{})
    testbench_button = QPushButton("Edit testbench…")
    form.addRow("Testbench",testbench_button)

    def update_testbench_button():
        testbench_button.setEnabled(digital_mode.currentData()=="testbench" and backend.currentData()!="analog")

    def edit_testbench():
        nonlocal saved_testbench
        from .digital_testbench import configure as configure_testbench
        result = configure_testbench(dialog,draft,duration.text().strip(),saved_testbench)
        if result is not None:
            saved_testbench = result

    digital_mode.currentIndexChanged.connect(update_testbench_button)
    backend.currentIndexChanged.connect(update_testbench_button)
    testbench_button.clicked.connect(edit_testbench)
    update_testbench_button()
    def configure(name):
        profile = draft.profiles[name]
        detail = QDialog(dialog)
        detail.setWindowTitle(name)
        fields = QFormLayout(detail)
        keys = ANALYSIS_FIELDS[profile.mode]
        inputs = {}
        for key in keys:
            inputs[key] = QLineEdit(str(getattr(profile,key)))
            fields.addRow(key.replace("_"," ").capitalize(),inputs[key])
        if not keys:
            fields.addRow(QLabel("Calculate steady-state node voltages and currents."))
        buttons(detail,fields)
        if detail.exec():
            try:
                args = vars(profile).copy()
                args.update({k:int(v.text()) if k=="points" else v.text().strip() for k,v in inputs.items()})
                candidate = Profile(**args)
                candidate.directive()
                draft.profiles[name] = candidate
            except ValueError as error:
                QMessageBox.warning(dialog,name,str(error))
    for name in draft.profiles:
        check = QCheckBox()
        check.setChecked(name in project.analysis_plan.get("enabled",[project.active]))
        checks[name] = check
        edit = QPushButton(name+"…")
        edit.clicked.connect(lambda checked=False,n=name:configure(n))
        form.addRow(check,edit)
    sweep = QCheckBox("Parametric Sweep")
    plan = project.analysis_plan
    sweep.setChecked(plan.get("parametric",False))
    form.addRow(sweep)
    base = QComboBox()
    base.addItems(draft.profiles.keys())
    base.setCurrentText(plan.get("profile",project.active))
    part = QComboBox()
    part.addItems(targets(project))
    part.setCurrentText(plan.get("ref",""))
    second = QComboBox()
    second.addItems(["None",*targets(project)])
    second.setCurrentText(plan.get("second_ref","None"))
    second_values = QLineEdit(", ".join(plan.get("second_values",[])))
    values = QLineEdit(", ".join(plan.get("values",[])))
    values.setPlaceholderText("e.g. 1k, 2.2k, 4.7k")
    spacing = QComboBox()
    spacing.addItems(["Value list","Linear range","Logarithmic range"])
    spacing.setCurrentText(plan.get("spacing","Value list"))
    bounds = QLineEdit(plan.get("bounds",""))
    bounds.setPlaceholderText("e.g. 0.5u, 3u, 10")
    bounds.textEdited.connect(lambda text: spacing.setCurrentIndex(1) if text.strip() and not spacing.currentIndex() else None)
    values.textEdited.connect(lambda text: spacing.setCurrentIndex(0) if text.strip() else None)
    for label,w in (("Base analysis",base),("Primary target",part),("Spacing",spacing),
                    ("Second target",second),("Second target values",second_values),
                    ("Explicit values",values),("Range: start, end, point count",bounds)):
        form.addRow(label,w)
        w.setEnabled(sweep.isChecked())
        sweep.toggled.connect(w.setEnabled)
    buttons(dialog,form)
    while dialog.exec():
        v = [item.strip() for item in values.text().split(",") if item.strip()]
        if sweep.isChecked() and not spacing.currentIndex() and not v and bounds.text().strip():
            spacing.setCurrentIndex(1)
        if sweep.isChecked() and spacing.currentIndex():
            try:
                start,end,count = [t.strip() for t in bounds.text().split(",")]
                start,end,count = number(start),number(end),int(count)
                if start==end or not 2<=count<=64 or (spacing.currentIndex()==2 and min(start,end)<=0):
                    raise ValueError("Enter distinct endpoints and 2 to 64 points. Logarithmic endpoints must be positive.")
                if spacing.currentIndex()==2:
                    v = [format(math.exp(math.log(start)+(math.log(end)-math.log(start))*i/(count-1)),".12g") for i in range(count)]
                else:
                    v = [format(start+(end-start)*i/(count-1),".12g") for i in range(count)]
            except (ValueError,OverflowError) as error:
                QMessageBox.warning(dialog,"Parametric Sweep",str(error))
                continue
        draft.analysis_plan = dict(spacing=spacing.currentText(),bounds=bounds.text(),enabled=[n for n,c in checks.items() if c.isChecked()],parametric=sweep.isChecked(),
                                   profile=base.currentText(),ref=part.currentText(),values=v)
        try:
            if time_ps(duration.text())<=0:
                raise ValueError("Digital duration must be positive.")
            draft.analysis_plan["digital"] = dict(backend=backend.currentData(),mode=digital_mode.currentData(),
                                                  duration=duration.text().strip())
            if saved_testbench:
                draft.analysis_plan["digital"]["testbench"] = saved_testbench
            if digital_mode.currentData()=="testbench" and backend.currentData()!="analog":
                from circuitbench.digital_testbench import prepare_saved
                prepare_saved(draft, duration=duration.text().strip(), saved=saved_testbench)
            if sweep.isChecked() and not v:
                raise ValueError("Enter explicit sweep values or a range with start, end and point count.")
            if sweep.isChecked() and len(v)>64:
                raise ValueError("Choose up to 64 sweep values.")
            if sweep.isChecked() and second.currentText()!="None":
                secondary = [item.strip() for item in second_values.text().split(",") if item.strip()]
                if not secondary:
                    raise ValueError("Enter at least one value for the second target.")
                draft.analysis_plan.update(second_ref=second.currentText(),second_values=secondary)
            if backend.currentData()!="digital":
                jobs(draft)
        except (OSError,ValueError) as error:
            QMessageBox.warning(dialog,"Analysis Setup",str(error))
            continue
        editor.checkpoint()
        project.profiles,project.analysis_plan = draft.profiles,draft.analysis_plan
        enabled = project.analysis_plan["enabled"]
        if enabled and project.active not in enabled:
            project.active = enabled[0]
        elif not enabled and project.analysis_plan["parametric"]:
            project.active = project.analysis_plan["profile"]
        editor.refresh()
        break


def buttons(dialog,form):
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    form.addRow(box)


def annotation(editor):
    editor.set_mode("Text")
    editor.canvas.setFocus()


def export_canvas(editor):
    from .preferences import folder, pref

    formats = ["PNG image (*.png)", "PDF diagram (*.pdf)"]
    if pref("prefer_pdf_export", False, getattr(editor, "theme_settings", None)):
        formats.reverse()
    name,fmt = QFileDialog.getSaveFileName(editor, "Export schematic", folder("export_folder"), ";;".join(formats))
    if not name:
        return
    pdf = fmt.startswith("PDF")
    path = Path(name)
    if not path.suffix:
        path = path.with_suffix(".pdf" if pdf else ".png")
    canvas = editor.canvas
    cell,offset = canvas.cell,canvas.offset
    try:
        editor.fit_view()
        image = canvas.grab()
    finally:
        canvas.cell,canvas.offset = cell,offset
        canvas.update()
    if pdf:
        writer = QPdfWriter(str(path))
        painter = QPainter(writer)
        if painter.isActive():
            size = image.size().scaled(writer.width(),writer.height(),Qt.AspectRatioMode.KeepAspectRatio)
            painter.drawPixmap(0,0,size.width(),size.height(),image)
            painter.end()
        else:
            editor.error("Could not write PDF.")
    elif not image.save(str(path),"PNG"):
        editor.error("Could not write PNG.")
