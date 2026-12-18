"""The planets on the night sky of a Space song stage: which ones, where and how they are lit.

map2lap_moon.lua draws them from map2lap_planets.json with the models of map2lap_planets.kn5, moved with the camera:
at infinity, with a fixed angular size, so they stand still while the car drives. Directions are in AC's world (y up)."""
import hashlib
import io
import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from track import kn5, obj_to_kn5

KINDS = ("saturn", "giant", "neptune", "ice", "ocean", "dune", "jade", "violet", "ember")
# Apparent radii in degrees including rings. Leave room for smaller companions and occasional close encounters
# without filling the whole upper half of the 56 degree cockpit view.
COMPANION = (1.3, 3.4)
FEATURED = (4., 10.)
RING_OUTER = 2.27
TEXTURES = ("map2lap_moon.png", "map2lap_clouds.png",
            *(f"map2lap_planet_{kind}.png" for kind in (*KINDS, "rings")))
JSON = "map2lap_planets.json"
# The models the sky script draws each planet with, scaled and turned per planet: a unit sphere and Saturn's rings in
# its equator plane (local y is the pole).
MODELS, BODY, RINGS = "map2lap_planets.kn5", "M2L_PLANET_BODY", "M2L_PLANET_RINGS"
RING_INNER = 1.24
# Keep the driving band clear of the road silhouette and leave dark sky between neighbouring discs.
HORIZON, APART = np.radians(4.), np.radians(5.)
# The highest centre: a driver looking ahead sees about 28 degrees above the horizon (a vertical field of view near 56).
TOP, HALF_VIEW = np.radians([24., 28.])
# Light from 56 degrees beside the viewer: about four fifths of each disc is lit and the terminator still shows.
FRONT, SIDE = .55, .835


def extent(planet):
    """Angular radius in radians of everything drawn for a planet: including Saturn's rings. Pure."""
    return np.arcsin(np.sin(planet["radius"]) * (RING_OUTER if planet["kind"] == "saturn" else 1))


def _seed(song):
    """A stable seed from a song id. Pure."""
    return int.from_bytes(hashlib.sha256(str(song).encode()).digest()[:8], "little")


def _direction(azimuth, elevation):
    """A unit vector in AC's world from azimuth and elevation in radians. Pure."""
    return np.array([np.cos(elevation)*np.sin(azimuth), np.sin(elevation), np.cos(elevation)*np.cos(azimuth)])


def _rotate(vector, axis, angle):
    """vector turned by angle about the unit axis (Rodrigues). Pure."""
    return (vector*np.cos(angle) + np.cross(axis, vector)*np.sin(angle)
            + axis*np.dot(axis, vector)*(1-np.cos(angle)))


def _pole(centre, rng, opening):
    """A rotation pole tipped toward or away from the viewer by opening (radians) and rolled up to 30 degrees. Pure."""
    up = np.array([0., 1., 0.]) - centre*centre[1]
    up /= np.linalg.norm(up)
    pole = up*np.cos(opening) + centre*np.sin(opening)*rng.choice((-1., 1.))
    return _rotate(pole, centre, np.radians(rng.uniform(-30., 30.)))


def _light(centre, side):
    """Light from the viewer's side of a planet, turned toward the stage's shared light side. Pure."""
    across = side - centre*np.dot(side, centre)
    across /= np.linalg.norm(across)
    light = -centre*FRONT + across*SIDE
    return light / np.linalg.norm(light)


def _elevation(rng, reach, region):
    """Sample an elevation for a disc of angular radius reach in the given sky region."""
    if region in ("ahead", "below"):
        angle = rng.uniform(HORIZON + reach, min(TOP, HALF_VIEW - reach))
        return angle if region == "ahead" else -angle
    # Uniform height on the unit sphere gives equal probability per solid angle, even at the poles.
    if region == "sphere":
        return np.arcsin(rng.uniform(-1., 1.))
    angle = np.arcsin(rng.uniform(np.sin(HALF_VIEW), 1.))
    return angle if region == "overhead" else -angle


def _place(rng, planet, placed, region):
    """Find a centre in region clear of all placed discs and rings."""
    reach = extent(planet)
    for _ in range(500):
        elevation = _elevation(rng, reach, region)
        centre = _direction(rng.uniform(0., 2*np.pi), elevation)
        if all(np.arccos(np.clip(np.dot(centre, p["centre"]), -1., 1.)) > reach + extent(p) + APART for p in placed):
            return centre
    raise RuntimeError("no free place in the sky for " + planet["kind"])


def planets(song):
    """Six to eight distinct worlds for the song id song: every build and layout of a song gets the same sky. Pure.

    Each planet: kind, centre (unit direction), radius (angular, radians), pole (unit), light (unit direction toward
    its sun), spin (radians about the pole at the start) and period (seconds per turn)."""
    rng = np.random.Generator(np.random.PCG64(_seed(song)))
    kinds = rng.choice(KINDS, size=rng.integers(2, 5), replace=False)
    # A continuous curve favours mid-sized discs while still allowing very large ones.
    small, large = FEATURED
    def large_radius():
        return small + (large - small) * rng.random()**2

    featured = large_radius()
    # One light side for the stage: a horizontal direction, a little raised.
    side = _direction(rng.uniform(0., 2*np.pi), np.radians(20.))
    result = []

    def add(kind, region, degrees):
        reach = np.radians(degrees)
        radius = np.arcsin(np.sin(reach) / RING_OUTER) if kind == "saturn" else reach
        planet = {"kind": str(kind), "radius": float(radius)}
        centre = _place(rng, planet, result, region)
        # Saturn's rings open 12 to 30 degrees toward the viewer; other poles tip less, their bands stay level.
        opening = np.radians(rng.uniform(12., 30.) if kind == "saturn" else rng.uniform(0., 20.))
        planet.update(centre=centre, pole=_pole(centre, rng, opening), light=_light(centre, side),
                      spin=float(rng.uniform(0., 2*np.pi)),
                      # One to three minutes a turn: a storm visibly crosses the disc within a lap.
                      period=float(rng.uniform(60., 180.)))
        result.append(planet)

    # Finish the cockpit group first so the extra worlds never reshuffle a song's familiar skyline.
    for kind in kinds:
        add(kind, "ahead", rng.uniform(*COMPANION) if result else featured)
    remaining = [kind for kind in KINDS if kind not in kinds]
    regions = ("underfoot", "below", "overhead", "sphere")
    for kind, region in zip(rng.choice(remaining, size=len(regions), replace=False), regions):
        # A second large disc below the track is visible through gaps and on steep descents.
        add(kind, region, large_radius() if region == "underfoot" else rng.uniform(*COMPANION))
    return result


def planet_json(song):
    """The planets of the song id song as the bytes of map2lap_planets.json, rounded for stable files. Pure."""
    def plain(planet):
        return {key: (np.round(value, 5).tolist() if isinstance(value, np.ndarray) else
                      round(value, 5) if isinstance(value, float) else value) for key, value in planet.items()}
    return json.dumps({"planets": [plain(p) for p in planets(song)]}, sort_keys=True).encode()


def _sphere(rings=48, segments=96):
    """Positions, UVs and triangles of a unit sphere, longitude by latitude, without the poles' empty triangles. Pure."""
    lat = np.linspace(-np.pi/2, np.pi/2, rings + 1)[:, None]
    lon = np.linspace(0., 2*np.pi, segments + 1)[None, :]
    points = np.stack(np.broadcast_arrays(np.cos(lat)*np.cos(lon), np.sin(lat), np.cos(lat)*np.sin(lon)), -1)
    uv = np.stack(np.broadcast_arrays(lon/(2*np.pi), lat/np.pi + .5), -1)
    row = segments + 1
    i, j = np.meshgrid(np.arange(rings), np.arange(segments), indexing="ij")
    a = (i*row + j).ravel()
    triangles = np.r_[np.c_[a, a + row, a + 1][a // row != 0], np.c_[a + 1, a + row, a + row + 1][a // row != rings - 1]]
    return points.reshape(-1, 3), uv.reshape(-1, 2), triangles


def _annulus(segments=192):
    """Positions, UVs and triangles of Saturn's rings in the y = 0 plane, in planet radii. Pure."""
    angle = np.linspace(0., 2*np.pi, segments + 1)
    radius = np.array([RING_INNER, RING_OUTER])[:, None]
    points = np.stack(np.broadcast_arrays(radius*np.cos(angle), 0*angle, radius*np.sin(angle)), -1).reshape(-1, 3)
    uv = np.stack(np.broadcast_arrays(angle/(2*np.pi), np.array([[0.], [1.]])), -1).reshape(-1, 2)
    a = np.arange(segments)
    triangles = np.r_[np.c_[a, a + segments + 1, a + 1], np.c_[a + 1, a + segments + 1, a + segments + 2]]
    return points, uv, triangles


def model_bytes():
    """map2lap_planets.kn5: the hidden template meshes of the planets, the same bytes every time (via a temporary
    file)."""
    white = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(white, "PNG")
    # The sky script draws these meshes with its own shaders; the material only makes a valid kn5.
    material = kn5.Material("m2l_planet", "ksPerPixel", 0, 0, 0,
                            [("ksAmbient", 0., (0., 0.), (0., 0., 0.), (0., 0., 0., 0.))],
                            [("txDiffuse", 0, "m2l_planet.png")])
    nodes = [*obj_to_kn5.mesh_nodes(BODY, 0, True, *_sphere()), *obj_to_kn5.mesh_nodes(RINGS, 0, True, *_annulus())]
    for node in nodes:
        node.cast_shadows = 0
    root = kn5.Node(1, "M2L_PLANETS", 1, matrix=tuple(np.eye(4).ravel()), children=nodes)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp, MODELS)
        kn5.write(path, [("m2l_planet.png", white.getvalue())], [material], root)
        return path.read_bytes()
