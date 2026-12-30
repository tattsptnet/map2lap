"""Dependency-free convex feasibility experiment on a cached approach graph.

Alternating projections onto linear slabs and height bounds. A result is
accepted only after independent residual checks; nonconvergence is NOT proof
of infeasibility. No generator/mesh changes. All heights are lift-only.
"""
import numpy as np
from v83_grade_feasibility import solve


def station_weights(s, x, start):
    k=int(np.clip(np.searchsorted(s,x,side='right')-1,0,len(s)-2))
    d=s[k+1]-s[k]
    t=float(np.clip((x-s[k])/d,0.,1.)) if d>1e-12 else 0.
    return {start+k:1.-t,start+k+1:t}


def combine(terms):
    out={}
    for scale,weights in terms:
        for i,v in weights.items():out[i]=out.get(i,0.)+scale*v
    return {i:v for i,v in out.items() if abs(v)>1e-12}


def color_rows(rows):
    """Disjoint variable supports can be projected simultaneously."""
    groups=[];used=[]
    for idx,coeff,center,cap,kind in rows:
        support=set(idx)
        for j,taken in enumerate(used):
            if not support&taken:break
        else:j=len(groups);groups.append([]);used.append(set())
        used[j].update(support);groups[j].append((idx,coeff,center,cap,kind))
    out=[]
    width=max((len(r[0]) for r in rows),default=1)
    for group in groups:
        ids=np.zeros((len(group),width),int); w=np.zeros_like(ids,dtype=float)
        for i,(idx,coeff,*_) in enumerate(group):ids[i,:len(idx)]=idx;w[i,:len(idx)]=coeff
        out.append((ids,w,np.array([r[2] for r in group]),np.array([r[3] for r in group])))
    return out


def smooth(graph, *, joint_tolerance=0., curvature_floor=.015, curvature_steps=(1.,), max_iter=6000, tolerance=1e-5):
    base=np.asarray(graph['base'],float)
    edges=[tuple(e) for e in graph['edges']]
    joints=sorted({tuple(sorted((int(i),int(j)))) for i,j,_ in graph['links']})
    edges.extend((i,j,joint_tolerance) for i,j in joints)
    bound=solve(base,edges,graph['minimums'],graph['anchors'])
    if not bound['feasible']:
        return {'status':'linear_constraints_infeasible','deficit_m':bound['maximum_deficit_m'],
                'joint_tolerance_m':joint_tolerance}
    low=bound['lower']-base;high=bound['upper']-base;x=low.copy();rows=[]
    def row(coeff,limit,kind):
        idx=np.array(sorted(coeff),int);w=np.array([coeff[i] for i in idx],float)
        norm=float(np.linalg.norm(w))
        if norm<1e-12:return
        # abs(w @ (base+x)) <= limit
        rows.append((idx,w/norm,-float(w@base[idx])/norm,float(limit)/norm,kind))
    for i,j,cap in edges:row({i:1.,j:-1.},cap,'grade_or_joint')
    sections=[];ends={}
    for section in graph['sections']:
        start=section['start'];n=section['count'];xy=np.asarray(section['xy']);s=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(xy,axis=0),axis=1))]
        if len(s)!=n or s[-1]<=0:raise ValueError('invalid section')
        sections.append((section,s))
        step=min(1.,s[-1]); ends[start]=(s,start,step,0);ends[start+n-1]=(s,start,step,1)
        # Two phases of 1 m curvature estimates; preserve the maximum of
        # original profile and experimental conservative floor per section.
        for spacing in curvature_steps:
            if not np.isfinite(spacing) or spacing<=0:raise ValueError('invalid curvature spacing')
            triples=[];baseline_max=0.
            for phase in (0.,spacing/2.):
                sample=np.arange(phase,s[-1]+1e-9,spacing)
                for a,b,c in zip(sample,sample[1:],sample[2:]):
                    coeff=combine(((1.,station_weights(s,a,start)),(-2.,station_weights(s,b,start)),(1.,station_weights(s,c,start))))
                    baseline_max=max(baseline_max,abs(sum(base[i]*v for i,v in coeff.items())))
                    triples.append(coeff)
            for coeff in triples:row(coeff,max(curvature_floor*spacing**2,baseline_max),f'curvature_{spacing:g}m')
    # Deck-to-approach tangent continuity in addition to shared height.
    deck=graph['sections'][0];deck_ends={deck['start'],deck['start']+deck['count']-1}
    for i,j in joints:
        if not ((i in deck_ends) ^ (j in deck_ends)):continue
        coeffs=[]
        for at in (i,j):
            s,start,step,end=ends[at]
            near=s[-1]-step if end else step
            coeffs.append((1./step,station_weights(s,near,start)));coeffs.append((-1./step,{at:1.}))
        coeff=combine(coeffs);old=abs(sum(base[k]*v for k,v in coeff.items()))
        row(coeff,max(.02,old),'deck_tangent')
    groups=color_rows(rows)
    def residual(x):
        by_kind={}
        for idx,w,center,cap,kind in rows:
            v=max(0.,abs(float(w@x[idx])-center)-cap)
            by_kind[kind]=max(by_kind.get(kind,0.),v)
        by_kind['height_box']=max(0.,float(np.max(low-x)),float(np.max(x-high)))
        return by_kind
    # Cyclic projections (POCS); a failed iterate is returned only as a
    # diagnostic, never as a usable geometry. No optimizer dependency.
    for iteration in range(1,max_iter+1):
        for idx,w,center,cap in groups:
            d=np.sum(w*x[idx],axis=1)-center
            err=d-np.clip(d,-cap,cap)
            np.add.at(x,idx,-err[:,None]*w)
        np.clip(x,low,high,out=x)
        if iteration%50==0 or iteration==max_iter:
            errors=residual(x)
            if max(errors.values())<=tolerance:break
    height=base+x
    # Independent unnormalized checks for bounds, grades and connectors.
    checks={'minimum_lift_m':float(x.min()),'maximum_lift_m':float(x.max()),
            'maximum_anchor_error_m':max((abs(float(height[i])-a) for i,a in graph['anchors']),default=0.),
            'maximum_clearance_shortfall_m':max((max(0.,a-float(height[i])) for i,a in graph['minimums']),default=0.),
            'maximum_edge_excess_m':max((max(0.,abs(float(height[i]-height[j]))-cap) for i,j,cap in edges),default=0.),
            'maximum_joint_mismatch_m':max((abs(float(height[i]-height[j])) for i,j in joints),default=0.)}
    passed=max(errors.values())<=tolerance and checks['maximum_edge_excess_m']<=2*tolerance and checks['maximum_anchor_error_m']<=tolerance and checks['maximum_clearance_shortfall_m']<=tolerance and checks['minimum_lift_m']>=-tolerance
    profiles=[]
    for section,s in sections:
        start=section['start'];ix=slice(start,start+section['count']);u=np.arange(0.,s[-1]+1e-9,1.)
        def metric(z):
            g=np.diff(np.interp(u,s,z));return {'max_grade_pct':float(100*np.max(abs(g),initial=0.)),'max_curvature_m_inv':float(np.max(abs(np.diff(g)),initial=0.))}
        profiles.append({'part':section['part'],'max_lift_m':float(np.max(x[ix])),'original':metric(base[ix]),'smoothed':metric(height[ix])})
    return {'status':'constraints_pass' if passed else 'not_converged_reject','iterations':iteration,'rows':len(rows),'groups':len(groups),
            'joint_tolerance_m':joint_tolerance,'normalized_residuals':errors,'checks':checks,'profiles':profiles,
            'heights':height.tolist() if passed else None}
