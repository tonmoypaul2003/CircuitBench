"""Geometry helpers for editable ink."""
from math import ceil, dist

from PyQt6.QtCore import QPointF


def erase_segments(points, area, step):
    """Clip a polyline to the outside of an eraser path."""
    def inside(point):
        return area.contains(QPointF(*point))

    def mix(a,b,fraction):
        return [a[i]+(b[i]-a[i])*fraction for i in range(2)]

    pieces=[]
    run=[] if inside(points[0]) else [points[0]]
    previous=points[0]
    was_inside=inside(previous)
    changed=was_inside
    for a,b in zip(points,points[1:]):
        count=max(1,ceil(dist(a,b)/step))
        for i in range(1,count+1):
            current=mix(a,b,i/count)
            hit=inside(current)
            if hit!=was_inside:
                left,right=previous,current
                for _ in range(8):
                    middle=mix(left,right,.5)
                    if inside(middle)==was_inside:
                        left=middle
                    else:
                        right=middle
                boundary=mix(left,right,.5)
                changed=True
                if hit:
                    run.append(boundary)
                    if len(run)>1:
                        pieces.append(run)
                    run=[]
                else:
                    run=[boundary]
            if not hit and i==count:
                run.append(b)
            previous,was_inside=current,hit
    if len(run)>1:
        pieces.append(run)
    return pieces if changed else None
