"""Route reviewed nets on CircuitBench's integer schematic grid."""
from heapq import heappop, heappush
from itertools import count

STEPS = ((1,0), (0,1), (-1,0), (0,-1))


def distance(a,b):
    return abs(a[0]-b[0])+abs(a[1]-b[1])


def path_to_tree(start, goals, blocked, bounds, guide):
    if start in goals:
        return [start]
    left,top,right,bottom=bounds
    index=count()
    gx,gy=zip(*goals)
    low_x,high_x,low_y,high_y=min(gx),max(gx),min(gy),max(gy)
    def h(point):
        x,y=point
        return max(low_x-x,0,x-high_x)+max(low_y-y,0,y-high_y)
    first=(start,-1)
    queue=[(h(start),0,next(index),first)]
    costs={first:0}
    parents={}
    while queue:
        _,cost,_,state=heappop(queue)
        if cost!=costs[state]:
            continue
        point,direction=state
        if point in goals:
            path=[point]
            while state in parents:
                state=parents[state]
                path.append(state[0])
            return path[::-1]
        x,y=point
        for i,(dx,dy) in enumerate(STEPS):
            p=x+dx,y+dy
            if p in blocked or not (left<=p[0]<=right and top<=p[1]<=bottom):
                continue
            nxt=(p,i)
            value=cost+1+(3 if direction not in (-1,i) else 0)+(1 if guide and p not in guide else 0)
            if value<costs.get(nxt,float("inf")):
                costs[nxt]=value
                parents[nxt]=state
                heappush(queue,(value+h(p),value,next(index),nxt))
        if len(costs)>45000:
            break
    return None


def segments(path):
    if len(path)<2:
        return
    last=path[0]
    direction=None
    for a,b in zip(path,path[1:]):
        step=b[0]-a[0],b[1]-a[1]
        if direction is not None and step!=direction:
            yield last,a
            last=a
        direction=step
    yield last,path[-1]


def route_nets(project, endpoints, part_boxes, label_part, guides=None):
    """Add orthogonal wires, falling back to labels per net if necessary."""
    blocked=set()
    for left,top,right,bottom in part_boxes:
        blocked.update((x,y) for y in range(top,bottom+1) for x in range(left,right+1))
    reserved=set()
    for endpoints_for_net in endpoints.values():
        for pin,escape,existing_ground in endpoints_for_net:
            if not existing_ground:
                reserved.update((x,y)
                                for x in range(min(pin[0],escape[0]),max(pin[0],escape[0])+1)
                                for y in range(min(pin[1],escape[1]),max(pin[1],escape[1])+1))
    if not blocked:
        return
    xs,ys=zip(*blocked)
    bounds=min(xs)-5,min(ys)-5,max(xs)+5,max(ys)+5
    occupied=set()
    for net, contacts in sorted(endpoints.items(),key=lambda item:(len(item[1]),item[0])):
        # Existing ground symbols already define node 0. Include their pins
        # in the route only if they can be reached without crossing a part.
        if len(contacts)<2:
            continue
        source_points=(guides or {}).get(net,())
        guide={(x+dx,y+dy) for x,y in source_points
               for dx in range(-2,3) for dy in range(-2,3)}
        exits=[escape for _,escape,_ in contacts]
        stubs=[(pin,escape) for pin,escape,_ in contacts if pin!=escape]
        obstacles=(blocked|reserved|occupied)-set(exits)
        ex,ey=zip(*exits)
        nearby=(min(ex)-3,min(ey)-3,max(ex)+3,max(ey)+3)
        tree={exits[0]}
        routed=[]
        junctions=set()
        remaining=exits[1:]
        while remaining:
            start=min(remaining,key=lambda p:min(distance(p,q) for q in tree))
            remaining.remove(start)
            path=path_to_tree(start,tree,obstacles,nearby,guide)
            if path is None:
                path=path_to_tree(start,tree,obstacles,bounds,guide)
            if path is None:
                break
            if len(path)>1 and path[-1] not in exits:
                junctions.add(path[-1])
            tree.update(path)
            routed.extend(segments(path))
        else:
            project.wires.extend(stubs+routed)
            project.junctions.extend(sorted(junctions))
            occupied.update(tree)
            if not any(ground for _,_,ground in contacts):
                label_part(net,exits[0])
            continue
        project.wires.extend(stubs)
        for _,escape,ground in contacts:
            if not ground:
                label_part(net,escape)
