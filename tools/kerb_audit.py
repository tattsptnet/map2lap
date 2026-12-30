"""Kerbs over carriageway: use physical road material and painted asphalt as
independent evidence. Legitimate edge/median kerbs may still be candidates;
no automatic deletion or widening is performed here.
"""
import math
import numpy as np


def audit_kerbs(obstacles,tri,names,paint,heights_fn,*,profiles=None,tile=None,min_height=.055,max_height=.5):
    groups={}; checked=0; painted_checked=0
    # Estimated road-width support, using *all* mapped centre/edge stations,
    # even if a side falls on grass. Do not equate this evidence to a proven
    # interior collision; map widths can be wrong and medians can be real.
    centres=[]
    if profiles:
        for (fid,line,lane),samples in profiles.items():
            if lane!=1: continue
            left=profiles.get((fid,line,3),{}); right=profiles.get((fid,line,4),{})
            for station,c in samples.items():
                l,r=left.get(station),right.get(station)
                if c[1]!='ground' or c[4] is None or l is None or r is None: continue
                half=(math.hypot(l[2]-c[2],l[3]-c[3])+math.hypot(r[2]-c[2],r[3]-c[3]))/(2*.96)
                if half>0.: centres.append((c[2],c[3],c[4],half))
    centres=np.asarray(centres,dtype=float).reshape(-1,4)
    for name,tt in obstacles:
        if not name.startswith('1KERB_walkcol_') or not len(tt): continue
        normal=np.cross(tt[:,1]-tt[:,0],tt[:,2]-tt[:,0]); norm=np.linalg.norm(normal,axis=1)
        top=tt[(norm>1e-8)&(np.abs(normal[:,1])>.35*norm)]
        if not len(top): continue
        centre=top.mean(axis=1)
        # Take the longest edge in plan to estimate the local kerb direction.
        edge=np.roll(top[:,:,[0,2]],-1,axis=1)-top[:,:,[0,2]]
        longest=np.linalg.norm(edge,axis=2).argmax(axis=1)
        axis=edge[np.arange(len(edge)),longest]; length=np.linalg.norm(axis,axis=1)
        side=axis[:,::-1]*[-1,1]/np.maximum(length[:,None],1e-8)
        xy=centre[:,[0,2]]
        q=np.concatenate([xy,xy+.45*side,xy-.45*side]); h=heights_fn(tri,names,q[:,0],q[:,1]) if len(tri) else [((),())]*len(q)
        vis=heights_fn(paint,np.zeros(len(paint),dtype=bool),q[:,0],q[:,1]) if len(paint) else [((),())]*len(q)
        def road_height(idx,y):
            hs,ns=h[idx]; candidates=[float(z) for z,n in zip(hs,ns) if str(n).startswith(('1ROAD_ground_','1ROAD_deck')) and -.08<=y-z<=max_height+.2]
            return min(candidates,key=lambda z:abs(y-z)) if candidates else None
        def on_paint(idx,y):
            return any(abs(float(z)-y)<=.10 for z in vis[idx][0])
        for i,(x,y,z) in enumerate(centre):
            if tile is not None and (math.floor(x/256),math.floor(-z/256))!=tuple(tile): continue
            checked+=1; floor=road_height(i,y)
            ground=[float(hh) for hh,nn in zip(*h[i]) if '_ground_' in str(nn) and min_height<=y-hh<=max_height]
            if floor is None and ground: floor=min(ground,key=lambda hh:abs(y-hh))
            if floor is None or not min_height<=y-floor<=max_height: continue
            n=len(centre); floors=[road_height(j,y) for j in (i+n,i+2*n)]
            both=all(v is not None and abs(v-floor)<.15 for v in floors)
            painted=on_paint(i,floor)
            painted_sides=both and all(on_paint(j,v) for j,v in zip((i+n,i+2*n),floors))
            if painted: painted_checked+=1
            # Painted carriageway on both sides = strong evidence of an
            # interior kerb. Physical asphalt either side without paint is
            # weaker, retained separately for manual review.
            inside=False; depth=None
            if len(centres):
                distance=np.hypot(centres[:,0]-x,centres[:,1]-z)
                valid=abs(centres[:,2]-floor)<.6
                if valid.any(): depth=float(np.max((centres[:,3]-distance)[valid]))
                inside=depth is not None and depth>.30
            if painted_sides: kind='kerb_inside_painted_carriageway'
            elif both and road_height(i,y) is not None: kind='kerb_over_road_collision'
            elif inside: kind='kerb_inside_mapped_width'
            else: continue
            key=(name,kind,math.floor(x/4),math.floor(z/4)); rise=float(y-floor)
            item=groups.setdefault(key,{'mesh':name,'kind':kind,'rise_m':0.,'samples':0})
            item['samples']+=1
            if rise>item['rise_m']: item.update(x=round(float(x),3),z=round(float(z),3),rise_m=round(rise,3),mapped_inside_m=round(depth,3) if depth is not None else None,painted_both_sides=bool(painted_sides),physical_road_both_sides=bool(both),evidence='paint_and_collision' if painted_sides else 'collision_and_mapped_width' if both and depth is not None and depth>=1. else 'collision_only' if both else 'mapped_width_only',auto_repair=False)
    return {'checked_top_faces':checked,'painted_samples':painted_checked,'findings':list(groups.values())}
