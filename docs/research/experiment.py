"""Run from the repository root with NGSPICE configured."""
import csv
import math
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1]))
import circuitbench as cb
from circuitbench.model import example, Part
from circuitbench.state_diagram import observed_transitions

p = example()
print("Divider", cb.simulate(p).voltage("out"))
p.parts[2] = Part("C2", "C", 5, 0, "1u", 1)
for mode in ("AC", "TRAN"):
    if mode == "TRAN":
        p.parts[0].value = "PULSE 0 1 100u 1n 1n 10m 20m"
    run = cb.simulate(p, analysis=mode)
    axis = run.frequency if mode == "AC" else run.time
    rows = []
    for x, y in zip(axis, run.voltage("out"), strict=True):
        x = x.real
        if mode == "AC":
            expected = 1 / (1 + 2j * math.pi * x * .001)
        else:
            expected = 1 - math.exp(-max(0, x - .0001) / .001)
        rows.append((x, y.real, y.imag, abs(y), abs(expected), abs(y - expected)))
    with (here / (mode + ".csv")).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["axis", "real", "imag", "amplitude", "reference", "error"])
        w.writerows(rows)
    print(mode, len(rows), max(rows,key=lambda r:r[-1]),rows[-1])
    assert max(r[-1] for r in rows) < (1e-9 if mode=="AC" else .001)

d = cb.digital.Design()
d.input("a")
d.input("b")
d.gate("XOR", ["a", "b"], "sum")
d.gate("AND", ["a", "b"], "carry")
for i, (_, out) in enumerate(d.truth_table(["sum", "carry"])):
    assert int(out["carry"] + out["sum"], 2) == i.bit_count()

trace = {"d": [(5000,0),(20000,1),(50000,0),(60000,1)],
         "clk": [(i*5000,i%2) for i in range(15)]}
for chosen in (["d"], ["d","clk"]):
    states, edges, first = observed_transitions(trace, chosen)
    print(chosen, states, sum(edges.values()))
# Compare every j-th sample with a log-frequency half-power interpolant.
from circuitbench.connectivity import wire_contacts, on_wire
import statistics, time
with (here/'AC.csv').open() as f:
    samples = [(float(r['axis']),float(r['amplitude'])) for r in csv.DictReader(f)]
for j in [20,10,5,2,1]:
    grid = samples[::j]
    for (x,a),(y,b) in zip(grid,grid[1:]):
        if a >= 2**-.5 > b:
            estimate = x*(y/x)**((a-2**-.5)/(a-b))
            print(len(grid),estimate,100*(estimate*2*math.pi*.001-1))

with (here/'contacts.csv').open('w',newline='') as f:
    w=csv.writer(f)
    w.writerow(['rows','repeat','indexed_ms','scan_ms'])
    for n in [32,64,128,256,512]:
        points = [(x,y) for y in range(n) for x in range(4)]
        wires = [((0,y),(3,y)) for y in range(n)]
        def index():
            return list(wire_contacts(wires,points))
        def scan():
            return [(wire,tuple(p for p in points if on_wire(p,wire))) for wire in wires]
        assert index()==scan()
        pairs=[]
        for k in range(9):
            t={}
            for fn in ([index,scan] if k%2 else [scan,index]):
                start=time.perf_counter_ns()
                fn()
                t[fn]=(time.perf_counter_ns()-start)/1e6
            w.writerow([n,k,t[index],t[scan]])
            pairs.append((t[index],t[scan]))
        print(n,*[statistics.median(v) for v in zip(*pairs)])
