"""Reversible grouping of the visible triangles of any local car, in showroom coordinates (nose at -Z)."""
import re

import numpy as np


def shared_edges(positions, faces):
    """Pairs of matching directed sides as flat corner indices, ignoring vertex seams. Pure."""
    # KN5 splits positions at UV and shading seams. A 10 µm grid tolerates single-precision
    # round-off at car scale. A shared point alone must never link two otherwise separate panels.
    xyz = np.ascontiguousarray(np.rint(positions * 1e5), dtype=np.int64)
    _, ids = np.unique(xyz.view("V24").ravel(), return_inverse=True)
    corners = ids[faces]
    other = np.roll(corners, -1, axis=1)
    edges = np.minimum(corners, other) * len(ids) + np.maximum(corners, other)
    order = np.argsort(edges.ravel(), kind="stable")
    edge = edges.ravel()[order]
    shared = (edge[1:] == edge[:-1]) & ((corners != other).ravel()[order[1:]])
    return order[1:][shared], order[:-1][shared]


def islands(count, left, right):
    """First triangle ID of each face's component, given adjacent face pairs. Pure."""
    # Hook larger roots to smaller roots and compress each tree. The first face of each
    # island gives a stable order even on non-manifold edges with more than two neighbours.
    roots = np.arange(count)
    while len(left):
        np.minimum.at(roots, np.maximum(left, right), np.minimum(left, right))
        while not np.array_equal(roots[roots], roots):
            roots = roots[roots]
        left, right = roots[left], roots[right]
        keep = left != right
        left, right = left[keep], right[keep]
    return roots


def connected(positions, faces):
    """Face permutation and offsets of edge-connected islands in one source mesh. Pure."""
    left, right = shared_edges(positions, faces)
    roots = islands(len(faces), left // 3, right // 3)
    order = np.argsort(roots, kind="stable")
    return order, np.r_[0, np.flatnonzero(np.diff(roots[order])) + 1]


def _named(path, material, centre):
    """Classify a mesh from its assembly ancestry first, then its names and material. Pure."""
    name = "_".join(path).upper()
    surface = material.upper()
    rear = centre[2] > .5
    if "STEER_HR" in name or "STEERING_WHEEL" in name:
        return "steering"
    if "COCKPIT" in name:
        return "cockpit"
    if re.search(r"(?:^|_)RIM(?:_|\d|$)", name) or re.search(r"(?:^|_)RIM(?:_|$)", surface):
        return "rims"
    if re.search("TYRE|TIRE", name + "_" + surface):
        return "tyres"
    if re.search(r"CALIPER|BRAKE_?(DIS[CK]|PAD)|(?:^|_)DISC_(?:LF|RF|LR|RR)", name + "_" + surface):
        return "brakes"
    if re.search(r"(?:^|_)(SUSP|HUB|WHEEL)_", name):
        return "suspension"
    if re.search("MIRROR|SPECCH", name + "_" + surface):
        return "mirrors"
    if re.search("EXHAUST|SCARIC|MUFFLER|MARMITT", name + "_" + surface):
        return "exhaust"
    if re.search(r"(?:^|_)(PLATE|TARGA)(?:_|$)", name + "_" + surface):
        return "plates"
    if "WIPER" in name:
        return "wipers"
    if re.search("SPLITTER|FRONT_?LIP|M2L_(CLUB|RACE)_", name):
        return "splitter"
    if "DIFFUSER" in name:
        return "diffuser"
    if re.search("WING|SPOILER|ALETTONE|M2L_(GT|SPORT)_", name):
        return "front_wing" if "FRONT" in name or re.search(r"(?:^|_)F_WING", name) else "rear_wing"
    if re.search("REAR_?HOOD|BONNET_REAR|TRUNK|(?:^|_)(LID|BOOT)(?:_|$)|BAULE", name):
        return "trunk"
    if re.search("HOOD|BONNET|COFANO", name):
        return "hood"
    if "DOOR" in name:
        if re.search(r"DOOR_?L(?:\d|_|$)|(?:^|_)L_DOOR", name):
            return "door_l"
        if re.search(r"DOOR_?R(?:\d|_|$)|(?:^|_)R_DOOR", name):
            return "door_r"
        # AC left is positive X in model space, negated for the showroom.
        return "door_l" if centre[0] < .5 else "door_r"
    if re.search("SKIRT|(?:^|_)SILL(?:_|$)", name):
        return "skirts"
    if re.search("FENDER|WHEEL_?ARCH", name):
        return "fenders"
    if re.search("HEADLIGHT|TAILLIGHT|LIGHT|LAMP|FARO|FARI", name) and "DASH" not in name:
        return "rear_lights" if rear or "REAR" in name else "front_lights"
    if re.search("BUMPER|PARAURTI", name):
        return "rear_bumper" if rear or re.search("REAR|BUMPER_R|R_BUMPER", name) else "front_bumper"
    if re.search("WINDSCREEN|WINDSHIELD|WINDOW|GLASS|VETRO", name + "_" + surface):
        return "glass"
    if surface.startswith("INT_"):
        return "cockpit"
    return "body"


def _running_gear(low, high, size, labels):
    """Mark outboard, ground-touching wheels and concentric rims. Return front tread indices."""
    x, _, z = ((low + high) / 2).T
    width, height, diameter = ((high - low) * size).T
    # Look down the axle. A round tyre projects to nearly equal height and length.
    # Allow 4% for coarse tread and camber. A wheel arch can be wider and stand above
    # the floor, especially on GT cars. Exclude thin side faces and small brake hardware.
    outboard = (np.abs(x - .5) > .25) & (np.abs(z - .5) > .14)
    circles = outboard & (np.abs(height - diameter) < .04 * diameter)
    tread = circles & (low[:, 1] < .03) & (width > .07 * diameter) & (width < .9 * diameter)
    # A full wheel spans at least 8% of a passenger or racing car's length. Pick the
    # largest contact surface per corner, then look for a rim centred inside that wheel.
    candidates = tread & (diameter > .08 * size[2])
    centres = (low + high) * size / 2
    front = []
    for side in (x < .5, x >= .5):
        for axle in (z < .5, z >= .5):
            corner = side & axle
            choices = np.flatnonzero(candidates & corner)
            if not len(choices):
                continue
            wheel = choices[np.argmax(width[choices] * diameter[choices])]
            if z[wheel] < .5:
                front.append(wheel)
            d = diameter[wheel]
            error = np.linalg.norm(centres[:, 1:] - centres[wheel, 1:], axis=1)
            aligned = corner & outboard & (error < .035 * d)
            labels[aligned & circles & (diameter > .91 * d) & (diameter < 1.08 * d)] = "tyres"
            # Thick sidewalls on single seaters can leave just half the wheel
            # diameter for the rim. Use barrel width relative to the tread to
            # separate it from a large brake disc. A deep dish with camber can
            # stretch the rim's side projection more than the rounded tread.
            off_axis = np.abs(centres[:, 0] - centres[wheel, 0]) / width[wheel]
            nested = aligned & (np.abs(height - diameter) < .065 * diameter) & (diameter < .91 * d)
            barrel = nested & (diameter > .46 * d) & (width > .44 * width[wheel]) & (off_axis < .3)
            if not np.any(barrel):
                continue
            rim = diameter[barrel].max()
            labels[nested & (diameter >= .9 * rim) & (off_axis < .58)] = "rims"
            # A thin rotor inside the barrel is concentric to within a few mm.
            # Avoid the much smaller hub and the outer rim face.
            disc = nested & (diameter > .49 * rim) & (diameter < .88 * rim)
            labels[disc & (off_axis < .23) & (width < .35 * width[wheel]) & (error < .007*d)] = "brakes"
    return front


def _panels(low, high, labels):
    """Identify separate panels by proportions in the unit vehicle box. Pure."""
    width, height, depth = (high - low).T
    x, y, z = ((low + high) / 2).T
    # Body panels span the centreline. Bumpers wrap a low end of the car. A hood
    # or deck sits above it, extending in towards the cabin. Exclude full shells.
    wide = (width > .49) & (np.abs(x - .5) < .1)
    bumper = wide & (width > .68) & (low[:, 1] < .28) & (height > .18) & (depth < .275)
    labels[bumper & (low[:, 2] < .08) & (z < .16)] = "front_bumper"
    labels[bumper & (high[:, 2] > .92) & (z > .84)] = "rear_bumper"
    # A thin trim band half-way up a bumper never reaches the top of a deck.
    deck = wide & (low[:, 1] > .28) & (high[:, 1] > .5) & (high[:, 1] < .86) & (height < .42)
    labels[deck & (low[:, 2] < .16) & (high[:, 2] < .46) & (depth > .15)] = "hood"
    labels[deck & (low[:, 2] > .62) & (high[:, 2] > .91) & (depth > .105)] = "trunk"
    # A separate wing is shallower and higher than a boot. A splitter is a low
    # shelf under the nose. Continuous lips stay with the parent surface.
    wing = wide & (z > .87) & (low[:, 1] > .56) & (height < .21) & (depth < .105)
    labels[wing] = "rear_wing"
    lip = wide & (z < .105) & (high[:, 1] < .22) & (height < .08) & (depth < .135)
    labels[lip] = "splitter"
    # Doors are tall outboard panels between the arches. Rockers run underneath.
    side = (np.abs(x - .5) > .31) & (np.abs(z - .5) < .135) & (depth > .18) & (depth < .48)
    door = side & (height > .28) & (low[:, 1] < .42) & (high[:, 1] > .55) & (width < .255)
    labels[door & (x < .5)] = "door_l"
    labels[door & (x >= .5)] = "door_r"
    sill = (np.abs(x - .5) > .395) & (high[:, 1] < .25) & (width < .13) & (depth > .28) & (depth < .62)
    labels[sill] = "skirts"


def _rear_wing(low, high, labels):
    """Attach vertical supports and end plates to rear blades."""
    width, height, depth = (high - low).T
    for i in np.flatnonzero(labels == "rear_wing"):
        # Thin uprights meet the blade from below. On single seaters the endplates
        # can join across the bottom, forming one wide U as tall as half the car.
        # Demand a real overlap at blade height to keep tail lamps and the deck out.
        if high[i, 1] < .68:
            continue
        gap = np.maximum(low - high[i], low[i] - high)
        near = (gap[:, 0] < .015) & (gap[:, 1] < .01) & (gap[:, 2] < .005)
        bridge = (np.abs(width-width[i]) < .055) & (height > .23)
        mount = near & ((width < .11) | bridge) & (depth < .16) & (height > .05)
        mount &= (low[:, 1] > .24) & (low[:, 2] > .78) & (high[:, 1] >= high[i, 1]-.08)
        labels[mount] = "rear_wing"


def _front_wing(low, high, front, points, labels):
    """Identify a low span ahead of uncovered front tyres and the flaps within its footprint."""
    if len(front) != 2:
        return
    # Test the central tread patch on each side for an arch overhead. Use actual
    # samples here because the bounding box of an open-wheel shell spans both wheels.
    for i in front:
        mid = (low[i]+high[i]) / 2
        margin = (high[i]-low[i]) * .35
        above = points[points[:, 1] > high[i, 1] + .01]
        if np.any((np.abs(above[:, 0]-mid[0]) < margin[0]) & (np.abs(above[:, 2]-mid[2]) < margin[2])):
            return
    # A full-width aerofoil sits below the axle and ends before the front tyres.
    # The upper flaps may be separate half spans, with a centre gap for the nose.
    width, _, depth = (high-low).T
    tip = min(low[front, 2])
    nose = (high[:, 2] < tip+.01) & (high[:, 1] < .36)
    span = nose & (width > .49) & (depth > .03) & (low[:, 2] < .05)
    if np.any(span):
        labels[nose] = "front_wing"


def shapes(boxes, bounds, points=None):
    """One geometry-only suggestion per island. Bounds and boxes are in the same frame. Pure."""
    base, top = bounds
    size = top - base
    labels = np.full(len(boxes), "", dtype=object)
    if np.min(size) <= 0:
        return labels
    low, high = (boxes[:, :3] - base) / size, (boxes[:, 3:6] - base) / size
    _panels(low, high, labels)
    _rear_wing(low, high, labels)
    front = _running_gear(low, high, size, labels)
    if points is not None:
        _front_wing(low, high, front, (points - base) / size, labels)
    return labels


def _resolve(shape, hint):
    """Resolve ambiguities like door-shaped cabin trim and circular brake discs. Pure."""
    if not shape:
        return hint, "other" if hint == "body" else "name"
    # Interior panels, windows and lenses can share the envelope of the outer
    # panel. Preserve specific evidence for these and for inboard brake discs.
    if shape != "tyres" and hint in ("cockpit", "glass", "front_lights", "rear_lights"):
        return hint, "name"
    if (shape == "rims" and hint == "brakes" or shape == "brakes" and hint in ("rims", "suspension") or
            shape in ("splitter", "front_bumper") and hint == "front_wing" or
            shape == "rear_bumper" and hint == "diffuser"):
        return hint, "name"
    return shape, "shape"


def analyse(groups, materials, *, hints=True):
    """Partition a car's batches by physical island, retaining every original triangle once. Pure."""
    # Aerials and small antennas make the raw height unstable. Leave the outer
    # thousandth of samples at each extreme out of the reference box only. Use
    # existing samples so a sparse mesh keeps its actual extremities.
    xyz = np.vstack([v[:, :3] for group in groups.values() for v, _, _ in group])
    bounds = np.quantile(xyz, [.001, .999], axis=0, method="nearest")
    base, top = bounds
    result, boxes, names = {}, [], []
    for key, group in groups.items():
        segments, counts, offset = [], [], 0
        for v, faces, path in group:
            order, starts = connected(v[:, :3], faces)
            triangles = faces[order]
            segments.append(triangles.astype("<u4") + offset)
            offset += len(v)
            points = v[triangles.ravel(), :3]
            low = np.minimum.reduceat(points, starts * 3, axis=0)
            high = np.maximum.reduceat(points, starts * 3, axis=0)
            boxes.append(np.column_stack((low, high)))
            counts.extend(np.diff(np.r_[starts, len(faces)]) * 3)
            centre = np.divide(low.min(0) + high.max(0) - 2*base, 2*(top-base),
                               out=np.full(3, .5), where=top > base)
            # Drop the root model ID. Names are optional evidence, never island boundaries.
            hint = _named(path[1:], materials[key[2]].name, centre) if hints else "body"
            names.extend([hint] * len(starts))
        result[key] = (np.concatenate(segments), counts)
    suggestions = iter(zip(shapes(np.vstack(boxes), bounds, xyz), names, strict=True))
    for key, (triangles, counts) in result.items():
        result[key] = triangles, [[int(n), *_resolve(*next(suggestions))] for n in counts]
    return result
