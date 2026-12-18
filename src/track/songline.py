"""Driver chevrons and AC's race spline on the banked rows of a song track."""
import hashlib
import json
import re

import numpy as np

from app import mytracks
from track import airacing, fastlane, songscenery

DECK_STRIPS = 8


def _straight(a, b):
    """Interpolate the long approach or runout between two deck rows. Pure."""
    length = np.linalg.norm(b[1] - a[1])
    return np.linspace(a, b, int(np.ceil(length / fastlane.SPACING)) + 1)


def _fit(rows, circuit, fixed=None):
    """Minimum-curvature positions on sampled deck rows, centred at fixed stations. Pure."""
    centre = rows[:, 1]
    side = rows[:, 2] - centre
    half = np.linalg.norm(side, axis=1)
    right = side / half[:, None]
    # AC measures side clearances horizontally, even across a steep bank.
    room = half - fastlane.RACING_CLEARANCE
    if fixed is not None:
        # Float32 edge vertices can round asymmetrically far from the origin.
        spans = np.linalg.norm((rows[:, [0, 2]] - centre[:, None])[:, :, fastlane.XZ], axis=2)
        room = (spans.min(axis=1) - fastlane.RACING_CLEARANCE) / np.linalg.norm(right[:, fastlane.XZ], axis=1)
    # One steering knot per four deck rows (about 8 m) resolves the 35 m
    # circuit bends while keeping a long A–B stage affordable to optimise.
    end = len(rows) if circuit else len(rows)-1
    knots = np.linspace(0, end, int(np.ceil(len(rows)/4)) + 1).round().astype(int)
    if circuit:
        knots = knots[:-1]
    else:
        room[[0, -1]] = 0
    limit = room[knots]
    if fixed is not None:
        # Centre the knots that contribute to a pinned row. Clamping only the
        # row itself would put a kink at the grid edge, especially on short grids.
        reach = 4 + 2  # One interpolation interval plus the smoothing kernel's half-width.
        padded = np.pad(fixed, reach, mode="wrap" if circuit else "edge")
        limit[np.convolve(padded, np.ones(2*reach+1), mode="valid")[knots] > 0] = 0
    move = airacing.offsets(centre[knots][:, [0, 2]], right[knots][:, [0, 2]],
                            -limit, limit, circuit)
    # Interpolate a fraction of the available road so a closing lane always retains
    # the same edge clearance. Smooth the knot joins over one steering interval.
    fraction = np.divide(move, room[knots], out=np.zeros_like(move), where=room[knots] > 0)
    fraction = np.interp(np.arange(len(rows)), knots, fraction, period=len(rows) if circuit else None)
    fraction = np.convolve(np.pad(fraction, 2, mode="wrap" if circuit else "edge"),
                           np.array([1, 2, 3, 2, 1])/9, mode="valid")
    offset = room * fraction
    return centre + offset[:, None] * right, right


def _original(model):
    """Check that the generator still owns both the collision geometry and saved route."""
    try:
        files = json.loads((model.parent / mytracks.MUSIC_FILE).read_bytes())["files"]
        for key, path in (("model", model), (fastlane.ROUTE.as_posix(), model.parent / fastlane.ROUTE)):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != files[key]:
                    return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _deck(meshes):
    """Recover left, centre and right vertices from songtrack._deck in face order. Pure."""
    # KN5 splits can fall inside a row and repeat only some of its vertices.
    # Older racing decks have two strips. All refined layouts
    # keep the same centre vertex. Match consecutive cross sections at the joins.
    faces = np.concatenate([pos[indices] for name, (_, pos, _, indices) in meshes.items()
                            if re.fullmatch(r"1ROAD_deck_music(?:_\d+)?/\d+", name)])
    for strips in (2, DECK_STRIPS):
        if len(faces) % (2*strips):
            continue
        pairs = faces.reshape(-1, strips, 2, 3, faces.shape[-1])
        rows = np.stack((pairs[:,0,0,0], pairs[:,strips//2,0,0], pairs[:,-1,0,1]), axis=1)
        ends = np.stack((pairs[:,0,0,2], pairs[:,strips//2,0,2], pairs[:,-1,1,1]), axis=1)
        if np.array_equal(rows[1:], ends[:-1]):
            return np.concatenate((rows, ends[-1:]))


def _race_rows(deck, path, grid, circuit):
    """Fit rows, route metres through the finish and pinned grid samples. Pure."""
    metres = fastlane._distances(path)
    if circuit:
        if not np.array_equal(deck[0], deck[-1]):
            return None
        rear, _ = fastlane._project(path, metres, grid[0, [12, 14]])
        return deck[:-1], metres, (metres[:-1] >= rear) | (metres[:-1] == 0)

    # The approach and braking area are each a single long quad. Begin a car
    # length behind the rear grid guide and keep a car length off the end wall.
    start = np.linalg.norm(grid[0, [12, 14]] - path[0]) + fastlane.GRID_RUN_IN
    approach = np.linalg.norm(deck[1, 1] - deck[0, 1])
    runout = np.linalg.norm(deck[-1, 1] - deck[-2, 1])
    if approach < start or runout <= fastlane.GRID_RUN_IN:
        return None
    before = _straight(deck[1] + (deck[0]-deck[1]) * (start/approach), deck[1])
    after = _straight(deck[-2], deck[-1] + (deck[-2]-deck[-1]) * (fastlane.GRID_RUN_IN/runout))
    rows = np.concatenate((before[:-1], deck[1:-1], after[1:]))
    stations = np.r_[np.linspace(-start, 0., len(before))[:-1], metres,
                     metres[-1] + fastlane._distances(after[:, 1][:, fastlane.XZ])[1:]]
    return rows, stations, (stations <= 0.) | (stations >= metres[-1])


def _between_rows(values, circuit):
    """Sample each span including the last, omitting a repeated lap finish. Pure."""
    middle = (values[:-1] + values[1:]) / 2
    if circuit:
        return np.concatenate((values[:1], middle))
    return np.concatenate((values[:1], middle, values[-1:]))


def race_line(model, inputs, circuit):
    """Fit the verified song deck. Fall back to the full collision search on other geometry."""
    path, markers, meshes, mapped, rings, origin, _ = inputs
    grid = fastlane._grid(markers)
    if mapped or rings or origin or not len(grid) or not _original(model):
        return None
    deck = _deck(meshes)
    if deck is None or len(deck) != len(path) + (0 if circuit else 2):
        return None
    sampled = _race_rows(deck, path, grid, circuit)
    if sampled is None:
        return None
    rows, metres, fixed = sampled
    xyz, right = _fit(rows, circuit, fixed)
    if airacing.folded(xyz[:, fastlane.XZ], rows[:, 1][:, fastlane.XZ], circuit).any():
        return None
    # AC probes the ground at the spline and 60 cm either side. On a straight
    # grid all three can hit the same triangle seam and crash calculateNormals.
    # Sample inside each span, retaining the timing origin or the two open ends.
    # Interpolate the asphalt clearances with the line, excluding pit mouths.
    widths = np.linalg.norm((rows[:, [0, 2]] - xyz[:, None])[:, :, fastlane.XZ], axis=2)
    if circuit:
        # Route metres already include the full lap. Close the fitted geometry too.
        xyz, right, widths = (np.concatenate((v, v[:1])) for v in (xyz, right, widths))
    xyz, right, widths, metres = (_between_rows(v, circuit) for v in (xyz, right, widths, metres))
    _, _, forward, left = fastlane._frame(xyz, circuit)
    normal = np.cross(right, forward)
    slope = -np.sum(normal * left, axis=1) / normal[:, 1]
    sections = np.column_stack((widths, slope))
    points, detail = fastlane._records(xyz, metres, None, circuit, checked_sections=sections)
    gates = ("AC_TIME_0", "AC_TIME_1", "AC_TIME_2") if circuit else ("AC_AB_START", "AC_AB_FINISH")
    lap = np.vstack((points["pos"], points["pos"][0])) if circuit else points["pos"]
    for gate in gates:
        if (gate + "_L" not in markers or gate + "_R" not in markers
                or not len(fastlane._gate_crossings(lap[:, fastlane.XZ], markers, gate)[0])):
            return None
    return points, detail, metres


def arrows(deck, circuit, first_material):
    """Visual chevrons grouped by target speed on the fitted song deck. Pure."""
    rows = deck[:-1] if circuit else np.concatenate((_straight(deck[0], deck[1])[:-1], deck[1:-1],
                                                     _straight(deck[-2], deck[-1])[1:]))
    xyz, right = _fit(rows, circuit)
    ds, metres, forward, _ = fastlane._frame(xyz, circuit)
    speed, _, _ = fastlane._speed(fastlane._bend(xyz[:, [0, 2]], circuit), ds, circuit)
    # A four-metre pitch reads as a continuous guide at speed. Leave the first
    # and last half arrow inside the deck, including the implicit circuit seam.
    index = np.searchsorted(metres, np.arange(2., metres[-1]-1., 4.))
    up = fastlane._unit(np.cross(right[index], forward[index]))
    side = fastlane._unit(np.cross(forward[index], up))
    p = xyz[index] + .04 * up
    front = .75 * forward[index]
    # The notch and tip share the centre edge of the two triangles.
    corners = np.stack((p+front, p-front-.58*side, p-.28*forward[index], p-front+.58*side), axis=1)
    # Use one material per 10 km/h so a change of car speed recolours the whole
    # line with a bounded number of CSP calls, even on a long stage.
    targets = np.rint(speed[index]*3.6/10).astype(int)*10
    materials, nodes = [], []
    for target in np.unique(targets):
        name = f"music_ideal_{target}"
        material = first_material + len(materials)
        materials.append(songscenery._light_material(name, (1.6, 1.6, 1.6), lit=True))
        nodes.extend(songscenery._quads("nocol_" + name, material, corners[targets == target]))
    return materials, nodes
