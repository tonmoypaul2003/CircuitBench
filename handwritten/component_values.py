"""Extract local text and cautiously associate engineering values with symbols."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

import cv2
import numpy as np

VALUE = re.compile(r"(?P<number>\d+(?:[.,]\d+)?)(?P<prefix>meg|[pnumkMGT]?)"
                   r"(?P<unit>ohms?|Ω|Ω|[FVHA])?", re.IGNORECASE)
EXPECTED = {"R":{"ohm","ohms","ω","Ω"}, "C":{"f"}, "L":{"h"}, "V":{"v"}, "I":{"a"}}


def encoding(region):
    if not region.size:
        return b""
    zoom=min(4, max(1, 150 // max(1,region.shape[0])))
    enlarged=cv2.resize(region,None,fx=zoom,fy=zoom,interpolation=cv2.INTER_CUBIC)
    enlarged=cv2.copyMakeBorder(enlarged,12,12,12,12,cv2.BORDER_CONSTANT,value=255)
    ok,data=cv2.imencode(".png",enlarged)
    return data.tobytes() if ok else b""


def local_text(regions):
    encoded=[encoding(region) for region in regions]
    if not encoded:
        return []
    executable=shutil.which("tesseract")
    if not executable:
        candidate=Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Tesseract-OCR"/"tesseract.exe"
        if candidate.is_file():
            executable=str(candidate)
    flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
    if executable:
        texts=[]
        for data in encoded:
            try:
                output=subprocess.run([executable,"stdin","stdout","--psm","7"],input=data,
                                      capture_output=True,timeout=3,creationflags=flags)
                texts.append(output.stdout.decode("utf-8",errors="replace") if output.returncode==0 else "")
            except (OSError,subprocess.TimeoutExpired):
                texts.append("")
        return texts
    powershell=shutil.which("powershell.exe") if os.name=="nt" else None
    if powershell:
        try:
            with TemporaryDirectory(prefix="studio-ocr-") as directory:
                folder=Path(directory)
                paths=[]
                for index,data in enumerate(encoded):
                    path=folder/f"{index}.png"
                    path.write_bytes(data)
                    paths.append(str(path))
                manifest=folder/"inputs.json"
                manifest.write_text(json.dumps(paths),encoding="utf-8")
                script=Path(__file__).with_name("windows_ocr.ps1")
                output=subprocess.run([powershell,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",
                                       "-File",str(script),str(manifest)],capture_output=True,
                                      timeout=15,creationflags=flags)
                if output.returncode==0:
                    values=json.loads(output.stdout.decode("utf-8-sig"))
                    if isinstance(values,list) and len(values)==len(regions):
                        return values
        except (ValueError,OSError,subprocess.TimeoutExpired):
            pass
    return [""]*len(regions)


def text_candidates(regions):
    """Read alternate crops and retain which OCR readings agree."""
    from .handwriting_ocr import recognize

    def clean(text):
        return " ".join(text.split())[:160]

    variants=[]
    for region in regions:
        if not region.size:
            variants.extend((region,region,region))
            continue
        binary=cv2.threshold(region,0,255,cv2.THRESH_BINARY|cv2.THRESH_OTSU)[1]
        points=cv2.findNonZero(255-binary)
        if points is not None:
            x,y,w,h=cv2.boundingRect(points)
            binary=binary[y:y+h,x:x+w]
        variants.extend((region,binary,cv2.resize(binary,None,fx=1,fy=1.35)))
    neural=recognize(variants)
    system=local_text(regions)
    results=[]
    for index,text in enumerate(system):
        readings=[clean(value) for value in neural[3*index:3*index+3]]
        if text:
            readings.insert(0,clean(text))
        results.append([value for value in readings if value])
    return results


def ohm_prefix(region):
    """Find a separate handwritten omega glyph and return the preceding ink."""
    if not region.size:
        return None
    ink=cv2.threshold(region,0,255,cv2.THRESH_BINARY_INV|cv2.THRESH_OTSU)[1]
    occupied=np.flatnonzero(ink.any(axis=0))
    if len(occupied)<12:
        return None
    for i in reversed(np.flatnonzero(np.diff(occupied)>=max(5,round(region.shape[0]*.1)))):
        a,b=int(occupied[i]),int(occupied[i+1])
        if a<region.shape[1]*.24 or b>region.shape[1]*.78:
            continue
        suffix=ink[:,b:]
        points=cv2.findNonZero(suffix)
        if points is None:
            continue
        x,y,w,h=cv2.boundingRect(points)
        if h<12 or not .8<=w/h<=3:
            continue
        glyph=suffix[y:y+h,x:x+w]>0
        _,_,stats,_=cv2.connectedComponentsWithStats(glyph.astype(np.uint8))
        if len(stats)<2 or max(stats[1:,cv2.CC_STAT_AREA])<glyph.sum()*.82:
            continue
        middle=glyph[:,int(w*.4):max(int(w*.6),int(w*.4)+1)]
        if middle[:max(1,h//2)].any() and middle[-max(1,h//4):].mean()<.48:
            return region[:,:a+1]
    return None


def read_regions(regions):
    prefixes=[(index,value) for index,region in enumerate(regions)
              if (value:=ohm_prefix(region)) is not None]
    readings=text_candidates([*regions,*(value for _,value in prefixes)])
    results=[{"readings":items} for items in readings[:len(regions)]]
    for (index,_),options in zip(prefixes,readings[len(regions):]):
        votes=Counter("".join(value.split()) for value in options
                      if re.fullmatch(r"[1-9]\d{0,5}\s*[kKmM]?",value))
        if not votes:
            continue
        number,count=votes.most_common(1)[0]
        if count>=2 and len(votes)==1:
            results[index]["ohm_reading"]=f"{number} Ω"
    for result in results:
        alternatives=result["readings"]
        result["text"]=(result.get("ohm_reading")
                        or (Counter(alternatives).most_common(1)[0][0] if alternatives else ""))
    return results


def parse_value(text,kind):
    if kind not in EXPECTED:
        return None
    cleaned="".join(text.strip().split()).replace("μ","u").replace("µ","u")
    if len(cleaned)>1 and cleaned[0] in "Il|":
        cleaned="1"+cleaned[1:]
    match=VALUE.fullmatch(cleaned)
    if not match:
        return None
    number,prefix,unit=match.groups()
    if unit and unit.casefold() not in EXPECTED[kind]:
        return None
    if not unit and (kind!="R" or prefix.lower() not in {"k","m","meg"}):
        return None
    number=number.replace(",",".")
    if float(number)<=0 and kind not in ("V","I"):
        return None
    suffix="meg" if prefix=="M" else prefix.lower()
    return ("DC " if kind in ("V","I") else "")+number+suffix


def values_for_text(text,kind):
    readings=text.get("readings")
    if readings is None:
        value=parse_value(text["text"],kind)
        return (value,0) if value is not None else (None,0)
    options={value for reading in readings
             if (value:=parse_value(reading.rstrip(" ."),kind)) is not None}
    if kind=="R" and text.get("ohm_reading"):
        inferred=parse_value(text["ohm_reading"],kind)
        explicit={value for reading in readings
                  if re.search(r"(?:ohms?|[ΩΩ])\s*[.]?$",reading,re.IGNORECASE)
                  and (value:=parse_value(reading.rstrip(" ."),kind)) is not None}
        if inferred and (not explicit or explicit=={inferred}):
            return inferred,0
    if len(options)==1:
        value=next(iter(options))
        reliable=sum(parse_value(r.rstrip(" ."),kind)==value for r in readings)>=2
        return value,0 if reliable else .15
    if kind=="R" and not options:
        # These OCR substitutions are meaningful only for a nearby resistor.
        votes=Counter()
        for reading in readings:
            normalized="".join(reading.lower().rstrip(" .").split())
            match=re.fullmatch(r"([1-9]\d{0,5})(k|m)?(?:s|g)",normalized)
            if match:
                number,suffix=match.groups()
                votes[number+(suffix or "")]+=1
        if len(votes)==1 and next(iter(votes.values()))>=2:
            return next(iter(votes)),.28
    return None,0


def assignment(costs):
    """Return one minimum-cost column per row using the rectangular Hungarian method."""
    rows,columns=len(costs),len(costs[0])
    u,v=[0.0]*(rows+1),[0.0]*(columns+1)
    owner,previous=[0]*(columns+1),[0]*(columns+1)
    for row in range(1,rows+1):
        owner[0]=row
        lowest=[float("inf")]*(columns+1)
        seen=[False]*(columns+1)
        col=0
        while True:
            seen[col]=True
            active=owner[col]
            step,next_col=float("inf"),0
            for j in range(1,columns+1):
                if seen[j]:
                    continue
                estimate=costs[active-1][j-1]-u[active]-v[j]
                if estimate<lowest[j]:
                    lowest[j],previous[j]=estimate,col
                if lowest[j]<step:
                    step,next_col=lowest[j],j
            for j in range(columns+1):
                if seen[j]:
                    u[owner[j]]+=step
                    v[j]-=step
                else:
                    lowest[j]-=step
            col=next_col
            if owner[col]==0:
                break
        while col:
            predecessor=previous[col]
            owner[col]=owner[predecessor]
            col=predecessor
    return {owner[col]-1:col-1 for col in range(1,columns+1) if owner[col]}


def assign_values(components,texts):
    symbols=[component for component in components
             if component["kind"] in EXPECTED and component["class"]!="voltage-ac"]
    if not symbols or not texts:
        return
    suggestions=[]
    costs=[]
    for text in texts:
        x,y=text.get("center",text["at"])
        left,top,right,bottom=text.get("bbox",[x,y,x,y])
        row=[]
        for component in symbols:
            value,uncertainty=values_for_text(text,component["kind"])
            l,t,r,b=component["bbox"]
            # Work in the source page coordinate system. Edge clearance makes a
            # wide handwritten label comparable to a compact symbol box.
            gap_x,gap_y=max(l-right,left-r,0),max(t-bottom,top-b,0)
            scale=max(16,min(110,max(r-l,b-t)))
            edge=np.hypot(gap_x,gap_y)/scale
            center=np.hypot(x-(l+r)/2,y-(t+b)/2)/scale
            score=edge+.28*center+uncertainty
            row.append((score,value) if value is not None and edge<=1.6 and score<2.0
                       else (10.0,None))
        suggestions.append(row)
        costs.append([score for score,_ in row]+[2.0]*len(texts))
    assignment_result=assignment(costs)
    for i,j in assignment_result.items():
        if j>=len(symbols):
            continue
        score,value=suggestions[i][j]
        if value is None:
            continue
        # A close alternative is fine when its label was matched elsewhere,
        # but two free, equally plausible symbols need manual review.
        used={column for row,column in assignment_result.items() if row!=i}
        if any(k!=j and k not in used and candidate is not None and abs(other-score)<.08
               for k,(other,candidate) in enumerate(suggestions[i])):
            continue
        component=symbols[j]
        component.update(value=value,value_text=texts[i]["text"],
                         value_source_bbox=texts[i].get("bbox"))


def annotate_text(image, predictions):
    """Attach local OCR transcriptions to detector text regions."""
    from .vision import pixels

    source=cv2.cvtColor(pixels(image),cv2.COLOR_RGB2GRAY)
    height,width=source.shape
    records=[r for r in predictions if r["label"].casefold()=="text"]
    crops=[]
    for record in records:
        (a,b),(c,d)=record["rings"][0]
        x1,y1=max(0,round(a)),max(0,round(b))
        x2,y2=min(width,round(c)),min(height,round(d))
        crops.append(source[y1:y2,x1:x2])
    for record,reading in zip(records,read_regions(crops)):
        record["ocr"]=reading
