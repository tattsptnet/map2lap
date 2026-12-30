"""Exact XY clipping of painted lane lines against native road blockers.

No changes to road surfaces, elevations, kerbs, junctions or sidewalks. A road
blocker is a union of capsules (segments with a constant radius). The native
sidewalk clipper's three-metre minimum is inappropriate for painted dashes and
for pieces clipped at tile boundaries. Preserve the native points and Z by
interpolating only where an actual blocker intersects a segment.
"""
import math
import numpy as np

def _intersect(a,b):
    lo=max(a[0],b[0]);hi=min(a[1],b[1]);return (lo,hi) if hi>=lo else None

def _band(a,b,lo,hi):
    if abs(b)<1e-12:return (0.,1.) if lo<=a<=hi else None
    u,v=(lo-a)/b,(hi-a)/b
    return _intersect((min(u,v),max(u,v)),(0.,1.))

def _disk(p,d,c,r):
    q=p-c;aa=float(d@d);bb=float(q@d);cc=float(q@q-r*r)
    disc=bb*bb-aa*cc
    if disc<0:return None
    s=math.sqrt(max(0.,disc));return _intersect(((-bb-s)/aa,(-bb+s)/aa),(0.,1.))

def _capsule(p,d,a,b,r):
    out=[];v=b-a;L=float(np.linalg.norm(v))
    for c in (a,b) if L>1e-10 else (a,):
        z=_disk(p,d,c,r)
        if z is not None:out.append(z)
    if L>1e-10:
        u=v/L;n=np.array([-u[1],u[0]]);q=p-a
        x=_band(float(q@u),float(d@u),0.,L);y=_band(float(q@n),float(d@n),-r,r)
        if x is not None and y is not None and (z:=_intersect(x,y)) is not None:out.append(z)
    return out

def _remaining(intervals):
    end=0.
    for lo,hi in sorted(intervals):
        if lo>end+1e-10:yield end,lo
        end=max(end,hi)
    if end<1.-1e-10:yield end,1.

def cut_paint(pts,blockers,paint_width=0.,min_piece=1e-4):
    """Return centreline pieces outside all blockers incl half paint width.

    Only the paint caller should use this. In particular do not replace
    roads.walks.cut_outside for physical sidewalks/kerbs. Native junction cuts
    must already have been applied. No continuation blockers are exempted.
    """
    p=np.asarray(pts,np.float64)
    if p.ndim!=2 or p.shape[1]!=3 or len(p)<2 or not np.isfinite(p).all():return []
    if not math.isfinite(paint_width) or paint_width<0 or min_piece<0:raise ValueError('bad paint dimensions')
    lo,hi=p[:,:2].min(0),p[:,:2].max(0);a=[];b=[];rad=[]
    for line,hw in blockers:
        q=np.asarray(line,np.float64);r=float(hw)+paint_width/2+1e-5
        if q.ndim!=2 or q.shape[1]!=2 or not np.isfinite(q).all() or not math.isfinite(r) or r<0:raise ValueError('bad road blocker')
        if len(q)<2 or np.any(q.max(0)+r<lo) or np.any(q.min(0)-r>hi):continue
        mask=np.all(np.maximum(q[:-1],q[1:])+r>=lo,axis=1)&np.all(np.minimum(q[:-1],q[1:])-r<=hi,axis=1)
        a.extend(q[:-1][mask]);b.extend(q[1:][mask]);rad.extend([r]*int(mask.sum()))
    a=np.asarray(a).reshape(-1,2);b=np.asarray(b).reshape(-1,2);rad=np.asarray(rad)
    bounds_lo=np.minimum(a,b)-rad[:,None];bounds_hi=np.maximum(a,b)+rad[:,None]
    out=[];current=[]
    def flush():
        nonlocal current
        if len(current)>1:
            v=np.asarray(current);length=float(np.linalg.norm(np.diff(v[:,:2],axis=0),axis=1).sum())
            if length>=min_piece:out.append(v)
        current=[]
    for x,y in zip(p[:-1],p[1:]):
        d=y-x
        if np.linalg.norm(d[:2])<1e-10:continue
        mask=np.all(bounds_lo<=np.maximum(x[:2],y[:2]),axis=1)&np.all(bounds_hi>=np.minimum(x[:2],y[:2]),axis=1)
        ints=[]
        for i in np.flatnonzero(mask):ints.extend(_capsule(x[:2],d[:2],a[i],b[i],rad[i]))
        for u,v in _remaining(ints):
            start=x+d*u;end=x+d*v
            if current and np.linalg.norm(current[-1]-start)>1e-8:flush()
            if not current:current=[start]
            current.append(end)
            if v<1.-1e-10:flush()
        # If the end was blocked, do not connect to a later segment.
        if not current or np.linalg.norm(current[-1]-y)>1e-8:flush()
    flush();return out
