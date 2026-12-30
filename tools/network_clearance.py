"""Conservative full-network collision-ribbon audit, not a repair algorithm."""
import math
from collections import defaultdict
import numpy as np

LANES=(3,0,1,2,4)


def ribbon_segments(profiles):
    """Use actual measured heights; missing/ambiguous levels break the ribbon."""
    lines=defaultdict(dict)
    for (feature,line,lane),samples in profiles.items():
        for station,row in samples.items():
            lines[(feature,line)].setdefault(station,{})[lane]=row
    for key, stations in lines.items():
        segment=[]
        for s, lanes in sorted(stations.items()):
            rows=[lanes.get(i) for i in LANES]
            valid=(all(r is not None and r[4] is not None for r in rows) and
                   len({r[1] for r in rows})==1 and rows[2][1] in ('ground','bridge','tunnel'))
            if valid:
                c=rows[2]; offsets=np.array([math.hypot(r[2]-c[2],r[3]-c[3]) for r in rows])*[-1,-1,0,1,1]
                valid=bool(np.all(np.diff(offsets)>.05))
            if not valid or (segment and (not .1 <= s-segment[-1][0] <= 1.01 or c[1] != segment[-1][1])):
                if len(segment)>1: yield key, segment
                segment=[]
            if valid: segment.append((s,c[1],np.array([[r[2],r[4],r[3]] for r in rows]),offsets))
        if len(segment)>1: yield key,segment


def scan_ribbons(profiles, obstacles, *, min_inside=.08):
    """Use the same car clearance prism as the route checker, over all mapped
    carriageways. Group collisions by road and 5 m bin. Since a mapped width
    is an estimate, contacts are candidates; don't remove objects blindly.
    """
    from road_obstacles import _ribbon, _contacts, _buckets
    from track import aicorridor
    from bisect import bisect_right
    blocks=[]; starts=[]; meta=[]; cursor=0.; checked=0.
    for key, segment in ribbon_segments(profiles):
        stations=np.array([r[0] for r in segment]); distances=stations-stations[0]
        road=np.array([r[2] for r in segment]); offsets=np.array([r[3] for r in segment])
        faces=_ribbon(distances+cursor,road,offsets)
        if not len(faces): continue
        blocks.append(faces); starts.append(cursor)
        meta.append((key,segment[0][1],stations,road[:,2,[0,2]],float(distances[-1])))
        checked+=float(distances[-1]); cursor+=float(distances[-1])+2.
    if not blocks: return {'checked_road_m':0.,'findings':[]}
    faces=np.concatenate(blocks); lower=faces[:,:,:3].min(axis=1); upper=faces[:,:,:3].max(axis=1)
    lower[:,1]+=aicorridor.BRIDGE_LIP_M; upper[:,1]+=aicorridor.CAR_HEIGHT
    grid=_buckets(lower,upper); groups={}
    for name,triangles in obstacles:
        # Deck surfaces have their own level audit. Retain deck walls, kerbs,
        # buildings, parked cars, fences and other real collision obstacles.
        if name.startswith('1ROAD_') or not len(triangles): continue
        for m,h,inside,_ in _contacts(faces,lower,upper,grid,triangles):
            if inside<min_inside: continue
            ix=bisect_right(starts,m)-1
            if ix<0: continue
            key,level,stations,centre,length=meta[ix]
            at=m-starts[ix]
            if at < -1e-5 or at > length+1e-5: continue
            s=float(stations[0]+at)
            group=(key,level,name,math.floor(s/5))
            item=groups.setdefault(group,{'kind':'network_collision_intrusion','feature':key[0],
                'level':level,'mesh':name,'inside_m':0.,'height_m':0.,'samples':0})
            item['samples']+=1; item['height_m']=max(item['height_m'],round(float(h),3))
            if inside>item['inside_m']:
                item.update(inside_m=round(float(inside),3),station_m=round(s,3),
                            x=round(float(np.interp(s,stations,centre[:,0])),3),
                            z=round(float(np.interp(s,stations,centre[:,1])),3))
    return {'checked_road_m':round(checked,3),'findings':list(groups.values())}
