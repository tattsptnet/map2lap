"""Blender barriers along the outer collision lines of installed song Routes."""
import json

import numpy as np

from track import songlandscape, songorbit, songstructures


KINDS = {"jungle": ("fence", "wall"), "desert": ("adobe", "drums"), "ice": ("bank", "fence"),
         "lava": ("basalt", "shield"), "alien": ("growth", "crystals")}
# Metres along the wall in the Blender gallery. Two facing caps share each change.
BAY, CAP = 6., 1.4


def _sections(pit, seed):
    """Start, end and alternating kind per stretch, in centre-line metres on both sides. Pure."""
    rng = songorbit._random(seed, "barriers")
    length = pit.deck.distance[-1]
    kind = int(rng.integers(2))
    start = 0.
    runs = []
    # The 800 m approach leaves room for a change before the pit. Make the next one
    # past the exit, even on a short song, and keep a full stretch for the runout.
    while length-start > 1000. or start < pit.origin:
        low, high = start+300., min(start+1000., length-300.)
        if not runs:
            high = min(high, pit.origin-pit.access_end-CAP)
        else:
            low = max(low, pit.origin+pit.access_end+CAP)
        if low > high:
            break
        end = rng.uniform(low, high)
        runs.append((start, end, kind))
        start, kind = end, 1-kind
    return runs+[(start, length, kind)]


def _profile(line, outward, distance, origin, scale, length):
    """Wall samples in increasing model X, each with a position and horizontal outward axis. Pure."""
    end = origin+scale*length
    lo, hi = sorted((origin, end))
    # Preserve the intermediate metre rows in a hairpin. Exclude sub-millimetre
    # slivers at either end so rounding the placement never creates a zero interval.
    a, b = np.searchsorted(distance, [lo+.0005, hi-.0005])
    stations = np.concatenate(([lo], distance[a:b], [hi]))
    if scale < 0:
        stations = stations[::-1]
    i = np.clip(np.searchsorted(distance, stations, side="right")-1, 0, len(distance)-2)
    t = ((stations-distance[i])/(distance[i+1]-distance[i]))[:, None]
    pos = line[i]+t*(line[i+1]-line[i])
    axis = (outward[i]+t*(outward[i+1]-outward[i]))[:, (0, 2)]
    x = (stations-origin)/scale
    # Share the original vertex buffer where one transform stays within 5 mm
    # at the face and the back of the roughly two-metre-deep modules.
    chord = pos[0]+(x/length)[:, None]*(pos[-1]-pos[0])
    error = np.linalg.norm(pos-chord, axis=1)+2.11*np.linalg.norm(axis-axis.mean(axis=0), axis=1)
    if error.max() < .005:
        axis[:] = axis.mean(axis=0)
        x, pos, axis = x[::len(x)-1], pos[::len(x)-1], axis[::len(x)-1]
    return np.column_stack((x, pos, axis)).round(6).tolist()


def _side(deck, line, sign, side, runs, world, seed):
    """Yield the seeded model and its wall samples for each whole bay and cap on one side."""
    rng = songorbit._random(seed, "barriers/"+side)
    outward = sign*songstructures._unit(deck.right*[1., 0., 1.])
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    wall = line, outward, distance
    for a, b, kind in runs:
        prefix = world+"_"+KINDS[world][kind]+"_"
        start, end = np.interp([a, b], deck.distance, distance)
        # Bring short posts together inside the gallery spacing, letting their glow overlap.
        cap = min(CAP, float(songstructures._parts("barriers")[prefix+"cap"][0]["pos"][:, 0].max()))
        if a > 0:
            start += cap
            yield [prefix+"cap", *_profile(*wall, start, -1., cap)]
        if b < deck.distance[-1]:
            end -= cap
            yield [prefix+"cap", *_profile(*wall, end, 1., cap)]
        count = round((end-start)/BAY)
        edges = np.linspace(start, end, count+1)
        for part, lo, hi in zip(rng.integers(1, 4, count), edges, edges[1:]):
            # Reverse X on the left so both sides can share front-facing triangles.
            origin = lo if sign > 0 else hi
            yield [prefix+str(part), *_profile(*wall, origin, sign*(hi-lo)/BAY, BAY)]


def write(ext, pit, left, right, seed, world):
    """Write the Route's CSP model bank and the placement plan for its two outer walls."""
    songlandscape.write_library(ext, world, "barriers", "barrier")
    runs = _sections(pit, seed)
    plan = [p for side, sign, line in (("left", -1, left), ("right", 1, right))
            for p in _side(pit.deck, line, sign, side, runs, world, seed)]
    (ext/"map2lap_barriers.json").write_text(json.dumps(plan, separators=(",", ":"), allow_nan=False))
