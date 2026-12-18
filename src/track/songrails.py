"""Fit Blender guardrails to song lane changes and the outer shoulders of the pit access roads."""
import numpy as np

from track import obj_to_kn5, songcourse, songpit, songstructures


# One second at 100 km/h from the shoulder to the full 85.5 cm height.
RAMP = 28.


def _open_sections(start, end, portals):
    """Parts of a taper outside the tunnel shells, with the two ends that meet a portal marked. Pure."""
    joined = False
    for entrance, exit in portals:
        if exit < start:
            continue
        if entrance > end:
            break
        if start < entrance:
            yield start, entrance, joined, True
        start = exit
        joined = True
    if start < end:
        yield start, end, joined, False


def _approaches(runs, portals, low, high):
    """Leave a full ramp before or after a portal, up to the nearest pit mouth or road end. Pure."""
    sections = []
    for a, b in runs:
        for start, end, first, last in _open_sections(a, b, portals):
            # A taper may begin just a metre before the tunnel. Start the rise on the preceding
            # constant-width shoulder and join an earlier rail if the extra approach reaches it.
            if last:
                start = min(start, end-RAMP)
            if first:
                end = max(end, start+RAMP)
            start, end = max(low, start), min(high, end)
            if start >= end:
                continue
            while sections and start <= sections[-1][1]:
                prev, stop, first, _ = sections.pop()
                start, end = min(start, prev), max(stop, end)
            sections.append((start, end, first, last))
    return sections


def _ease(distance, length):
    """Smooth rise over length metres with level ends. Pure."""
    t = np.clip(distance/length, 0., 1.)
    return t*t*(3-2*t)


def _path(deck, sign, section, pit_width):
    """Feet, lateral axes and vertical scales at the model's one-metre ribs. Pure."""
    start, end, join_start, join_end = section
    # Fit whole four-metre modules between the exact endpoints, including portals between road rows.
    count = max(1, round((end-start)/4))
    at = np.linspace(start, end, 4*count+1)
    centre, right, up = deck.frame(at)
    rim = np.interp(at, deck.distance, deck.rim)
    if pit_width is not None:
        # The asphalt follows straight chords between sampled rows, including around the lap seam.
        rim += np.interp(at, deck.distance, pit_width)
    # The inner beam face meets the tunnel panel 1.37 m off the road. This leaves the
    # 14 cm luminous rim clear even beside the broader base of the pit panels.
    foot = centre + (sign*(rim-.33))[:, None]*right
    # Keep full height at a portal even where the pit leaves less than a full ramp.
    ramp = min(RAMP, end-start) if join_start or join_end else RAMP
    rise = np.ones_like(at)
    if not join_start:
        rise *= _ease(at-start, ramp)
    if not join_end:
        rise *= _ease(end-at, ramp)
    # Sink the tips 2 cm. Keep 2% (17.5 mm) of the section there so the cap triangles
    # retain area beneath the shoulder without the model showing through the deck underside.
    return foot-.02*up, right, (.02+.98*rise)[:, None]*up


def _fit(vertices, path):
    """Map GLB X along the ribs, Y up and Z to driver's right, keeping inserts on their panels. Pure."""
    x, y, z = vertices["pos"].astype(float).T
    # Each module is split at whole metres. Bend the panel and its decals on the same chord.
    step = np.minimum((x+2).astype(int), 3)
    i = np.arange(0, len(path[0])-1, 4)[:, None]+step
    t = (x+2-step)[:, None]
    def along(axis):
        return axis[i] + t*(axis[i+1]-axis[i])
    foot, right, height = path
    return along(foot) + (y+.02)[:, None]*along(height) + z[:, None]*along(right)


def _rail(deck, sign, section, name, materials, pit_width=None):
    """Bend one run of twin beams or pit panels onto the banked deck."""
    path = _path(deck, sign, section, pit_width)
    asset = "rail_twin" if pit_width is None else "rail_panel"
    roles = {**materials, "accent": materials["magenta" if sign < 0 else "cyan"]}
    if pit_width is None:
        roles["screen"] = materials["screen_left" if sign < 0 else "screen_right"]
    nodes = []
    for role, (vertices, faces) in songstructures._parts(asset).items():
        points = _fit(vertices, path)
        triangles = faces + (np.arange(len(points))*len(vertices))[:, None, None]
        batch = obj_to_kn5.mesh_nodes(name+"_"+role, roles[role], True, points.reshape(-1, 3),
                                      np.tile(vertices["uv"]*[1., -1.], (len(points), 1)), triangles.reshape(-1, 3))
        for node in batch:
            node.cast_shadows = 0
            if role == "screen":
                # AC culls back faces. Show the same single translucent sheet from both sides.
                node.transparent = 1
                back = node.indices.reshape(-1, 3)[:, ::-1]
                node.indices = np.concatenate((node.indices, back.ravel()))
        nodes.extend(batch)
    return nodes


def merge_rails(deck, base_lanes, portals, materials, pit=None, *, circuit=False):
    """Twin rails on the shoulder where a lane opens or closes, cut at tunnel portals."""
    pitch = songcourse.CIRCUIT_LANE if circuit else songcourse.ROUTE_LANE
    left, right = songcourse.lane_split(2*deck.width/pitch, base_lanes)
    nodes = []
    for sign, side, count in ((-1, "left", left), (1, "right", right)):
        # Ignore sub-millimetre roundoff in the banked width on constant stretches.
        section = np.flatnonzero(abs(np.diff(count))*pitch > .0002)
        if not len(section):
            continue
        low, high = 0., deck.distance[-1]
        if pit is not None and sign > 0:
            low = pit.station(songpit.ACCESS_END)
            if pit.circuit:
                high = pit.station(-songpit.ACCESS_END)
        runs = [deck.distance[[run[0], run[-1]+1]]
                for run in np.split(section, np.flatnonzero(np.diff(section) != 1)+1)]
        for i, span in enumerate(_approaches(runs, portals, low, high)):
            nodes.extend(_rail(deck, sign, span, f"nocol_music_merge_rail_{side}_{i}", materials))
    return nodes


def pit_rails(deck, pit, materials):
    """Follow the outer rim of the banked deck around both pit access roads."""
    width = pit.width(deck.distance)
    nodes = []
    for label, ends in (("entry", [-songpit.ACCESS_END, -songpit.GARAGE_END]),
                        ("exit", [songpit.GARAGE_END, songpit.ACCESS_END])):
        start, end = pit.station(ends)
        nodes.extend(_rail(deck, 1, (start, end, False, False),
                           "nocol_music_pit_rail_"+label, materials, width))
    return nodes
