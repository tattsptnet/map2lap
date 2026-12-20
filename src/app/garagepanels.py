"""Find individual paint panels without changing the rigid pieces of the parts inspector."""
import numpy as np

from app import garageassemblies


def _patches(area, left, right, seam, length):
    """Large authored patches, absorbing narrow bevels along their longest contact. Pure."""
    roots = garageassemblies.islands(len(area), left[~seam], right[~seam])
    # About a sheet of A4. Smaller UV islands on a continuous shell are usually
    # returns, trim or lips. Separate physical parts have no such minimum.
    large = np.bincount(roots, weights=area, minlength=len(area)) >= .06
    if large.sum() < 2:
        return np.zeros(len(area), dtype=int)
    a, b = roots[left[seam]], roots[right[seam]]
    links = np.r_[a, b]
    heads = np.r_[b, a]
    weights = np.tile(length[seam], 2)
    while True:
        use = ~large[links] & large[heads]
        if not use.any():
            break
        pairs, ids = np.unique(links[use]*len(area)+heads[use], return_inverse=True)
        order = np.argsort(np.bincount(ids, weights=weights[use]), kind="stable")
        src, dst = np.divmod(pairs[order], len(area))
        roots[src] = dst
        roots = roots[roots]
        links, heads = roots[links], roots[heads]
    return roots


def _cut(graph, source, sink):
    """Return the source side of the minimum cut, consuming the residual capacities in graph."""
    while True:
        levels = {source: 0}
        queue = [source]
        for a in queue:
            for b, capacity in graph[a].items():
                if capacity > 0 and b not in levels:
                    levels[b] = levels[a]+1
                    queue.append(b)
        if sink not in levels:
            return levels.keys()
        edges = {a: [b for b,w in graph[a].items() if w and levels.get(b) == levels[a]+1] for a in queue}
        path = [source]
        while path:
            a = path[-1]
            if a == sink:
                flow = min(graph[u][v] for u,v in zip(path,path[1:]))
                for u,v in zip(path,path[1:]):
                    graph[u][v] -= flow
                    graph[v][u] += flow
                path = [source]
                continue
            while edges[a]:
                b = edges[a][-1]
                if graph[a][b] and b in levels:
                    path.append(b)
                    break
                edges[a].pop()
            else:
                levels.pop(a)
                path.pop()


def _smooth(seed, left, right, cost, area):
    """Minimise exposed boundary length, balancing distance from the rough roof by surface area. Pure."""
    # Several rows either side allow a cut to follow a gutter on a dense model
    # without letting a distant seam across the bonnet attract the roof edge.
    band = np.zeros(len(seed),bool)
    near = seed[left] != seed[right]
    for _ in range(10):
        band[left[near]] = band[right[near]] = True
        near = band[left] | band[right]
    source, sink = -1, -2
    graph = {i:{} for i in np.flatnonzero(band).tolist()+[source,sink]}
    def edge(u,v,value):
        graph[u][v] = graph[u].get(v,0)+value
        graph[v][u] = graph[v].get(u,0)+value
    node = np.where(band,np.arange(len(seed)),np.where(seed,source,sink))
    for a,b,w in zip(node[left[near]].tolist(),node[right[near]].tolist(),cost[near].tolist()):
        if a != b:
            edge(a,b,w)
    # Moving a metre of smooth border by a pillar width (12 cm) costs as
    # much as keeping that metre. A nearby fold can win, a remote one cannot.
    for i in np.flatnonzero(band).tolist():
        edge(i,source if seed[i] else sink,area[i]/.12)
    roof = seed & ~band
    chosen = _cut(graph,source,sink)
    roof[[i for i in chosen if i >= 0]] = True
    return roof


def _seams(v, faces, first, second, bend):
    """Distinguish panel seams from duplicate vertices in the source buffer. Pure."""
    ends = np.stack((faces,np.roll(faces,-1,axis=1)),axis=2).reshape(-1,2)
    a, b = ends[first], ends[second]
    # Compare corresponding endpoints even on a reversed or nonmanifold face.
    reverse = np.any(np.rint(v[a[:,0],:3]*1e5) != np.rint(v[b[:,0],:3]*1e5),axis=1)
    b[reverse] = b[reverse,::-1]
    split = np.any(a != b,axis=1)
    delta = v[a[split],3:8] - v[b[split],3:8]
    # Ignore sub-texel round-off and tiny normal changes. Smooth seams on
    # the centreline are often mirrored UVs for a single symmetric sheet.
    uv = np.max(np.abs(delta[:,:,3:]),axis=(1,2)) > 1e-5
    shading = np.max(np.linalg.norm(delta[:,:,:3],axis=2),axis=1) > .1
    middle = np.max(np.abs(v[a[split],0]),axis=1) < .001
    # A fold of 60 degrees or more can mark a gap even with a shared UV map.
    seam = bend < .5
    seam[split] |= (uv | shading) & ~middle
    return seam


def divide(vertices, faces, seed):
    """Labels for one welded island's faces and a roof mask from its coarse seed. Pure."""
    used, local = np.unique(faces, return_inverse=True)
    v = vertices[used].astype(float,copy=False)
    faces = local.reshape(faces.shape)
    points = v[faces,:3]
    side = np.roll(points,-1,axis=1)-points
    normal = np.cross(side[:,0],side[:,1])
    area = np.linalg.norm(normal,axis=1)/2
    normal /= np.maximum(2*area[:,None],1e-12)
    l, r = garageassemblies.shared_edges(v[:,:3], faces)
    left, right = l//3, r//3
    length = np.linalg.norm(side.reshape(-1,3)[l],axis=1)
    bend = np.einsum("ij,ij->i",normal[left],normal[right])
    seam = _seams(v, faces, l, r, bend)
    labels = _patches(area,left,right,seam,length)
    if seed is None or seed.all():
        return labels, seed
    # Make a seam almost free and strongly favour folds (a 45 degree
    # bend costs 1/64 of a smooth edge) over cutting through a flat sheet.
    cost = length*np.where(seam,.01,np.maximum(bend,0)**12)
    # Both angles opposite a triangulation diagonal are near right angles.
    # Cutting such an edge produces saw-teeth even on a nearly flat roof.
    edges = np.linalg.norm(side,axis=2)**2
    diagonal = (edges*2 >= .9*edges.sum(axis=1,keepdims=True)).ravel()
    cost[diagonal[l] & diagonal[r]] *= 3
    roof = _smooth(seed,left,right,cost,area)
    # A shallow insert (sunroof, escape hatch or rear roof sheet) belongs
    # together even if the cabin length limit crosses it. Allow a hand's
    # breadth of roof curvature but exclude patches descending the pillars.
    multiple = labels.min() != labels.max()
    for i in np.unique(labels[seed | roof]):
        patch = labels == i
        total = area[patch].sum()
        if np.ptp(points[patch,:,1]) < .14 and area[patch & seed].sum() > .5*total:
            roof[patch] = True
        elif multiple:
            # A few millimetres of folded window lip can remain on the far
            # side of a seam. Absorb only a sliver of the neighbouring panel,
            # at most a 5 mm return along a metre of glass.
            covered = area[patch & roof].sum()
            if min(covered, total-covered) < min(.005, .01*total):
                roof[patch] = covered > .5*total
    return labels, roof
