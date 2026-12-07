"""Verify the packaged editor and its embedded simulator."""
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import traceback

from PyQt6.QtCore import QEventLoop, QTimer

from circuitbench.model import Profile, Project, example, netlist


def run_profile(window, application, folder, profile):
    window.project.active = profile
    window.path = folder / "demo.cwb"
    window.wave.plot = None
    window.run()
    deadline = time.monotonic() + 20
    while window.process is not None and time.monotonic() < deadline:
        loop = QEventLoop()
        QTimer.singleShot(25, loop.quit)
        loop.exec()
    application.processEvents()
    if window.process is not None:
        window.cancel()
        raise RuntimeError("Packaged solver timed out")
    if window.wave.plot is None:
        raise RuntimeError(window.log.toPlainText())
    return window.wave.plot


def verify_handwritten(window, application):
    from handwritten.schematic_bridge import ConstructionWindow
    from handwritten.vision import MODEL, detect_run

    window.open_handwritten()
    sketch = window.handwriting_window
    sketch.load((320,240),sketch.source,[
        {"kind":"ink","width":3,"rings":[[[65,50],[250,50],[250,170],[65,170],[65,50]]]},
        {"kind":"component","label":"resistor","rings":[[[130,38],[170,62]]]},
        {"kind":"component","label":"capacitor-unpolarized","rings":[[[238,90],[262,130]]]},
        {"kind":"component","label":"voltage-dc","rings":[[[48,90],[82,130]]]},
    ],None)
    if MODEL.is_file():
        detect_run(sketch.canvas_image(),.25)
    sketch.construct_circuit()
    deadline=time.monotonic()+20
    while sketch.construction_job is not None and time.monotonic()<deadline:
        loop=QEventLoop()
        QTimer.singleShot(25,loop.quit)
        loop.exec()
    review=next((w for w in sketch.findChildren(ConstructionWindow) if w.isVisible()),None)
    if review is None or len(review.graph["nets"])!=3:
        raise RuntimeError("Handwritten schematic reconstruction failed")
    headings={a.text().replace("&","") for a in review.editor.menuBar().actions() if a.isVisible()}
    if headings!={"Edit","Draw","View"} or review.editor.run_action.isEnabled():
        raise RuntimeError("The construction preview exposes non-editing actions")
    if not window.run_action.isEnabled():
        raise RuntimeError("The main editor's simulator was disabled")
    resistor=next(part for part in review.editor.project.parts if part.kind=="R")
    resistor.value="4.7k"
    review.insert_schematic()
    application.processEvents()
    if "4.7k" not in netlist(window.project):
        raise RuntimeError("The reviewed schematic was not inserted in the main window")
    window.project=Project()
    window.saved=window.project.dump()
    return MODEL.is_file()


def verify(application, window, report):
    result = {"frozen": bool(getattr(sys, "frozen", False)), "platform": application.platformName()}
    try:
        if not window.solver or Path(window.solver).name != "ngspice_con.exe":
            raise RuntimeError("The bundled ngspice was not selected")
        payload = Path(__file__).resolve().parent.parent / "runtime"
        if not Path(window.solver).resolve().is_relative_to(payload):
            raise RuntimeError("The solver was resolved outside the application payload")
        if application.windowIcon().isNull() or window.canvas.grab().isNull():
            raise RuntimeError("The application icon or drawing canvas failed to load")
        result["local_model_checked"]=verify_handwritten(window,application)
        result["handwritten_insert"]=True
        window.import_starter_pack()
        count, issues = window.import_library_files([payload / "models" / "qucs-diodes.lib"])
        if issues or count == 0 or "IRFP240" not in window.project.device_models or "OP07" not in window.project.subcircuits:
            raise RuntimeError("Bundled model-library import failed")
        result["qucs_models_imported"] = count
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            window.project = example()
            operating = run_profile(window, application, folder, "Operating point")
            midpoint = operating.rows[0][operating.names.index("v(out)")].real
            if not math.isclose(midpoint, 5., abs_tol=1e-6):
                raise RuntimeError(f"Incorrect DC divider midpoint: {midpoint}")
            ac = run_profile(window, application, folder, "AC sweep")
            ac_column = ac.names.index("v(out)")
            if len(ac.rows) < 2 or not math.isclose(abs(ac.rows[0][ac_column]), .5, abs_tol=1e-6):
                raise RuntimeError("Incorrect AC divider sweep")
            plot = window.plot_pages.currentWidget()
            plot.export(folder / "plot.png")
            plot.export(folder / "plot.pdf")
            if not (folder / "plot.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError("PNG export failed")
            if not (folder / "plot.pdf").read_bytes().startswith(b"%PDF-"):
                raise RuntimeError("PDF export failed")
            result.update(midpoint_volts=midpoint, ac_samples=len(ac.rows), png_export=True, pdf_export=True)
            window.project.design_variables = {"LOAD": "3k"}
            window.project.parts[2].value = "{LOAD}"
            operating = run_profile(window, application, folder, "Operating point")
            if not math.isclose(operating.rows[0][operating.names.index("v(out)")].real, 7.5):
                raise RuntimeError("Design variable did not change the divider")
            window.project.profiles["Noise"] = Profile("NOISE")
            noise = run_profile(window, application, folder, "Noise")
            if len(noise.rows) != 201 or noise.rows[0][noise.names.index("onoise_spectrum")].real <= 0:
                raise RuntimeError("Bundled noise analysis failed")
            metadata = json.loads((window.run_dir / "dataset.json").read_text(encoding="utf8"))
            if metadata["mode"] != "NOISE":
                raise RuntimeError("Missing typed noise result metadata")
            result.update(design_variable_volts=7.5, noise_samples=len(noise.rows))
        workspace = getattr(window,"workspace",None)
        if workspace is not None:
            first = workspace.tabs.currentWidget()
            code = workspace.new_code()
            if workspace.tabs.currentWidget() is not code or workspace.tabs.count()!=2:
                raise RuntimeError("Packaged workspace could not open a code tab")
            if not workspace.close_tab(workspace.tabs.indexOf(code)):
                raise RuntimeError("Packaged workspace could not close the code tab")
            if workspace.tabs.currentWidget() is not first:
                raise RuntimeError("Packaged workspace did not restore the schematic tab")
            result["workspace_tabs"] = True
        if (payload / "iverilog" / "bin" / "iverilog.exe").is_file():
            from circuitbench.hdl import compiler_tools, run
            compiler,_ = compiler_tools()
            if not Path(compiler).samefile(payload / "iverilog" / "bin" / "iverilog.exe"):
                raise RuntimeError("Packaged Icarus discovery used a different compiler")
            with tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / "probe.v"
                source.write_text('module probe; initial begin $display("bundled Icarus"); $finish; end endmodule',
                                  encoding="ascii")
                check = run([source],"probe")
                if check.returncode or "bundled Icarus" not in check.run_log:
                    raise RuntimeError(check.compile_log+check.run_log)
            result["bundled_icarus"] = True
        result["status"] = "passed"
    except Exception:
        result.update(status="failed", traceback=traceback.format_exc())
    report.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    return 0 if result["status"] == "passed" else 1
