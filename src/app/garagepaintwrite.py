"""Apply the exact visible paint regions to a copied KN5 and project them onto simpler car models."""

import re
import struct

import numpy as np

from app import garageassemblies, garagebodydecals, garagebrakes, garagecaps, garagecoats, garagepaint, garagerims, garagesidewall, garagesize, garagesuspension, garagetread, racecarassets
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


def _detail_key(key, material):
    """Match only the same texture binding and moving assembly on simpler models. Pure."""
    diffuse = next((name.casefold() for slot,_,name in material.maps if slot=="txDiffuse"), None)
    return ("detail", key[:2], material.name.casefold(), material.shader, diffuse)


def _details(groups, layout, materials, details, choices, result, samples, layer_count):
    """Map new inspector IDs to source faces without renumbering older drafts. Pure."""
    for key, (first, rows) in details.items():
        if not any(first+i in choices for i in range(len(rows))):
            continue
        labels = np.zeros(len(layout[key][0]), dtype=np.int32)
        for i, (_, _, (start,count), *_) in enumerate(rows):
            layer = choices.pop(first+i, 0)
            if layer:
                # The same colour recipe can be used on paintwork and a translucent
                # lamp. Keep their material variants separate in the export cache.
                labels[start//3:(start+count)//3] = layer_count + layer
        surface = _detail_key(key, materials[key[2]])
        offset = 0
        target = result.setdefault(key, [np.zeros(len(f),dtype=np.int32) for _,f,_ in groups[key]])
        for (v,faces,_), current in zip(groups[key],target,strict=True):
            order, _ = garageassemblies.connected(v[:,:3],faces)
            native = np.empty(len(faces), dtype=np.int32)
            native[order] = labels[offset:offset+len(faces)]
            # Keep zero samples too. They protect the rest of the same atlas.
            samples.setdefault(surface, []).append((v[faces,:3].mean(axis=1),native))
            np.copyto(current,native,where=native!=0)
            offset += len(faces)


def _original(groups, materials, layers, nodes, layout, partition, regions=None):
    """Material labels per source face plus the surface samples shared by the remaining LODs. Pure."""
    zones, details, starts = partition
    choices = {idx: i+1 for i, layer in enumerate(layers) for idx in layer["ids"]}
    if regions:
        choices = {idx:idx+1 for idx in regions}
    result, samples, rim_coats = {}, {}, {}
    for key, entries in zones.items():
        labels = np.zeros(len(layout[key][0]), dtype=np.int32)
        for idx, row in enumerate(entries, starts[key]):
            _, zone, runs, *_ = row
            region = row[5].get("id",idx) if len(row) > 5 else idx
            layer = choices.pop(region, 0)
            if regions:
                # The clicked ID validates the anchor. All neighbouring body sheets
                # can carry the same projection, including panels with a different coat.
                printable = not key[0] and zone not in ("tyres","rims","suspension","grille")
                if layer and not printable:
                    raise ValueError("Choose a body panel")
                layer = region+1 if printable else 0
            if zone == "rims" and key[0] and key[0] not in rim_coats:
                rim_coats[key[0]] = layers[layer-1]["coat"] if layer else None
            for start, count in zip(runs[::2], runs[1::2]):
                labels[start//3:(start+count)//3] = layer
        kind = garagepaint.material_kind(materials[key[2]])
        result[key] = []
        start = 0
        parts = garagepaint.components(key,groups[key],materials[key[2]],nodes) if not kind else []
        for i,(vertices, faces, _) in enumerate(groups[key]):
            # Islands are stable-sorted in the preview. Undo that permutation,
            # keeping original winding even below a mirrored transform.
            order, _ = garageassemblies.connected(vertices[:, :3], faces)
            native = np.empty(len(faces), dtype=np.int32)
            native[order] = labels[start:start+len(faces)]
            result[key].append(native)
            surface = kind or parts[i]
            if surface:
                # Lower detail models only need to distinguish printable surfaces.
                samples.setdefault(surface, []).append((vertices[faces, :3].mean(axis=1), (native>0).astype(np.int32) if regions else native))
            start += len(faces)
    if choices and not regions:
        _details(groups,layout,materials,details,choices,result,samples,len(layers))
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
            # Shared atlases can include unrelated geometry. Transfer
            # colours only between matching rigid components at lower detail.
            parts = garagepaint.components(key,group,materials[key[2]],nodes)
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
    for key, group in groups.items():
        surface = _detail_key(key,materials[key[2]])
        if surface not in reference:
            continue
        points, coats = reference[surface]
        target = result.setdefault(key, [np.zeros(len(f),dtype=np.int32) for _,f,_ in group])
        for (v,faces,_), current in zip(group,target,strict=True):
            native = _nearest(points,coats,v[faces,:3].mean(axis=1))
            np.copyto(current,native,where=native!=0)
    return result


def _tree(node, splits, skin):
    """Yield the node tree with replacement siblings and untouched animated vertex payloads. Pure."""
    children = [piece for child in node.children for piece in splits.get(id(child), (child,))]
    if node.cls == 3:
        raw = skin[id(node)]
        if len(children) != len(node.children):
            raw = bytearray(raw)
            struct.pack_into("<i", raw, 8 + struct.unpack_from("<i",raw,4)[0], len(children))
        yield raw
    else:
        yield from kn5.node_bytes(node, children=len(children))
    for child in children:
        yield from _tree(child, splits, skin)


def _rewrite(source, target, layers, read, reference, sidewalls, donors, rim_coats, rim_paint, caps, sizes, treads, brakes, kit, stance, aliases, decals, decal_reference):
    """Write all colours at one detail level, preserving materials and pixels of every unselected face."""
    skin, groups, nodes, pivots = {}, {}, {}, {}
    model = kn5.read(source, bind_pose=True, skin_bytes=skin)
    materials = model["materials"]
    racecarassets._parts(model["root"], np.diag([-1., 1., -1., 1.]), groups, pivots,
                         showroom=True, mesh_nodes=nodes)
    main = reference is None
    rims = garagerims.rim_vertices(model, groups, nodes) if sidewalls or layers or sizes or treads or decals else set()
    if main and (layers or decals):
        layout = garageassemblies.analyse(groups, materials)
        partition = garagepaint.partition(groups, layout, materials, rims, nodes, pivots)
    if decals:
        if main:
            decal_labels, decal_reference, _ = _original(groups, materials, [], nodes, layout, partition,
                                                         {d["region"] for d in decals})
        else:
            decal_labels = _simplified(groups, materials, decal_reference, nodes)
    if not layers:
        labels, reference = {}, {}
    elif main:
        labels, reference, rim_coats = _original(groups, materials, layers, nodes, layout, partition)
    else:
        labels = _simplified(groups, materials, reference, nodes)
    cache, images, splits = {}, [], {}

    def material(index, layer):
        detail = layer > len(layers)
        coat = layers[layer-len(layers)-1 if detail else layer-1]["coat"]
        key = index, coat["color"] if detail else layer
        if key not in cache:
            if detail:
                finish, textures = garagecoats.detail_material(materials[index], index, coat, read)
            else:
                finish, textures = garagecoats.material(materials[index], index, coat, read)
            cache[key] = len(materials)
            materials.append(finish)
            images.extend(textures)
        return cache[key]

    positions = garagecaps.seats(model, donors, caps, main) if caps else {}
    fitted = garagerims.install(model, donors, rim_coats, images, main, rim_paint) if donors else set()
    for key, parts in labels.items():
        for node, ids, (vertices, _, _) in zip(nodes[key], parts, groups[key], strict=True):
            if key[0] in fitted and id(vertices) in rims:
                continue
            if ids.any():
                pieces = garagepaint.split(node, ids, material, skin)
                splits[id(node)] = pieces
                if len(pieces) > 1:
                    aliases.setdefault(node.name, set()).update(p.name for p in pieces[1:])
    if decals:
        garagebodydecals.append(groups, nodes, materials, images, splits, decals, decal_labels, main)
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
    return reference, rim_coats, decal_reference


def bind_lights(data, aliases):
    """Duplicate the stock light controls for newly named siblings in the staged car."""
    key = next((k for k in data if k.casefold() == "lights.ini"), None)
    if not key or not aliases:
        return
    raw = data[key]
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    sections = re.split(rb"(?m)(?=^[ \t]*\[)", raw)
    counts, matches = {}, []
    for section in sections:
        header = re.match(rb"[ \t]*\[(LIGHT|BRAKE)_(\d+)\]", section, re.I)
        if not header:
            continue
        kind = header[1].upper()
        counts[kind] = max(counts.get(kind, 0), int(header[2])+1)
        name = re.search(rb"(?im)^[ \t]*NAME[ \t]*=[ \t]*([^;#\r\n]+)", section)
        if name:
            source = name[1].rstrip()
            for sibling in sorted(aliases.get(source.decode("utf-8","replace"), ())):
                matches.append((kind, section[header.end():name.start(1)] + sibling.encode()
                                + section[name.start(1)+len(source):]))
    if matches:
        additions = []
        for kind, body in matches:
            additions.append(b"[%s_%d]" % (kind,counts[kind]) + body.rstrip(b"\r\n") + newline)
            counts[kind] += 1
        data[key] = raw + newline + b"".join(additions)


def apply(root, stage, skin, models, layers, sidewalls=None, rims=None, rim_paint=None, caps=None, sizes=None, treads=None,
          brakes=None, brake_source=None, stance=None, decals=None):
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

    reference = decal_reference = None
    donors = garagerims.sources(rims or {})
    kit = garagebrakes.donor(brake_source) if brake_source else None
    rim_coats, aliases = {}, {}
    for source in models:
        reference, rim_coats, decal_reference = _rewrite(source, stage / source.name, layers, read, reference,
                                        sidewalls, donors, rim_coats, rim_paint or {}, caps, sizes, treads, brakes, kit, stance, aliases, decals, decal_reference)
    return aliases
