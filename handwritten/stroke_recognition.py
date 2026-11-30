"""Recognize selected strokes from reviewed examples using only numeric geometry."""
import math


def signature(strokes):
    points = [p for stroke in strokes for p in stroke]
    left, top = map(min, zip(*points))
    right, bottom = map(max, zip(*points))
    scale = max(right - left, bottom - top, 1)
    samples = []
    for stroke in strokes:
        lengths = [0.0]
        for a, b in zip(stroke, stroke[1:]):
            lengths.append(lengths[-1] + math.dist(a, b))
        segment = 0
        for i in range(16):
            distance = lengths[-1] * i / 15
            while segment < len(lengths) - 2 and lengths[segment + 1] < distance:
                segment += 1
            a, b = stroke[segment:segment + 2]
            length = lengths[segment + 1] - lengths[segment]
            fraction = (distance - lengths[segment]) / length if length else 0
            x = a[0] + (b[0] - a[0]) * fraction
            y = a[1] + (b[1] - a[1]) * fraction
            samples.append(((x - left) / scale, (y - top) / scale))
    return samples


def shape_distance(a, b):
    def directed(source, target):
        return sum(min(math.dist(x, y) for y in target) for x in source) / len(source)
    return (directed(a, b) + directed(b, a)) / 2


def recognize(members, records):
    """Return the closest unambiguous reviewed class and normalized distance."""
    selected = {record["id"] for record in members}
    available = {r["id"]: r["rings"][0] for r in records if r["kind"] == "ink"}
    sample = signature([r["rings"][0] for r in members])
    scores = {}
    for record in records:
        ids = record.get("member_ids", [])
        if not ids or record.get("review") != "accepted" or selected.intersection(ids):
            continue
        if any(ident not in available for ident in ids):
            continue
        distance = shape_distance(sample, signature([available[ident] for ident in ids]))
        label = record["label"]
        scores[label] = min(scores.get(label, math.inf), distance)
    ranked = sorted((distance, label) for label, distance in scores.items())
    if not ranked or ranked[0][0] > 0.12:
        return None
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < 0.025:
        return None
    return ranked[0][1], ranked[0][0]
