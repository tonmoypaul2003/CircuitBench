"""A persistent Icarus session for a connected digital schematic.

A generated Verilog controller owns the simulation clock. The pipe protocol
stages drives, applies them together at an integer picosecond, and samples one
femtosecond later after the event queues for the commanded time have drained.
No VPI plugin or separate native solver is needed for this whole-graph backend.
"""

from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from queue import Empty, Full, Queue
import os
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

from . import hdl
from .digital import bits, time_ps
from .vcd import VCDReader


@dataclass(frozen=True)
class Capabilities:
    backend: str
    live_input: bool
    scheduled_stimulus: bool
    event_step: str
    observation: str
    live_trace: bool = False
    trace_resolution_fs: int | None = None


CAPABILITIES = Capabilities("icarus-pipe", True, True, "stimulus timestamp",
                            "settled snapshots and digital VCD transitions through the current boundary",
                            live_trace=True,trace_resolution_fs=1)


def _wrapper(design, token):
    names = {name:f"cb_net{i}" for i,name in enumerate(design.nets)}
    lines = ["\x60timescale 1fs/1fs", "module cb_live;"]
    stage, apply, initial = [], [], []
    for index,(name,width) in enumerate(design.nets.items()):
        signal = names[name]
        lines.append(f"wire [{width-1}:0] {signal};")
        if name in design.inputs:
            literal = f"{width}'b{design.inputs[name]}"
            lines.extend((f"reg [{width-1}:0] {signal}_input;",
                          f"reg [{width-1}:0] {signal}_next = {literal};",
                          f"assign {signal} = {signal}_input;"))
            initial.append(f"{signal}_input = {literal};")
            stage.append(f"{index}: {signal}_next = cb_value[{width-1}:0];")
            apply.append(f"{signal}_input = {signal}_next;")
    for index,gate in enumerate(design.gates):
        # _emit_gate interprets its numeric delay in the containing module's time unit.
        lines.extend(hdl._emit_gate(replace(gate,delay=gate.delay*1000),names,design.nets,index))
    sources = hdl.emit_instances(design,names,lines)
    lines.extend(("integer cb_command, cb_index, cb_read;",
                  "reg [63:0] cb_delta;", "reg [255:0] cb_value;",
                  "task cb_snapshot; begin $dumpflush;",
                  f'$write("{token}");'))
    lines.extend(f'$write(" %b", {signal});' for signal in names.values())
    lines.extend(('$display(""); $fflush(); end endtask',
                  'initial begin $dumpfile("live.vcd"); $dumpvars(0, cb_live);',
                  *initial, "#1; cb_snapshot;",
                  "forever begin",
                  'cb_read = $fscanf(32\'h80000000, "%d %d %b", cb_command, cb_delta, cb_value);',
                  "if (cb_read != 3) $finish;",
                  "case (cb_command)",
                  "0: begin cb_index = cb_delta; case (cb_index)", *stage,
                  "default: $fatal(1,\"Unknown input\"); endcase end",
                  "1: begin",
                  "if (cb_delta == 0) $fatal(1,\"Time must advance\");",
                  "#(cb_delta * 64'd1000 - 1);", *apply, "#1; cb_snapshot; end",
                  "2: $finish;",
                  "default: $fatal(1,\"Unknown command\");",
                  "endcase end end endmodule",
                  "\x60timescale 1ps/1ps"))
    return "\n".join(lines)+"\n",sources


class LiveVerilog:
    """One compiled process with monotonic input transactions and settled snapshots."""

    capabilities = CAPABILITIES

    def __init__(self, design, *, iverilog=None, vvp=None, timeout=5):
        self.time = 0
        self.timeout = timeout
        self.values = {}
        self._widths = dict(design.nets)
        root_aliases = {f"cb_live.cb_net{i}": name for i,name in enumerate(design.nets)}
        instance_prefixes = tuple(f"cb_live.{block['instance']}." for block in design.hdl_blocks)

        def trace_name(path):
            if path in root_aliases:
                return root_aliases[path]
            if path.startswith(instance_prefixes):
                return path.removeprefix("cb_live.")
            return None

        self._trace = VCDReader(trace_name)
        self._inputs = {name:i for i,name in enumerate(design.nets) if name in design.inputs}
        self._token = "CB_" + uuid4().hex
        self._messages = Queue(maxsize=4)
        self._logs = deque(maxlen=40)
        self._workspace = TemporaryDirectory(prefix="cb-live-")
        self._trace_path = Path(self._workspace.name) / "live.vcd"
        self._process = None
        self._reader = None
        try:
            compiler,runtime = hdl.compiler_tools(iverilog,vvp)
            workspace = Path(self._workspace.name)
            prepared = hdl.materialize_design(design,workspace)
            code,sources = _wrapper(prepared,self._token)
            wrapper = workspace / "live.v"
            wrapper.write_text(code,encoding="ascii")
            include = [item for folder in dict.fromkeys(Path(path).parent for path in sources)
                       for item in ("-I",str(folder))]
            creation = getattr(subprocess,"CREATE_NO_WINDOW",0)
            compiled = subprocess.run(
                [compiler,*hdl.compiler_base_args(compiler,workspace),"-g2012","-s","cb_live","-o","live.vvp",*include,str(wrapper),*map(str,sources)],
                cwd=workspace,capture_output=True,text=True,errors="replace",
                timeout=timeout,creationflags=creation,env=hdl.compiler_environment(compiler))
            if compiled.returncode:
                raise ValueError((compiled.stdout+compiled.stderr).strip() or
                                 f"Icarus compiler exited with status {compiled.returncode}.")
            self._process = subprocess.Popen(
                [runtime,"live.vvp"],cwd=workspace,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",bufsize=1,
                creationflags=creation,env=hdl.compiler_environment(compiler))
            self._reader = Thread(target=self._read,name="CircuitBench HDL output",daemon=True)
            self._reader.start()
            self.values = self._snapshot()
            self._trace.read(self._trace_path)
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            self.close()
            raise ValueError(f"Could not start live Icarus simulation: {error}") from error

    @property
    def process_id(self):
        return self._process.pid if self._process else None

    @property
    def running(self):
        return self._process is not None and self._process.poll() is None

    def _read(self):
        for line in self._process.stdout:
            line = line.rstrip()
            if line.startswith(self._token+" "):
                self._offer(line[len(self._token):].split())
            else:
                self._logs.append(line)
        self._offer(None)

    def _offer(self, message):
        try:
            self._messages.put_nowait(message)
        except Full:
            pass

    def _snapshot(self):
        try:
            message = self._messages.get(timeout=self.timeout)
        except Empty as error:
            raise ValueError("Live Icarus timed out while settling the requested timestamp.") from error
        if message is None:
            log = "\n".join(self._logs)
            raise ValueError(f"Live Icarus ended before reporting state.\n{log}".strip())
        if len(message)!=len(self._widths):
            raise ValueError("Live Icarus returned an invalid state frame.")
        return {name:bits(value,width) for (name,width),value in zip(self._widths.items(),message)}

    def transact(self, at, drives=None):
        at = time_ps(at)
        if not self.time < at <= (1 << 52)//1000:
            raise ValueError("Live HDL transactions require a strictly increasing picosecond timestamp.")
        drives = drives or {}
        stages = []
        for name,value in drives.items():
            if name not in self._inputs:
                raise ValueError(f"{name} is not an input driver.")
            stages.append(f"0 {self._inputs[name]} {bits(value,self._widths[name])}\n")
        if not self.running:
            raise ValueError("The live Icarus process is closed.")
        commands = "".join(stages)+f"1 {at-self.time} 0\n"
        try:
            self._process.stdin.write(commands)
            self._process.stdin.flush()
            self.values = self._snapshot()
            self._trace.read(self._trace_path)
            self.time = at
        except (OSError,ValueError) as error:
            self.close()
            raise ValueError(f"Live Icarus transaction failed: {error}") from error
        return dict(self.values)

    def trace_since(self, cursor=0):
        """Return (next cursor, transitions) at integer femtosecond timestamps."""
        end = len(self._trace.transitions)
        if type(cursor) is not int or not 0<=cursor<=end:
            raise ValueError("Invalid live waveform cursor.")
        return end,tuple(self._trace.transitions[cursor:end])

    def close(self):
        process = self._process
        try:
            if process is None:
                return
            try:
                if process.poll() is None:
                    process.stdin.write("2 0 0\n")
                    process.stdin.flush()
                process.wait(timeout=.3)
            except (OSError,subprocess.TimeoutExpired):
                if process.poll() is None:
                    process.kill()
                process.wait()
            if self._reader is not None:
                self._reader.join(timeout=1)
            for stream in (process.stdin,process.stdout):
                try:
                    stream.close()
                except OSError:
                    # The child may already have closed its end of the pipe.
                    pass
        finally:
            self._workspace.cleanup()

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()
