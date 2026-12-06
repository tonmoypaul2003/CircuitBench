"""Run from the repository root with CB-Engine installed and ngspice available."""
# @ __init__ | Sessions and execution
from pathlib import Path
from tempfile import TemporaryDirectory
import circuitbench as cb
from circuitbench import model as m

# Keep every output in a fresh workspace. The divider has a 10 V
# DC source, unit AC excitation, two equal resistors and an out label.
scratch = TemporaryDirectory()
root = Path(scratch.name)
p = m.example()
backend = cb.NgspiceBackend()
session = cb.EngineSession(backend=backend)
session.activate(p)
with cb.use_session(session):
    assert cb.default_session() is session
    assert session.require_project() is p
    op_result = cb.simulate(analysis="operating_point")
    assert abs(op_result.voltage("out")[0] - 5) < 1e-8
    ac_result = session.simulate(analysis="ac_sweep",
                                 start="10", end="10k")
    assert abs(ac_result.voltage("out")[0] - 0.5) < 1e-8
tr = cb.simulate(p, analysis="transient", session=session)
print("Transient samples", len(tr.time))

# @ circuit | Project files and validation
from circuitbench import circuit
file = root / "divider.cwb"
circuit.save(file, p)
detached = circuit.load(file)
other = cb.EngineSession()
opened = circuit.construct(file, session=other)
assert circuit.active(session=other) is opened
print(circuit.describe(opened))
check = circuit.validate(opened)
assert check.valid, check.errors
print(circuit.Validation(("Missing ground",)).valid)
# A moved draft is independent. Use an unconnected part here.
loose = cb.Project()
loose.add("R", (0, 0))
moved = circuit.move(1, 0, parts=[0], project=loose)
assert moved.parts[0].x == 1 and loose.parts[0].x == 0

# @ component | Reference and value edits
from circuitbench import component
print([item.ref for item in component.list(detached)])
assert component.get("r1", detached).value == "1k"
changed = component.edit("R1", detached, new_reference="R9",
                         value="2k")
assert changed.ref == "R9"
assert abs(session.simulate(detached).voltage("out")[0]
           - 10 / 3) < 1e-7

# @ net | Electrical names and points
from circuitbench import net
print(net.list(p))
points = net.get("OUT", p)
assert (5, -2) in points

# @ netlist | SPICE decks
from circuitbench import netlist
deck = netlist.generate(p)
netlist.export(root / "divider.cir", p)
assert ".op" in deck.lower()

# @ model | Components, profiles and hierarchy
# A Part stores schematic grid coordinates. Use pins for electrical
# positions. Offsets describe local device and box shapes.
r = cb.Part("R7", "R", 0, 0, "1k")
print(r.pins(), r.is_op07())
print(cb.Part("Q1", "Q", 0, 0, "NPN").device_offsets())
box = cb.Part("X1", "X", 0, 0, "CELL", port_names=["A","B"])
print(box.box_offsets(), m.symbol_geometry(["Left","Right"]))
print(m.number("4.7k"), m.normalized_label("OUT"))
print(m.source_tokens("SIN(0 2 1k)"), m.source_value("5"))
print(m.part_parameters(p, p.parts[0]))
print(m.valid_label_style({}))
m.validate_plot_layouts(p.plot_layouts)
print(m.schematic_bounds(p))
draft = cb.Project.load(p.dump())
draft.preserve_connected_legacy_pins()
m.center_generated_schematic(draft)
draft.save(root / "centered.cwb")
draft.add_profile("Test", "DC")
draft.remove_active_profile()
profile = cb.Profile("AC", points=20)
print(profile.frequency_range(), profile.directive())
print(cb.Profile.node("out"))
nodes = m.connectivity(p)
print(m.marker_node((5, -2), p, nodes))
assert m.on_wire((3, -2), p.wires[1])
m.translate_selection(moved, {0}, set(), set(), 1, 0)
print(m.diode_model("DX", "1e-14", "1"))
print(m.qucs_diode_model("DY", {"IS":"1e-14","N":"1"}))
print(m.behavioral_value("V=2*v(out)", {}, {"out"}, {}))
print(m.simulation_cards(p), m.scoped_name("cell", "R1"))
measurements = []
print(m.netlist(p, measurements))
lines, models, definitions, refs = m.compile_circuit(p, [])

# Expose both terminals of a resistor as reusable ports.
cell = cb.Project(parts=[r, cb.Part("N1","N",-2,0,"a"),
                         cb.Part("N2","N",2,0,"b")])
cell.subcircuit_design = dict(name="CELL", ports=[
    dict(name="A", net="a", side="Left"),
    dict(name="B", net="b", side="Right")])
m.validate_design(cell)
name, definition = m.reusable_subcircuit(cell)
print(m.emit_subcircuit(name, definition, 0))
print(m.port_groups(definition))
wrapper = cb.Project(subcircuits={name:definition})
print(m.shared_port_pins(wrapper, box))

# @ commands | Routing and history
from circuitbench import commands as cmd
work = cb.Project()
work.add("R", (0, 0))
work.add("R", (10, 2))
undo, redo = [work.dump()], []
cmd.edit_part(work, "R1", value="3k")
work = cmd.restore_snapshot(work, undo, redo)
cmd.transform_part(work, work.parts[0], 0, 0, 1)
aligned = cmd.arrange_parts(work, [0, 1], "align")
copy, reason = cmd.routed_move(aligned, {1}, set(), set(), 1, 0)
assert copy is not None, reason
segments = cmd.add_wire(copy, (20, 0), (24, 4))
assert len(segments) == 2
cmd.add_junction(copy, (24, 0))
cmd.remove_selection(copy, wires=[0], junctions=[(24, 0)])

# @ analysis | Sweep plans and queues
from circuitbench import analysis as a
plan = cb.Project.load(p.dump())
print(a.targets(plan))
a.set_target(plan, "@temperature", "27")
plan.analysis_plan = dict(enabled=[], parametric=True,
    profile=plan.active, ref="R1", values=["1k","2k"],
    second_ref="R2", second_values=["1k","3k"])
assert len(a.assignments(plan.analysis_plan)) == 4
print([job.label for job in a.plan_jobs(plan)])
print([label for snapshot, label in a.jobs(plan)])
single = a.AnalysisJob(p, "Nominal")
queue = a.AnalysisBatch(plan)
while queue:
    job = queue.next_job()
    queue.finish("completed" if circuit.validate(job.project).valid
                 else "failed")
sweep = list(a.run_plan(plan, backend))
for job, result in sweep:
    print(job.assignment, result.voltage("out")[0])
folder = a.allocate_run(root, file, "nominal")

# @ simulation | Backends, events and saved runs
from circuitbench import simulation as sim
from threading import Event
print(sim.discover_solver())
driver: sim.SimulationBackend = sim.NgspiceBackend()
prepared = sim.prepare(p)
assert isinstance(prepared, sim.PreparedRun)
prepared.write(folder)
assert driver.execute(folder, timeout=30) == 0
saved = sim.read_run(folder, prepared)
assert isinstance(saved, sim.SimulationResult)
print(saved.signal("v(out)"), saved.current("V1"))
print(ac_result.frequency[:2], tr.time[:2])
events = []
event = sim.execute_run(driver, folder, prepared=prepared,
                        notify=events.append, timeout=30)
assert isinstance(event, sim.RunEvent)
assert event.state == "completed", event.error
print([e.state for e in events])
stop = Event()
stop.set()
try:
    sim.simulate_project(p, driver, cancel=stop)
except sim.SimulationCancelled:
    print("Cancelled before launch")
except sim.SimulationError as error:
    raise RuntimeError("Check solver logs") from error

# @ results | Latest result and CSV
from circuitbench import results
last = results.latest(session=session)
assert last is not None
results.export(root / "trace.csv", ac_result)

# @ waveforms | Raw data, bias and measurements
from circuitbench import waveforms as w
raw = w.load_plot(folder / "result.raw")
print(raw.describe("Operating point", folder.name))
raw.export(root / "raw.csv")
print(w.ac_excitation_missing(p))
print(w.analysis_deck(deck))
bias_source, meta = w.bias_deck(p)
bias = sim.simulate_project(p, backend, deck=bias_source).plot
print(w.bias_readings(bias, meta))
selected = bias.marker_columns([("out", "v(out)", None)])
print(w.trim_bias_vectors(bias, meta, selected))
# Synthetic bandpass with two crossings bracketing the peak.
band = w.Plot("AC", ["frequency","v(out)"],
              ["frequency","voltage"],
              [[10,0.1],[100,1.0],[1000,0.1]])
print(w.bandwidth(band, 1, "", ""))
limits = w.measurement_result(5, ("4.9","5.1"))
print(w.measurement_text(limits))
spec = [("peak","Maximum","v(out)","","","0.9","1.1")]
assert w.named_measurements(band, spec)["peak"]["passed"]

# @ plot_math | Expressions and design variables
from circuitbench import plot_math as pm
xs, ys = [0,1,2], [0,2,0]
print(pm.sample_rms(ys), pm.linear_square_integral(1,0,2))
print(list(pm.level_crossings(xs,ys,1,0,2)))
print(pm.series_transform("derivative", xs, ys))
print(pm.evaluate("db(v(out))", band))
values = pm.resolve_design({"base":"1k","total":"base*2"},
                           m.number)
print(pm.design_lookup(values,"total"))
print(pm.design_scalar("total/2", values, m.number))
print(pm.evaluate_design("base+1", values.__getitem__, m.number))

# @ waveform_math | Interpolation, clipping and spectra
from circuitbench import waveform_math as wm
from math import sin, tau
assert wm.sample(xs, ys, 0.5) == 1
print(list(wm.visible_segments(xs,ys,(0,2),(0,1),False)))
measured = wm.measure_visible(xs,ys,(0,2),(-1,3),False,
                              ys,"time","voltage",0)
print(measured[0])
samples = [sin(tau*i/8) for i in range(32)]
print(wm.fft(samples)[4])
span, amps, peak = wm.hann_spectrum(list(enumerate(samples)),0,31)
print(peak/span, amps[peak])

# @ overlays | Comparing runs
from circuitbench import overlays
runs = [("full", ac_result.plot),
        ("short", session.simulate(p, analysis="AC",
                                   end="1k").plot)]
print(overlays.common_vectors(runs))
comparison = overlays.overlay_plot(runs,"Divider",["v(out)"])
print(comparison.names)

# @ power | Transient power
from circuitbench import power
tp = cb.Project.load(tr.revision)
watts = power.transient_rows(tp, 1, backend)
mean, peak = power.interval_power(watts, 0, 0.005)
assert abs(mean - 0.025) < 1e-8

# @ study_math | Yield, optimization and Fourier data
from circuitbench import study_math as study
settings = dict(target="R1", signal="v(out)", min="900",
                max="1100", count=3, seed=7, pass_min="4.5",
                pass_max="5.5", goal="5", distribution="uniform")
for mode in ("Monte Carlo", "Optimization"):
    print(study.trial_values(settings, mode))
    record = study.run_trials(p, mode, settings, backend)
    print(study.summarize_trials(record))
print(study.trial_result(raw,"v(out)"))
fourier = cb.Project.load(p.dump())
fourier.parts[0].value = "SIN(0 1 1k 0 0 0)"
fourier.add_profile("Harmonics", "FOURIER")
logdir = a.allocate_run(root, file, "fourier")
sim.simulate_project(fourier, backend, folder=logdir)
summary, harmonics = study.fourier_data(logdir / "stdout.log")
assert harmonics, summary
print(summary)

# @ spice_library | SPICE model files
from circuitbench import spice_library as sp
line = ".model DTEST D(IS=1e-14 N=1)"
key, model = sp.parse_model(line, m.number)
print(sp.model_statement(key, model, m.number))
sp.validate_subcircuit("CELL", ["A","B"], ["R1 A B 1k"], m.number)
lib = root / "example.lib"
lib.write_text(line + "\n.subckt CELL A B\nR1 A B 1k\n.ends CELL\n")
print(sp.library_source(lib, root.resolve(), set(), [100000]))
models, blocks, issues = sp.read_library(lib, m.number)
assert not issues, issues
print(sp.read_subcircuits(lib, m.number))

# @ qucs_library | Qucs diode import
from circuitbench import qucs_library as q
library = Path("runtime/models/qucs-diodes.lib")
entry = q.import_diodes(library, m.number)[0]
assert isinstance(entry, q.LibraryDiode)
print(entry.name, entry.description, entry.parameters)
print(draft.register_qucs_diode(entry))
scratch.cleanup()
