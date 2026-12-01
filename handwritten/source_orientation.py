"""Infer source direction from marks inside the detected symbol."""
import numpy as np


def source_rotation(mask, rect, name, rotation):
    left, top, right, bottom = rect
    crop = mask[top:bottom, left:right]
    # Express the first candidate's positive terminal at the top. An opposite
    # orientation then swaps the two matching leads without changing the axis.
    upright = np.rot90(crop, rotation - 1)
    y, x = np.nonzero(upright)
    x = (2*x + 1)/upright.shape[1] - 1
    y = (2*y + 1)/upright.shape[0] - 1
    inner = x*x + y*y < .70**2
    x, y = x[inner], y[inner]
    if len(x) < 12:
        return None
    if name == "current":
        # The arrowhead places ink on both sides of the shaft toward its tip.
        # Ignore the shaft and tolerate an off-center or slightly slanted stem.
        center = np.median(x)
        side = abs(x-center) > .12
        top_wings, bottom_wings = side & (y < -.07), side & (y > .07)
        a, b = np.count_nonzero(top_wings), np.count_nonzero(bottom_wings)
        if max(a,b) < 6 or abs(a-b) < max(4, .25*max(a,b)):
            return None
        wings = top_wings if a>b else bottom_wings
        if not (np.any(x[wings]<center-.12) and np.any(x[wings]>center+.12)):
            return None
        # CircuitBench's arrow points from the first pin toward the second.
        return (rotation+2)%4 if a>b else rotation
    if name not in ("voltage-dc","voltage-battery"):
        return None

    def spans(half):
        if np.count_nonzero(half)<5:
            return 0,0
        return np.ptp(np.percentile(x[half],(5,95))), np.ptp(np.percentile(y[half],(5,95)))

    upper, lower = spans(y<-.04), spans(y>.04)
    if min(upper[0],lower[0]) < .12:
        return None
    if name == "voltage-battery":
        # The longer plate is positive.
        a,b=upper[0],lower[0]
        if abs(a-b)<max(.09,.22*max(a,b)):
            return None
    else:
        # A plus extends along the source axis. A minus is shallow there.
        a,b=upper[1],lower[1]
        if abs(a-b)<.12 or min(a,b)>.68*max(a,b):
            return None
    return rotation if a>b else (rotation+2)%4
