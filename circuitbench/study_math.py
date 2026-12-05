import math
import random
from .model import number


def fourier_data(path):
    summary = "Fourier harmonics are unavailable for this run."
    rows = []
    active = False
    if path.is_file():
        for line in path.read_text(encoding="utf8",errors="replace").splitlines():
            if "Fourier analysis for" in line:
                active = True
                summary = line.strip().rstrip(":")
            if not active:
                continue
            if "THD:" in line:
                summary += " · " + line.split("THD:",1)[1].split(",",1)[0].strip() + " THD"
            cells = line.split()
            if len(cells)==6 and cells[0].isdigit():
                rows.append(cells)
            elif rows:
                break
    return summary,rows


def trial_values(settings,mode):
    count = settings.get("count",21)
    seed = settings.get("seed",0)
    low,high = (number(str(settings[key])) for key in ("min","max"))
    if type(count) is not int or not 2<=count<=64 or not low<high:
        raise ValueError("Choose 2–64 trials and increasing bounds.")
    if mode=="Monte Carlo":
        rng = random.Random(seed)
        distribution = settings.get("distribution","uniform")
        if distribution=="normal":
            return [rng.gauss((low+high)/2,(high-low)/6) for _ in range(count)]
        if distribution!="uniform":
            raise ValueError("Choose uniform or normal distribution.")
        return [rng.uniform(low,high) for _ in range(count)]
    return [low+(high-low)*i/(count-1) for i in range(count)]


def trial_result(plot,signal):
    index = next((i for i,name in enumerate(plot.names) if name.casefold()==signal.casefold()),None)
    if index is None or not plot.rows:
        raise ValueError(f"Result vector {signal} is absent.")
    value = plot.rows[-1][index]
    scalar = abs(value) if value.imag else value.real
    if not math.isfinite(scalar):
        raise ValueError("The trial returned a nonfinite result.")
    return scalar
