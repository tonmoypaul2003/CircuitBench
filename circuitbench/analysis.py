"""Analysis planning and persistent run allocation."""
from dataclasses import dataclass
from datetime import datetime
from itertools import product
import re

from .model import Project, number, resolve_design


def allocate_run(parent,path,label):
    prefix = re.sub(r'[^\w.-]+','_',((path.stem+'_') if path else '')+label).strip('.')[:120]
    if len(str(parent))+len(prefix)>223:
        prefix = prefix[:max(8,223-len(str(parent)))]
    pattern = re.compile(re.escape(prefix)+r'_(\d+)_')
    n = max((int(m[1]) for p in parent.iterdir() if (m:=pattern.match(p.name))),default=0)+1
    while True:
        dest = parent/f"{prefix}_{n:04}_{datetime.now():%Y%m%d-%H%M%S}"
        try:
            dest.mkdir()
            return dest
        except FileExistsError:
            n+=1


ANALYSIS_NAMES = {"OP":"Operating point","DC":"DC Sweep","AC":"AC sweep","TRAN":"Transient",
                  "NOISE":"Noise","PZ":"Pole-zero","SENS":"DC Sensitivity","TF":"DC Transfer Function","FOURIER":"Fourier","DISTO":"Distortion"}
ANALYSIS_FIELDS = {
    "OP":(), "AC":("start_hz","stop_hz","points"), "TRAN":("step","start","stop"),
    "DC":("sweep_source","sweep_start","sweep_stop","sweep_step"),
    "NOISE":("sweep_source","output_node","start_hz","stop_hz","points"),
    "PZ":("input_node","output_node"), "SENS":("output_node",), "TF":("sweep_source","output_node"),
    "FOURIER":("output_node","fourier_hz","step","start","stop"),
    "DISTO":("start_hz","stop_hz","points"),
}


def targets(project):
    return [p.ref for p in project.parts if p.kind in "RCL"]+[f"${name}" for name in project.design_variables]+["@temperature"]


def set_target(project,target,value):
    numeric = number(value)
    if target.startswith("$") and target[1:] in project.design_variables:
        project.design_variables[target[1:]] = value
        resolve_design(project.design_variables,number)
    elif target=="@temperature" and numeric>-273.15:
        project.simulation_options["temperature"] = value
    else:
        part = next((p for p in project.parts if p.ref==target and p.kind in "RCL"),None)
        if part is None or numeric<=0:
            raise ValueError("Use a valid sweep target and value. Passive values must be positive.")
        part.value = value


def assignments(plan):
    first = [(plan["ref"],value) for value in plan["values"]]
    second = [(plan["second_ref"],value) for value in plan.get("second_values",[])]
    if second and plan["ref"]==plan["second_ref"]:
        raise ValueError("Choose different targets for the two sweep axes.")
    if len(first)*max(1,len(second))>64:
        raise ValueError("Choose at most 64 sweep combinations.")
    return [dict(pair) for pair in product(first,second)] if second else [dict([item]) for item in first]


@dataclass(frozen=True)
class AnalysisJob:
    project: Project
    label: str
    assignment: dict | None = None


def plan_jobs(project):
    plan = project.analysis_plan
    names = plan.get("enabled",[project.active])
    result = []
    for name in names:
        if name not in project.profiles:
            raise ValueError("Update Analysis setup: missing profile "+name)
        snapshot = Project.load(project.dump())
        snapshot.active = name
        result.append(AnalysisJob(snapshot, name))
    if plan.get("parametric"):
        profile = plan["profile"]
        if profile not in project.profiles:
            raise ValueError("Choose an existing parametric base profile.")
        for index,assignment in enumerate(assignments(plan),1):
            snapshot = Project.load(project.dump())
            snapshot.active = profile
            for target,value in assignment.items():
                set_target(snapshot,target,value)
            label = "_".join(f"{name}_{value}" for name,value in assignment.items())
            result.append(AnalysisJob(snapshot, f"Parametric_{label}_{index:02}", assignment))
    if not result:
        raise ValueError("Enable at least one analysis.")
    return result


def jobs(project):
    """Legacy analysis setup contract."""
    return [(job.project, job.label) for job in plan_jobs(project)]


class AnalysisBatch:
    """Sequence analysis jobs and stop on the first unsuccessful outcome."""

    def __init__(self, project):
        from collections import deque

        self._pending = deque(plan_jobs(project))

    @classmethod
    def single(cls, project):
        from collections import deque

        batch = cls.__new__(cls)
        batch._pending = deque([AnalysisJob(project, "Edited netlist")])
        return batch

    def __bool__(self):
        return bool(self._pending)

    def next_job(self):
        return self._pending.popleft()

    def finish(self, status):
        if status != "completed":
            self._pending.clear()


def run_plan(project, backend, *, timeout=60, cancel=None, notify=None):
    """Yield each job and result in plan order, stopping on failure or cancellation."""
    from .simulation import simulate_project

    batch = AnalysisBatch(project)
    while batch:
        job = batch.next_job()
        yield job, simulate_project(job.project, backend, timeout=timeout, cancel=cancel,
                                    notify=notify, assignment=job.assignment)
