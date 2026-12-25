"""Conservative structural matches. These describe wiring, not operating regions."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class Motif:
    title: str
    devices: tuple[str, ...]
    connections: tuple[tuple[str, str], ...]


def recognize(snapshot):
    """Identify analog stages using terminal order and device family."""
    rails = {"0"}
    for device in snapshot.devices:
        if device.kind == "V" and "0" in device.terminals:
            rails.update(device.terminals)
    transistors = defaultdict(list)
    loads = defaultdict(list)
    for device in snapshot.devices:
        if device.kind == "R":
            for net in device.terminals:
                loads[net].append(device)
        if device.kind in ("Q", "M") and len(device.terminals) >= 3:
            family = snapshot.device_models.get(device.value.upper(), {}).get("type")
            if family:
                transistors[device.kind, family].append(device)
    matches = []
    for (kind, family), devices in transistors.items():
        for first, second in combinations(devices, 2):
            a, ga, sa = first.terminals[:3]
            b, gb, sb = second.terminals[:3]
            if a == b or sa != sb:
                continue
            if ga == gb and ga in (a,b):
                output = b if ga == a else a
                matches.append(Motif("Current mirror", (first.ref,second.ref),
                                     (("Reference",ga),("Output",output),("Common rail",sa))))
            elif ga != gb and sa not in rails and ga not in (a,b) and gb not in (a,b):
                resistors = []
                for net in (a,b):
                    for load in loads[net]:
                        if load in loads[a] and load in loads[b]:
                            continue
                        resistors.append(load.ref)
                matches.append(Motif("Differential pair", (first.ref,second.ref,*resistors),
                                     (("Input 1",ga),("Input 2",gb),("Output 1",a),
                                      ("Output 2",b),("Tail",sa))))
        for lower in devices:
            for upper in devices:
                if lower is upper:
                    continue
                a, ga, sa = lower.terminals[:3]
                b, gb, sb = upper.terminals[:3]
                if a == sb and ga != gb and len({a,b,sa})==3 and a not in rails:
                    matches.append(Motif("Cascode candidate", (lower.ref,upper.ref),
                                         (("Input",ga),("Bias",gb),("Intermediate",a),
                                          ("Output",b),("Return",sa))))
    return matches
