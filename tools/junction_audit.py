"""Detailed entry/exit audit around shared ground-road mapping vertices."""
from collections import defaultdict
import math
import numpy as np

DISTANCES=np.array([0.,.25,.5,.75,1.,1.5,2.,3.,4.,5.,6.])


def junction_arms(features, tile):
    """Only vertices shared by distinct mapped ground ways, with >=3 arms.
    No proximity-only intersections: a nearby parallel road or flyover must not
    acquire a connection. Bridges/tunnels/ambiguous features are deferred to
    level-transition tests. Endpoints of one way can join an internal vertex.
    """
    nodes=defaultdict(list)
    xmin,zmin,xmax,zmax=tile[0]*256,-(tile[1]+1)*256,(tile[0]+1)*256,-tile[1]*256
    for f in features:
        spec=f.get('spec') or {}; tags=f.get('tags') or {}
        if f.get('layer')!='roads' or spec.get('kind') not in ('paved','cobble','dirt','gravel') or f.get('level_ranges'): continue
        if tags.get('osm_bridge') not in (None,'no',False) or tags.get('osm_tunnel') not in (None,'no',False): continue
        if str(tags.get('osm_layer','0')) not in ('0','0.0','None'): continue
        for ln,p in enumerate(f.get('geometry') or []):
            p=np.asarray(p,dtype=float)
            if p.ndim!=2 or p.shape[1]!=2 or len(p)<2 or not np.isfinite(p).all(): continue
            for i,(x,z) in enumerate(p):
                if not xmin<=x<xmax or not zmin<z<=zmax: continue
                key=(round(float(x),2),round(float(z),2)); fid=str(f.get('id',''))
                if not fid: continue
                for sign in (-1,1):
                    if (sign<0 and i==0) or (sign>0 and i==len(p)-1): continue
                    arm=p[i::-1] if sign<0 else p[i:]
                    arc=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(arm,axis=0),axis=1))]
                    if arc[-1]<1.: continue
                    nodes[key].append((fid,ln,sign,i,arm,arc,i in (0,len(p)-1),float(spec.get('width') or 0)))
    for key,arms in nodes.items():
        unique={(a[0],a[1],a[2],a[3]):a for a in arms}; arms=list(unique.values())
        if len(arms)>=3 and len({a[0] for a in arms})>=2 and any(a[6] for a in arms): yield key,arms


def audit_junctions(features,tile,tri,names,heights_fn,matching_height):
    """Small-step scans of each connected same-level arm from the shared node.
    Width-lateral samples are intentional candidates for visual review. Only
    heights selected unambiguously at the ground level are compared.
    """
    records=[]; query=[]; count=0
    for node,arms in junction_arms(features,tile):
        count+=1
        for fid,ln,sign,i,p,s,_,width in arms:
            ds=DISTANCES[DISTANCES<=s[-1]]
            coords=np.array([np.interp(ds,s,p[:,j]) for j in (0,1)]).T
            # At node all arms must read the same physical point; lateral
            # offsets taper in over 2 m so we test the turning approach.
            tangent=np.diff(coords,axis=0,prepend=coords[:1]); tangent[0]=tangent[1]
            norm=np.linalg.norm(tangent,axis=1); normal=np.divide(tangent[:,::-1]*[-1,1],norm[:,None],out=np.zeros_like(tangent),where=norm[:,None]>1e-8)
            for offset in ((-width*.25,0.,width*.25) if width>1. else (0.,)):
                pts=coords+np.minimum(ds[:,None]/2.,1.)*offset*normal
                records.append((node,fid,ds,pts,len(query))); query.extend(pts)
    if not query: return {'junctions':count,'checked_samples':0,'missing_samples':0,'uncertain_samples':0,'findings':[]}
    q=np.asarray(query); hits=heights_fn(tri,names,q[:,0],q[:,1]) if len(tri) else [((),())]*len(q)
    groups={}; checked=0; missing=0; uncertain=0
    for node,fid,ds,pts,start in records:
        values=[matching_height(y,n,'ground') for y,n in hits[start:start+len(ds)]]
        checked+=sum(v is not None for v in values)
        for i in range(len(ds)):
            def flag(kind,rise,grade):
                key=(node,fid,kind); old=groups.get(key)
                if old is None or rise>old['rise_m']:
                    groups[key]={'kind':kind,'feature':fid,'level':'ground','x':round(float(pts[i,0]),3),'z':round(float(pts[i,1]),3),'rise_m':round(rise,3),'grade':round(grade,3),'distance_from_junction_m':float(ds[i])}
            if values[i] is None:
                h,n=hits[start+i]
                if not len(h):
                    missing+=1; flag('junction_missing_surface',0.,0.)
                else:
                    uncertain+=1; flag('junction_uncertain_level',0.,0.)
                continue
            if i>=1 and values[i-1] is not None:
                run=math.hypot(*(pts[i]-pts[i-1])); rise=abs(values[i]-values[i-1])
                if run>.05 and rise>=.10 and rise/run>.28: flag('junction_approach_grade',rise,rise/run)
            if i>=1 and i+1<len(ds) and values[i-1] is not None and values[i+1] is not None:
                d=math.hypot(*(pts[i]-pts[i-1])); e=math.hypot(*(pts[i+1]-pts[i]));
                if min(d,e)>.05:
                    residual=abs(values[i]-(e*values[i-1]+d*values[i+1])/(d+e))
                    if residual>=.06: flag('junction_grade_break',residual,abs((values[i+1]-values[i])/e-(values[i]-values[i-1])/d))
    return {'junctions':count,'checked_samples':checked,'missing_samples':missing,'uncertain_samples':uncertain,'findings':list(groups.values())}
