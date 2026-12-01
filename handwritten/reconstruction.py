"""Recover wire nets from Studio geometry and symbol detections."""
from collections import Counter

import cv2
import numpy as np

from .component_values import assign_values, read_regions
from .vision import pixels
from .source_orientation import source_rotation

# Pin order matches CircuitBench's native symbols.
SYMBOLS = {
    "resistor": ("R", ("1", "2")), "capacitor-unpolarized": ("C", ("1", "2")),
    "capacitor-polarized": ("C", ("+", "-")), "inductor": ("L", ("1", "2")),
    "voltage-dc": ("V", ("+", "-")), "voltage-ac": ("V", ("+", "-")),
    "voltage-battery": ("V", ("+", "-")), "current": ("I", ("+", "-")),
    "diode": ("D", ("A", "K")), "diode-light_emitting": ("D", ("A", "K")),
    "diode-zener": ("D", ("A", "K")), "gnd": ("G", ("0",)),
    "ground": ("G", ("0",)), "transistor-bjt": ("Q", ("C", "B", "E")),
    "and": ("Y", ("A", "B", "Y")), "or": ("Y", ("A", "B", "Y")),
    "nand": ("Y", ("A", "B", "Y")), "nor": ("Y", ("A", "B", "Y")),
    "xor": ("Y", ("A", "B", "Y")), "not": ("Z", ("A", "Y")),
    "integrated_circuit-ne555": ("X", ("GND","TRIG","OUT","RST","VCC","DIS","THR","CV")),
}
HELPERS = {"text", "junction", "crossover", "terminal"}
SIDES = ("left", "right", "top", "bottom")


def boxes(records):
    for record in records:
        if record["kind"] != "component" or record.get("review") in ("rejected", "superseded"):
            continue
        (a, b), (c, d) = record["rings"][0]
        if a != c and b != d:
            yield record["label"].casefold().strip(), (min(a,c), min(b,d), max(a,c), max(b,d)), record


def layout(kind):
    if kind == "G":
        return [("top", .5)]
    if kind in ("Q", "Y"):
        return [("right", .22), ("left", .5), ("right", .78)] if kind == "Q" else [
            ("left", .25), ("left", .75), ("right", .5)]
    if kind == "X":
        return [(side, (i+.5)/4) for side in ("left","right") for i in range(4)]
    return [("left", .5), ("right", .5)]


def rotate(side, fraction, steps):
    # Clockwise quarter-turn in top-left image coordinates.
    for _ in range(steps):
        side, fraction = {"left": ("top", 1-fraction), "right": ("bottom", 1-fraction),
                          "top": ("right", fraction), "bottom": ("left", fraction)}[side]
    return side, fraction


def probe(labels, rect, side, fraction, tolerance, *, span=None):
    l,t,r,b = rect
    x = l + (r-l)*fraction
    y = t + (b-t)*fraction
    if side == "left":
        x, dx, dy = l-1, -1, 0
    elif side == "right":
        x, dx, dy = r, 1, 0
    elif side == "top":
        y, dx, dy = t-1, 0, -1
    else:
        y, dx, dy = b, 0, 1
    x,y = round(x),round(y)
    best = {}
    span = tolerance if span is None else span
    height,width = labels.shape
    for distance in range(tolerance+1):
        for shift in range(-span,span+1):
            col,row=x+dx*distance+dy*shift,y+dy*distance+dx*shift
            if 0<=col<width and 0<=row<height and (label:=int(labels[row,col])):
                score = abs(shift)*tolerance/max(1,span)*1.5+distance
                if label not in best or score<best[label][0]:
                    best[label]=(score,[col,row])
    if not best:
        return 0,None,tolerance*2+1
    ranked=sorted((score,label,point) for label,(score,point) in best.items())
    score,label,point=ranked[0]
    if len(ranked)>1 and ranked[1][0]-score<1.5:
        return 0,None,tolerance*2+1
    return label,point,score


def thin_wire_mask(mask):
    """Find four-way branches on a thinned mask before assigning connectivity."""
    ink = np.pad(mask > 0, 1)
    while True:
        changed = False
        for second in (False, True):
            n = (ink[:-2,1:-1], ink[:-2,2:], ink[1:-1,2:], ink[2:,2:],
                 ink[2:,1:-1], ink[2:,:-2], ink[1:-1,:-2], ink[:-2,:-2])
            degree = sum(part.astype(np.uint8) for part in n)
            turns = sum((~a & b).astype(np.uint8) for a,b in zip(n, n[1:]+n[:1]))
            a,b,c,d = n[0],n[2],n[4],n[6]
            protected = ((a & b & d) | (a & c & d)) if second else ((a & b & c) | (b & c & d))
            body = ink[1:-1,1:-1]
            remove = body & (degree >= 2) & (degree <= 6) & (turns == 1) & ~protected
            if remove.any():
                body[remove] = False
                changed = True
        if not changed:
            break
    return body.copy(), degree, turns


def unmarked_crossings(skeleton, turns, marks):
    branches = (skeleton & (turns >= 4)).astype(np.uint8)
    _,_,_,centers = cv2.connectedComponentsWithStats(branches)
    return [(round(x),round(y)) for x,y in centers[1:]
            if not any(l-5<=x<=r+5 and t-5<=y<=b+5 for l,t,r,b in marks)]


def repair_gaps(skeleton, labels, blocked, junctions, join, root, limit, extent):
    """Restore short breaks supported by facing traces or an annotated corner."""
    degree=cv2.filter2D(skeleton.astype(np.uint8),-1,np.ones((3,3),np.uint8))
    lengths=np.bincount(labels[skeleton])
    sizes=np.zeros(int(labels.max())+1,dtype=int)
    sizes[:len(lengths)]=lengths
    endpoints=np.argwhere(skeleton & (degree==2) & (labels!=0) & (sizes[labels]>=max(6,limit)))
    l,t,r,b=extent
    endpoints=[(y,x) for y,x in endpoints if l<=x<=r and t<=y<=b]
    height,width=labels.shape
    index={}
    for y,x in endpoints:
        index.setdefault((int(x)//limit,int(y)//limit),[]).append((int(x),int(y)))

    def tangent(x,y):
        previous=None
        origin=(x,y)
        for _ in range(5):
            neighbors=[(a,b) for a in range(max(0,x-1),min(width,x+2))
                       for b in range(max(0,y-1),min(height,y+2))
                       if (a,b)!=(x,y) and (a,b)!=previous and skeleton[b,a]]
            if len(neighbors)!=1:
                break
            previous,(x,y)=(x,y),neighbors[0]
        dx,dy=origin[0]-x,origin[1]-y
        norm=np.hypot(dx,dy)
        return (dx/norm,dy/norm) if norm else (0,0)

    choices={}
    for points in index.values():
        for x,y in points:
            start=(x,y)
            heading=tangent(x,y)
            for gx in range(x//limit-1,x//limit+2):
                for gy in range(y//limit-1,y//limit+2):
                    for a,b in index.get((gx,gy),()):
                        if (a,b)<=start or labels[b,a]==labels[y,x]:
                            continue
                        dx,dy=a-x,b-y
                        length=np.hypot(dx,dy)
                        if not 1<length<=limit:
                            continue
                        in_mark=any(l-2<=x<=r+2 and t-2<=y<=d+2 and
                                    l-2<=a<=r+2 and t-2<=b<=d+2 for l,t,r,d in junctions)
                        back=tangent(a,b)
                        facing=(heading[0]*dx+heading[1]*dy>=length*.77 and
                                back[0]*dx+back[1]*dy<=-length*.77)
                        if not (in_mark or facing):
                            continue
                        steps=round(length)+1
                        cx=np.rint(np.linspace(x,a,steps)).astype(int)
                        cy=np.rint(np.linspace(y,b,steps)).astype(int)
                        if blocked[cy,cx].any():
                            continue
                        ids=set(labels[cy,cx])-{0,labels[y,x],labels[b,a]}
                        if ids:
                            continue
                        for left,right in ((start,(a,b)),((a,b),start)):
                            choices.setdefault(left,[]).append((length,right))

    repaired=[]
    for start, matches in choices.items():
        length,end=min(matches)
        if start>=end or min(choices[end])[1]!=start:
            continue
        if sum(candidate<=length+1 for candidate,_ in matches)>1:
            continue
        if sum(candidate<=length+1 for candidate,_ in choices[end])>1:
            continue
        x,y=start
        a,b=end
        first,second=int(labels[y,x]),int(labels[b,a])
        if root(first)!=root(second):
            join(first,second)
            repaired.append([list(start),list(end)])
    return repaired


def recover_payload(drawing, annotations, rasterize, text_image=None):
    """Reconstruct from the drawing and annotation JSON contracts."""
    if list(drawing["size"]) != list(annotations["size"]):
        raise ValueError("Drawing and annotation page sizes do not match.")
    records = list(drawing["records"])
    for annotation in annotations["annotations"]:
        x1,y1,x2,y2=annotation["bbox_xyxy"]
        records.append({
            "kind":"component","label":annotation["class_name"],
            "rings":[[[x1,y1],[x2,y2]]],"score":annotation.get("confidence",0),
            "review":annotation.get("review","pending"),
            **{key:annotation[key] for key in ("ocr","text_override") if key in annotation},
        })
    return recover(rasterize(drawing),records,text_image)


def recover(image, records, text_image=None):
    gray=cv2.cvtColor(pixels(image),cv2.COLOR_RGB2GRAY)
    mask=cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV|cv2.THRESH_OTSU)[1]
    height,width=gray.shape
    original_mask=mask.copy()
    blocked=np.zeros_like(mask,dtype=bool)
    detections=[]
    for name, box, record in boxes(records):
        l,t,r,b=map(round,box)
        rect=max(0,l),max(0,t),min(width,r),min(height,b)
        if rect[0]+1<rect[2] and rect[1]+1<rect[3]:
            detections.append((name,rect,record))
    # Accepted/manual boxes take precedence. Competing detections of the same
    # object otherwise create duplicate pins and erase valid leads.
    chosen=[]
    for name,rect,record in sorted(detections,key=lambda item:(
        item[2].get("review","accepted")=="pending",-item[2].get("score",0))):
        l,t,r,b=rect
        overlap=False
        if name not in HELPERS:
            for other,(a,c,e,f),_ in chosen:
                if other in HELPERS:
                    continue
                intersection=max(0,min(r,e)-max(l,a))*max(0,min(b,f)-max(t,c))
                if intersection/( (r-l)*(b-t)+(e-a)*(f-c)-intersection )>.55:
                    overlap=True
                    break
        if not overlap:
            chosen.append((name,rect,record))
    texts=[]
    issues=[]
    text_gray=cv2.cvtColor(pixels(text_image),cv2.COLOR_RGB2GRAY) if text_image is not None else gray
    missing=[(record,text_gray[t:b,l:r]) for name,(l,t,r,b),record in chosen
             if name=="text" and "ocr" not in record and not record.get("text_override")]
    computed={id(record):reading for (record,_),reading in zip(
        missing,read_regions([crop for _,crop in missing]))}
    for name,(l,t,r,b),record in chosen:
        if name!="text":
            continue
        entry={"at":[l,t],"center":[(l+r)/2,(t+b)/2],"bbox":[l,t,r,b]}
        if record.get("text_override"):
            texts.append({**entry,"text":record["text_override"]})
            continue
        reading=record.get("ocr",computed.get(id(record),{}))
        if reading.get("text"):
            texts.append({**entry,**reading})
            if not reading.get("ohm_reading"):
                readings=reading["readings"]
                if len(set(readings))>1 or len(readings)==1:
                    alternatives=" / ".join(dict.fromkeys(readings))
                    issues.append({"at":[l,t],"message":f"OCR needs review: {alternatives}"})
        else:
            issues.append({"at":[l,t],"message":"Unread text. Transcribe from the source."})
    for name,(l,t,r,b),_ in chosen:
        if name not in ("junction", "terminal"):
            mask[t:b,l:r]=0
            blocked[t:b,l:r]=True
    for record in records:
        if record["kind"]=="note":
            texts.append({"at":record["rings"][0][0],"text":record["label"]})
    marks = [rect for name,rect,_ in chosen if name in ("crossover","junction")]
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
    skeleton,_,turns=thin_wire_mask(mask)
    for x,y in unmarked_crossings(skeleton, turns, marks):
        radius=max(4,min(18,round(distance[y,x]*3)))
        cv2.circle(mask,(x,y),radius,0,-1)
        cv2.circle(blocked.view(np.uint8),(x,y),radius,1,-1)
        issues.append({"at":[x,y],"message":"Unmarked intersection isolated. Check before joining."})
    # Keep cut crossings out of gap repair.
    blocked |= (original_mask>0) & (mask==0)
    skeleton &= mask>0
    _, labels, stats, _=cv2.connectedComponentsWithStats(mask,connectivity=8)
    labels[stats[labels,cv2.CC_STAT_AREA]<3]=0
    parents={}
    def root(i):
        while i in parents:
            i=parents[i]
        return i
    def join(a,b):
        a,b=root(a),root(b)
        if a!=b:
            parents[max(a,b)]=min(a,b)
    tolerance=max(4,min(14,round(max(width,height)*.008)))
    for name,rect,_ in chosen:
        if name!="crossover":
            continue
        exits={side:probe(labels,rect,side,.5,tolerance)[0] for side in SIDES}
        if all(exits.values()) and not ({exits["left"],exits["right"]}&{exits["top"],exits["bottom"]}):
            join(exits["left"],exits["right"])
            join(exits["top"],exits["bottom"])
        else:
            issues.append({"at":list(rect[:2]),"message":"Wire crossing needs review."})
    junctions=[rect for name,rect,_ in chosen if name=="junction"]
    gap_limit=max(5,min(24,round(max(width,height)*.016)))
    symbol_boxes=[rect for name,rect,_ in chosen if name not in HELPERS]
    if symbol_boxes:
        left,top,right,bottom=zip(*symbol_boxes)
        extent=(min(left)-gap_limit,min(top)-gap_limit,max(right)+gap_limit,max(bottom)+gap_limit)
        repaired=repair_gaps(skeleton,labels,blocked,junctions,join,root,gap_limit,extent)
    else:
        repaired=[]
    for a,b in repaired:
        issues.append({"at":[(a[0]+b[0])/2,(a[1]+b[1])/2],
                       "message":"Joined a short break supported by the drawing. Verify the connection."})
    components=[]
    counts=Counter()
    for name,rect,_ in sorted(chosen,key=lambda row:(row[1][1],row[1][0])):
        if name in HELPERS:
            continue
        l,t,r,b=rect
        generic=name not in SYMBOLS
        oriented_source=False
        if generic:
            kind="X"
            names=[]
            matches=[]
            sides=[]
            for side in SIDES:
                seen=set()
                for fraction in (.12,.25,.38,.5,.62,.75,.88):
                    match=probe(labels,rect,side,fraction,max(3,tolerance//2))
                    if match[0] and match[0] not in seen:
                        seen.add(match[0])
                        matches.append(match)
                        sides.append(side.capitalize())
            if not matches:
                sides=["Left","Right"]
                matches=[(0,None,0)]*2
            matches,sides=matches[:16],sides[:16]
            names=[f"P{i}" for i in range(1,len(matches)+1)]
            rotation=0
            issues.append({"at":[l,t],"message":f"{name}: generic block. Verify every pin and replace its model."})
        else:
            kind,names=SYMBOLS[name]
            variants=[layout(kind)]
            if kind=="Q":
                variants.append([("top",.86),("left",.44),("bottom",.86)])
            options=[]
            for template in variants:
                for steps in range(4):
                    matches=[]
                    axial=kind in ("R","C","L","V","I","D","Z")
                    for side,fraction in template:
                        edge,position=rotate(side,fraction,steps)
                        if axial:
                            edge_length=(b-t) if edge in ("left","right") else (r-l)
                            # Detection boxes loosely enclose ink. An axial lead can
                            # enter almost anywhere on its side of the box.
                            span=max(tolerance,round(edge_length*.44))
                            distance=max(tolerance,round(min(r-l,b-t)*.18))
                            matches.append(probe(labels,rect,edge,position,distance,span=span))
                        else:
                            matches.append(probe(labels,rect,edge,position,tolerance))
                    matched=sum(bool(value[0]) for value in matches)
                    score=sum(value[2] for value in matches if value[0])
                    if axial and matched==2 and matches[0][0]==matches[1][0]:
                        score+=tolerance

                    duplicates=sum(count-1 for count in Counter(
                        str(value[1]) for value in matches if value[1]).values())
                    options.append((-matched,score+duplicates*(tolerance+1),steps,matches))
            _,_,rotation,matches=min(options,key=lambda value:value[:2])
            if kind in ("V","I"):
                inferred=source_rotation(original_mask,rect,name,rotation)
                if inferred is not None:
                    oriented_source=True
                    if inferred!=rotation:
                        rotation,matches=inferred,list(reversed(matches))
            sides=None
        counts[kind]+=1
        ref=f"{kind}{counts[kind]}"
        if kind in ("V","I","D","C","Q","X"):
            if kind in ("V","I","D","Q","X") or name=="capacitor-polarized":
                message = ("verify the source model/value." if oriented_source else
                           "verify pin order, orientation and model/value.")
                issues.append({"at":[l,t],"message":f"{ref}: {message}"})
        if kind in ("R","L") or (kind=="C" and name!="capacitor-polarized"):
            issues.append({"at":[l,t],"message":f"{ref}: verify the component value."})
        if kind=="Q":
            # A detector box can cover the start of a junction at an outer
            # corner of the transistor. Recover only ink in a small region
            # around the matched pin and keep other terminal leads separate.
            attached={m[0] for m in matches if m[0]}
            for pin,(label,point,_) in zip(names,matches):
                if not label or point is None:
                    continue
                x,y=point
                radius=max(5,min(17,round(min(r-l,b-t)*.32)))
                x0,y0=max(0,x-radius),max(0,y-radius)
                x1,y1=min(width,x+radius+1),min(height,y+radius+1)
                _, local=cv2.connectedComponents(original_mask[y0:y1,x0:x1],connectivity=8)
                selected=local[y-y0,x-x0]
                if not selected:
                    continue
                candidates,area=np.unique(labels[y0:y1,x0:x1][local==selected],return_counts=True)
                for candidate,count in zip(candidates,area):
                    candidate=int(candidate)
                    if candidate and candidate not in attached and count>=3 and root(label)!=root(candidate):
                        join(label,candidate)
                        issues.append({"at":point,"message":f"{ref}.{pin}: recovered wire branch partly covered by symbol box."})
        pins=[]
        for pin,(label,point,_) in zip(names,matches):
            if not label:
                issues.append({"at":[l,t],"message":f"{ref}.{pin} unresolved or open."})
            pins.append({"name":pin,"wire":root(label),"at":point})
        components.append({"ref":ref,"class":name,"kind":kind,"rotation":rotation,
                           "at":[(l+r)/2,(t+b)/2],"bbox":list(rect),"pins":pins,"sides":sides})
    for comp in components:
        for pin in comp["pins"]:
            pin["wire"]=root(pin["wire"])
    by_wire={}
    ground=set()
    for comp in components:
        for pin in comp["pins"]:
            if pin["wire"]:
                by_wire.setdefault(pin["wire"],[]).append(f"{comp['ref']}.{pin['name']}")
                if comp["kind"]=="G":
                    ground.add(pin["wire"])
    if not ground:
        sources=[c for c in components if c["kind"]=="V"]
        if len(sources)==1:
            negative=sources[0]["pins"][1]
            if negative["wire"] and len(by_wire[negative["wire"]])>=2:
                ground.add(negative["wire"])
                issues.append({"at":negative["at"],
                               "message":"SPICE reference chosen at the single voltage source negative pin."})
    nets={}
    wire_names={}
    for wire,pins in sorted(by_wire.items(),key=lambda item:sorted(item[1])):
        name="0" if wire in ground else f"N{1+sum(k!='0' for k in nets):03d}"
        nets.setdefault(name,[]).extend(pins)
        wire_names[wire]=name
    names_by_pin={pin:name for name,pins in nets.items() for pin in pins}
    for component in components:
        for pin in component["pins"]:
            pin["net"]=names_by_pin.get(f"{component['ref']}.{pin['name']}")
    trace_points={}
    for y,x in np.argwhere(skeleton & (labels>0)):
        name=wire_names.get(root(int(labels[y,x])))
        if name:
            trace_points.setdefault(name,[]).append([int(x),int(y)])
    traces={name:points[::max(1,(len(points)+399)//400)] for name,points in trace_points.items()}
    assign_values(components,texts)
    known={component["ref"] for component in components if "value" in component}
    issues=[issue for issue in issues if not (
        issue["message"].endswith(": verify the component value.")
        and issue["message"].split(":")[0] in known)]
    for component in components:
        component.pop("value_distance",None)
    return {"size":[width,height],"components":components,"nets":nets,"texts":texts,"issues":issues,"trace_points":traces,"repaired_gaps":repaired}
