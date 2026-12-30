"""Pure, guarded bridge-network candidate solver. No filesystem or mesh effects."""
import copy
import numpy as np
from v83_smooth_lift import smooth
from v83_constrained_hermite import basis, fit


def station(section):
    xy = np.asarray(section['xy'], float)
    if xy.shape != (section['count'], 2) or not np.isfinite(xy).all():
        raise ValueError('invalid section coordinates')
    d = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    if not len(d) or np.any(d <= 1e-8):
        raise ValueError('degenerate section')
    return np.r_[0., np.cumsum(d)]


def normalize(graph, road_lift):
    """Convert physical deck geodetic heights to pre-lift plan convention."""
    if graph.get('height_convention') is not None:
        raise ValueError('graph convention already specified')
    if not np.isfinite(road_lift) or not 0 <= road_lift <= .25:
        raise ValueError('invalid road lift')
    g = copy.deepcopy(graph)
    base = np.asarray(g['base'], float)
    if base.ndim != 1 or not len(base) or not np.isfinite(base).all():
        raise ValueError('invalid base')
    sections = g['sections']
    if not sections or not sections[0]['part'].startswith('deck:') or any(s['part'].startswith('deck:') for s in sections[1:]):
        raise ValueError('exactly one deck required')
    at = 0
    ends = set()
    for sec in sections:
        if sec['start'] != at or not isinstance(sec['count'], int):
            raise ValueError('invalid section partition')
        station(sec)
        ends.update((at, at + sec['count'] - 1))
        at += sec['count']
    if at != len(base):
        raise ValueError('incomplete section partition')
    n = sections[0]['count']
    def index(i):
        if not isinstance(i, int) or not 0 <= i < len(base):
            raise ValueError('invalid node index')
    for i, j, cap in g['edges'] + g['links']:
        index(i); index(j)
        if i == j or not np.isfinite(cap) or cap < 0:
            raise ValueError('invalid connection')
    for i, j, _ in g['links']:
        if i not in ends or j not in ends:
            raise ValueError('nonterminal join')
    for field in ('minimums', 'anchors'):
        for i, h in g[field]:
            index(i)
            if not np.isfinite(h):
                raise ValueError('invalid height')
        g[field] = [[i, h - (road_lift if i < n else 0.)] for i, h in g[field]]
    base[:n] -= road_lift
    g['base'] = base.tolist()
    g['height_convention'] = 'geodetic_before_road_lift'
    return g


def solve_bridge_graph(graph, road_lift=.04, *, max_iter=12000):
    g = normalize(graph, road_lift)
    old = np.asarray(g['base']); sec = g['sections'][0]; s = station(sec); n = len(s)
    if all(old[i] >= h - 1e-7 for i, h in g['minimums']):
        return {'status': 'not_needed'}
    r = smooth(g, curvature_steps=(1., .5, .25), max_iter=max_iter)
    if r['status'] != 'constraints_pass':
        return {'status': 'reject_graph', 'graph_result': r}
    h = np.asarray(r['heights']); base = old[:n]; initial = h[:n]; slopes = []
    for end in (0, n-1):
        peers = {j if i == end else i for i, j, _ in g['links'] if end in (i, j)}
        if len(peers) != 1:
            return {'status': 'reject_ambiguous_deck_join'}
        k = peers.pop()
        part = next((p for p in g['sections'][1:] if k in (p['start'], p['start'] + p['count'] - 1)), None)
        if part is None:
            return {'status': 'reject_ambiguous_deck_join'}
        ss = station(part); d = min(1., ss[-1], s[-1]); at_start = k == part['start']
        sl = slice(part['start'], part['start'] + part['count'])
        def outward(z):
            return (np.interp(d, ss, z)-z[0])/d if at_start else (np.interp(ss[-1]-d, ss, z)-z[-1])/d
        old_deck = (np.interp(d,s,base)-base[0])/d if end == 0 else (np.interp(s[-1]-d,s,base)-base[-1])/d
        slopes.append((outward(h[sl])*(-1 if end == 0 else 1), max(.02, abs(old_deck+outward(old[sl])))))
    grade_cap = float(np.max(abs(np.diff(base)/np.diff(s))))
    curve_cap = max(.015, max(float(np.max(abs(np.diff(np.interp(np.arange(p,s[-1],1.),s,base),2)),initial=0.)) for p in (0.,.25,.5,.75)))
    minimums = [(s[i],v) for i,v in g['minimums'] if i<n]
    edges = [(i,j,c) for i,j,c in g['edges'] if i<n and j<n]
    attempts = []
    for spacing in (4.,2.,1.):
        knots = np.linspace(0,s[-1],int(np.ceil(s[-1]/spacing))+1)
        result = fit(knots,s,base,initial,initial[[0,-1]],slopes,minimums,grade_cap=grade_cap,curve_cap=curve_cap,local_edges=edges)
        controls = result.pop('controls'); offset = result['offset']; new = h.copy()
        new[:n] = basis(knots,s)@controls+offset
        grid = np.unique(np.r_[s,np.arange(0.,s[-1],.02),s[-1]])
        z = basis(knots,grid)@controls+offset
        lift = z-np.interp(grid,s,base)
        checks = {'min_lift_m': min(float(lift.min()),float((new-old).min())),
                  'max_lift_m': max(float(lift.max()),float((new-old).max())),
                  'joint_error_m': max((abs(new[i]-new[j]) for i,j,_ in g['links']),default=0.),
                  'anchor_error_m': max((abs(new[i]-v) for i,v in g['anchors']),default=0.),
                  'clearance_shortfall_m': max((max(0.,v-new[i]) for i,v in g['minimums']),default=0.),
                  'edge_excess_m': max((max(0.,abs(new[i]-new[j])-c) for i,j,c in g['edges']),default=0.),
                  'deck_grade': float(np.max(abs(basis(knots,grid,1)@controls))),
                  'deck_curvature': float(np.max(abs(basis(knots,grid,2)@controls)))}
        attempts.append({'spacing_m':spacing, 'fit':result, 'checks':checks})
        if (result['status']=='pass' and checks['min_lift_m']>=-2e-5 and checks['max_lift_m']<=8.00002
                and max(checks[k] for k in ('joint_error_m','anchor_error_m','clearance_shortfall_m','edge_excess_m'))<=2e-5
                and checks['deck_grade']<=grade_cap+2e-5 and checks['deck_curvature']<=curve_cap+2e-5):
            return {'status':'candidate_pass', 'graph':g, 'heights':new.tolist(), 'road_lift':road_lift,
                    'deck':{'knots':knots.tolist(),'control_values':controls.tolist(),'offset':offset},
                    'grade_cap':grade_cap,'curve_cap':curve_cap,'attempts':attempts}
    return {'status':'reject_cubic', 'attempts':attempts}
