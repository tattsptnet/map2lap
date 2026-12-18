"""CSP traffic on the painted lanes of a music stage."""
import re

import numpy as np

from track import songcourse


def _junction(centre, right, station, index, shift, outer, neighbour):
    """Polygon connecting an opening or closing outer lane to its neighbour. Pure."""
    # A 32 m taper gives a car travelling at 60 km/h about two seconds to cross one lane.
    a, b = np.searchsorted(station, station[index] + np.array([-16., 16.])).clip(0, len(centre)-1)
    left, far = sorted((outer, neighbour))
    return [(centre[i] + right[i]*(x-shift[i])).round(4).tolist()
            for i, x in ((a, left-1.), (a, far+1.), (b, far+1.), (b, left-1.))]


def plan(centre, side, circuit, lanes=3, pitch=None):
    """Traffic Planner lanes and merge polygons from banked song deck rows.

    lanes: usual count. Panel numbers run from the left of the widest possible road.
    pitch: metres of a lane, without it those of a three-lane lap or of a stage. Pure."""
    width = np.linalg.norm(side, axis=1)
    right = side / width[:, None]
    pitch = pitch or (float(2*width[0]/3) if circuit else songcourse.ROUTE_LANE)
    left, _ = songcourse.lane_split(2*width/pitch, lanes)
    shift = width-left*pitch
    divider = (lanes+1)//2
    station = np.r_[0., np.linalg.norm(np.diff(centre, axis=0), axis=1).cumsum()]
    rows = np.arange(len(centre))
    paths, junctions = [], []
    for panel in range(lanes+1):
        x = (panel+.5-divider)*pitch
        # A two-metre car needs half a metre of clearance to the moving edge.
        usable = abs(x-shift) <= width-1.5
        if not usable.any():
            continue
        loop = circuit and usable.all()
        order, metres, seam = rows, station, None
        if circuit and not loop:
            # Cut an intermittent lane inside a gap so a run through the timing line
            # stays connected and its ends meet the actual merge junctions.
            cut = np.flatnonzero(~usable[:-1])[0]
            order = np.r_[rows[cut:-1], rows[:cut+1]]
            metres = np.r_[station[cut:-1], station[:cut+1]+station[-1]] - station[cut]
            seam = len(rows)-1-cut
        starts, ends = np.flatnonzero(np.diff(np.r_[False, usable[order], False])).reshape(-1, 2).T
        for start, end in zip(starts, ends):
            last = end-1
            if (start or end < len(order)) and metres[last]-metres[start] < 48:
                continue  # Two half tapers plus one car-length gap between their maneuver zones.
            distance = metres[last]-metres[start]
            count = max(3, int(np.ceil(distance/8)))  # Cubic knots about every 8 m on song bends.
            indices = np.linspace(start, last, count+1).round().astype(int)
            if seam is not None and start < seam < last:
                # Meet the timing line on the same row as both through lanes.
                indices[1+np.argmin(abs(indices[1:-1]-seam))] = seam
            indices = np.unique(indices)
            if loop:
                indices = indices[:-1]  # The closing edge is implicit in CSP.
            indices = order[indices]
            path = centre[indices] + (x-shift[indices,None])*right[indices]
            lane_id = len(paths)+1
            paths.append(dict(id=lane_id, name=f"Lane {panel+1} ({lane_id})", role=1,
                              points=path.round(4).tolist(), loop=bool(loop)))
            for i in ([start] if start else []) + ([last] if end < len(order) else []):
                neighbour = x + (pitch if panel == 0 else -pitch)
                polygon = _junction(centre, right, station, order[i], shift, x, neighbour)
                junctions.append(dict(id=len(junctions)+1, name=f"Lane {panel+1} taper", points=polygon))
    # CSP drivers choose 60–100% of the limit in free flow, then slow for
    # curves, vehicles ahead and the individual model's top speed.
    return dict(lanes=paths, intersections=junctions, areas=[], songDivider=divider,
                rules=dict(laneRoles=[dict(name="Song road", priority=0, speedLimit=110)]))


def lane_metres(lanes):
    """Total metres available to traffic including each circuit's closing edge. Pure."""
    total = 0.
    for lane in lanes:
        points = np.asarray(lane["points"], dtype=float)
        if lane.get("loop"):
            points = np.vstack((points, points[0]))
        total += np.linalg.norm(np.diff(points, axis=0), axis=1).sum()
    return float(total)


def _panels(lanes):
    """Group generated lanes by painted panel, ordered left to right. Pure."""
    panels = {}
    for lane in lanes:
        match = re.fullmatch(r"Lane (\d+) \((\d+)\)", lane.get("name", ""))
        if not match or int(match[2]) != lane.get("id"):
            return None
        panels.setdefault(int(match[1]), []).append(lane)
    return dict(sorted(panels.items()))


def _session_lanes(data):
    """Translate generated taper polygons into neighbour IDs for the music mode. Pure."""
    lanes = data["lanes"]
    panels = _panels(lanes)
    if not panels:
        return None
    changes = {}
    for junction in data["intersections"]:
        match = re.fullmatch(r"Lane (\d+) taper", junction.get("name", ""))
        if not match or len(junction.get("points", [])) != 4:
            return None  # Leave custom traffic networks to CSP.
        panel = int(match[1])
        inner = panels.get(2 if panel == 1 else panel-1, [])
        if len(inner) != 1:
            return None
        # A curved lane can pierce both sides of the straight polygon. Its own endpoint
        # identifies the connection even there and on runs spanning the timing line.
        centre = np.mean(junction["points"], axis=0)
        ends = ((np.linalg.norm(centre-lane["points"][i]), lane["id"], key)
                for lane in panels.get(panel, []) if not lane["loop"]
                for i, key in ((0, "songOpen"), (-1, "songMerge")))
        distance, lane_id, key = min(ends, default=(np.inf, None, None))
        # The endpoint must be within one half of the 32 m junction of its centre.
        if distance > 16 or key in changes.get(lane_id, {}):
            return None
        changes.setdefault(lane_id, {})[key] = inner[0]["id"]
    return dict(data, intersections=[], lanes=[
        dict(lane, params={**lane.get("params", {}), **changes[lane["id"]]}) if lane["id"] in changes else lane
        for lane in lanes])


def _one_way(data):
    """Session copy of generated traffic data, including the original two-lane format. Pure."""
    if data.get("intersections"):
        return _session_lanes(data)
    lanes = data.get("lanes", [])
    if ([lane.get("name") for lane in lanes] != ["Left", "Right"]
            or data.get("areas") or data.get("rules")):
        return None
    left, right = (np.array(lane["points"]) for lane in lanes)
    if left.shape != right.shape or len(left) < 3 or lanes[0]["loop"] != lanes[1]["loop"]:
        return None
    circuit = lanes[0]["loop"]
    centre, side = (right+left)/2, (right-left)/2
    if circuit:
        centre = np.vstack((centre, centre[0]))
        side = 1.5*np.vstack((side, side[0]))
    else:
        side += 2*side/np.linalg.norm(side, axis=1)[:,None]
    converted = plan(centre, side, circuit)
    return _session_lanes(converted) if converted["intersections"] else converted


def _reverse(lane):
    """Run a lane from its other end, exchanging the entry and exit tapers. Pure."""
    params = dict(lane.get("params", {}))
    start, end = params.pop("songOpen", None), params.pop("songMerge", None)
    if start is not None:
        params["songMerge"] = start
    if end is not None:
        params["songOpen"] = end
    return dict(lane, points=lane["points"][::-1], params=params)


def _span(lane, edge, loop):
    """Rows of a temporary lane on the through lanes' common sample grid. Pure."""
    def nearest(point):
        return int(np.argmin(np.linalg.norm(edge-point, axis=1)))

    start, end = (nearest(np.asarray(lane["points"][i])) for i in (0, -1))
    if end < start and loop:
        end += len(edge)
    if end-start < 2:
        raise ValueError("Cannot locate a traffic taper on the road.")
    return np.arange(start, end+1) % len(edge)


def _shift(stations, rows, lap):
    """Fraction of a panel to shift at each station outside a temporary lane. Pure."""
    # Move one panel over 64 m of the 180 m or longer taper. Even a five-metre
    # panel then needs less than seven degrees of steering off the road tangent.
    start, end = stations[rows[0]], stations[rows[-1]]
    if lap:
        ahead = (start-stations) % lap
        behind = (stations-end) % lap
        distance = np.minimum(ahead, behind)
        distance[rows] = 0
    else:
        distance = np.maximum(0., np.maximum(start-stations, stations-end))
    t = np.clip(1-distance/64, 0, 1)
    return t*t*(3-2*t)


def _switch_edges(through, left, right):
    """Move temporary lanes to the opposite edge without crossing any through path. Pure."""
    # On a 2-to-3 widening the new painted panel can be on the left. It must
    # carry forward traffic on the right. Slide the two through paths together
    # to the left before the third opens. The next widening does the reverse.
    first, second = (np.asarray(lane["points"], dtype=float) for lane in through[:2])
    step = second-first  # One panel across the bank, including its vertical component.
    middle = first + step*((len(through)-1)/2)
    stations = np.r_[0., np.linalg.norm(np.diff(middle, axis=0), axis=1).cumsum()]
    lap = stations[-1]+np.linalg.norm(middle[-1]-middle[0]) if through[0]["loop"] else None
    offset = np.zeros(len(first))
    spans = []
    for group, sign, panel, neighbour in ((left, -1, -1, through[-1]), (right, 1, len(through), through[0])):
        edge = first + panel*step
        for lane in group:
            rows = _span(lane, edge, lap is not None)
            offset += sign*_shift(stations, rows, lap)
            spans.append((lane, rows, neighbour, sign))

    moved = {}
    for lane in through:
        points = np.asarray(lane["points"]) + offset[:, None]*step
        moved[lane["id"]] = dict(lane, points=points.round(4).tolist())
    for lane, rows, neighbour, sign in spans:
        points = np.asarray(moved[neighbour["id"]]["points"])[rows] - sign*step[rows]
        params = dict(lane["params"])
        for key in ("songOpen", "songMerge"):
            if key in params:
                params[key] = neighbour["id"]
        moved[lane["id"]] = dict(lane, points=points.round(4).tolist(), params=params)
    return moved


def _two_way(data):
    """Left panels oncoming, with the extra lane forward at every width. Pure."""
    panels = _panels(data["lanes"])
    if not panels or data.get("intersections") or data.get("areas"):
        raise ValueError("Oncoming traffic requires a generated music road.")
    # New plans put the direction pair after a fixed panel, even if a temporary
    # lane never opens. Older installs still need the path shifts below.
    if "songDivider" in data:
        return dict(data, lanes=[_reverse(lane) if panel <= data["songDivider"] else lane
                                 for panel, group in panels.items() for lane in group])
    groups = list(panels.values())

    def temporary(group):
        return any("songOpen" in lane.get("params", {}) or "songMerge" in lane.get("params", {}) for lane in group)

    left = groups.pop(0) if temporary(groups[0]) and min(panels) == 1 else []
    right = groups.pop() if groups and temporary(groups[-1]) else []
    if len(groups) < 2 or any(len(group) != 1 or temporary(group) for group in groups):
        raise ValueError("Oncoming traffic needs at least two continuous lanes.")
    through = [group[0] for group in groups]
    # The left panel opens first, then the right. Each increase from an odd
    # count adds an oncoming lane, each increase from even adds a forward lane.
    swap = len(through) % 2 == 0 if left else len(through) % 2 == 1
    moved = _switch_edges(through, left, right) if swap and (left or right) else {}
    reverse = {lane["id"] for lane in through[:len(through)//2]}
    reverse.update(lane["id"] for lane in (right if swap else left))
    lanes = [moved.get(lane["id"], lane) for lane in data["lanes"]]
    return dict(data, lanes=[_reverse(lane) if lane["id"] in reverse else lane for lane in lanes])


def upgrade(data, *, oncoming=False):
    """Session plan for the selected directions, or None to keep the exported file. Pure."""
    converted = _one_way(data)
    return _two_way(converted or data) if oncoming else converted
