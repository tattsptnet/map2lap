"""Open shipyards, asteroid belts and solar observatories on the Space deck."""
from dataclasses import replace
from functools import lru_cache

import numpy as np

from track import kn5, obj_to_kn5, songsky, songstructures


MODELS = ("wheel", "carrier", "cradle", "geode", "debris", "mirror")
SHEET = "music_orbital.png"
# Cant the mirror toward an eye 17 m below it on the 100 m approach.
TILT = np.arctan(.17)


def sites(spans, seed):
    """Station, module, side, gap beyond field, lift, size, yaw and light phase per open span. Pure."""
    rng = np.random.default_rng(songsky._seed(f"orbit/orbital/{seed}"))
    bag, last = [], None
    for a, b in spans:
        # A ship needs 59 m plus a separate wheel and two clear sightlines.
        cuts = np.linspace(a, b, max(1, int((b-a)/108))+1)
        for start, end in zip(cuts, cuts[1:]):
            if not bag:
                bag = list(rng.permutation(["yard", "belt", "sun"]))
                if bag[-1] == last:
                    bag.reverse()
            last = bag.pop()
            middle = (start+end)/2
            if last == "yard":
                # Keep the nozzles ahead of the first arm. The ring turns beyond the bow.
                yield middle-8, "carrier", 0, 0., 16., 1., 0., 0
                for i in range(3):
                    yield middle-26+i*18, "cradle", 0, 0., 0., 1., 0., i
                yield end-4, "wheel", 0, 0., 0., 1., 0., 0
            elif last == "sun":
                yield middle, "mirror", 0, 0., 19., 1., 0., 0
            else:
                side = int(rng.choice([-1, 1]))
                # The lode reaches 22 m from its centre, the rubble about 11 m.
                yield middle, "geode", side, 25., 10., 1., rng.uniform(-.6,.6), 0
                for i, t in enumerate((.1, .32, .58, .86)):
                    sign = (side, -side, 0, -side)[i]
                    lift = 22. if not sign else rng.uniform(2, 15)
                    yield start+t*(end-start), "debris", sign, 14., lift, rng.uniform(.68, 1.), rng.uniform(-3,3), 0


def paint():
    """Shared diffuse sheet and independent beacons along the three repair arms."""
    from track import songscenery
    finishes = [("hull", (.92, .94, 1.)), ("lit", (2.6, 2.6, 2.6)), ("gold", (1.45, 1.25, 1.))]
    finishes.extend((f"pulse_{i}", (2.,)*3) for i in range(3))
    return ([songscenery._light_material("orbital_"+role, colour, SHEET, lit=role=="hull")
             for role, colour in finishes], songstructures.diffuse_texture("orbital", "carrier", SHEET))


@lru_cache(maxsize=len(MODELS))
def _geometry(role):
    """Convert each rigid model once, retaining smooth normals at the UV seams."""
    parts = songstructures._parts("orbital")
    nodes = []
    for suffix, index in (("", 0), ("_lit", 1), ("_face", 2)):
        if role+suffix not in parts:
            continue
        v, f = parts[role+suffix]
        nodes += obj_to_kn5.mesh_nodes("nocol_orbital_"+role+suffix, index, True, v["pos"], v["uv"]*[1,-1],
                                       f, normals=v["normal"])
    return nodes


def assembly(role, first, number=0, phase=0):
    """A local bearing or static model at the same origin for streamed and installed decks."""
    children = []
    for node in _geometry(role):
        name, material = node.name, node.material
        if role == "cradle" and material == 1:
            name, material = f"nocol_orbital_pulse_{phase}", 3+phase
        children.append(replace(node, name=name, material=first+material, cast_shadows=0))
    if role in ("wheel", "mirror"):
        return [kn5.Node(1, f"M2L_{role.upper()}_{number}", 1, matrix=tuple(np.eye(4).ravel()), children=children)]
    return children


def _rock(deck, edges, origin, right, widths, sign, gap):
    """Fit the entire rock beyond either apron, or above nearby returns on a crowded deck. Pure."""
    # The gap encloses the rotating cluster plus a road sample interval.
    # A close hairpin may bring the opposite lane through the nominal site.
    reach = edges.max(axis=1)
    for side in (sign, -sign):
        centre = origin+side*right*(widths[int(side>0)]+gap)
        if np.all(np.linalg.norm(deck.centre-centre, axis=1) > reach+gap):
            return centre
    near = np.linalg.norm((deck.centre-origin)[:, [0,2]], axis=1) < reach+gap
    crest = deck.centre[near,1]+reach[near]*abs(deck.right[near,1])
    raised = origin.copy()
    # Leave the same six metres as the force field, including on an uphill return.
    raised[1] = max(origin[1], crest.max()+6+gap)
    return raised


def build(deck, layout, field, seed, first):
    """Mount rigid assemblies above the deck or beyond the full force field."""
    stations, spans = layout
    runs = [(stations[a], stations[b]) for a, b in spans]
    edges = deck.rim[:, None]+np.broadcast_to(field, (len(deck.rim), 2))
    nodes = []
    for i, (at, role, sign, gap, lift, size, yaw, phase) in enumerate(sites(runs, seed)):
        mid, right, up = deck.frame(at)
        back = songstructures._unit(np.cross(right, up))
        widths = [np.interp(at, deck.distance, e) for e in edges.T]
        if role in ("cradle", "wheel"):
            # Rotate around a round opening. The inner rail stays beyond both walls on wide lanes.
            size = max(1., (max(widths)+2)/22.)
        origin = mid+up*lift
        if sign:
            origin = _rock(deck, edges, origin, right, widths, sign, gap)
        if role == "mirror":
            c, s = np.cos(TILT), np.sin(TILT)
            up, back = up*c+back*s, back*c-up*s
        c, s = np.cos(yaw), np.sin(yaw)
        matrix = np.eye(4)
        matrix[:3, :3] = np.stack((right*c-back*s, up, back*c+right*s))*size
        matrix[3, :3] = origin
        nodes.append(kn5.Node(1, f"M2L_ORBITAL_{role}_{i}", 1, matrix=tuple(matrix.ravel()),
                              children=assembly(role, first, i, phase)))
    return nodes
