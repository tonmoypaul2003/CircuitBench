"""Persistent native simulation over a main-canvas schematic snapshot."""

from .digital import Simulator, time_ps
from .digital_schematic import compile_design


class DigitalSession:
    def __init__(self, project, *, duration="100ns"):
        self.design, self.pin_nets = compile_design(project,duration=duration)
        if self.design.hdl_blocks:
            raise ValueError("Interactive HDL requires a persistent Verilog runtime. Use Timing simulation.")
        self.snapshot = project.dump()
        self.limit = time_ps(duration)
        self.simulator = Simulator(self.design)

    @property
    def time(self):
        return self.simulator.time

    @property
    def values(self):
        return dict(self.simulator.values)

    def set_input(self, reference, value, *, radix=2):
        if reference not in self.pin_nets or len(self.pin_nets[reference])!=1:
            raise ValueError("Select a controllable input block.")
        net, = self.pin_nets[reference]
        if net not in self.design.inputs:
            raise ValueError("Select a controllable input block.")
        self.simulator.set(net,value,radix=radix)
        return self.simulator.run(self.time)

    def step_event(self):
        self.simulator.step()
        return self.values

    def advance(self, step):
        return self.simulator.run(min(self.limit,self.time+time_ps(step)))
