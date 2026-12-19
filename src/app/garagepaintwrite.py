"""Apply the exact visible paint regions to a copied KN5 and project them onto simpler car models."""

import numpy as np

from app import garageassemblies, garagebrakes, garagecaps, garagecoats, garagepaint, garagerims, garagesidewall, garagesize, garagesuspension, garagetread, racecarassets
from track import kn5


def _nearest(points, labels, queries):
    """Labels of the closest original triangle centres. Pure."""
    distances = np.full(len(queries), np.inf)
    out = np.zeros(len(queries), dtype=np.int32)

    def visit(indices, sample):
        if not len(sample):
            return
        if len(indices) <= 48:
            # Work in small blocks even if many faces meet on the split plane.
            for start in range(0, len(sample), 1024):
                batch = sample[start:start+1024]
                delta = queries[batch, None] - points[indices]
                squared = np.einsum("ijk,ijk->ij", delta, delta)
                closest = squared.argmin(axis=1)
                best = squared[np.arange(len(batch)), closest]
                use = best < distances[batch]
                distances[batch[use]] = best[use]
                out[batch[use]] = labels[indices[closest[use]]]
            return
        axis = np.ptp(points[indices], axis=0).argmax()
        middle = len(indices)//2
        order = indices[np.argpartition(points[indices, axis], middle)]
        delta = queries[sample, axis]-points[order[middle], axis]
        left, right = order[:middle], order[middle:]
        low = delta < 0
        visit(left, sample[low])
        visit(right, sample[~low])
        # Only cross the dividing plane if the other half can improve a match.
        cross = delta**2 < distances[sample]
        visit(left, sample[cross & ~low])
        visit(right, sample[cross & low])

    visit(np.arange(len(points)), np.arange(len(queries)))
    return out


def _original(groups, materials, layers, rims, nodes):
    """Material labels per source face plus the surface samples shared by the remaining LODs. Pure."""
    layout = garageassemblies.analyse(groups, materials)
    zones = garagepaint.regions(groups, layout, materials, rims, nodes)
    choices = {idx: i+1 for i, layer in enumerate(layers) for idx in layer["ids"]}
    result, samples, cursor, rim_coats = {}, {}, 0, {}
    for key, entries in zones.items():
        labels = np.zeros(len(layout[key][0]), dtype=np.int32)
        for _, zone, runs, *_ in entries:
            layer = choices.pop(cursor, 0)
            if zone == "rims" and key[0] and key[0] not in rim_coats:
                rim_coats[key[0]] = layers[layer-1]["coat"] if layer else None
            for start, count in zip(runs[::2], runs[1::2]):
                labels[start//3:(start+count)//3] = layer
            cursor += 1
        kind = garagepaint.material_kind(materials[key[2]])
        result[key] = []
        start = 0
        parts = garagepaint.hardware(key,groups[key],materials[key[2]],nodes) if not kind else []
        for i,(vertices, faces, _) in enumerate(groups[key]):
            # Islands are stable-sorted in the preview. Undo that permutation,
            # keeping original winding even below a mirrored transform.
            order, _ = garageassemblies.connected(vertices[:, :3], faces)
            native = np.empty(len(faces), dtype=np.int32)
            native[order] = labels[start:start+len(faces)]
            result[key].append(native)
            surface = kind or parts[i]
            if surface:
                samples.setdefault(surface, []).append((vertices[faces, :3].mean(axis=1), native))
            start += len(faces)
    if choices:
        raise ValueError("Selected paint surface is not on this car")
    reference = {kind: (np.vstack([p for p, _ in rows]), np.concatenate([v for _, v in rows]))
                 for kind, rows in samples.items() if any(v.any() for _, v in rows)}
    return result, reference, rim_coats


def _simplified(groups, materials, reference, nodes):
    """Project by car-space position within the same surface type, including merged LOD panels. Pure."""
    result = {}
    for key, group in groups.items():
        kind = garagepaint.material_kind(materials[key[2]])
        if not kind:
            # Shared mechanical atlases include non-suspension geometry. Transfer
            # colours only between matching rigid components at lower detail.
            parts = garagepaint.hardware(key,group,materials[key[2]],nodes)
            if any(part in reference for part in parts):
                labels = []
                for (vertices,faces,_),part in zip(group,parts,strict=True):
                    if part in reference:
                        points,coats = reference[part]
                        labels.append(_nearest(points,coats,vertices[faces,:3].mean(axis=1)))
                    else:
                        labels.append(np.zeros(len(faces),dtype=np.int32))
                result[key] = labels
            continue
        if kind not in reference:
            continue
        points, coats = reference[kind]
        centres = np.vstack([v[f, :3].mean(axis=1) for v, f, _ in group])
        assigned = np.full(len(centres), coats[0]) if np.all(coats == coats[0]) else _nearest(points, coats, centres)
        result[key] = np.split(assigned, np.cumsum([len(f) for _, f, _ in group[:-1]]))
    return result


def _tree(node, splits, skin):
    """Yield the node tree with replacement siblings and untouched animated vertex payloads. Pure."""
    children = [piece for child in node.children for piece in splits.get(id(child), (child,))]
    if node.cls == 3:
        if len(children) != len(node.children):
            raise ValueError("Unsupported skinned paint parent")
        yield skin[id(node)]
    else:
        yield from kn5.node_bytes(node, children=len(children))
    for child in children:
        yield from _tree(child, splits, skin)


def _rewrite(source, target, layers, read, reference, sidewalls, donors, rim_coats, rim_paint, caps, sizes, treads, brakes, kit, stance):
    """Write all colours at one detail level, preserving materials and pixels of every unselected face."""
    skin, groups, nodes, pivots = {}, {}, {}, {}
    model = kn5.read(source, bind_pose=True, skin_bytes=skin)
    materials = model["materials"]
    racecarassets._parts(model["root"], np.diag([-1., 1., -1., 1.]), groups, pivots,
                         showroom=True, mesh_nodes=nodes)
    main = reference is None
    rims = garagerims.rim_vertices(model, groups, nodes) if sidewalls or layers or sizes or treads else set()
    if not layers:
        labels, reference = {}, {}
    elif main:
        labels, reference, rim_coats = _original(groups, materials, layers, rims, nodes)
    else:
        labels = _simplified(groups, materials, reference, nodes)
    cache, images, splits = {}, [], {}

    def material(index, layer):
        if (index, layer) not in cache:
            finish, textures = garagecoats.material(materials[index], index, layers[layer-1]["coat"], read)
            cache[index, layer] = len(materials)
            materials.append(finish)
            images.extend(textures)
        return cache[index, layer]

    positions = garagecaps.seats(model, donors, caps, main) if caps else {}
    fitted = garagerims.install(model, donors, rim_coats, images, main, rim_paint) if donors else set()
    for key, parts in labels.items():
        for node, ids, (vertices, _, _) in zip(nodes[key], parts, groups[key], strict=True):
            if key[0] in fitted and id(vertices) in rims:
                continue
            if ids.any():
                splits[id(node)] = garagepaint.split(node, ids, material)
    if brakes:
        garagebrakes.install(model, (groups, pivots, nodes), brakes, kit, splits, images, read, main)
    if treads:
        garagetread.apply(groups, nodes, pivots, materials, images, splits, treads, main, rims, labels, material)
    if sidewalls:
        garagesidewall.append(groups, nodes, pivots, materials, images, splits, sidewalls, main, rims)
    if positions:
        garagecaps.append(model, positions, caps, images)
    if sizes:
        garagesize.apply(model, groups, nodes, pivots, rims, splits, sizes, main)
    if stance:
        garagesuspension.pose(model["root"], pivots, stance, main)
    if splits or fitted or positions or sizes or stance:
        with source.open("rb") as f, target.open("wb") as out:
            kn5._copy_header(f, out, None, materials, images)
            out.writelines(_tree(model["root"], splits, skin))
        check = kn5.read(target, bind_pose=True)
        if check["size"] != check["end"] or len(check["materials"]) != len(materials):
            raise ValueError("Could not verify painted model")
    return reference, rim_coats


def apply(root, stage, skin, models, layers, sidewalls=None, rims=None, rim_paint=None, caps=None, sizes=None, treads=None,
          brakes=None, brake_source=None, stance=None):
    """Install colours in the staged LODs, reading original textures in the same order as the showroom."""
    main = models[0]
    embedded, _ = racecarassets._header(main, racecarassets._stamp(main))
    files = racecarassets._images(root / "texture") | racecarassets._images(root / "skins" / skin)

    def read(name):
        key = name.casefold()
        if key in files:
            return files[key].read_bytes()
        if key in embedded:
            offset, length = embedded[key]
            with main.open("rb") as stream:
                stream.seek(offset)
                return stream.read(length)
        return None

    reference = None
    donors = garagerims.sources(rims or {})
    kit = garagebrakes.donor(brake_source) if brake_source else None
    rim_coats = {}
    for source in models:
        reference, rim_coats = _rewrite(source, stage / source.name, layers, read, reference,
                                        sidewalls, donors, rim_coats, rim_paint or {}, caps, sizes, treads, brakes, kit, stance)
