"""Persistent interactive simulation over a main-canvas schematic snapshot."""

from collections import deque

from .digital import Simulator, bits, time_ps
from .digital_schematic import compile_design
from .hdl_live import Capabilities, LiveVerilog

NATIVE_CAPABILITIES = Capabilities("native-digital", True, True, "any queued event timestamp",
                                   "settled net states and event history")


class DigitalSession:
    def __init__(self, project, *, duration="100ns"):
        self.design, self.pin_nets = compile_design(project,duration=duration)
        self.input_refs = {part.ref for part in project.parts if part.kind=="DL" and
                           part.value in ("INPUT","CLOCK","STIMULUS")}
        self.snapshot = project.dump()
        self.limit = time_ps(duration)
        self._scheduled = deque()
        if self.design.hdl_blocks:
            initial = self.design.loads(self.design.dumps())
            by_time = {}
            for at,name,value in initial.stimulus:
                if at==0:
                    initial.inputs[name] = value
                elif at<=self.limit:
                    by_time.setdefault(at,{})[name] = value
            self._scheduled.extend(sorted(by_time.items()))
            self.simulator = LiveVerilog(initial)
        else:
            self.simulator = Simulator(self.design)

    @property
    def capabilities(self):
        if isinstance(self.simulator,LiveVerilog):
            return self.simulator.capabilities
        return NATIVE_CAPABILITIES

    @property
    def time(self):
        return self.simulator.time

    @property
    def values(self):
        return dict(self.simulator.values)

    def set_input(self, reference, value, *, radix=2):
        return self.set_inputs({reference:value},radix=radix)

    def set_inputs(self, updates, *, radix=2):
        drives = {}
        for reference,value in updates.items():
            nets = self.pin_nets.get(reference,())
            if len(nets)!=1 or nets[0] not in self.design.inputs or reference not in self.input_refs:
                raise ValueError("Select a controllable input block.")
            net = nets[0]
            drives[net] = bits(value,self.design.nets[net],radix)
        if isinstance(self.simulator,LiveVerilog):
            target = self.time + 1
            if target>self.limit:
                raise ValueError("The live session reached its configured duration.")
            return self._hdl_advance(target,drives)
        for net,value in drives.items():
            self.simulator.set(net,value)
        return self.simulator.run(self.time)

    def step_event(self):
        if isinstance(self.simulator,LiveVerilog):
            if self._scheduled:
                return self._hdl_advance(self._scheduled[0][0])
            return self.values
        self.simulator.step()
        return self.values

    def advance(self, step):
        target = min(self.limit,self.time+time_ps(step))
        if isinstance(self.simulator,LiveVerilog):
            return self._hdl_advance(target)
        return self.simulator.run(target)

    def _hdl_advance(self, target, overrides=None):
        pending = dict(overrides or {})
        while self._scheduled and self._scheduled[0][0]<=target:
            at,drives = self._scheduled[0]
            self.simulator.transact(at,{**drives,**pending} if at==target else drives)
            self._scheduled.popleft()
        if target>self.time:
            self.simulator.transact(target,pending)
        return self.values

    def trace_since(self, cursor=0):
        """Return new live HDL transitions, including internal IC signals, in femtoseconds."""
        if not self.capabilities.live_trace:
            raise ValueError("Internal HDL traces require the live Icarus backend.")
        return self.simulator.trace_since(cursor)

    def close(self):
        if isinstance(self.simulator,LiveVerilog):
            self.simulator.close()

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()
