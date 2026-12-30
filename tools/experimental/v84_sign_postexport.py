"""Post-export speed sign clearance; edits only owned sign faces, never re-generates pavement.
Conservative: refuse unknown ownership, malformed/split geometry and source-ownership conflicts.
Source OBJ and sidecars are immutable; output must be new.
"""
from pathlib import Path
import json,zipfile,collections,hashlib
import numpy as np
from v84_sign_clearance import classify

PREFIX='nocol_signs_'

def sections(raw):
    chunks=[];cur=[];name=None
    for line in raw.splitlines(keepends=True):
        if line.startswith(b'o '):
            if cur:chunks.append((name,cur))
            name=line.split()[1].decode();cur=[]
        cur.append(line)
    if cur:chunks.append((name,cur))
    names=[n for n,_ in chunks if n is not None]
    if len(names)!=len(set(names)):raise ValueError('Duplicate OBJ object name')
    return chunks

def runs_of(owners):
    if not len(owners):return []
    a=np.r_[0,np.flatnonzero(owners[1:]!=owners[:-1])+1];return [[int(owners[i]),int(i),int(j-i)] for i,j in zip(a,np.r_[a[1:],len(owners)])]

def unpack(runs,n):
    a=np.full(n,-2,dtype=int)
    for i,start,count in runs:
        if start<0 or count<=0 or start+count>n or np.any(a[start:start+count]!=-2):raise ValueError('Invalid ownership span')
        a[start:start+count]=i
    if np.any(a==-2):raise ValueError('Incomplete ownership')
    return a

def local_faces(lines):
    # Native writer uses relative OBJ indices only, each section owns all its vertices/UVs/normals.
    nv=nt=nn=0;faces=[]
    for i,line in enumerate(lines):
        if line.startswith(b'v '):nv+=1
        elif line.startswith(b'vt '):nt+=1
        elif line.startswith(b'vn '):nn+=1
        elif line.startswith(b'f '):
            for v in line.split()[1:]:
                for x,n in zip(v.split(b'/'),(nv,nt,nn)):
                    if not -n<=int(x)<0:raise ValueError('Nonlocal index in sign section')
            faces.append(i)
    return faces

def plan(src):
    from track import obj_to_kn5
    src=Path(src);data=json.loads(src.with_suffix('.objects.json').read_text(encoding='utf-8'));obj=obj_to_kn5.read_obj(str(src));road=[p[t] for n,(_,p,_,t) in obj.items() if n.startswith('1ROAD_ground')];tri=np.concatenate(road) if road else np.empty((0,3,3));results={}
    for i,(k,s,p) in enumerate(zip(data['kinds'],data['sorts'],data['at'])):
        if k=='road sign' and s=='speeds':results[i]=classify(p,tri)
    remove={i for i,(s,n) in results.items() if s=='intrusion_candidate'};raw=src.read_bytes();chunks=sections(raw);by={n:c for n,c in chunks};new={};counts={};facts={};changed=set();removed=collections.Counter();retained=collections.Counter()
    for base,runs in list(data['meshes'].items()):
        if not base.startswith(PREFIX):continue
        names=[];k=0
        while (n:=base if k==0 else f'{base}_{k}') in by:names.append(n);k+=1
        if not names:raise ValueError('Missing sign object '+base)
        n=sum(len(obj[name][3]) for name in names);owners=unpack(runs,n)
        if np.any(owners>=len(data['kinds'])) or np.any(owners< -1):raise ValueError('Out of range owner')
        keep=~np.isin(owners,list(remove));retained.update(owners[keep]);removed.update(owners[~keep])
        if keep.all():continue
        changed.add(base);at=0;part=0;meshpts=[]
        for name in names:
            lines=by[name];idx=local_faces(lines);m,p,uv,t=obj[name]
            if len(idx)!=len(t):raise ValueError('OBJ ownership count mismatch')
            mask=keep[at:at+len(t)];at+=len(t)
            if not mask.any():new[name]=b'';continue
            newname=base if part==0 else f'{base}_{part}';part+=1;drop={idx[j] for j in np.flatnonzero(~mask)};lines=[line for i,line in enumerate(lines) if i not in drop];newline=b'\r\n' if lines[0].endswith(b'\r\n') else b'\n';lines[0]=b'o '+newname.encode()+newline;new[name]=b''.join(lines);meshpts.append(p[t[mask]].reshape(-1,3))
        if int(keep.sum()):
            data['meshes'][base]=runs_of(owners[keep]);q=np.concatenate(meshpts);facts[base]={'triangles':int(keep.sum()),'bounds':[q.min(0).round(3).tolist(),q.max(0).round(3).tolist()]}
        else:del data['meshes'][base];facts[base]=None
        counts[base]=int((~keep).sum())
    unknown=[n for n in obj if n.startswith(PREFIX) and not any(n==b or (n.startswith(b+'_') and n[len(b)+1:].isdigit()) for b in set(data['meshes'])|changed)]
    if unknown:raise ValueError('Unowned sign meshes '+str(unknown))
    if not remove.issubset(removed):raise ValueError('Confirmed sign owner has no triangles')
    out=b''.join(new.get(n,b''.join(c)) for n,c in chunks)
    return out,data,facts,{'tile':src.name,'removed':sorted(remove),'removed_faces':sum(removed.values()),'classification':{str(k):list(v) for k,v in results.items()},'changed_meshes':counts}

def write_tile(src,dst):
    src=Path(src);dst=Path(dst);ed=src.with_suffix('.editor.zip');edout=dst.with_suffix('.editor.zip');side=dst.with_suffix('.objects.json')
    if any(p.exists() for p in (dst,side,edout)):raise FileExistsError(dst)
    raw,data,facts,report=plan(src)
    with zipfile.ZipFile(ed) as z:
        meta=json.loads(z.read('tile.json'));source=meta.get('build',{}).get('source_ownership',{})
        if any(n in source for n in facts):raise ValueError('Unexpected source ownership for signs')
        seen=set();rows=[]
        for f in meta['meshes']:
            n=f['name']
            if n in facts:
                seen.add(n)
                if facts[n] is not None:rows.append({**f,**facts[n]})
            else:rows.append(f)
        if seen!=set(facts):raise ValueError('Missing editor mesh fact')
        meta['meshes']=rows
        dst.write_bytes(raw);side.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        with zipfile.ZipFile(edout,'x') as out:
            for info in z.infolist():out.writestr(info,json.dumps(meta,ensure_ascii=False).encode('utf-8') if info.filename=='tile.json' else z.read(info.filename))
    # Strict byte-level preservation of every non-sign object (stronger than just physics hash).
    orig=[(n,c) for n,c in sections(src.read_bytes()) if not (n or '').startswith(PREFIX)];now=[(n,c) for n,c in sections(dst.read_bytes()) if not (n or '').startswith(PREFIX)]
    if orig!=now:raise RuntimeError('Non-sign OBJ sections changed')
    return report
