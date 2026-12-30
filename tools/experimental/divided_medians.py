"""Conservative map-independent divided road median repair at the OBJ stage.
Only explicit opposing paired 2+2 carriageways; no elevation, road width, bridge,
asset or terrain changes. Uncertain sections retain original geometry.
"""
from dataclasses import dataclass
import collections, math, unicodedata, json, zipfile, os, sys, tempfile, shutil, hashlib, re
from pathlib import Path
import numpy as np
from app.paths import ROOT
R=Path(ROOT)/'out/tracks'
ELIGIBLE={'width_review','missing_median_candidate','existing_median_evidence'}
MARGIN=.15
MATERIAL='kerbstone'
# The production measurement modules are imported on demand, avoiding a global
# environment change at generator import time.
measure=road_obstacles=aicorridor=None

def init_measurement():
    global measure,road_obstacles,aicorridor
    if measure is not None:return
    tool_path=str(Path(ROOT)/'tools')
    old=os.environ.get('MAP2LAP_STRICT')
    sys.path.insert(0,tool_path)
    try:
        import measure as m, road_obstacles as ro
        from track import aicorridor as ai
        if Path(m.HERE).resolve()!=Path(ROOT).resolve():raise RuntimeError('Unexpected measurement root')
        measure,road_obstacles,aicorridor=m,ro,ai
    finally:
        sys.path.remove(tool_path)
        if old is None:os.environ.pop('MAP2LAP_STRICT',None)
        else:os.environ['MAP2LAP_STRICT']=old


def normalize(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(s or '').casefold()) if not unicodedata.combining(c)).split())

def explicit_lanes(tags):
    try:
        n=float(tags.get('osm_lanes',tags.get('lanes')))
        return int(n) if math.isfinite(n) and n.is_integer() and 1<=n<=12 else None
    except (ValueError,TypeError,OverflowError):
        return None

@dataclass
class Road:
    key:str
    xy:np.ndarray
    spec:dict
    tags:dict
    structure:bool=False
    def __post_init__(self):
        a=np.asarray(self.xy,float)
        if a.ndim!=2 or a.shape[1]!=2 or len(a)<2 or not np.isfinite(a).all():raise ValueError('bad polyline')
        a=a[np.r_[True,np.linalg.norm(np.diff(a,axis=0),axis=1)>1e-6]]
        if len(a)<2:raise ValueError('zero length')
        self.xy=a;self.dv=np.diff(a,axis=0);self.length=np.linalg.norm(self.dv,axis=1);self.u=self.dv/self.length[:,None]
        self.s=np.r_[0,np.cumsum(self.length)];self.lo=a.min(0);self.hi=a.max(0)
        self.width=float(self.spec['width'])
        if not math.isfinite(self.width) or self.width<=0:raise ValueError('bad width')
        self.direction=self.spec.get('dir',0);self.lanes=explicit_lanes(self.tags)
        self.identity=(normalize(self.tags.get('name')),normalize(self.tags.get('ref',self.tags.get('osm_ref'))))
        self.junction=normalize(self.tags.get('junction',self.tags.get('osm_junction')))
    def eligible(self):
        return bool(any(self.identity) and self.spec.get('oneway') and self.direction in (-1,1) and self.lanes is not None and self.lanes>=2 and self.spec.get('kind') in ('paved','cobble') and not self.spec.get('link') and self.junction not in ('roundabout','circular'))
    def near(self,p,margin):
        return bool(np.all(p>=self.lo-margin) and np.all(p<=self.hi+margin))
    def projections(self,p):
        along=np.sum((p-self.xy[:-1])*self.u,axis=1)
        clipped=np.clip(along,0,self.length);q=self.xy[:-1]+clipped[:,None]*self.u
        return along,clipped,q,np.linalg.norm(q-p,axis=1)
    def sample(self,step):
        # Midpoints of intervals: no doubled endpoint samples, weighted by exact length.
        edges=np.r_[np.arange(0,self.s[-1],step),self.s[-1]]
        for a,b in zip(edges[:-1],edges[1:]):
            if b-a<1e-7:continue
            s=(a+b)/2;i=min(len(self.u)-1,int(np.searchsorted(self.s,s,side='right')-1))
            yield s,self.xy[i]+(s-self.s[i])*self.u[i],self.u[i]*self.direction,b-a

def same_corridor(a,b):
    # Matching name or route ref; conflicting nonempty names are ambiguous.
    an,ar=a.identity;bn,br=b.identity
    return a.spec.get('cls')==b.spec.get('cls') and ((an and an==bn) or (ar and ar==br and not(an and bn and an!=bn)))

def opposite(a,b,p,t,left_hand=False):
    if not b.eligible() or not same_corridor(a,b) or not b.near(p,24):return None
    along,c,q,d=b.projections(p);delta=q-p;n=np.array([-t[1],t[0]])*(-1 if left_hand else 1);side=delta@n
    good=(along>=-.05)&(along<=b.length+.05)&(b.u@t*b.direction<=-math.cos(math.radians(25)))&(side>=d*.95)&(d>=4)&(d<=24)
    if not good.any():return None
    i=int(np.argmin(np.where(good,d,np.inf)))
    return float(d[i]),q[i],float(b.s[i]+c[i])

def connected(a,b):
    if not same_corridor(a,b) or not (a.eligible() and b.eligible()):return False
    astart,aend=(0,-1) if a.direction==1 else (-1,0)
    bstart,bend=(0,-1) if b.direction==1 else (-1,0)
    for x,y,ta,tb in ((a.xy[aend],b.xy[bstart],a.u[-1 if a.direction==1 else 0]*a.direction,b.u[0 if b.direction==1 else -1]*b.direction),(b.xy[bend],a.xy[astart],b.u[-1 if b.direction==1 else 0]*b.direction,a.u[0 if a.direction==1 else -1]*a.direction)):
        if np.linalg.norm(x-y)<=.25 and ta@tb>=math.cos(math.radians(25)):return True
    return False

def obstacle_class(a,b,c,mid,t,reserve=.6,continuation_endcaps=True):
    # Never discard a possible crossing simply because the road name matches.
    if not c.near(mid,c.width/2+reserve/2+.25):return None
    along,_,q,d=c.projections(mid);i=int(np.argmin(d))
    if d[i]>c.width/2+reserve/2+.25:return None
    if c.structure:return 'structure_or_level_review'
    if abs(c.u[i]@t)<math.cos(math.radians(25)):return 'crossing_review'
    if connected(a,c) or connected(b,c):
        # A clipped endpoint produces a fictitious circular width cap beyond the
        # actual mapped continuation. Exclude only in the experimental topology
        # pass; actual pavement and crossing checks must still follow.
        outside=(i==0 and along[i]<-.05) or (i==len(c.length)-1 and along[i]>c.length[i]+.05)
        if not continuation_endcaps and outside:return None
        return 'continuation_width_review'
    return 'other_parallel_or_access_review'

def coverage_at(mid,bands,owners,margin=.3):
    # Source/export side records only. Physical coverage needs a separate KN5 probe.
    for owner,line,width in bands:
        if owner not in owners:continue
        d=np.diff(line,axis=0);n=np.maximum(np.sum(d*d,axis=1),1e-12)
        u=np.clip(np.sum((mid-line[:-1])*d,axis=1)/n,0,1)
        if np.min(np.linalg.norm(mid-line[:-1]-u[:,None]*d,axis=1))<=width/2+margin:return True
    return False

def audit(roads,bands=(),step=2.,reserve=.6,min_lane=2.8,left_hand=False,continuation_endcaps=True):
    if not math.isfinite(step) or step<=0 or not math.isfinite(reserve) or reserve<=0 or not math.isfinite(min_lane) or min_lane<=0:raise ValueError('bad limits')
    eligible=[a for a in roads if a.eligible()];rows=[];unpaired=collections.Counter()
    for a in eligible:
        peers=[b for b in eligible if b.key!=a.key and same_corridor(a,b) and np.all(a.hi+24>=b.lo) and np.all(b.hi+24>=a.lo)]
        local=[c for c in roads if c.key!=a.key and np.all(a.hi+24+c.width/2>=c.lo) and np.all(c.hi+24+c.width/2>=a.lo)]
        for s,p,t,weight in a.sample(step):
            found=[(hit,b) for b in peers if (hit:=opposite(a,b,p,t,left_hand)) is not None]
            found.sort(key=lambda v:(v[0][0],v[1].key))
            if not found:unpaired['unpaired_or_missing_evidence']+=weight;continue
            (gap,q,sb),b=found[0]
            if len(found)>1 and found[1][0][0]-gap<.3:unpaired['ambiguous_peer']+=weight;continue
            # Reciprocal closest pair prevents two roads claiming the same opposite lane.
            tb=b.u[min(len(b.u)-1,int(np.searchsorted(b.s,sb,side='right')-1))]*b.direction
            reciprocal=[(hit,c) for c in eligible if c.key!=b.key and (hit:=opposite(b,c,q,tb,left_hand)) is not None]
            reciprocal.sort(key=lambda v:(v[0][0],v[1].key))
            if not reciprocal or reciprocal[0][1].key!=a.key or (len(reciprocal)>1 and reciprocal[1][0][0]-reciprocal[0][0][0]<.3):
                unpaired['nonreciprocal_or_ambiguous']+=weight;continue
            if a.key>b.key:continue
            axis=(q-p)/gap
            # Use inner edges, not midpoint between centre-lines of unequal widths.
            left=p+axis*a.width/2;right=q-axis*b.width/2;mid=(left+right)/2
            free=gap-(a.width+b.width)/2
            required=(a.lanes+b.lanes)*min_lane/2+reserve
            ob=[(ob,c.key) for c in local if c.key!=b.key and (ob:=obstacle_class(a,b,c,mid,t,reserve,continuation_endcaps))]
            covered=coverage_at(mid,bands,{a.key,b.key}) if free>=0 else False
            if a.structure or b.structure:status='structure_or_level_review'
            elif ob:status='third_road_review'
            elif gap<required or a.width<a.lanes*min_lane or b.width<b.lanes*min_lane:status='insufficient_lane_budget'
            elif free<reserve:status='width_review'
            elif covered:status='existing_median_evidence'
            else:status='missing_median_candidate'
            rows.append(dict(a=a.key,b=b.key,station=s,peer_station=sb,weight=weight,mid=mid.tolist(),centres=[p.tolist(),q.tolist()],widths=[a.width,b.width],lanes=[a.lanes,b.lanes],gap=gap,free=free,status=status,covered=covered,blockers=ob))
    return rows,dict(unpaired)

def pair_key(r):return r['a'],r['b']

def ordered_segments(rows,step=2.):
    groups=collections.defaultdict(list);segments=[]
    for r in rows:groups[pair_key(r)].append(r)
    for rr in groups.values():
        run=[]
        for r in sorted(rr,key=lambda v:v['station']):
            if run and (r['station']-run[-1]['station']>step+.05 or r['status'] not in ELIGIBLE):segments.append(run);run=[]
            if r['status'] in ELIGIBLE:run.append(r)
        if run:segments.append(run)
    return segments

def proposed_join(a,b,roads,step=2.,continuation_endcaps=True):
    if pair_key(a)==pair_key(b):return None
    keys_a=pair_key(a);keys_b=pair_key(b);pa=np.asarray(a['centres'],float);pb0=np.asarray(b['centres'],float)
    options=[]
    for order in ((0,1),(1,0)):
        kb=tuple(keys_b[i] for i in order);pb=pb0[list(order)];m=pb-pa
        if max(np.linalg.norm(m,axis=1))>step*1.5:continue
        if any(not (x==y or connected(roads[x],roads[y])) for x,y in zip(keys_a,kb)):continue
        if any(roads[x].structure for x in set(keys_a+kb)):continue
        # A structure boundary or turn with a markedly rotated cross-section is not a join.
        sa=pa[1]-pa[0];sb=pb[1]-pb[0];na=np.linalg.norm(sa);nb=np.linalg.norm(sb)
        if min(na,nb)<1e-8 or sa@sb<na*nb*math.cos(math.radians(25)):continue
        delta=pb.mean(0)-pa.mean(0);dist=float(np.linalg.norm(delta))
        if dist<.05 or dist>step*1.5 or abs(delta@sa/na)>dist*.35:continue
        if [a['lanes'][i] for i in (0,1)]!=[b['lanes'][i] for i in order]:continue
        lanes=sum(a['lanes']);widths=np.array(a['widths']);wb=np.asarray(b['widths'])[list(order)]
        safe=True
        for f in np.linspace(0,1,max(3,int(np.ceil(dist/.25))+1)):
            p,q=pa+f*m;gap=np.linalg.norm(q-p)
            if gap<lanes*1.4+.9 or np.any((1-f)*widths+f*wb<np.asarray(a['lanes'])*2.8):safe=False;break
            mid=(p+q)/2;t=delta/dist
            for c in roads.values():
                if c.key in keys_a+kb:continue
                if obstacle_class(roads[keys_a[0]],roads[keys_a[1]],c,mid,t,continuation_endcaps=continuation_endcaps):safe=False;break
            if not safe:break
        if safe:options.append((dist,order))
    return options[0] if len(options)==1 else None

def graph(rows,road_list,step=2.,continuation_endcaps=True):
    roads={r.key:r for r in road_list};segments=ordered_segments(rows,step);ends={}
    for i,rs in enumerate(segments):
        if len(rs)<2:continue
        ends[i,0]=rs[0];ends[i,1]=rs[-1]
    choices=collections.defaultdict(list);keys=list(ends)
    for i,x in enumerate(keys):
        for y in keys[i+1:]:
            if x[0]==y[0]:continue
            hit=proposed_join(ends[x],ends[y],roads,step,continuation_endcaps)
            if hit is None:continue
            choices[x].append(y);choices[y].append(x)
    links={x:v[0] for x,v in choices.items() if len(v)==1 and choices[v[0]]==[x]}
    # Each endpoint may match at most one other endpoint. No branch is silently resolved.
    visited=set();chains=[]
    for i in range(len(segments)):
        if i in visited:continue
        comp=[];todo=[i]
        while todo:
            j=todo.pop()
            if j in visited:continue
            visited.add(j);comp.append(j)
            for side in (0,1):
                if (j,side) in links:todo.append(links[j,side][0])
        chains.append(comp)
    return segments,links,chains

def load_roads(name,track_root=R):
    parts=sorted((Path(track_root)/name/'obj/parts').glob('t_*.editor.zip'))
    if not parts:return [],[],0,0
    features={};variants=collections.defaultdict(set);walks={}
    for path in parts:
        with zipfile.ZipFile(path) as z:d=json.loads(z.read('tile.json'))
        for f in d.get('features',[]):
            if f.get('layer')!='roads' or not f.get('spec'):continue
            k=f['id'];features[k]=f;variants[k].add(json.dumps([f['spec'],f['geometry'],f.get('level_ranges')],sort_keys=True))
        for w in d.get('build',{}).get('editor',{}).get('walks',[]):
            if not w.get('median') or len(w.get('pts',[]))<2:continue
            pts=np.asarray(w['pts'],float)[:,:2];key=(str(w.get('fid')),pts.tobytes());walks[key]=(str(w.get('fid')),pts,float(w['w']))
    roads=[];byid=collections.defaultdict(list);bad=0
    for fid,f in features.items():
        if len(variants[fid])!=1:bad+=1;continue
        for i,p in enumerate(f['geometry']):
            if len(p)<2:continue
            try:a=Road(f'{fid}:{i}',np.asarray(p,float)*[1,-1],f['spec'],f['tags'],bool(f.get('level_ranges') or f['tags'].get('bridge') in ('yes','true') or f['tags'].get('tunnel') in ('yes','true')))
            except ValueError:bad+=1;continue
            roads.append(a);byid[fid].append(a.key)
    bands=[]
    for owner,p,w in walks.values():
        for key in byid.get(owner,[owner]):bands.append((key,p,w))
    return roads,bands,bad,len(parts)

def chain_sequence(comp,segments,links):
    ends=[(i,s) for i in comp for s in (0,1) if (i,s) not in links]
    if len(ends)!=2:return None # cyclic or ambiguous; never force an ordering
    pos=min(ends);visited=set();out=[]
    while pos is not None:
        i,s=pos
        if i in visited:return None
        visited.add(i);out.extend(segments[i] if s==0 else reversed(segments[i]));pos=links.get((i,1-s))
    return out if len(visited)==len(comp) else None

def align(prev,row):
    a=np.asarray(prev['centres']);b=np.asarray(row['centres']);flip=np.linalg.norm(a-b[::-1],axis=1).sum()<np.linalg.norm(a-b,axis=1).sum()
    if not flip:return dict(row)
    return dict(row,centres=row['centres'][::-1],widths=row['widths'][::-1],lanes=row['lanes'][::-1])

def corridor_rows(sequence,chain_id):
    out=[];prev=None;station=0.
    for r in sequence:
        current=dict(r,source_pair=list(pair_key(r))) if prev is None else align(prev,dict(r,source_pair=list(pair_key(r))))
        if prev is not None:
            pa=np.asarray(prev['centres']);pb=np.asarray(current['centres']);dist=float(np.linalg.norm((pb-pa).mean(0)))
            if dist<.05:raise ValueError('duplicate section in chain')
            if pair_key(prev)!=pair_key(current):
                # Only graph-approved joins occur here. Reprobe interpolated samples.
                n=max(1,int(np.ceil(dist/.25)))
                if prev['lanes']!=current['lanes']:raise ValueError('lane count changes at join')
                for j in range(1,n):
                    f=j/n;r=dict(current,centres=(pa+f*(pb-pa)).tolist(),widths=((1-f)*np.asarray(prev['widths'])+f*np.asarray(current['widths'])).tolist(),weight=dist/n,status='width_review',chain_id=chain_id,station=station+f*dist)
                    out.append(r)
            station+=dist
        current.update(chain_id=chain_id,station=station);out.append(current);prev=current
    return out

def candidate_runs(rows,physical):
    run=[]
    for r in rows:
        v=physical.get((r['chain_id'],r['station']))
        if v is None or v['physical_status']!='section_candidate_review' or (run and (r['lanes']!=run[-1]['lanes'] or r['station']-run[-1]['station']>2.5)):
            if len(run)>1 and run[-1]['station']-run[0]['station']>=6:yield run
            run=[]
        if v is not None and v['physical_status']=='section_candidate_review':run.append(r)
    if len(run)>1 and run[-1]['station']-run[0]['station']>=6:yield run

def section(row,placement_margin=0.):
    if not np.isfinite(placement_margin) or placement_margin<0:raise ValueError('invalid placement margin')
    p,q=np.asarray(row['centres'],float)*[1,-1];d=q-p;gap=float(np.linalg.norm(d));u=d/gap
    a,b=np.asarray(row['lanes'],float)*1.4
    lo=a+.3+placement_margin;hi=gap-b-.3-placement_margin
    if hi<lo-1e-8:return None
    t=float(np.clip((gap+row['widths'][0]/2-row['widths'][1]/2)/2,lo,hi))
    # full minimal lane widths on each side, not just lane-centres.
    lanea=p+np.linspace(-a,a,1+int(np.ceil(a*2/.35)))[:,None]*u
    laneb=q+np.linspace(-b,b,1+int(np.ceil(b*2/.35)))[:,None]*u
    mid=p+t*u;med=mid+np.linspace(-.3,.3,5)[:,None]*u
    gap_strip=p+np.linspace(a+.025,gap-b-.025,1+int(np.ceil((gap-a-b)/.20)))[:,None]*u
    return np.vstack([p,q,lanea,laneb,gap_strip,med]),len(lanea),len(laneb),mid,u

def road_hits(hit):
    h,n=hit
    return sorted(set(round(float(z),4) for z,k in zip(h,n) if str(k).startswith(('1ROAD_ground','1ROAD_stitch'))))

def nearest(values,z):
    return min(values,key=lambda y:abs(y-z)) if values else None

def check(row,sec,hits,ob):
    points,na,nb,mid,u=sec;ss=[road_hits(h) for h in hits];a,b=ss[:2]
    result=dict(row,placement_mid_ac=mid.tolist())
    if len(a)!=1 or len(b)!=1 or abs(a[0]-b[0])>.35:result['physical_status']='centre_level_review';return result
    za,zb=a[0],b[0];aa=ss[2:2+na];bb=ss[2+na:2+na+nb];med=ss[-5:]
    la=[nearest(v,za) for v in aa];lb=[nearest(v,zb) for v in bb];mm=[nearest(v,(za+zb)/2) for v in med]
    if any(v is None or abs(v-z)>.35 for seq,z in ((la,za),(lb,zb)) for v in seq):result['physical_status']='lane_surface_review';return result
    base=np.array(la+lb);object_heights=[]
    for i,((h,n),z) in enumerate(zip(ob[2:2+na+nb],base)):
        if any(.055<float(v)-z<2.8 for v in h):object_heights.append(i)
    if object_heights:result['physical_status']='lane_obstacle_review';result['lane_obstacle_samples']=len(object_heights);return result
    if any(v is None or abs(v-(za+zb)/2)>.35 for v in mm):result['physical_status']='median_unpaved_or_level_review';return result
    if np.ptp(mm)>.10:result['physical_status']='median_crossfall_review';return result
    contacts=[]
    # Reject a second median anywhere between protected lane envelopes.
    for hit, (hh,nn) in zip(ss[2+na+nb:-5],ob[2+na+nb:-5]):
        z=nearest(hit,(za+zb)/2)
        if z is None:continue
        for v,k in zip(hh,nn):
            if .055 <= float(v)-z <= .30:contacts.append(str(k))
    for (h,n),z in zip(ob[-5:],mm):
        for v,k in zip(h,n):
            if -.03<=float(v)-z<=.25:contacts.append(str(k))
    if contacts:result['physical_status']='physical_median_or_other_contact';result['contact_meshes']=sorted(set(contacts));return result
    result.update(physical_status='section_candidate_review',median_y=mm,centre_y=[za,zb],lane_probe_count=len(la)+len(lb))
    return result

def evaluate_rows(rows,target,path,placement_margin=0.):
    eligible=[x for x in rows if x['status'] in ('width_review','missing_median_candidate','existing_median_evidence')]
    groups=collections.defaultdict(list)
    for x in eligible:
        if (s:=section(x,placement_margin)) is not None:groups[tuple(np.floor(s[3]/128).astype(int))].append((x,s))
    result=[];counts=collections.Counter()
    for key,rs in sorted(groups.items()):
        q=np.concatenate([s[0] for _,s in rs]);box=tuple(np.r_[q.min(0)-1,q.max(0)+1]);ob=[]
        (tri,_,names),_,_=measure._track_parts(target,box,obstacles=ob,kn5_path=str(path) if path else None)
        oh=np.concatenate([t for _,t in ob]) if ob else np.zeros((0,3,3));on=np.concatenate([np.full(len(t),n,object) for n,t in ob]) if ob else np.zeros(0,object)
        hits=measure._heights(tri,np.asarray(names),q[:,0],q[:,1]);obs=measure._heights(oh,on,q[:,0],q[:,1]);i=0
        for row,s in rs:
            j=i+len(s[0]);v=check(row,s,hits[i:j],obs[i:j]);i=j;result.append(v);counts[v['physical_status']]+=v['weight']
        print('Cell',key,'sections',len(rs),flush=True)
    return result,counts

def dense(run,placement_margin=0.):
    s=np.array([r['station'] for r in run]);cs=np.array([r['centres'] for r in run])
    widths=np.asarray([r['widths'] for r in run],float)
    if any(r['lanes']!=run[0]['lanes'] for r in run):raise ValueError('lane count changes inside run')
    # Preserve the source-pair geometry; interpolate only adjacent sections.
    # Subdivide each original interval, rather than unioning an unrelated
    # global grid with knots (which can introduce near-zero mesh segments).
    if np.any(np.diff(s)<.05):raise ValueError('station spacing below mesh minimum')
    t=np.r_[np.concatenate([np.linspace(a,b,max(1,int(np.ceil((b-a)/.25-1e-9)))+1)[:-1] for a,b in zip(s[:-1],s[1:])]),s[-1]]
    for a in t:
        row=dict(run[0],station=float(a),centres=[[float(np.interp(a,s,cs[:,i,j])) for j in range(2)] for i in range(2)],widths=[float(np.interp(a,s,widths[:,i])) for i in range(2)])
        sec=section(row,placement_margin)
        if sec is None:raise ValueError('infeasible interpolated section')
        yield row,sec

def prism_test(floor,triangles,low=.015,high=.20):
    # A true triangle/prism test; catches vertical triangles missed by vertical height rays.
    if not len(triangles):return 0
    lo=floor.min(1);hi=floor.max(1);lo[:,1]+=low;hi[:,1]+=high
    tl=triangles.min(1);th=triangles.max(1);count=0
    for i,f in enumerate(floor):
        ids=np.flatnonzero(np.all((tl<=hi[i])&(th>=lo[i]),axis=1))
        if not len(ids):continue
        hits,_=aicorridor.prism_contacts(np.broadcast_to(f,(len(ids),3,3)),triangles[ids],low,high)
        count+=len(hits)
    return count

def evaluate(run,track,path,placement_margin=0.):
    source=list(dense(run,placement_margin));q=np.concatenate([s[0] for _,s in source]);box=tuple(np.r_[q.min(0)-1,q.max(0)+1]);obs=[]
    (tri,_,names),_,_=measure._track_parts(track,box,obstacles=obs,kn5_path=str(path) if path else None)
    ot=np.concatenate([t for _,t in obs]) if obs else np.zeros((0,3,3));on=np.concatenate([np.full(len(t),n,object) for n,t in obs]) if obs else np.zeros(0,object)
    h=measure._heights(tri,np.asarray(names),q[:,0],q[:,1]);o=measure._heights(ot,on,q[:,0],q[:,1]);stations=[];rows=[];status=collections.Counter();idx=0
    for row,s in source:
        end=idx+len(s[0]);item=check(row,s,h[idx:end],o[idx:end]);status[item['physical_status']]+=1;idx=end
        if item['physical_status']!='section_candidate_review':continue
        p=s[0][-5:]
        rows.append([[p[0,0],item['median_y'][0],p[0,1]],[p[-1,0],item['median_y'][-1],p[-1,1]]]);stations.append(row['station'])
    report={'pair':[run[0]['a'],run[0]['b']],'first':run[0]['station'],'last':run[-1]['station'],'status':'review','samples':len(source),'section_counts':dict(status)}
    if len(rows)!=len(source):return report
    r=np.asarray(rows);m=r.mean(1);length=float(np.linalg.norm(np.diff(m[:,[0,2]],axis=0),axis=1).sum());report['length_m']=length
    try:v,t=slab(r)
    except ValueError as e:report['reason']=str(e);return report
    f=road_obstacles._ribbon(np.asarray(stations),r,np.broadcast_to([-.3,.3],(len(r),2)))[:,:,:3]
    conflicts=[]
    for name,tt in obs:
        n=prism_test(f,tt)
        if n:conflicts.append([name,n])
    report['contacts']=conflicts
    if conflicts:return report
    report.update(status='dense_candidate_review',vertices=v.tolist(),triangles=t.tolist(),tile_reach_review=length>80)
    return report

def lane_probe_gate(candidate,rows):
    v=np.asarray(candidate['vertices']);t=np.asarray(candidate['triangles']);tri=v[t];lo=v[:,[0,2]].min(0);hi=v[:,[0,2]].max(0)
    points=[];owners=[]
    for r in rows:
        s=section(r)
        if s is None:continue
        q=s[0][2:2+s[1]+s[2]]
        valid=np.all((q>=lo-.001)&(q<=hi+.001),axis=1)
        points.extend(q[valid]);owners.extend([(r['a'],r['b'],r['station'])]*int(valid.sum()))
    if not points:return []
    p=np.asarray(points);hits=measure._heights(tri,np.full(len(tri),'candidate',object),p[:,0],p[:,1]);return sorted(set(owners[i] for i,h in enumerate(hits) if len(h[0])))

def slab(rows,height=.14,sink=.025):
    """Rows: N x 2 x 3, left and right pavement edge positions at proposed curb width.
    Returns closed surface (vertices, triangles); rejects twist, gaps and malformed rows.
    """
    q=np.asarray(rows,float)
    if q.ndim!=3 or q.shape[1:]!=(2,3) or len(q)<2 or not np.isfinite(q).all():raise ValueError('bad rows')
    if not .05<=height<=.25 or not 0<sink<.10:raise ValueError('bad height')
    span=q[:,1][:,[0,2]]-q[:,0][:,[0,2]];w=np.linalg.norm(span,axis=1);mid=q.mean(1);ds=np.linalg.norm(np.diff(mid[:,[0,2]],axis=0),axis=1)
    if np.any((w<.55)|(w>.65)) or np.any((ds<.05)|(ds>1.55)):raise ValueError('width or spacing')
    if np.any(np.sum(span[1:]*span[:-1],axis=1)<=0):raise ValueError('twisted rows')
    if np.any(abs(np.diff(mid[:,1]))>.15*ds):raise ValueError('excessive local along-slab slope')
    bottom=q.copy();bottom[:,:,1]-=sink;top=q.copy();top[:,:,1]+=height;v=np.concatenate([bottom,top],axis=1).reshape(-1,3);faces=[]
    for i in range(len(q)-1):
        a=i*4;b=a+4
        # Four quad faces, paired triangles; road below unchanged.
        for i0,i1 in ((0,1),(1,3),(3,2),(2,0)):
            faces.extend(((a+i0,a+i1,b+i1),(a+i0,b+i1,b+i0)))
    faces.extend(((0,2,3),(0,3,1)));a=(len(q)-1)*4;faces.extend(((a,a+1,a+3),(a,a+3,a+2)))
    t=np.asarray(faces,int)
    # The road-axis direction may be either way in AC; normalize closed mesh orientation.
    p=v[t];signed=float(np.sum(np.einsum('ij,ij->i',p[:,0],np.cross(p[:,1],p[:,2])))/6)
    if signed<0:t=t[:,[0,2,1]];signed=-signed
    if signed<=1e-8:raise ValueError('degenerate volume')
    return v,t

def block(name,v,t):
    v=np.round(np.asarray(v,float),3);t=np.asarray(t,int)
    if not name.startswith(('1KERB_walkcol_v84median_','nocol_walk_v84median_')) or v.ndim!=2 or v.shape[1]!=3 or t.ndim!=2 or t.shape[1]!=3 or not np.isfinite(v).all() or t.min()<0 or t.max()>=len(v):raise ValueError('Invalid slab')
    normals=np.cross(v[t[:,1]]-v[t[:,0]],v[t[:,2]]-v[t[:,0]])
    if np.any(np.linalg.norm(normals,axis=1)<1e-8):raise ValueError('Degenerate rounded triangle')
    if not np.all(normals[np.all(t%4>=2,axis=1),1]>0):raise ValueError('Wrong top normal')
    n=len(v);lines=[f'o {name}',f'usemtl {MATERIAL}']
    lines.extend('v %.3f %.3f %.3f'%tuple(p) for p in v)
    # Texture coordinates in metres, with offset to limit float magnitudes.
    uv=v[:,[0,2]]-v[0,[0,2]];lines.extend('vt %.3f %.3f'%tuple(p) for p in uv)
    lines.extend('f '+' '.join(f'{j-n}/{j-n}' for j in row) for row in t)
    return ('\n'.join(lines)+'\n').encode(),dict(name=name,material=MATERIAL,role='walkcol' if name.startswith('1KERB_') else 'walk',bounds=[v.min(0).tolist(),v.max(0).tolist()],triangles=len(t))

def append_tile(src,dst,runs):
    src=Path(src);dst=Path(dst);ed=src.with_suffix('.editor.zip');edout=dst.with_suffix('.editor.zip');side=dst.with_suffix('.objects.json')
    if any(p.exists() for p in (dst,side,edout)):raise FileExistsError(dst)
    raw=src.read_bytes();new=[];facts=[]
    with zipfile.ZipFile(ed) as z:
        meta=json.loads(z.read('tile.json'));names={f['name'] for f in meta['meshes']}
        for name,v,t in runs:
            if name in names or ('o '+name+'\n').encode() in raw:raise ValueError('Duplicate slab')
            b,f=block(name,v,t);new.append(b);facts.append(f);names.add(name)
        meta['meshes'].extend(facts)
        with zipfile.ZipFile(edout,'x') as out:
            for info in z.infolist():out.writestr(info,json.dumps(meta,ensure_ascii=False).encode() if info.filename=='tile.json' else z.read(info.filename))
    dst.write_bytes(raw+(b'' if raw.endswith(b'\n') else b'\n')+b''.join(new));side.write_bytes(src.with_suffix('.objects.json').read_bytes())
    return facts

def chunks(vertices,triangles,limit=35.):
    v=np.asarray(vertices,float);t=np.asarray(triangles,int);rows=v.reshape(-1,4,3);m=rows.mean(1)[:,[0,2]]
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(m,axis=0),axis=1))]
    cuts=[0];a=0
    while a<len(rows)-1:
        b=min(len(rows)-1,max(a+1,int(np.searchsorted(s,s[a]+limit,side='right')-1)))
        cuts.append(b);a=b
    # Assign every input face exactly once. Shared seam coordinates are identical.
    owner=np.searchsorted(cuts[1:],(t//4).min(1),side='right');owner=np.minimum(owner,len(cuts)-2)
    for i,(a,b) in enumerate(zip(cuts[:-1],cuts[1:])):
        z=t[owner==i]-a*4;w=v[4*a:4*(b+1)]
        if z.min()<0 or z.max()>=len(w):raise ValueError('face crosses chunk boundary')
        yield w,z

def groups(runs,protect=(),first_id=2000):
    out=collections.defaultdict(list);length=0.;excluded=0.;midlines=[]
    for r in runs:
        if r['status']!='dense_candidate_review':continue
        v=np.asarray(r['vertices'],float);t=np.asarray(r['triangles'],int)
        xy=v[:,[0,2]];lo=xy.min(0);hi=xy.max(0)
        if any(np.all(hi>=np.asarray(b[:2])) and np.all(lo<=np.asarray(b[2:])) for b in protect):
            excluded+=r['length_m'];continue
        mid=v.reshape(-1,4,3).mean(1)[:,[0,2]]
        for old in midlines:
            # Dense station spacing <=.25 m, reject even near duplicate centerline.
            if np.min(np.linalg.norm(mid[:,None,:]-old[None,:,:],axis=2))<.7:raise ValueError('overlapping candidate runs')
        midlines.append(mid)
        for w,z in chunks(v,t):
            center=(w.min(0)+w.max(0))/2;x,y=math.floor(center[0]/256),math.floor(-center[2]/256)
            if np.max(np.linalg.norm(w[:,[0,2]]-center[[0,2]],axis=1))>25:raise ValueError('unexpected chunk reach')
            for prefix in ('1KERB_walkcol','nocol_walk'):
                n=f'{prefix}_v84median_{first_id}_{x}_{y}';block(n,w,z);out[f't_{x}_{y}'].append((n,w,z))
            first_id+=1
        length+=r['length_m']
    return dict(out),length,excluded

def plan(track,log=print,track_root=R):
    init_measurement()
    if Path(track_root).resolve()!=R.resolve():raise ValueError("Measurement requires the installed track root")
    root=Path(track_root);anchor=json.loads((root/track/'tiles/anchor.json').read_text(encoding='utf-8'));rules=anchor.get('rules') or {};left_hand=bool(rules.get('left_hand',False));roads,bands,bad,tiles=load_roads(track,root)
    if not tiles:raise ValueError('No geographic road facts available')
    raw,_=audit(roads,bands,left_hand=left_hand,continuation_endcaps=False)
    # Exactly two explicitly mapped lanes per direction, reciprocal parallel
    # one-way carriageways. Never infer a divider from the count of one way alone.
    rows=[r for r in raw if r['lanes']==[2,2]]
    segments,links,chains=graph(rows,roads,continuation_endcaps=False);seqs=[];reasons=collections.Counter()
    for i,comp in enumerate(chains):
        seq=chain_sequence(comp,segments,links)
        if seq is None:reasons['ambiguous_chain']+=1;continue
        try: seqs.append(corridor_rows(seq,i))
        except ValueError:reasons['invalid_chain']+=1
    all_sections=[r for s in seqs for r in s];actual,_=evaluate_rows(all_sections,track,None,MARGIN);physical={(r['chain_id'],r['station']):r for r in actual};candidates=[]
    for seq in seqs:
        for run in candidate_runs(seq,physical):
            try: c=evaluate(run,track,None,MARGIN)
            except ValueError:reasons['invalid_dense_geometry']+=1;continue
            if c['status']!='dense_candidate_review':reasons['dense_review']+=1;continue
            if lane_probe_gate(c,rows+all_sections):reasons['lane_projection_reject']+=1;continue
            c['source_pairs']=sorted(set(tuple(r['source_pair']) for r in run));c['chain_id']=run[0]['chain_id'];candidates.append(c);log(f'Divided-road median: {c["length_m"]:.1f} m verified candidate')
    # Unique nonoverlapping physical meshes and ownership for the entire map.
    meshes,length,excluded=groups(candidates,first_id=10000)
    result=dict(track=track,tiles=tiles,eligible_sections=len(rows),excluded_source_variants=bad,joins=len(links)//2,chains=len(chains),candidate_count=len(candidates),candidate_m=length,mesh_nodes=sum(map(len,meshes.values())),reasons=dict(reasons),physical_status_counts=dict(collections.Counter(r['physical_status'] for r in actual)),candidates=candidates)
    return result,meshes


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def verify_staged(src,dst,expected):
    """Verify unchanged original bytes, unchanged editor data and exact appended mesh metadata."""
    with src.open('rb') as a,dst.open('rb') as b:
        while data:=a.read(1024*1024):
            if b.read(len(data))!=data:raise RuntimeError('Original OBJ changed')
        tail=b.read()
        if not tail.strip():raise RuntimeError('Missing appended mesh')
    if sha(src.with_suffix('.objects.json'))!=sha(dst.with_suffix('.objects.json')):raise RuntimeError('Object sidecar changed')
    with zipfile.ZipFile(src.with_suffix('.editor.zip')) as a,zipfile.ZipFile(dst.with_suffix('.editor.zip')) as b:
        if a.namelist()!=b.namelist():raise RuntimeError('Editor archive members changed')
        for name in a.namelist():
            if name!='tile.json' and a.read(name)!=b.read(name):raise RuntimeError('Editor mask changed')
        orig=json.loads(a.read('tile.json'));new=json.loads(b.read('tile.json'));before=orig.pop('meshes');after=new.pop('meshes')
        if orig!=new or after[:len(before)]!=before or after[len(before):]!=expected:raise RuntimeError('Editor mesh inventory changed')
    # The actual encoded new faces are reconstructed deterministically by block().
    return True


def apply_groups(parts,mesh_groups,log=print):
    """Stage all parts, validate, then commit with rollback if the replacement fails.
    Operates only on the supplied current build parts, never an installed game track.
    """
    parts=Path(parts).resolve(); mapping={}
    for tile,meshes in mesh_groups.items():
        if not re.fullmatch(r't_-?\d+_-?\d+',tile):raise ValueError('Unsafe tile key')
        src=parts/(tile+'.obj')
        if not all(src.with_suffix(s).is_file() for s in ('.obj','.editor.zip','.objects.json')):raise FileNotFoundError(src)
        mapping[tile]=(src,meshes)
    if not mapping:return 0
    with tempfile.TemporaryDirectory(prefix='.median-stage-',dir=parts.parent) as tmp:
        stage=Path(tmp)/'stage';backup=Path(tmp)/'backup';stage.mkdir();backup.mkdir(); staged=[]
        for tile,(src,meshes) in sorted(mapping.items()):
            dst=stage/src.name;expected=append_tile(src,dst,meshes);verify_staged(src,dst,expected)
            # Independently verify the exact appended bytes for every generated node.
            payload=b''.join(block(n,v,t)[0] for n,v,t in meshes)
            with dst.open('rb') as f:f.seek(-len(payload),2);assert f.read()==payload
            for s in ('.obj','.editor.zip','.objects.json'):
                a=src.with_suffix(s);b=dst.with_suffix(s);c=backup/a.name
                shutil.copy2(a,c);staged.append((a,b,c,sha(a)))
        if any(sha(a)!=fingerprint for a,b,c,fingerprint in staged):raise RuntimeError('Original changed during staging')
        committed=[]
        try:
            for a,b,c,_ in staged:os.replace(b,a);committed.append((a,c))
        except BaseException:
            for a,c in reversed(committed):os.replace(c,a)
            raise
    count=sum(map(len,mesh_groups.values()));log(f'Divided-road median: appended {count} validated mesh nodes across {len(mapping)} tiles');return count


def run(work,log=print):
    """Production hook. The report lists review cases; no global clearance claim."""
    work=Path(work).resolve()
    if work.parent!=R.resolve():raise ValueError('Not a current build directory')
    report,meshes=plan(work.name,log)
    # Reject any entire candidate if its owner tile is absent at the map boundary.
    keep=[];missing=0
    for candidate in report['candidates']:
        g,_,_=groups([candidate],first_id=10000)
        if all((work/'obj/parts'/(tile+'.obj')).is_file() for tile in g):keep.append(candidate)
        else:missing+=1
    meshes,length,_=groups(keep,first_id=10000)
    nodes=apply_groups(work/'obj/parts',meshes,log)
    report.update(applied_m=length,applied_mesh_nodes=nodes,excluded_missing_owner=missing,status='obj_applied_review')
    report.pop('candidates',None)
    (work/'divided_median_report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    return nodes
