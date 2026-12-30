"""V8.1 transverse exterior audit: candidates only, never automatic flattening."""
import math
import numpy as np

OFFSETS_M = (0., 2., 4., 6., 8., 10.)  # outward from mapped edge

def classify_profile(h, offsets=OFFSETS_M):
    """Return largest contiguous sharp exterior slope, or None.

    This is geometric evidence, not a verdict about the real-world terrain.
    No interpolation through missing/ambiguous samples or level changes.
    """
    hits=[]
    for i, (a,b) in enumerate(zip(h,h[1:])):
        if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
            continue
        delta=b-a; run=offsets[i+1]-offsets[i]
        if abs(delta)>=1.0 and abs(delta)/run>=.5:
            hits.append((abs(delta),i,delta))
    if not hits:return None
    _,i,delta=max(hits)
    return {'start_offset_m':offsets[i],'end_offset_m':offsets[i+1],
            'step_m':round(delta,3),'grade':round(delta/(offsets[i+1]-offsets[i]),3)}


def audit_lateral(features, profiles, tri, names, heights, matching_height, in_footprint):
    """Sample both exterior edges of urban ground roads on the final terrain.

    Only complete centre/edge sections at 5m intervals. Bridges/tunnels not
    sampled; stacked ground matches remain uncertain. Report steep banks as
    candidates, not faults. No changes to the mesh and no imagery dependency.
    """
    specs={str(f.get('id')):f.get('spec') or {} for f in features if f.get('layer')=='roads'}
    ground=np.array(['_ground_' in str(n) for n in names],bool)
    rec=[]; points=[]
    for (fid,line,lane), samples in profiles.items():
        sp=specs.get(fid,{})
        if lane!=1 or not sp.get('urban') or sp.get('link') or sp.get('cls') in ('motorway','trunk') or sp.get('kind') not in ('paved','cobble'):
            continue
        for key,c in sorted(samples.items()):
            if abs(c[0]/5-round(c[0]/5))>1e-5 or c[1]!='ground' or c[4] is None:continue
            for edge in (3,4):
                e=profiles.get((fid,line,edge),{}).get(key)
                if e is None or e[1]!='ground' or e[4] is None:continue
                vec=np.asarray(e[2:4])-c[2:4]; norm=np.linalg.norm(vec)
                if norm<.1:continue
                q=np.asarray(e[2:4])+np.asarray(OFFSETS_M)[:,None]*vec/norm
                if not all(in_footprint(*xy) for xy in q):continue
                rec.append((fid,c,edge,q)); points.extend(q)
    if not points or not ground.any():return {'checked_sections':0,'uncertain_sections':len(rec),'findings':[]}
    q=np.asarray(points); got=heights(tri[ground],np.asarray(names)[ground],q[:,0],q[:,1]); values=[matching_height(h,n,'ground') for h,n in got]
    result={'checked_sections':0,'uncertain_sections':0,'findings':[]}
    for i,(fid,c,edge,q) in enumerate(rec):
        h=values[i*len(OFFSETS_M):(i+1)*len(OFFSETS_M)]
        if any(v is None for v in h):result['uncertain_sections']+=1;continue
        result['checked_sections']+=1
        finding=classify_profile(h)
        if finding:
            result['findings'].append({'feature':fid,'kind':'lateral_terrain_step_candidate','station_m':round(c[0],3),
              'x':round(float(q[0,0]),3),'z':round(float(q[0,1]),3),'edge_lane':edge,'auto_repair':False,**finding})
    return result
