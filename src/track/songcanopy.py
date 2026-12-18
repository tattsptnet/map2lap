"""Suspended timber walkways and curtains of lianas over rainforest straights."""
import numpy as np

from track import songlandscape, songorbit, songscenery, songstructures


def _frame(deck, walls, row):
    """Horizontal span axes and top of the local walls' footings, or None on a crowded bend. Pure."""
    origin = deck.centre[row]
    across = songstructures._unit(deck.right[row]*[1., 0., 1.])
    back = np.cross(across, [0., 1., 0.])
    # The entire crown lies within 60 m. Allow another 50 for the widest pit,
    # including a road sample, on a neighbouring arm or the far side of a hairpin.
    near = abs(deck.distance-deck.distance[row]) <= 110.
    delta = deck.centre[~near]-origin
    if np.any(delta[:, 0]**2+delta[:, 2]**2 < 110.**2):
        return None
    local = walls[:, near, :].reshape(-1, 3)-origin
    # Roots stop 30 m from the centre. Allow a road interval around the trunk
    # and keep the high side of the bank clear below the lowest hanging tendril.
    local = local[abs(local@back) < 17.]
    if not len(local) or np.any(abs(local@across) > 28.):
        return None
    return origin+[0., max(0., local[:, 1].max()), 0.], across, back


def _sites(pit, left, right, rng, layout=None):
    """Pick spaced supports off the pit straight and both approaches to every vault."""
    deck = pit.deck
    d = deck.distance
    # Reserve the full canopy radius around the garages and another tunnel bay
    # at each portal for the entrance arch and advance signs.
    clear = abs(pit.offset(d)) > pit.access_end+65.
    stations, spans = layout or songstructures.tunnel_layout(deck, pit.circuit, pit)
    for a, b in spans:
        clear &= (d < stations[a]-85.) | (d > stations[b]+85.)
    walls = np.stack((left, right))
    # Try a support every ten metres. Spacing leaves open sky even between two vine runs.
    rows = np.unique(np.searchsorted(d, np.arange(0., d[-1], 10.)))
    next_at = 0.
    chosen = []
    for row in rows[clear[rows]]:
        if d[row] < next_at:
            continue
        frame = _frame(deck, walls, row)
        if frame is not None:
            chosen.append(frame)
            next_at = d[row]+rng.uniform(205., 365.)
    # Bound mesh cost even on extended laps while retaining sites throughout the song.
    if len(chosen) > 20:
        chosen = [chosen[i] for i in np.linspace(0, len(chosen)-1, 20).round().astype(int)]
    return chosen


def crossings(pit, left, right, seed, first_material, *, layout=None):
    """Fit Blender canopy assemblies across clear racing fields. Return KN5 paint, sheet and meshes."""
    rng = songorbit._random(seed, "suspension")
    sites = _sites(pit, left, right, rng, layout)
    if not sites:
        return [], [], []
    origin, across, back = map(np.stack, zip(*sites))
    # Rotate alternate spans by half a turn and vary the sag height, keeping
    # sockets shared by the branches and bridge. Only the buried feet stay fixed.
    flip = rng.choice([-1., 1.], len(sites))
    lift = rng.uniform(0., 3., len(sites))
    bridge = np.arange(len(sites)) % 2 == 0
    nodes = []
    for role, mask in (("tree", np.ones(len(sites), bool)), ("bridge", bridge), ("vine", ~bridge)):
        if not mask.any():
            continue
        vertices, faces = songstructures._parts("canopy")[role]
        x, y, z = vertices["pos"].T
        points = origin[mask, None]+flip[mask, None, None]*(
            across[mask, None]*x[:, None]+back[mask, None]*z[:, None])
        points[:, :, 1] += y+lift[mask, None]*(y > 0.)
        nodes += songlandscape.instances("canopy_"+role, first_material, points, vertices["uv"], faces)
    image = songstructures.diffuse_texture("canopy", "tree", "music_canopy.png")
    paint = songscenery._light_material("music_canopy", (.69, .65, .48), image[0], lit=True)
    paint.shader, paint.alpha_tested = "ksPerPixelAT", 1
    paint.props.append(("ksAlphaRef", .4, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)))
    return [paint], [image], nodes
