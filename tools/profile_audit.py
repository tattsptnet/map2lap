"""V8 candidate: road-level audit independent of the selected lap.
All findings are review candidates, never a request to flatten or join levels.
"""
import math
from collections import defaultdict


def road_material_present(heights, names, expected_kind, height):
    if height is None:
        return None
    prefixes = {'paved': ('1ROAD_',), 'cobble': ('1ROAD_',),
                'dirt': ('1GRAVEL_', '1ROAD_'), 'gravel': ('1GRAVEL_', '1ROAD_')}
    permitted = prefixes.get(expected_kind)
    if permitted is None:
        return None
    # Compare to the sampled collision level, not to an unrelated elevated deck.
    same_level = [str(n) for h,n in zip(heights,names)
                  if '_ground_' in str(n) and abs(float(h)-height) <= .075]
    if any(n.startswith(permitted) for n in same_level):
        return True
    # Ground.SURF_AC maps both DIRT and GRASS to 1GRASS. A prefix cannot
    # establish whether the dirt road was painted or was never generated.
    if expected_kind == 'dirt' and any(n.startswith('1GRASS_') for n in same_level):
        return None
    return False


def profile_audit(profiles, *, transverse_grade=.22, transverse_rise=.30,
                  longitudinal_grade=.25, bend_residual=.12):
    """Detect steep approaches, abrupt grade breaks and transverse distortions.
    Only compare samples belonging to the same mapped road and level. A grade
    is a candidate (some real roads are steep); a constant grade is not a bump.
    """
    groups = {}
    counts = defaultdict(int)
    cross = defaultdict(dict)
    def flag(kind, key, row, rise, grade):
        s, level, x,z,_ = row
        fid,line,lane = key
        bin_key = (kind,fid,line,level,math.floor(s/5))
        result = groups.setdefault(bin_key, {'kind':kind,'feature':fid,'level':level,
                    'samples':0,'rise_m':0.,'grade':0.})
        result['samples'] += 1
        if rise > result['rise_m']:
            result.update(station_m=round(s,3),x=round(x,3),z=round(z,3),
                          rise_m=round(rise,3),grade=round(grade,3),lane=lane)
    def valid(a,b):
        return (a[4] is not None and b[4] is not None and
                a[1] == b[1] and a[1] in ('ground','bridge','tunnel'))
    def run(a,b):
        return math.hypot(a[2]-b[2],a[3]-b[3])
    for key, samples in profiles.items():
        fid,line,lane = key
        rows = sorted(samples.values())
        for row in rows:
            cross[(fid,line,round(row[0],6))][lane] = row
        for a,b in zip(rows,rows[1:]):
            if not valid(a,b) or not .1 <= b[0]-a[0] <= 1.01:
                continue
            d=run(a,b)
            if d < .1: continue
            counts['longitudinal_pairs'] += 1
            dh=abs(b[4]-a[4])
            if dh >= .20 and dh/d > longitudinal_grade:
                flag('steep_road_approach',key,b,dh,dh/d)
        for a,b,c in zip(rows,rows[1:],rows[2:]):
            if not (valid(a,b) and valid(b,c) and .1 <= b[0]-a[0] <= 1.01
                    and .1 <= c[0]-b[0] <= 1.01): continue
            d,e=run(a,b),run(b,c)
            if min(d,e) < .1: continue
            counts['longitudinal_triplets'] += 1
            predicted=(e*a[4]+d*c[4])/(d+e)
            delta=abs(b[4]-predicted)
            grade_change=abs((c[4]-b[4])/e-(b[4]-a[4])/d)
            if delta >= bend_residual:
                flag('abrupt_grade_break',key,b,delta,grade_change)
    for (fid,line,_), row in cross.items():
        # Lane IDs 0/1/2 = left quarter/centre/right quarter;
        # 3/4 = nearer to the left/right outer edge, in that order.
        for i,j in zip((3,0,1,2),(0,1,2,4)):
            a,b=row.get(i),row.get(j)
            if a is None or b is None or not valid(a,b): continue
            d=run(a,b)
            if d < .1: continue
            counts['transverse_pairs'] += 1
            dh=abs(b[4]-a[4])
            if dh >= transverse_rise and dh/d > transverse_grade:
                flag('transverse_height_mismatch',(fid,line,j),b,dh,dh/d)
        for i,j,k in ((3,0,1),(0,1,2),(1,2,4)):
            a,b,c=row.get(i),row.get(j),row.get(k)
            if a is None or b is None or c is None or not (valid(a,b) and valid(b,c)): continue
            d,e=run(a,b),run(b,c)
            if min(d,e)<.1: continue
            counts['transverse_triplets'] += 1
            residual=abs(b[4]-(e*a[4]+d*c[4])/(d+e))
            if residual >= .15:
                flag('transverse_grade_break',(fid,line,j),b,residual,
                     abs((c[4]-b[4])/e-(b[4]-a[4])/d))
    return {'checks':dict(counts),'thresholds':{'transverse_grade':transverse_grade,
            'transverse_rise_m':transverse_rise,'longitudinal_grade':longitudinal_grade,
            'longitudinal_residual_m':bend_residual,'transverse_residual_m':.15},
            'findings':list(groups.values())}
