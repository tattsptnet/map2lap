"""Reef walls, kelp beds and schools of fish around the submerged Circuit."""
import io

import numpy as np
from PIL import Image

from track import songaquarium, songlandscape, songorbit, songscenery, songstructures


# Entrance, repeating section and fittings. All sockets share the glass reference section.
PASSAGES = (("bow", "frames", "anchor"), ("rockgate", "reefarch", "anemones"),
            ("lock", "pod", "antenna"), ("ventfield", "chimney", "plume"))


def passages(runs, seed):
    """Yield the Blender role and station in metres for each clear run. Pure."""
    rng = songorbit._random(seed, "ocean passages")
    bag, previous = [], None
    for start, end in runs:
        if not bag:
            bag = list(rng.permutation(len(PASSAGES)))
            if bag[-1] == previous:
                bag.reverse()
        previous = bag.pop()
        gate, body, extra = PASSAGES[previous]
        yield gate, start
        yield extra, start
        # A bay is roughly one glass rib pitch. Keep one open sightline between clusters.
        count = max(2, round((end-start)/rng.uniform(34., 48.)))
        for at in np.linspace(start, end, count+1)[1:]:
            yield body, at
            if extra in ("plume", "anemones") and rng.random() < .5:
                yield extra, at


def runs(stations, spans):
    """Split long clear stretches into galleries with a glass bay between them. Pure."""
    for first, last in spans:
        start, end = stations[first], stations[last]
        # At least 90 m per gallery, with 32 m of unobstructed reef between them.
        count = max(1, int((end-start+32.)/122.))
        bounds = np.linspace(start, end+32., count+1)
        for a, b in zip(bounds, bounds[1:]):
            yield a, b-32.


def crossings(pit, left, right, layout, seed, material):
    """Sweep each socket along the same two banked wall lines as the aquarium glass."""
    nodes = []
    distance = pit.deck.distance
    for i, (role, station) in enumerate(passages(runs(*layout), seed)):
        verts, faces = songstructures._parts("oceanpass")[role]
        x, y, z = verts["pos"].astype(float).T
        at = station-z
        if abs(pit.offset(station)) <= pit.access_end+abs(z).max():
            continue
        a, b = (songaquarium._sample(line, distance, at) for line in (left, right))
        points = songaquarium._fit(a, b, x, y)
        nodes += songlandscape.instances(f"ocean_passage_{role}_{i}", material, points[None], verts["uv"], faces)
    return nodes


def _seabed(x, z, y, clearance, seed):
    """Sculpt shelves and a deep blue outer basin in y. Return its relative depth."""
    rng = songorbit._random(seed, "seabed")
    # Keep one full cell beyond the widest garage wall. Light reaches the shelf on
    # either side of the glass, then the seabed falls away between the spires.
    margin = max(60., 45.+np.hypot(x[1]-x[0], z[1]-z[0]))
    shelf = np.clip((clearance-margin)/28., 0., 1.)
    depth = np.clip((clearance-95.)/240., 0., 1.)
    ridge = np.sin(x/35.+z[:, None]/29.+rng.uniform(0., 2*np.pi))
    y += shelf*shelf*(3.-2.*shelf)*(3.+3.*ridge)-depth*depth*(3.-2.*depth)*65.
    return depth


def _floor_image(x, z, y, depth, shade, seed):
    """Colour the slopes of y and soften the contact shadows beneath the reef. Pure."""
    rng = songorbit._random(seed, "sand")
    dz, dx = np.gradient(y, z, x)
    shape = (2048, 2048)

    def noise(h, w):
        return songlandscape.resize(rng.standard_normal((h, w), dtype="f"), shape)

    fine = noise(346, 412)
    grain = rng.standard_normal(shape, dtype="f")
    tint = songlandscape.resize(.42+.17*dx-.2*dz-.28*depth-.21*shade, shape)
    tint = tint+.084*noise(26, 34)+.061*fine+.03*grain
    colours = np.array([[3, 19, 53], [7, 54, 95], [13, 118, 144], [65, 171, 177],
                        [124, 219, 211], [194, 248, 243]])
    pixels = np.empty((*shape, 3), dtype="uint8")
    for channel, ramp in enumerate(colours.T):
        pixels[:, :, channel] = np.interp(tint, np.linspace(0., 1., len(ramp)), ramp)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "JPEG", quality=94)
    return stream.getvalue()


def _reef(x, z, y, clearance, seed, material):
    """Arrange the tall spires behind the reef and place the fronds nearest the glass."""
    rng = songorbit._random(seed, "reef")
    nodes = []
    shade = np.zeros_like(y)
    # Density falls with distance. Leave space between the low coral gardens for
    # kelp forests and occasional clusters of porous tube sponges.
    for role, count, low, high, size in (("spire", 34, 205., 515., 1.94),
                                         ("buttress", 23, 158., 335., 1.7),
                                         ("sponge", 42, 55., 93., 1.6),
                                         ("coral", 136, 50., 94., 1.5),
                                         ("kelp", 215, 51., 99., 1.44),
                                         ("seagrass", 140, 50., 78., 1.35),
                                         ("buoys", 15, 50., 86., 1.5),
                                         ("pipes", 18, 50., 79., 1.65),
                                         ("cable", 17, 50., 89., 1.3),
                                         ("container", 12, 50., 83., 1.26)):
        verts, _ = songstructures._parts("ocean")[role]
        rocks = role in ("spire", "buttress")
        sites = clearance
        if not rocks:
            phase = rng.uniform(-np.pi, np.pi)
            bank = np.sin(x/24.+phase)+np.cos(z[:, None]/36.-phase)
            sites = np.where(bank > -.28, clearance, 0.)
        nodes += songlandscape.scatter(x, z, y, sites, rng, "ocean", role, material+int(not rocks),
                                       count, low, high, size, foot=verts["pos"][:, 1] < 0.)
    # Each placement shares a terrain vertex with the floor. Preserve contact
    # shadows with the shadows of individual alpha-tested fronds switched off.
    for node in nodes:
        points = node.vertices["pos"]
        i = np.rint((points[:, 0]-x[0])/(x[1]-x[0])).astype(int)
        j = np.rint((points[:, 2]-z[0])/(z[1]-z[0])).astype(int)
        foot = points[:, 1] < y[j, i]+.25
        shade[j[foot], i[foot]] = 1.
    return nodes, shade


# Count, members, maximum scale, turning radius (m), cruising speed (m/s), beat frequency (Hz).
# A whale shark needs a broad turn. Small fish travel in a tighter formation at a faster cadence.
SWIMMERS = {
    "manta": (18, 1, 1.72, 25., 3.2, .28), "shark": (32, 1, 1.76, 33., 3.9, .34),
    "shoal": (32, 14, 1.23, 18., 2.8, 1.34), "tang": (24, 12, 1.15, 15., 2.4, 1.12),
    "whale": (13, 1, 1.85, 39., 2.1, .16), "hammerhead": (22, 1, 1.52, 23., 3.6, .52),
    "turtle": (32, 1, 1.61, 13., 1.32, .31), "barracuda": (21, 8, 1.19, 21., 4.7, 1.31),
    "sardine": (20, 36, 1.14, 12., 3.2, 2.1), "bannerfish": (24, 10, 1.24, 16., 2.3, 1.06),
    "mola": (24, 1, 1.32, 18., 1.42, .38), "octopus": (16, 1, 1.9, 23., 1.84, .24),
}


def _formation(role, centre, rng):
    """Start the animals tangent to their individual figure eights around centre."""
    _, members, size, radius, speed, frequency = SWIMMERS[role]
    verts, faces = songstructures._parts("ocean")[role]
    angle = rng.uniform(-np.pi, np.pi)
    # Stagger the fish in three ranks with a body length between neighbours.
    rank, column = np.divmod(np.arange(members), 6)
    offsets = np.zeros((members, 3))
    offsets[:, 1] = rng.uniform(-2., 2., members)
    if role == "sardine":
        # Distribute a compact bait ball throughout a sphere, including its core.
        offsets = rng.normal(size=(members, 3))
        offsets *= 5.*np.cbrt(rng.random((members, 1)))/np.linalg.norm(offsets, axis=1, keepdims=True)
    elif members > 1:
        offsets[:, 0] = (column-2.5)*6.+rank*2.+rng.uniform(-.7, .7, members)
        offsets[:, 2] = (rank-1)*3.2+rng.uniform(-.5, .5, members)
    heading = np.full(members, angle)
    dx, dz = np.cos(heading), np.sin(heading)
    ahead, lift, side = offsets.T
    origins = centre+np.column_stack((ahead*dx-dz*(radius+side), lift, ahead*dz+dx*(radius+side)))
    roll = rng.uniform(-.23, .23, (members, 1))
    scale = size*rng.uniform(.58, 1., (members, 1))
    a, b, c = verts["pos"].T
    up = np.cos(roll)*b-np.sin(roll)*c
    side = np.sin(roll)*b+np.cos(roll)*c
    local = np.stack((a*dx[:, None]-side*dz[:, None], up, a*dz[:, None]+side*dx[:, None]), axis=2)
    points = origins[:, None]+scale[:, :, None]*local
    # Whole UV repeats identify members even after CSP reorders vertices. All faces of
    # one animal keep the same offset, leaving the repeating texture and its gradients intact.
    uv = np.broadcast_to(verts["uv"], (*points.shape[:2], 2)).copy()
    uv[:, :, 0] += np.arange(members)[:, None]
    # Bound phase differences to about half a body length so the school stays together.
    pace = .1*np.sin(np.arange(members)*2.4)
    fish = np.column_stack((origins[:, (0, 2)], heading, scale, roll, pace, np.sqrt(size/scale)))
    path = dict(kind=role, radius=radius, x=centre[0], z=centre[2], omega=speed*rng.uniform(.82, 1.18)/SWIMMERS[role][3],
                beat=frequency*2*np.pi*rng.uniform(.87, 1.13), phase=rng.uniform(0., 2*np.pi), fish=fish.tolist())
    return points, uv, faces, path


def school(role, name, centre, rng, material, paths, *, terrain=None):
    """Prepare a school in local metres or raise it above the installed terrain."""
    points, uv, faces, path = _formation(role, centre, rng)
    # Reserve wing deflection, heave and the upward escape of small schools.
    # The tangent can turn broadside to the orbit, so include the entire body radius.
    stroke = 1.+3.5*SWIMMERS[role][2]+(4. if SWIMMERS[role][1] > 1 else 0.)
    fish = np.asarray(path["fish"])
    radius = path["radius"]
    radii = radius+np.hypot(fish[:, 0]-centre[0]+radius*np.sin(fish[:, 2]),
                            fish[:, 1]-centre[2]-radius*np.cos(fish[:, 2]))
    body = np.linalg.norm(songstructures._parts("ocean")[role][0]["pos"], axis=1).max()
    reach = np.max(radii+body*fish[:, 3])+stroke
    if terrain is not None:
        x, z, y = terrain
        i, j = (np.searchsorted(axis, value+np.array([-reach, reach]))
                for axis, value in ((x, centre[0]), (z, centre[2])))
        floor = y[max(0, j[0]-1):j[1]+1, max(0, i[0]-1):i[1]+1].max()
        points[:, :, 1] += max(0., floor+1.+stroke-points[:, :, 1].min())
    nodes = songlandscape.instances(name, material, points, uv, faces)
    # AC culls the original bounding sphere even while the vertex buffer is moving.
    for node in nodes:
        node.bs_center = tuple(centre)
        node.bs_radius = float(np.hypot(reach, abs(points[:, :, 1]-centre[1]).max()+stroke))
        paths[node.name] = path
    return nodes


def _schools(x, z, y, clearance, seed, material, paths):
    """Place swimmers both across the roof and broadside between the kelp and the spires."""
    rng = songorbit._random(seed, "shoals")
    # Leave room for the highest garage bay, the bank and a downstroke.
    crown = y[clearance < 45.].max()+28.
    nodes = []
    for slot, role in enumerate(SWIMMERS, 1):
        count, members, size, radius, _, _ = SWIMMERS[role]
        # Clearance includes the widest pit, a road sampling interval and the entire
        # swept body, allowing for an outstretched fin at the outside of the turn.
        verts = songstructures._parts("ocean")[role][0]["pos"]
        # Include the longest downward appendage at full roll, a stroke and 2 m of rank jitter.
        bottom = np.max(np.maximum(0., -verts[:, 1])+.23*np.abs(verts[:, 2]))
        roof = crown+max(21., 3.+size*(bottom+3.5))
        # A three-rank school spans up to 20 m from its centre, a bait ball only 5 m.
        spread = 5. if role == "sardine" else 21. if members > 1 else 0.
        reach = radius+spread+(np.linalg.norm(verts, axis=1).max()+3.5)*size+(5. if members > 1 else 1.)
        for overhead in (False, True):
            cells = clearance < 18. if overhead else (clearance > 50.+reach) & (clearance < 146.)
            number = count//3 if overhead else count-count//3
            j, i = songlandscape._spread(x, z, np.flatnonzero(cells), number, rng)
            height = roof+rng.uniform(0., 18., len(i)) if overhead else y[j, i]+rng.uniform(14., 34., len(i))
            for k, centre in enumerate(np.column_stack((x[i], height, z[j]))):
                name = f"ocean_{role}_{k}"+("_overhead" if overhead else "")
                nodes += school(role, name, centre, rng, material+slot, paths, terrain=(x, z, y))
    # The bubble plumes are rooted beside the reef and share its cutout atlas.
    sites = np.flatnonzero((clearance > 82.) & (clearance < 138.))
    j, i = songlandscape._spread(x, z, sites, 85, rng)
    if len(i):
        verts, faces = songstructures._parts("ocean")["bubble"]
        origins = np.column_stack((x[i], y[j, i]+rng.uniform(1., 19., len(i)), z[j]))
        points = origins[:, None]+rng.uniform(.68, 1.28, (len(i), 1, 1))*verts["pos"]
        nodes += songlandscape.instances("ocean_bubble", material, points, verts["uv"], faces)
    return nodes


def landscape(x, z, y, clearance, seed, material, *, paths=None):
    """Sculpt the submerged Circuit in y. Return KN5 materials, textures and visual reef meshes."""
    depth = _seabed(x, z, y, clearance, seed)
    nodes, shade = _reef(x, z, y, clearance, seed, material+1)
    images = [("music_seabed.jpg", _floor_image(x, z, y, depth, shade, seed)),
              songstructures.diffuse_texture("ocean", "spire", "music_spire.jpg"),
              songstructures.diffuse_texture("ocean", "coral", "music_reef.png")]
    lighting = (("floor", (.34, .58, .69)), ("spire", (.36, .47, .65)),
                ("reef", (.90, .85, .92)))
    materials = [songscenery._light_material("music_ocean_"+name, colour, image, lit=True)
                 for (image, _), (name, colour) in zip(images, lighting)]
    for role in SWIMMERS:
        image = songstructures.diffuse_texture("ocean", role, f"music_{role}.jpg")
        images.append(image)
        materials.append(songscenery._light_material("music_ocean_swimmer_"+role, (.93, .90, .95), image[0], lit=True))
    reef = materials[2]
    reef.shader, reef.alpha_tested = "ksPerPixelAT", 1
    reef.props.append(("ksAlphaRef", .4, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)))
    nodes += _schools(x, z, y, clearance, seed, material+2, {} if paths is None else paths)
    return materials, images, nodes
