"""Conservative height feasibility for a connected deck/approach network.

Each edge limits absolute height difference (grade times horizontal length).
Coincident *mapped* connections may be linked with a zero-length constraint.
All output is lift-only. This is a feasibility bound, not a smoothed road or
an earthworks solution; a feasible bound still needs geometry validation.
"""
import heapq
import numpy as np


def _upper_envelope(values,adj):
    out=np.asarray(values,dtype=float).copy()
    origin=np.arange(len(out),dtype=int)
    heap=[(-float(v),i) for i,v in enumerate(out) if np.isfinite(v)]
    heapq.heapify(heap)
    while heap:
        value,i=heapq.heappop(heap);value=-value
        if value<out[i]-1e-10:continue
        for j,cost in adj[i]:
            proposed=value-cost
            if proposed>out[j]+1e-10:
                out[j]=proposed;origin[j]=origin[i];heapq.heappush(heap,(-proposed,j))
    return out,origin


def solve(base, edges, minimums=(), anchors=(), max_raise_m=8.):
    """Return minimal feasible lift profile or an explicit infeasibility.

    `edges`: (i,j,max_change_m), minimums and anchors: (i,absolute_height_m).
    The result is exact for these difference constraints; no expensive optimizer
    or new dependencies. A minimum crossing height propagates along the whole
    connected approach until a fixed map junction forbids it.
    """
    base=np.asarray(base,dtype=float)
    if base.ndim!=1 or not len(base) or not np.isfinite(base).all():raise ValueError('invalid base')
    if not np.isfinite(max_raise_m) or max_raise_m<0:raise ValueError('invalid lift cap')
    adj=[[] for _ in base]; lower=base.copy(); cap=base+max_raise_m
    for i,j,cost in edges:
        if not (0<=i<len(base) and 0<=j<len(base)) or not np.isfinite(cost) or cost<0:raise ValueError('invalid edge')
        adj[i].append((j,float(cost)));adj[j].append((i,float(cost)))
    for i,h in minimums:
        if not 0<=i<len(base) or not np.isfinite(h):raise ValueError('invalid lower bound')
        lower[i]=max(lower[i],h)
    for i,h in anchors:
        if not 0<=i<len(base) or not np.isfinite(h):raise ValueError('invalid anchor')
        lower[i]=max(lower[i],h);cap[i]=min(cap[i],h)
    lo,lower_origin=_upper_envelope(lower,adj)
    neg_hi,upper_origin=_upper_envelope(-cap,adj);hi=-neg_hi
    diff=lo-hi; worst=int(np.argmax(diff)); feasible=bool(diff[worst]<=1e-7)
    return {'feasible':feasible,'lower':lo,'upper':hi,'lower_origin':lower_origin,'upper_origin':upper_origin,'worst_index':worst,
            'maximum_deficit_m':max(0.,float(diff[worst])),
            'height':lo if feasible else None}
