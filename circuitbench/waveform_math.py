import cmath
import math
from bisect import bisect_right
from .plot_math import linear_square_integral, sample_rms


def sample(xs, ys, x):
    i = bisect_right(xs, x)-1
    if i < 0 or x > xs[-1]:
        return complex(math.nan)
    if xs[i] == x or i+1 == len(xs):
        return ys[i]
    return ys[i]+(ys[i+1]-ys[i])*(x-xs[i])/(xs[i+1]-xs[i])


def fft(values):
    if len(values)==1:
        return values
    even,odd = fft(values[::2]),fft(values[1::2])
    terms = [cmath.exp(-2j*math.pi*k/len(values))*v for k,v in enumerate(odd)]
    return [a+b for a,b in zip(even,terms)]+[a-b for a,b in zip(even,terms)]


def visible_segments(xs, ys, x_limits, y_limits, logarithmic):
    """Clip each plotted segment independently and retain its fractional sample index."""
    for index, (x1, x2, y1, y2) in enumerate(zip(xs, xs[1:], ys, ys[1:])):
        if not all(math.isfinite(v) for v in (x1, x2, y1, y2)) or x1 == x2:
            continue
        start, end = 0., 1.
        for before, after, (low, high) in ((x1, x2, x_limits), (y1, y2, y_limits)):
            if before == after:
                if not low <= before <= high:
                    break
                continue
            t0, t1 = sorted(((low-before)/(after-before), (high-before)/(after-before)))
            start, end = max(start, t0), min(end, t1)
        else:
            if start < end:
                points = []
                for fraction in (start, end):
                    x = x1+(x2-x1)*fraction
                    y = max(y_limits[0], min(y_limits[1], y1+(y2-y1)*fraction))
                    points.append((10**x if logarithmic else x, y, index+fraction))
                yield tuple(sorted(points))



def hann_spectrum(candidates, lo, hi):
    pairs = sorted((x,y) for x,y in candidates if lo<=x<=hi)
    if len(pairs)<8 or pairs[0][0]==pairs[-1][0]:
        raise ValueError("Select at least eight transient samples with distinct times.")
    xs,ys = map(list,zip(*pairs))
    span = xs[-1]-xs[0]
    n = 2**min(15,int(math.log2(len(xs))))
    uniform = [sample(xs,ys,xs[0]+i*span/n) for i in range(n)]
    mean = sum(uniform)/n
    bins = fft([(v-mean)*(.5-.5*math.cos(2*math.pi*i/n)) for i,v in enumerate(uniform)])
    amps = [4*abs(v)/n for v in bins[:n//2]]
    peak = max(range(1,len(amps)),key=amps.__getitem__)
    return span, amps, peak


def measure_visible(display_x, values, x_limits, y_limits, logarithmic,
                    raw_values, axis, unit, presentation):
    ymin, ymax = y_limits
    segments = list(visible_segments(display_x,values,x_limits,(ymin,ymax),logarithmic))
    if not segments:
        raise ValueError("No visible line segments in the selected interval.")
    points = [point for segment in segments for point in segment]
    minimum = min(points,key=lambda point:point[1])
    maximum = max(points,key=lambda point:point[1])
    start_point = min(points)
    end_point = max(points)
    span = sum(b[0]-a[0] for a,b in segments)
    energy = sum(linear_square_integral(b-a,u,v) for (a,u,_),(b,v,_) in segments)
    integral = sum((b-a)*(u+v)/2 for (a,u,_),(b,v,_) in segments)
    mean = integral/span
    rms = math.sqrt(energy/span)
    trace_rms = sample_rms(raw_values)
    metrics = {"Minimum":minimum[1],"Maximum":maximum[1],"Mean":mean,"RMS":trace_rms,
               "Peak-to-peak":maximum[1]-minimum[1],"Absolute peak":max(abs(minimum[1]),abs(maximum[1])),
               "Standard deviation":math.sqrt(max(0,rms*rms-mean*mean)),
               "Integral":integral,"Sample count":sum(x_limits[0]<=x<=x_limits[1] and ymin<=y<=ymax
                                                      for x,y in zip(display_x,values))}
    metrics.update({"Midrange":(minimum[1]+maximum[1])/2,
                    "AC RMS":metrics["Standard deviation"],"Squared integral":energy})
    absolute_area = sum((b-a)*(abs(u)+abs(v))/2 if u*v>=0
                        else (b-a)*(u*u+v*v)/(2*(abs(u)+abs(v)))
                        for (a,u,_),(b,v,_) in segments)
    slopes = [(v-u)/(b-a) for (a,u,_),(b,v,_) in segments if b>a]
    metrics.update({"Absolute integral":absolute_area,"Mean slope":sum(v-u for (_,u,_),(_,v,_) in segments)/span})
    if slopes:
        metrics["Maximum slope"] = max(slopes)
        metrics["Minimum slope"] = min(slopes)
    metrics["Mean absolute value"] = absolute_area/span
    if absolute_area:
        metrics["Form factor"] = rms/metrics["Mean absolute value"]
    if rms:
        metrics["Crest factor"] = metrics["Absolute peak"]/rms

    def crossings(level, rising):
        for (x,u,i),(other_x,v,j) in segments:
            if u<=level<v if rising else u>=level>v:
                ratio = (level-u)/(v-u)
                location = (10**(math.log10(x)+ratio*(math.log10(other_x)-math.log10(x)))
                            if logarithmic else x+ratio*(other_x-x))
                yield location,i+ratio*(j-i)
    timing = {}
    if axis=="time":
        metrics["Rising zero crossings"] = sum(1 for _ in crossings(0,True))
        metrics["Falling zero crossings"] = sum(1 for _ in crossings(0,False))
        swing = maximum[1]-minimum[1]
        low = next(crossings(minimum[1]+.1*swing,True),None)
        high = next((point for point in crossings(minimum[1]+.9*swing,True)
                     if low is not None and point[0]>=low[0]),None)
        if high is not None:
            timing["10-90% rise (s)"] = [(low[1],"10%"),(high[1],"90%")]
            metrics["10-90% rise (s)"] = high[0]-low[0]
        high_fall = next(crossings(minimum[1]+.9*swing,False),None)
        low_fall = next((point for point in crossings(minimum[1]+.1*swing,False)
                         if high_fall is not None and point[0]>=high_fall[0]),None)
        if low_fall is not None:
            timing["90-10% fall (s)"] = [(high_fall[1],"90% falling"),(low_fall[1],"10% falling")]
            metrics["90-10% fall (s)"] = low_fall[0]-high_fall[0]
        edges = iter(crossings(metrics["Midrange"],True))
        first,second = next(edges,None),next(edges,None)
        if first and second and second[0]>first[0]:
            period = second[0]-first[0]
            falling = next((point for point in crossings(metrics["Midrange"],False)
                            if first[0]<point[0]<second[0]),None)
            markers = [(first[1],"Cycle start"),(second[1],"Next cycle")]
            for key,value in (("Period (s)",period),("Frequency (Hz)",1/period)):
                timing[key] = markers
                metrics[key] = value
            if falling:
                timing["Duty cycle (%)"] = [markers[0],(falling[1],"Falling edge"),markers[1]]
                metrics["Duty cycle (%)"] = 100*(falling[0]-first[0])/period
    elif axis=="frequency" and unit!="expression" and presentation!=1:
        peak = maximum[1]
        threshold = peak-20*math.log10(math.sqrt(2)) if presentation==2 else peak/math.sqrt(2)
        cutoff = next((point for point in crossings(threshold,False) if point[0]>=maximum[0]),None)
        if cutoff is not None:
            timing["Upper -3 dB crossing (Hz)"] = [(cutoff[1],"-3 dB")]
            metrics["Upper -3 dB crossing (Hz)"] = cutoff[0]
        lower = next((point for point in reversed(list(crossings(threshold,True)))
                      if point[0]<=maximum[0]),None)
        if lower is not None:
            timing["Lower -3 dB crossing (Hz)"] = [(lower[1],"Lower −3 dB")]
            metrics["Lower -3 dB crossing (Hz)"] = lower[0]
        if lower is not None and cutoff is not None:
            timing["-3 dB bandwidth (Hz)"] = [(lower[1],"Lower −3 dB"),(cutoff[1],"Upper −3 dB")]
            bandwidth = cutoff[0]-lower[0]
            metrics["-3 dB bandwidth (Hz)"] = bandwidth
            if lower[0]>0 and bandwidth>0:
                center = math.sqrt(lower[0]*cutoff[0])
                metrics["Geometric center (Hz)"] = center
                metrics["Loaded Q (center / bandwidth)"] = center/bandwidth
    return metrics, timing, segments, points, minimum, maximum, start_point, end_point, trace_rms
