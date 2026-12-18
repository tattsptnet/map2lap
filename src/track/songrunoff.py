"""Seeded, non-colliding scenery on the gravel of installed song Routes."""
import json
from math import cos, sin, tau

import numpy as np

from track import songlandscape, songorbit, songscenery, songstructures


def _props(world):
    """Read the Blender placement rules and combined body/glow bounds of each model in world."""
    parts = songstructures._parts("runoff")
    props = {}
    for mat in songstructures._model("runoff").materials:
        role = mat["name"]
        if not role.startswith(world+"_"):
            continue
        model = role.removesuffix("_glow")
        pos = parts[role][0]["pos"]
        radius = float(np.linalg.norm(pos[:, (0, 2)], axis=1).max())
        height = float(pos[:, 1].max())
        if model in props:
            _, _, r, h = props[model]
            radius, height = max(radius, r), max(height, h)
        props[model] = mat["extras"]["runoff"], mat["extras"]["made"], radius, height
    return sorted(props.items())


def _across(width, kind, radius, rng):
    """Metres from the shoulder within a strip of width, or None where the model cannot fit."""
    middle = width/2
    if kind == "wall":
        # Large rocks can nest in the barrier. Keep the whole footprint off the shoulder.
        inset = min(1., max(radius, rng.uniform(.5, 1.)))
        return width-inset if width-inset > radius else None
    if kind == "flat":
        return middle if middle > radius else None
    # Leave the last metre to wall props and the inner half clear for recovery.
    if width-1.-middle > 2*radius:
        return rng.uniform(middle+radius, width-1.-radius)


def _side(pit, rim, sign, props, rng):
    """Yield one side's transforms on actual gravel cross sections, including bank and grade."""
    deck = pit.deck
    edge = songscenery.runoff_edge(pit, sign)
    strip = rim-edge
    # Follow the middle of the gravel so an inside hairpin doesn't bunch up the models.
    mid = (edge+rim)/2
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(mid, axis=0), axis=1))]
    # Two to five car lengths between props. Snap to a deck row for exact ground contact.
    at = rng.uniform(5., 12.)
    while at < distance[-1]:
        i = np.searchsorted(distance, at)
        at += rng.uniform(10., 24.)
        role, (kind, made, radius, height) = props[rng.integers(len(props))]
        station = deck.distance[i]
        if (abs(pit.offset(station)) <= pit.access_end+radius or
                min(station, deck.distance[-1]-station) <= radius):
            continue
        width = np.linalg.norm(strip[i])
        across = _across(width, kind, radius, rng)
        if across is None:
            continue
        out = strip[i]/width
        pos = edge[i]+across*out
        # A change in bank can lift the gravel several cm per metre even on a level
        # centre line. Fit the local slope here or a 5 mm oil patch cuts into the ground.
        tangent = edge[i+1]-edge[i-1]+(across/width)*(strip[i+1]-strip[i-1])
        up = songstructures._unit(np.cross(sign*out, tangent))
        look = out
        if not made:
            angle = rng.uniform(0., tau)
            look = cos(angle)*out+sin(angle)*np.cross(up, out)
        row = [role, *np.concatenate((pos, up, look)).round(6).tolist()]
        if kind == "fly":
            row.extend((round(radius, 4), round(height, 4)))
        yield row


def placements(pit, left, right, seed, world):
    """Read world's models and place them on both sides of this song's pit deck."""
    props = _props(world)
    return [row for sign, rim, side in ((-1, left, "left"), (1, right, "right"))
            for row in _side(pit, rim, sign, props, songorbit._random(seed, "runoff/"+side))]


def write(ext, pit, left, right, seed, world):
    """Write the Route's CSP runoff library and placement plan to ext."""
    songlandscape.write_library(ext, world, "runoff", "runoff")
    plan = placements(pit, left, right, seed, world)
    (ext/"map2lap_runoff.json").write_text(json.dumps(plan, separators=(",", ":"), allow_nan=False))
