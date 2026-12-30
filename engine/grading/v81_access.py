"""Conservative correction of abrupt, mapped urban service-road entrances."""
import numpy as np


def smooth_access_profile(s,z,anchor,*,max_reach=30.,grade_limit=.25,start_grade=0.,coarse=True):
    """Repair only a steep early step on a mapped connected access.

    Keep remote elevations fixed. This is not a flat-road rule. A sustained
    steep approach, infeasible grade, large offset or conflicting anchors is
    left unchanged. Returns a new profile, or None when not justified.
    Caller must independently establish topology and structural exclusions.
    """
    s,z=np.asarray(s,float),np.asarray(z,float)
    if len(s)<4 or len(s)!=len(z) or not np.isfinite(np.r_[s,z,anchor,start_grade]).all() or abs(s[0])>1e-8:return None
    ds=np.diff(s)
    if np.any(ds<=1e-6) or abs(anchor-z[0])>4. or abs(start_grade)>.18:return None
    g=np.diff(z)/ds
    early=s[:-1]<12.
    if not early.any() or not (np.any(np.abs(g[early])>.35) or abs(anchor-z[0])>.75):return None
    if not coarse:
        # Fine/unknown coverage is not proof of accurate road elevations. Still
        # require a local vertical discontinuity, not merely a large gradient.
        # An actual abrupt step >= 1.2m in <= 3m with >=55% grade is required.
        jumps = (ds <= 3.) & (np.abs(np.diff(z)) >= 1.2) & (np.abs(g) >= .55) & early
        if not jumps.any():return None
    # A consistently steep street is not a spike at a driveway's entrance.
    tail=(s[:-1]>=12.)&(s[1:]<=max_reach)
    if not tail.any() or np.median(np.abs(g[tail]))>.18:return None
    for k in range(len(s)-2,1,-1):
        L=s[k]
        if L>max_reach or L<16.:continue
        endg=float(g[k]); delta=z[k]-anchor
        if abs(endg)>.18 or abs(delta/L)>.18:continue
        t=s[:k+1]/L
        # Hermite curve starts at the intersection level, tangent flat along
        # the access (projected through-road grade is supplied by the caller).
        target=anchor*(2*t**3-3*t**2+1)+z[k]*(-2*t**3+3*t**2)+L*endg*(t**3-t**2)+L*start_grade*(t**3-2*t**2+t)
        tt=np.linspace(0.,1.,101)
        deriv=(anchor-z[k])*(6*tt**2-6*tt)/L+endg*(3*tt**2-2*tt)+start_grade*(3*tt**2-4*tt+1)
        if np.max(np.abs(deriv))>grade_limit or np.max(np.abs(target-z[:k+1]))>4.:continue
        out=z.copy(); out[:k+1]=target;out[k]=z[k]
        return out
    return None


def _structural(p):
    return bool(p.tunnel or any(p.abut) or any(x is not None for x in p.portals) or any(p.under) or any(x is not None for x in p.beyond))


def _near_wall(xy,walls,margin):
    """Conservative bounding-box rejection, even if a mapped wall is oblique."""
    lo,hi=np.min(xy,axis=0)-margin,np.max(xy,axis=0)+margin
    for w in walls:
        w=np.asarray(w,float)
        if w.ndim!=2 or len(w)<2:continue
        a,b=w[:-1,:2],w[1:,:2]
        if ((np.minimum(a,b)<=hi)&(np.maximum(a,b)>=lo)).all(axis=1).any():return True
    return False


def repair_connected_accesses(feats,plans,specs,frame,walls,*,coarse=True,stats=None):
    """At actual shared mapped connectors only; no proximity-created joins.

    Urban paved service endpoints, stricter evidence outside coarse coverage. A higher
    class or a through service road can provide the anchored height. Other
    mapped vehicular connections inside the repair envelope limit its reach.
    All changes are local to the planning profile, not to the underlying DEM.
    """
    from .snap import _nearest_on,road_rank,near_portal
    import roads as roadsmod
    def note(reason):
        if stats is not None:stats[reason]=stats.get(reason,0)+1
    nodes=feats.rules.get('connectors')
    if nodes is None:
        note('no_connectors');return 0
    byid={}
    for (fid,p),sp in zip(plans,specs):byid.setdefault(fid,[]).append((p,sp))
    peers={}; byroad={}
    for i,fid in enumerate(feats.ids):
        if fid not in byid:continue
        parts=feats.parts(i)
        if len(parts)!=1 or len(parts[0])!=1 or len(parts[0][0])<2:continue
        ll=parts[0][0]
        entries=[]
        for node,frac,_ in nodes.for_feature(i):
            if not 0.<=frac<=1.:continue
            lon,lat=roadsmod.sub_polyline(ll,frac,frac)[0,:2]
            e,n,_=frame.geodetic_to_enu(lat,lon,0.)
            entry=(node,float(frac),np.array([float(e),float(n)]))
            entries.append(entry); peers.setdefault(node,[]).append((fid,float(frac)))
        byroad[fid]=entries
    changes=0; pending={}
    for fid,entries in byroad.items():
        for p,sp in byid[fid]:
            if sp.cls!='service' or not sp.urban:continue
            note('urban_service')
            if sp.kind not in ('paved','cobble') or sp.link or _structural(p):
                note('surface_or_structure');continue
            if len(p.z)<4:note('short_profile');continue
            # Do not override a resolved retaining cut or an engineered wall.
            if p.cut is not None and np.isfinite(p.cut).any():note("protected_cut");continue
            for node,frac,pt in entries:
                if frac not in (0.,1.):continue
                note("mapped_endpoint")
                end=0 if frac==0. else -1
                if np.linalg.norm(p.xy[end,:2]-pt)>1.:note("clipped_endpoint");continue
                candidates=[]
                for other,ofrac in peers[node]:
                    if other==fid:continue
                    for q,qs in byid[other]:
                        if _structural(q) or near_portal(q,pt) or len(q.z)<2:continue
                        rank=road_rank(qs)
                        if qs.kind not in ('paved','cobble') or (rank<=road_rank(sp) and not (qs.cls=='service' and 0.<ofrac<1.)):continue
                        if q.cut is not None and np.isfinite(q.cut).any():continue
                        d,h,along=_nearest_on(q,*pt)
                        if d>1. or qs.link or qs.cls in ('motorway','trunk'):continue
                        # At same-class junctions anchor on the through road only.
                        if rank==road_rank(sp) and along<2.:continue
                        inward=p.xy[1,:2]-p.xy[0,:2] if end==0 else p.xy[-2,:2]-p.xy[-1,:2]
                        length=np.linalg.norm(inward)
                        if length<1e-6:continue
                        inward=inward/length
                        slope=(_nearest_on(q,*(pt+inward))[1]-_nearest_on(q,*(pt-inward))[1])/2
                        candidates.append((rank,h,slope))
                if not candidates:note("no_eligible_peer");continue
                rank=max(r for r,_,_ in candidates); hs=[h for r,h,_ in candidates if r==rank]; gs=[g for r,_,g in candidates if r==rank]
                if max(hs)-min(hs)>.25 or max(gs)-min(gs)>.05:note("conflicting_peer");continue
                anchor=float(np.mean(hs)); xy=p.xy if end==0 else p.xy[::-1]; base=pending.get(p,p.z); z=base if end==0 else base[::-1]
                s=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(xy[:,:2],axis=0),axis=1))]
                reach=min(30.,s[-1]/2.)
                # Preserve other mapped junctions (including same-class service branches).
                for n,fr,loc in entries:
                    if n==node or not any(other!=fid for other,_ in peers[n]):continue
                    a,b=xy[:-1,:2],xy[1:,:2]; v=b-a; lens=np.linalg.norm(v,axis=1)
                    u=np.clip(((loc-a)*v).sum(1)/np.maximum(lens*lens,1e-12),0.,1.); d=np.linalg.norm(a+u[:,None]*v-loc,axis=1); j=int(d.argmin())
                    if d[j]<=1.:
                        at=s[j]+u[j]*lens[j]
                        if at>.5:reach=min(reach,at-1.)
                if reach<16.:note("protected_junction_or_short");continue
                if walls is None or _near_wall(xy[s<=reach+4.,:2],walls,p.half+2.):note("wall_or_unknown");continue
                result=smooth_access_profile(s,z,anchor,max_reach=reach,start_grade=float(np.mean(gs)),coarse=coarse)
                if result is None:note("profile_not_eligible");continue
                note("repaired")
                pending[p]=result if end==0 else result[::-1].copy(); changes+=1
    # Commit only after every candidate was evaluated against the original peers.
    for plan,z in pending.items():plan.z=z
    return changes


