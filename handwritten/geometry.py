"""Validate handwritten page geometry."""


def validate(records):
    import math

    if not isinstance(records, list):
        raise ValueError("Project records must be a list.")
    for record in records:
        kind, rings = record["kind"], record["rings"]
        minimum = {"outline": 3, "ink": 2, "component": 2, "terminal": 1, "note": 1}.get(kind)
        if minimum is None or not isinstance(rings, list) or not rings:
            raise ValueError("Invalid vector record.")
        for ring in rings:
            if len(ring) < minimum or any(
                len(point) != 2 or any(type(value) not in (int, float) or not math.isfinite(value)
                                       or abs(value) > 100_000 for value in point)
                for point in ring
            ):
                raise ValueError("Invalid vector coordinates.")
        if kind in ("ink", "component") and len(rings) != 1:
            raise ValueError("Strokes and boxes must have one path.")
        if kind == "ink" and (type(record["width"]) not in (int, float) or not 0 < record["width"] <= 30):
            raise ValueError("Invalid pen width.")
        if kind in ("component", "terminal", "note") and (
                len(rings) != 1 or len(rings[0]) != minimum or not isinstance(record["label"], str)):
            raise ValueError("Invalid annotation.")
