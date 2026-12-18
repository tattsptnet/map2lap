"""Hang City service cables and walkways from occupied shop bays."""
import random

import numpy as np

from track import songcity, songstructures


def _span(a, b, name):
    """Fit the Blender sockets at local X = ±8 m to two world positions. Pure."""
    axis = (b-a)/16.
    back = songstructures._unit(np.array([-axis[2], 0., axis[0]]))
    return dict(pos=((a+b)*.5).round(4).tolist(), forward=axis.round(6).tolist(),
                outward=back.round(6).tolist(), variant="nocol_soi_"+name, overhead=True)


def _bundles(wall, other, distance, bays, reverse):
    """Attach the two-metre support arms to occupied facades on one side. Pure."""
    previous = None
    for start, end in bays:
        at = (start+end)/2
        # The 16 m run can compress to half length or stretch by half before
        # the slack loops look flattened. Restart after a gap in the street.
        if previous is not None and at-previous < 8:
            continue
        p = songcity._at(distance, wall, at)
        across = p-songcity._at(distance, other, at)
        # Clear the sodium masts at 54 cm and stand just ahead of the recessed shop walls.
        hook = p + .94*songstructures._unit(across*[1., 0., 1.])
        if previous is not None and at-previous <= 24:
            # The brackets extend along local -Z towards the building.
            a, b = (hook, last) if reverse else (last, hook)
            if 8 <= np.linalg.norm(b-a) <= 24:
                yield _span(a, b, "bundle")
        previous, last = at, hook


def _opposite(left, right):
    """Intersect the two sorted rows of occupied deck intervals in one pass. Pure."""
    i = j = 0
    while i < len(left) and j < len(right):
        a,b = left[i]
        c,d = right[j]
        if max(a,c) < min(b,d):
            yield max(a,c), min(b,d)
        if b <= d:
            i += 1
        else:
            j += 1


def place(left, right, distance, sites, layout, seed, intensity):
    """Fit hanging spans to the street fronts, using a separate song-seeded sequence. Pure."""
    yield from _bundles(left, right, distance, sites[0], False)
    yield from _bundles(right, left, distance, sites[1], True)
    lamps = songstructures.sodium_stations(layout)
    rng = random.Random(f"overhead/{seed}")
    next_wire, next_bridge = 0., 0.
    bridge = rng.choice(("market", "express"))
    previous = -np.inf
    for start, end in _opposite(*sites):
        at = (start+end)/2
        # Both sockets need a metre of facade, clear of the lamp arms.
        if end-start < 1. or np.any(abs(lamps-at) < 2.):
            continue
        # A roof is 3 m deep. Leave a handspan either side of the doorways
        # and a full shop bay between the roof and the nearest crossing wires.
        walkway = at >= next_bridge and end-start >= 3.4 and at-previous >= 8.
        if not walkway and at < next_wire:
            continue
        power = np.clip(np.interp(at, distance, intensity), 0., 1.)
        a, b = (songcity._at(distance, wall, at) for wall in (left, right))
        # Continue the bank through the awnings to the concrete behind the
        # service strip. Level extensions would lower the span on the high side.
        extra = 3.1*(b-a)/np.linalg.norm((b-a)[[0, 2]])
        if walkway:
            yield _span(a-extra, b+extra, bridge)
            bridge = "market" if bridge == "express" else "express"
            # Roughly one footbridge per city block, closer together in loud sections.
            next_bridge = at + rng.uniform(270., 460.)*(1.-.32*power)
        else:
            yield _span(a-extra, b+extra, "crossing")
        previous = at
        # A few shop bays of sky between crossings, with denser wiring in choruses.
        next_wire = at + rng.uniform(42., 74.)*(1.-.4*power)
