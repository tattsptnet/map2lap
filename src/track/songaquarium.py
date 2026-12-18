"""One clear, wall-to-wall enclosure around an Ocean Circuit, including the pit apron."""
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from track import obj_to_kn5, songground, songlandscape, songorbit, songscenery, songstructures, songwet


def _faces(rows, columns):
    """Inward winding for a cross section traversed from left wall to right wall. Pure."""
    i = np.arange(rows*columns).reshape(rows, columns)[:-1, :-1]
    return (i[..., None, None]+[[0, columns, 1], [1, columns, columns+1]]).reshape(-1, 3)


def _fit(left, right, x, height):
    """Map the 42 m reference section to the two wall feet, including their bank. Pure."""
    width = np.linalg.norm(right-left, axis=-1)
    points = left+(right-left)*((x+21.)/42.)[..., None]
    # The first six metres stay vertical to clear the garage backs. Only the curved
    # roof grows over the pit apron. Offset vertically like the boundary colliders.
    points[..., 1] += height + np.maximum(0., height-6.)*(width/42.-1.)
    return points


def _panes(left, right, distance, count, material, *, closed=True):
    """Sweep the Blender glazing along every deck row, sharing the closed lap seam."""
    verts = songstructures._parts("aquarium")["pane"][0]
    profile = verts[verts["pos"][:, 2] == 0.]
    profile = profile[np.argsort(-profile["uv"][:, 1])]
    x, y, _ = profile["pos"].astype(float).T
    points = _fit(left[:, None], right[:, None], x, y)
    points[:, 0], points[:, -1] = left, right
    if closed:
        points[-1] = points[0]
    # One repeat per support, even where an inner wall is much shorter in a hairpin.
    u = np.repeat(distance*(count/distance[-1]), len(x))
    uv = np.column_stack((u, -np.tile(profile["uv"][:, 1], len(distance))))
    nodes = obj_to_kn5.mesh_nodes("nocol_aquarium_pane", material, True, points.reshape(-1, 3),
                                  uv, _faces(len(distance), len(x)))
    for node in nodes:
        node.transparent = 1
        node.cast_shadows = 0
    return nodes


def _bays(left, right):
    """Distances and support centres along the tube axis in metres. Pure."""
    centre = (left+right)*.5
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(centre, axis=0), axis=1))]
    # A full number of 32 m Blender bays closes the support spacing at the finish.
    count = max(1, round(distance[-1]/32.))
    stations = (np.arange(count)+.5)*distance[-1]/count
    return distance, stations


def _sample(line, distance, at):
    """Cross sections at distances along a polyline. Pure."""
    return np.stack([np.interp(at, distance, coord) for coord in line.T], axis=-1)


def optics(extension):
    """Stage the shell shader and a periodic tangent-space sand normal for either road format."""
    shader = Path(__file__).with_name("map2lap_ocean.hlsl")
    (extension/shader.name).write_bytes(shader.read_bytes())
    # Match the 16 m runoff tile. Smooth away the aggregate grain before taking
    # the slope so individual pebbles do not sparkle at driving speed.
    from PIL import ImageFilter
    close, _ = songground._tiles("ocean")
    grey = Image.open(io.BytesIO(close)).convert("L").resize((512, 512))
    relief = np.asarray(grey.filter(ImageFilter.GaussianBlur(1.6)), dtype="f")
    dx, dz = (np.roll(relief, 1, axis)-np.roll(relief, -1, axis) for axis in (1, 0))
    normal = songstructures._unit(np.stack((dx, dz, np.full_like(dx, 16.)), axis=-1))
    Image.fromarray((127.5+127.5*normal).astype("uint8")).save(extension/"map2lap_sand.png")


def effects(extension, pit, left, right, seed):
    """Reflect cyan guide strips in the deck and place intermittent condensation under the ribs."""
    optics(extension)
    distance, stations = _bays(left, right)
    a, b = (_sample(line, distance, stations) for line in (left, right))
    # Three samples per luminous arch keep the nearest four within the shader's 12-light limit.
    lights = []
    for angle in (np.pi/8, np.pi/2, 7*np.pi/8):
        xyz = _fit(a, b, 20.646*np.cos(angle), 6.+14.146*np.sin(angle))
        lights.extend((p, (.09, .83, 1.15)) for p in xyz)
    songwet.write_lights(extension, lights)
    # One seal in three, with a different period and phase at each. Skip the pit apron.
    rng = songorbit._random(seed, "condensation")
    d = np.interp(stations, distance, pit.deck.distance)
    keep = abs(pit.offset(d)) > pit.access_end
    indices = np.flatnonzero(keep)[::3]
    centre, right_axis, up = pit.deck.frame(d[indices])
    # Stay within the middle lane. Intersect the vertical fall with the banked deck.
    offset = rng.uniform(-2., 2., len(indices))
    floor = centre+offset[:, None]*right_axis
    width = np.linalg.norm(b[indices]-a[indices], axis=1)
    # Inner edge of the flange at the crown of the fitted arch.
    height = 6.+14.02*width/42.*np.sqrt(1.-(2.*offset/width)**2)
    period = rng.uniform(3.2, 6.7, len(indices))
    phase = period*rng.random(len(indices))
    slopes = -up[:, (0, 2)]/up[:, 1:2]
    data = np.column_stack((floor, height, period, phase, slopes))
    (extension/"map2lap_drips.json").write_text(json.dumps(data.round(5).tolist(), allow_nan=False))


def tube(left, right, first, *, closed=True):
    """Glass, pressure rings and marker lights on the finished perimeter, in driving order."""
    sheet = songstructures.diffuse_texture("aquarium", "pane", "music_aquarium.png")
    glass = songscenery._light_material("music_aquarium_pane", (.19, .37, .44), sheet[0], lit=True)
    glass.blend = 1
    materials = [glass]
    distance, stations = _bays(left, right)
    nodes = _panes(left, right, distance, len(stations), first, closed=closed)
    parts = songstructures._parts("aquarium")
    for role, colour in (("rib", (.035, .084, .14)), ("inlay", (.35, .58, .69)),
                         ("guide", (.08, 1.94, 2.26)), ("clasp", (2.5, .82, .22))):
        verts, faces = parts[role]
        x, y, z = verts["pos"].astype(float).T
        at = stations[:, None]-z

        points = _fit(_sample(left, distance, at), _sample(right, distance, at), x, y)
        nodes += songlandscape.instances("aquarium_"+role, first+len(materials), points, verts["uv"], faces)
        materials.append(songscenery._light_material("music_aquarium_"+role, colour, lit=role in ("rib", "inlay")))
    return materials, [sheet], nodes


def _water(seed):
    """Seamless light shafts and refracted surface bands over a deep blue horizon. Pure."""
    rng = songorbit._random(seed, "sun shafts")
    w, h = 2048, 1024
    u = np.arange(w, dtype="f")[None, :]/w
    v = np.linspace(1., -1., h, dtype="f")[:, None]
    noise = songorbit._noise(rng, w, h)
    t = u+.014*v+.002*noise
    rays = np.zeros_like(noise)
    for n, weight in ((14, .26), (31, .19), (93, .12), (265, .046)):
        rays += weight*np.sin(2*np.pi*n*t+rng.uniform(0., 2*np.pi))
    light = np.clip(v+.14, 0., 1.)
    ripple = np.exp(-5.*abs(np.sin(103.*v+3.*noise)))
    value = np.clip(.17+v*.93+light*(.12*noise+.49*rays+.37*ripple), 0., 1.)
    value += (1.-value)*np.clip((v-.52)*2.1, 0., 1.)
    ramp = np.array([[2, 20, 50], [3, 60, 91], [4, 110, 142], [15, 166, 182],
                     [62, 209, 224], [161, 248, 243]])
    rgb = np.stack([np.interp(value, np.linspace(0., 1., len(ramp)), c) for c in ramp.T], axis=-1)
    stream = io.BytesIO()
    Image.fromarray(rgb.astype("uint8")).save(stream, "JPEG", quality=94)
    return stream.getvalue()


def backdrop(centre, seed, material):
    """Close the view around the 600 m reef apron with an inward-facing underwater panorama."""
    mid = (centre.min(axis=0)+centre.max(axis=0))*.5
    radius = np.linalg.norm(np.ptp(centre, axis=0)*.5+750.)
    u, v = np.meshgrid(np.linspace(0., 1., 97), np.linspace(0., 1., 49))
    theta, phi = u.ravel()*2*np.pi, v.ravel()*np.pi
    points = mid+radius*np.column_stack((np.sin(phi)*np.cos(theta), np.cos(phi), np.sin(phi)*np.sin(theta)))
    nodes = obj_to_kn5.mesh_nodes("nocol_aquarium_water", material, True, points,
                                  np.column_stack((u.ravel(), -v.ravel())), _faces(*u.shape))
    for node in nodes:
        node.cast_shadows = 0
    sheet = "music_deep_water.jpg"
    paint = songscenery._light_material("music_deep_water", (.67, .82, .93), sheet)
    return paint, (sheet, _water(seed)), nodes
