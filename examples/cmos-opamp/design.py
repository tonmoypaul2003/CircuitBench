"""Generate the editable amplifier and verify both benches with CB-Engine."""
from pathlib import Path
import cmath
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from circuitbench import EngineSession, NgspiceBackend
from circuitbench.model import Part, Profile, Project, connectivity, netlist

ROOT = Path(__file__).resolve().parent


def circuit(inject=False, cc="35p"):
    p = Project()
    expected = {}

    def wire(*points):
        p.wires.extend((a,b) for a,b in zip(points,points[1:]) if a != b)

    def label(point, name):
        p.add("G" if name == "0" else "N", point)
        p.parts[-1].value = "" if name == "0" else name

    def part(ref, kind, xy, value, nets, rotation=0, pins=()):
        item = Part(ref,kind,*xy,value,rotation,port_names=list(pins))
        p.parts.append(item)
        expected[ref] = tuple(nets)
        return item.pins()

    def mos(ref, xy, kind, kp, nets, rotation=0):
        model = f"{kind}_{kp}U"
        p.device_models[model] = {"type":kind,"flags":[],"parameters":{
            "LEVEL":"1","VTO":"0.7" if kind=="NMOS" else "-0.7",
            "KP":f"{kp}u","LAMBDA":"0.025"}}
        return part(ref,"M",xy,model,nets,rotation,("D","G","S","B"))

    # Left input is inverting. M3 is diode-connected, setting M4's load current.
    d1,g1,s1,b1 = mos("M1",(0,0),"NMOS",100,("mirror","fb","tail","0"))
    d2,g2,s2,b2 = mos("M2",(12,0),"NMOS",100,("gain","inp","tail","0"))
    d3,g3,s3,b3 = mos("M3",(2,-10),"PMOS",100,("mirror","mirror","vdd","vdd"),2)
    d4,g4,s4,b4 = mos("M4",(14,-10),"PMOS",95,("gain","mirror","vdd","vdd"),2)
    wire(d1,d3)
    wire(d2,d4)
    wire(g3,(5,-10),(5,-8),d3)
    wire(g3,(8,-10),(8,-14),(17,-14),(17,-10),g4)
    p.junctions.extend([d3,(5,-10)])
    for pin in (s3,s4,b3,b4):
        label(pin,"vdd")
    for pin in (b1,b2):
        label(pin,"0")
    wire(s1,(1,5),(13,5),s2)
    d5,g5,s5,b5 = mos("M5",(7,10),"NMOS",200,("tail","nbias","0","0"))
    wire(d5,(8,5))
    p.junctions.append((8,5))
    label(g5,"nbias")
    label(s5,"0")
    label(b5,"0")
    label(g1,"fb")
    label(g2,"inp")
    label(d2,"gain")
    label(d1,"mirror")
    label(s1,"tail")

    # Common-source second stage and mirrored PMOS bias.
    d6,g6,s6,b6 = mos("M6",(29,0),"NMOS",60,("out","gain","0","0"))
    d7,g7,s7,b7 = mos("M7",(31,-10),"PMOS",400,("out","pbias","vdd","vdd"),2)
    wire(d6,d7)
    for pin,name in ((g6,"gain"),(s6,"0"),(b6,"0"),(g7,"pbias"),
                     (s7,"vdd"),(b7,"vdd"),(d7,"out")):
        label(pin,name)
    left,right = part("CC","C",(22,-10),cc,("gain","comp"))
    label(left,"gain")
    left,right2 = part("RZ","R",(24,-5),"12k",("comp","out"),1)
    wire(right,left)
    label(left,"comp")
    label(right2,"out")

    # Reference and bias mirrors. Independent current is a bench bias reference.
    d8,g8,s8,b8 = mos("M8",(-19,3),"NMOS",100,("nbias","nbias","0","0"))
    d9,g9,s9,b9 = mos("M9",(-9,3),"NMOS",100,("pbias","nbias","0","0"))
    d10,g10,s10,b10 = mos("M10",(-7,-10),"PMOS",200,("pbias","pbias","vdd","vdd"),2)
    v,i = part("IREF","I",(-18,-5),"DC 50u",("vdd","nbias"),1)
    wire(i,d8)
    wire(g8,(-23,3),(-23,1),d8)
    p.junctions.append(d8)
    wire(d9,d10)
    wire(g10,(-4,-10),(-4,-8),d10)
    p.junctions.append(d10)
    for pin,name in ((v,"vdd"),(d8,"nbias"),(g9,"nbias"),(d9,"pbias"),
                     (s8,"0"),(s9,"0"),(b8,"0"),(b9,"0"),(s10,"vdd"),(b10,"vdd")):
        label(pin,name)

    for ref,kind,xy,value,nets in (
        ("VDD","V",(-19,19),"DC 5",("vdd","0")),
        ("VIN","V",(-8,19),"DC 2.5 "+("AC 0" if inject else "AC 1 PULSE 2.5 2.6 2u 10n 10n 18u 50u"),("inp","0")),
        ("VFB","V",(5,19),"DC 0 "+("AC 1" if inject else ""),("fb","out")),
        ("RL","R",(25,19),"100k",("out","0")),
        ("CL","C",(34,19),"10p",("out","0")),
    ):
        a,b = part(ref,kind,xy,value.strip(),nets,1)
        label(a,nets[0])
        label(b,nets[1])

    p.annotations = [[-23,-16,"Bias reference and mirrors"],[-1,-16,"Differential pair and active load"],
                     [20,-16,"Miller compensation and output stage"],
                     [-24,14,"5 V follower bench"],[23,14,"100 kΩ ∥ 10 pF load"],
                     [1,24,"VFB preserves DC feedback. AC injection is active in this bench."
                      if inject else "VIN applies a 100 mV pulse. VFB is a short in normal operation."]]
    p.profiles["AC sweep"] = Profile("AC",start_hz="1",stop_hz="1g",points=200)
    p.profiles["Transient"] = Profile("TRAN",step="2n",stop="26u")
    p.active = "AC sweep" if inject else "Transient"
    nodes = connectivity(p)
    for item in p.parts:
        if item.ref in expected:
            actual = tuple(nodes[pin] for pin in item.pins())
            assert actual == expected[item.ref], (item.ref,actual,expected[item.ref])
    return p


def measure(follower, loop, backend):
    engine = EngineSession(backend=backend)
    op = engine.simulate(follower, analysis="OP")
    ac = engine.simulate(loop, analysis="AC sweep")
    ratios = [-out/fb for out,fb in zip(ac.voltage("out"),ac.voltage("fb"))]
    f = [x.real for x in ac.frequency]
    phases = []
    for value in ratios:
        phase = math.degrees(cmath.phase(value))
        if phases:
            phase += 360*round((phases[-1]-phase)/360)
        phases.append(phase)
    db = [20*math.log10(abs(x)) for x in ratios]
    crossings = []
    for i in range(1,len(db)):
        if (db[i-1] >= 0) == (db[i] >= 0):
            continue
        frac = db[i-1]/(db[i-1]-db[i])
        crossings.append((f[i-1]*(f[i]/f[i-1])**frac,180+phases[i-1]+frac*(phases[i]-phases[i-1])))
    assert len(crossings)==1, crossings
    frequency, margin = crossings[0]
    tran = engine.simulate(follower, analysis="Transient")
    time = [x.real for x in tran.time]
    out = [x.real for x in tran.voltage("out")]
    high = sum(v for t,v in zip(time,out) if 16e-6 <= t <= 19e-6)/sum(16e-6 <= t <= 19e-6 for t in time)
    low = out[0]
    rising = [(t,v) for t,v in zip(time,out) if 2e-6 <= t < 20e-6]
    overshoot = 100*(max(v for t,v in rising)-high)/(high-low)
    outside = [t for t,v in rising if abs(v-high)>.01*(high-low)]
    settling = (outside[-1]-2e-6)*1e6 if outside else 0
    print(f"DC {op.voltage('out')[0].real:.6f} V | loop gain {db[0]:.2f} dB | {frequency/1e6:.3f} MHz | PM {margin:.2f}°")
    print(f"Step {low:.6f} to {high:.6f} V | overshoot {overshoot:.2f}% | ~1% settling {settling:.3f} us")
    assert margin >= 60 and overshoot < 10 and settling < 3
    assert abs(low-2.5) < .01 and abs(high-2.6) < .01


if __name__ == "__main__":
    solver = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT.parents[1]/"runtime/ngspice/bin/ngspice_con.exe"
    follower, loop = circuit(), circuit(inject=True)
    for project in (follower,loop):
        netlist(project)
    measure(Project.load(follower.dump()),Project.load(loop.dump()),NgspiceBackend(str(solver)))
    (ROOT/"CMOS op-amp follower.cwb").write_bytes((follower.dump()+chr(10)).encode("utf8"))
    (ROOT/"CMOS op-amp loop gain.cwb").write_bytes((loop.dump()+chr(10)).encode("utf8"))
