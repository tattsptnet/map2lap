"""Conservative speed-sign filter based on actual emitted ground-road triangles.
Ground road only; no height edits; ambiguous pavement edges retained for review.
All coordinates are AC XYZ; footprint samples account for the native .30m post sink.
"""
import numpy as np
OFFSETS=np.array([[0,0],[.25,0],[-.25,0],[0,.25],[0,-.25],[.18,.18],[-.18,.18],[.18,-.18],[-.18,-.18]],float)
SINK_M=.30
HEIGHT_TOLERANCE_M=.15

def classify(point, triangles):
    p=np.asarray(point,float);t=np.asarray(triangles,float).reshape(-1,3,3)
    if not len(t) or not np.isfinite(p).all():return 'review_unavailable',0
    xy=t[:,:,[0,2]];lo=xy.min(1);hi=xy.max(1)
    nearby=np.all(hi>=p[[0,2]]-.25,axis=1)&np.all(lo<=p[[0,2]]+.25,axis=1)
    t=t[nearby];xy=xy[nearby]
    if not len(t):return 'clear_at_probe',0
    a=xy[:,0];u=xy[:,1]-a;v=xy[:,2]-a;det=u[:,0]*v[:,1]-u[:,1]*v[:,0];ok=np.abs(det)>1e-10
    den=np.where(ok,det,1.)
    resolved=[]
    for q in p[[0,2]]+OFFSETS:
        d=q-a;w1=(d[:,0]*v[:,1]-d[:,1]*v[:,0])/den;w2=(u[:,0]*d[:,1]-u[:,1]*d[:,0])/den
        inside=ok&(w1>=-1e-7)&(w2>=-1e-7)&(w1+w2<=1+1e-7)
        z=t[:,0,1]+w1*(t[:,1,1]-t[:,0,1])+w2*(t[:,2,1]-t[:,0,1])
        resolved.append(bool(np.any(inside&(np.abs(z-p[1]-SINK_M)<=HEIGHT_TOLERANCE_M))))
    n=sum(resolved)
    return ('intrusion_candidate' if resolved[0] and n>=7 else 'review_edge' if n else 'clear_at_probe'),n

def face_mask(owners, listed, triangles, memo):
    """All triangles of a confirmed speed-limit sign disappear together. Other kinds are untouched."""
    owners=np.asarray(owners);keep=np.ones(len(owners),bool)
    for i in np.unique(owners):
        if i<0 or i>=len(listed.kinds) or listed.kinds[i]!='road sign' or listed.sorts[i]!='speeds':continue
        if i not in memo:memo[i]=classify(listed.at[i],triangles)
        if memo[i][0]=='intrusion_candidate':keep[owners==i]=False
    return keep


def install():
    """Experimental scenery-only hook; no native rebuild or road/bridge edits."""
    from track import make_obj
    original=make_obj.Obj.add
    if getattr(original,'_v84_speed_clearance',False):raise RuntimeError('Already installed')
    def add(self,name,mat,P,UV,T,N=None,owners=None,source_ids=None,exact_xy=None,first_part=0):
        if name.startswith('1ROAD_ground') and len(T):
            # Obj.add's ENU is converted to the identical AC coordinate frame.
            q=np.asarray(P)[T][:,:,[0,2,1]].copy();q[:,:,2]*=-1
            self.__dict__.setdefault('_v84_pavement',[]).append(q)
        if name.startswith('nocol_signs_') and owners is not None and len(T):
            # Each sign material shares the same owner IDs. Cache one decision per sign.
            terrain=self.__dict__.get('_v84_pavement',[])
            if terrain:
                if '_v84_triangles' not in self.__dict__:self._v84_triangles=np.concatenate(terrain)
                memo=self.__dict__.setdefault('_v84_signs',{})
                k=face_mask(owners,self.listed,self._v84_triangles,memo)
                if not k.all():
                    T=np.asarray(T)[k];owners=np.asarray(owners)[k]
                    if source_ids is not None:source_ids=np.asarray(source_ids)[k]
                    if not len(T):return first_part
        return original(self,name,mat,P,UV,T,N,owners,source_ids,exact_xy,first_part)
    add._v84_speed_clearance=True
    make_obj.Obj.add=add
