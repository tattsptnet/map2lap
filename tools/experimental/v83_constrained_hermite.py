"""Constrained continuous cubic deck profile; NumPy-only offline experiment.

Each knot has an elevation and derivative. Height, slope and curvature are
linear in these variables. Bezier derivative control points bound the whole
cubic segment, not just its sampled stations. The approaches remain fixed
at the previously solved lift-only profile. No changes to generated tracks.
"""
import numpy as np


def basis(knots,x,order=0):
    k=np.clip(np.searchsorted(knots,x,side='right')-1,0,len(knots)-2);d=knots[k+1]-knots[k];u=(x-knots[k])/d
    # Tangent variables are scaled in metres for numerical conditioning.
    scale=float(np.mean(np.diff(knots)));m=len(knots);out=np.zeros((len(x),2*m));r=np.arange(len(x))
    if order==0:
        f=(2*u**3-3*u**2+1,-2*u**3+3*u**2,(u**3-2*u**2+u)*d/scale,(u**3-u**2)*d/scale)
    elif order==1:
        f=((6*u*u-6*u)/d,(-6*u*u+6*u)/d,(3*u*u-4*u+1)/scale,(3*u*u-2*u)/scale)
    elif order==2:
        f=((12*u-6)/d**2,(-12*u+6)/d**2,(6*u-4)/(d*scale),(6*u-2)/(d*scale))
    else:raise ValueError('invalid derivative')
    for j,c in zip((k,k+1,m+k,m+k+1),f):out[r,j]=c
    return out


def project_slabs(matrix,lo,hi,initial,max_iter=40000,tol=1e-7):
    """Most violated normalized slab projections. Failure is inconclusive."""
    mat=np.asarray(matrix,float);lo=np.asarray(lo);hi=np.asarray(hi);x=np.asarray(initial,float).copy()
    norm=np.linalg.norm(mat,axis=1);keep=norm>1e-12
    if np.any((~keep)&((lo>tol)|(hi<-tol))):return x,0,float('inf')
    a=mat[keep]/norm[keep,None];l=lo[keep]/norm[keep];u=hi[keep]/norm[keep]
    for it in range(max_iter+1):
        v=np.einsum('ij,j->i',a,x);error=v-np.clip(v,l,u);j=int(np.argmax(abs(error)))
        if abs(error[j])<=tol or it==max_iter:break
        x-=error[j]*a[j]
    return x,it,float(abs(error[j]))


def fit(knots,s,base,initial,end_height,end_slope,minimums,*,grade_cap,curve_cap,local_edges,max_iter=40000):
    """Fit total height, with physical caps and unchanged endpoint heights.

    `minimums`: (station, absolute height), `local_edges`: sample index pair
    and permitted height difference. Clearance/terrain checks sampled; cubic
    global derivative and curvature are bounded continuously.
    """
    m=len(knots);scale=float(np.mean(np.diff(knots)));offset=float(base[0]);rows=[];lower=[];upper=[]
    def add(a,l,u):
        rows.extend(np.atleast_2d(a));lower.extend(np.broadcast_to(l,(len(np.atleast_2d(a)),)));upper.extend(np.broadcast_to(u,(len(np.atleast_2d(a)),)))
    # Start with the graph solution, mapped to coarse controls.
    y=np.interp(knots,s,initial)-offset;start=np.r_[y,np.gradient(y,knots)*scale]
    # Nonnegative lift at original samples AND regular subdivisions, no lift>8m.
    grid=np.unique(np.r_[s,np.arange(0.,s[-1],.125),s[-1]]);raw=np.interp(grid,s,base)-offset
    add(basis(knots,grid),raw,raw+8.)
    if minimums:
        a,h=map(np.asarray,zip(*minimums));add(basis(knots,a),h-offset,np.inf)
    add(basis(knots,np.array([knots[0],knots[-1]])),np.asarray(end_height)-offset,np.asarray(end_height)-offset)
    # Endpoint derivatives can deviate only by the explicit allowed kink.
    slopes=np.asarray(end_slope)[:,0];slack=np.asarray(end_slope)[:,1]
    add(basis(knots,np.array([knots[0],knots[-1]]),1),slopes-slack,slopes+slack)
    B=basis(knots,s)
    for i,j,cap in local_edges:add(B[i]-B[j],-cap,cap)
    # The derivative is a quadratic Bezier. Its three control values are
    # m0, 3*(y1-y0)/d - m0-m1, m1. Constrain all for an analytic grade bound.
    for i,d in enumerate(np.diff(knots)):
        a=np.zeros(2*m);a[i]=-3/d;a[i+1]=3/d;a[m+i]=-1/scale;a[m+i+1]=-1/scale;add(a,-grade_cap,grade_cap)
        for k in (i,i+1):
            a=np.zeros(2*m);a[m+k]=1/scale;add(a,-grade_cap,grade_cap)
        # 2nd derivative is linear per segment. Its endpoint limits imply
        # a continuous curvature bound; handle each side of knot separately.
        a=np.zeros(2*m);a[i]=-6/d**2;a[i+1]=6/d**2;a[m+i]=-4/(d*scale);a[m+i+1]=-2/(d*scale);add(a,-curve_cap,curve_cap)
        a=np.zeros(2*m);a[i]=6/d**2;a[i+1]=-6/d**2;a[m+i]=2/(d*scale);a[m+i+1]=4/(d*scale);add(a,-curve_cap,curve_cap)
    mat=np.asarray(rows);lo=np.asarray(lower);hi=np.asarray(upper)
    x,it,res=project_slabs(mat,lo,hi,start,max_iter=max_iter)
    v=mat@x;err=max(float(np.max(lo-v,initial=0.)),float(np.max(v-hi,initial=0.)))
    return {'controls':x,'offset':offset,'iterations':it,'normalized_residual':res,'max_absolute_constraint_excess':err,'status':'pass' if err<=1e-5 and res<=1e-6 else 'reject'}
