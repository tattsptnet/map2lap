"""Circuit kerbs, track furniture and planetary landscapes under the Space sky."""
import io

import numpy as np
from PIL import Image

from track import (obj_to_kn5, songalien, songalpine, songaquarium, songbarriers, songcanopy, songdesert, songground, songice,
                   songjungle, songlandscape, songlava, songocean,
                   songorbit, songscenery, songsky, songstructures, songwear)

# Two metres of red and two of white. Leave a metre of flat shoulder before loose sand.
KERB_WIDTH, PAIR = .8, 4.
SHEET = "music_mars.png"
# Include sweepers up to the lateral limit at 200 km/h (~1.25 g).
BEND_RADIUS = 250.
# A row's length behind the barrier hides the seam without using up the
# space between the two legs of a hairpin for the bank on each side.
ROUTE_BANK = 2.


def _turns(deck):
    """Signed curvature and the racing bends it traces on a finished Circuit. Pure."""
    bend = songwear.curvature(deck.distance, deck.centre, deck.right)
    # Ignore lifts shorter than two cars.
    return bend, songwear.bends(deck.distance, bend, BEND_RADIUS, 10.)


def _open_rows(pit, submerged=False, layout=None):
    """Rows clear of pit access, tunnels and the sight lines to the portal signs. Pure."""
    d = pit.deck.distance
    clear = abs(pit.offset(d)) > pit.access_end
    if submerged:
        return clear
    st, spans = layout or songstructures.tunnel_layout(pit.deck, pit.circuit, pit)
    for a, b in spans:
        # Keep one rib and one road interval free on both approaches to the portal.
        clear &= (d < st[a-1]-2.) | (d > st[b+1]+2.)
    return clear


def kerbs(pit, sign, submerged=False, layout=None):
    """Rows beside the inside apex or the outside exit, clear of the pit and grid. Pure."""
    d = pit.deck.distance
    bend, turns = _turns(pit.deck)
    active = np.zeros(len(d), bool)
    for start, end, inside in turns:
        if sign == inside:
            # Follow the tightest part of each arc, including split peaks in a double apex.
            arc = (d >= start) & (d <= end)
            active[arc] = inside*bend[arc] >= .75*np.max(abs(bend[arc]))
        else:
            # Allow the car to unwind over the last quarter of the turn and two more car lengths.
            active |= (d >= end-.25*(end-start)) & (d <= end+10.)
    return active & _open_rows(pit, submerged, layout)


def _grid(rows, columns):
    """Two forward-facing triangles for each cell of a row-major strip. Pure."""
    base = np.arange(rows*columns).reshape(rows, columns)[:-1, :-1]
    return base[..., None, None]+np.array([[0, 1, columns], [1, columns+1, columns]])


def shoulder(pit, kerb_material, inside, outside, sign, road_material, *, submerged=False, layout=None):
    """Partition a banked shoulder into ROAD and profiled KERB faces with common seams. Pure."""
    # A shallow 4 cm crown with bevels at both edges. Taper back to the shoulder plane at each end
    # so a tyre crossing the first or last row never meets a step, even on a changing bank.
    kerb = kerbs(pit, sign, submerged, layout)
    up, distance = pit.deck.up, pit.deck.distance
    width = KERB_WIDTH/songscenery.SHOULDER_WIDTH
    across = np.r_[0., .3*width, .7*width, width, 1.]
    raised = kerb & np.roll(kerb, 1) & np.roll(kerb, -1)
    points = inside[:, None]+(outside-inside)[:, None]*across[:, None]
    points += (up*raised[:, None])[:, None]*np.array([0., .04, .04, 0., 0.])[:, None]
    cells = _grid(len(distance), len(across))
    if sign < 0:
        cells = cells[..., ::-1]
    mask = (kerb[:-1] & kerb[1:])[:, None] & (across[:-1] < width)
    side = "left" if sign < 0 else "right"
    nodes = []
    for label, material, subset, u, v in (
            ("1ROAD_deck_music_shoulder_", road_material, ~mask, across, distance[:, None]/3.6),
            ("1KERB_music_", kerb_material, mask, distance[:, None]/PAIR, -(.51+.10*across/width))):
        uv = np.stack(np.broadcast_arrays(u, v), axis=-1).reshape(-1, 2)
        nodes.extend(obj_to_kn5.mesh_nodes(label+side, material, True, points.reshape(-1, 3), uv,
                                           cells[subset].reshape(-1, 3)))
    for node in nodes:
        node.cast_shadows = 0
    return nodes


def _rim(line, outward, starts, step, role, side, material):
    """Fit the two-metre panels and six-metre bays to the actual wall, including the pit taper."""
    if not len(starts):
        return []
    verts, faces = songstructures._parts("mars")[role]
    x, y, z = verts["pos"].T
    # Reverse the length on the left to keep writing legible from the road.
    t = x/(2*step)
    if side == "left":
        t = 1.-t
    a, b = starts[:, None], starts[:, None]+step
    points = (line[a]+outward[a]*z[:, None])*(1.-t[:, None])+(line[b]+outward[b]*z[:, None])*t[:, None]
    points[:, :, 1] += y
    uv = np.tile(verts["uv"], (len(starts), 1, 1))
    # Only the printed faces move between atlas tiles. The steelwork uses fixed palette samples.
    if role == "protection":
        uv[:, uv[0, :, 1] < .75, 0] += (starts[:, None] % 4)/4
    if role == "banner":
        uv[:, uv[0, :, 1] < .125, 1] += (starts[:, None]//step % 3)/8
    return songlandscape.instances("mars_"+role+"_"+side, material, points, uv, faces)


def _approaches(deck, turns, clear):
    """Board positions in metres before turn-in, on the outside of independent braking zones. Pure."""
    last = -np.inf
    signs = []
    for start, end, inside in turns:
        at = start-np.array([150., 100., 50.])
        # Do not advertise a new braking point while the car is still in the preceding corner.
        if at[0] > last and np.all(clear[np.searchsorted(deck.distance, at)]):
            signs.append((-inside, at))
        last = end
    return signs


def _boards(deck, line, side, stations, material):
    """Upright boards mounted on the wall and facing the arriving driver."""
    verts, faces = songstructures._parts("mars")["brake"]
    x, y, z = verts["pos"].T
    nodes = []
    for i, at in enumerate(np.array(stations).T):
        _, right, _ = deck.frame(at)
        right = songstructures._unit(right*[1., 0., 1.])
        forward = np.cross([0., 1., 0.], right)
        mid = np.column_stack([np.interp(at, deck.distance, coord) for coord in line.T])
        points = mid[:, None]-right[:, None]*x[:, None]+forward[:, None]*z[:, None]
        points[:, :, 1] += y
        uv = verts["uv"].copy()
        uv[uv[:, 1] < .5, 0] += i*340/1024
        nodes += songlandscape.instances(f"mars_brake_{150-50*i}_"+side, material, points, uv, faces)
    return nodes


def _furniture(pit, left, right, material, *, submerged=False, layout=None):
    """Barriers at the sand edges and catch fences on exposed outside bends."""
    deck = pit.deck
    d = deck.distance
    bend, turns = _turns(deck)
    clear = _open_rows(pit, submerged, layout)
    approaches = _approaches(deck, turns, clear)
    nodes = []
    for side, sign, line in (("left", -1, left), ("right", 1, right)):
        outward = sign*songstructures._unit(deck.right*[1., 0., 1.])
        nodes += _rim(line, outward, np.arange(len(d)-1), 1, "protection", side, material)
        stations = [at for s, at in approaches if s == sign]
        free = clear.copy()
        if stations:
            nodes += _boards(deck, line, side, stations, material)
            for at in np.ravel(stations):
                free &= abs(d-at) > 2.
        # The pressure shell occupies the top of the barrier in the aquarium.
        if submerged:
            continue
        # Each six-metre bay spans three road intervals. Keep its entire footprint clear of portals.
        bays = np.arange(0, len(d)-3, 3)
        bays = bays[free[bays[:, None]+np.arange(4)].all(axis=1)]
        fences = bays[bend[bays+1]*sign < -1/BEND_RADIUS]
        nodes += _rim(line, outward, fences, 3, "fence", side, material)
        nodes += _rim(line, outward, fences, 3, "wire", side, material+1)
        # Groups of three ads with unprinted stretches between them to expose the landscape.
        banners = bays[(bays//3+sign*3) % 13 < 3]
        nodes += _rim(line, outward, banners, 3, "banner", side, material)
    return nodes


def _slopes(grid, x, z, slope):
    """Continue low points outwards at most slope metres per metre in either grid direction. Pure."""
    result = grid.copy()
    for rows, axis in ((result, x), (result.T, z)):
        for sign in (-1, 1):
            view = rows[:, ::sign]
            ramp = sign*slope*axis[::sign]
            view[:] = np.minimum.accumulate(view-ramp, axis=1)+ramp
    return result


def _corridor(deck, x, z, *, closed):
    """Nearest sampled road and, for closed layouts, the basin's upper height limit. Pure."""
    pitch = max(x[1]-x[0], z[1]-z[0])
    clearance = np.full((len(z), len(x)), np.inf)
    ceiling = clearance.copy() if closed else None
    # Reserve both sides out to the widest garage wall plus a grid diagonal and a sampling interval.
    # A full cell touching the field thus stays below it, even at a tight return on another level.
    stride = 4
    sample = deck.centre[::stride]
    # The wall stands one metre behind the full pit apron (see songscenery.field_edges).
    pit_rim = 23.5 + songscenery.SHOULDER_WIDTH + 1.
    margin = pit_rim + deck.width.max() + pitch*np.sqrt(2.) + stride*np.diff(deck.distance).max()
    # Exact radial clearance past the largest rock footprint. Beyond that, extend the slopes
    # to the horizon on the grid, so no abrupt edge marks the last sampled road section.
    reach = int(np.ceil((margin+90.)/pitch))
    dz, dx = np.mgrid[-reach:reach+1, -reach:reach+1].reshape(2, -1)
    for start in range(0, len(sample), 128):
        cx, cy, cz = sample[start:start+128].T[:, :, None]
        ix = np.searchsorted(x, cx)+dx
        iz = np.searchsorted(z, cz)+dz
        radius = np.hypot(x[ix]-cx, z[iz]-cz)
        np.minimum.at(clearance, (iz, ix), radius)
        # A six-degree bank can lower the outside wall 2.5 m. Keep a metre under it for grade changes.
        if closed:
            np.minimum.at(ceiling, (iz, ix), cy-3.6+.55*np.maximum(0., radius-margin))
    return _slopes(clearance, x, z, 1.), _slopes(ceiling, x, z, .55) if closed else None


def _span(axis, a, b):
    """First and last grid vertices covering each quad between lines a and b. Pure."""
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    return (np.searchsorted(axis, np.minimum(lo[:-1], lo[1:]))-1,
            np.searchsorted(axis, np.maximum(hi[:-1], hi[1:])))


def _route_heights(deck, rims, x, z):
    """Grid heights beneath the two banked half roads including their runoff and pits. Pure."""
    heights = np.full((len(z), len(x)), np.inf)
    for sign, rim in zip((-1, 1), rims):
        toe = rim+sign*ROUTE_BANK*deck.right
        # Cover the full bounds of each half row pair, including cells only
        # grazed by a corner. Where two legs need a vertex the lower road wins.
        i, end_i = _span(x, deck.centre[:, 0], toe[:, 0])
        j, end_j = _span(z, deck.centre[:, 2], toe[:, 2])
        # Leave half a metre under the lowest corner to hide the ground
        # even where the bank rolls through level between two rows.
        low = np.minimum(deck.centre[:, 1], toe[:, 1])
        floor = np.minimum(low[:-1], low[1:])-.5
        for dz in range((end_j-j).max()+1):
            for dx in range((end_i-i).max()+1):
                inside = (i+dx <= end_i) & (j+dz <= end_j)
                np.minimum.at(heights, (j[inside]+dz, i[inside]+dx), floor[inside])
    return heights


def _mountainside(heights):
    """Interpolate slopes between fixed road heights, from coarse grids to fine. Pure."""
    fixed = np.isfinite(heights)
    if min(heights.shape) < 3:
        return np.where(fixed, heights, heights[fixed].mean())
    # Average the road samples in each coarser cell. The coarse passes
    # carry the grade across valleys hundreds of fine cells wide.
    shape = tuple((n+1)//2 for n in heights.shape)
    j, i = np.nonzero(fixed)
    cells = (j//2)*shape[1]+i//2
    count = np.bincount(cells, minlength=shape[0]*shape[1])
    total = np.bincount(cells, weights=heights[j, i], minlength=count.size)
    coarse = np.divide(total, count, out=np.full_like(total, np.inf), where=count > 0)
    # Linear interpolation cannot overshoot either end of a steep slope.
    image = Image.fromarray(_mountainside(coarse.reshape(shape)).astype("f"))
    surface = np.asarray(image.resize(heights.shape[::-1], Image.Resampling.BILINEAR))
    # Relax over several neighbouring cells at each scale. Pin the road
    # again after every pass so a deep valley cannot pull a summit down.
    for _ in range(16):
        surface = np.where(fixed, heights, surface)
        p = np.pad(surface, 1, mode="edge")
        surface = (p[1:-1, :-2]+p[1:-1, 2:]+p[:-2, 1:-1]+p[2:, 1:-1])*.25
    return np.where(fixed, heights, surface)


def _dunes(x, z, clearance, seed):
    """Dune relief and the outer ridge above the local ground. Pure."""
    rng = songorbit._random(seed, "dunes")
    a, b, c, wind = rng.uniform(0., 2*np.pi, 4)
    u = x*np.cos(wind)+z[:, None]*np.sin(wind)
    v = z[:, None]*np.cos(wind)-x*np.sin(wind)
    # Long transverse crests with a shorter ripple on the windward face, backed by an eroded escarpment.
    # A narrow crest separates the long windward face from the slip face. Warp it along the
    # wind so neighbouring ridges pinch out and overlap instead of making parallel waves.
    phase = u/47.+.81*np.sin(v/83.+a)+.32*np.sin((v+u)/43.+b)
    crest = .63-np.sqrt(.002+np.sin(phase+.24*np.sin(2.*phase+c))**2)
    relief = 24.*crest+2.*np.sin(u/13.+v/33.+c)+10.*np.sin(v/65.+a)
    ridge = 65.+24.*np.sin(u/83.+a)+17.*np.cos(v/45.+b)+10.*np.sin((u+v)/54.+c)
    horizon = np.clip((clearance-170.)/360., 0., 1.)
    return relief, ridge*horizon**2*(3.-2.*horizon)


def terrain(deck, seed, *, rims=None, world=None):
    """Grid axes, height and road clearance. Open Routes supply both barrier lines in rims. Pure.

    world: "alpine" raises limestone massifs (songalpine.relief) instead of dunes and keeps steeper slopes."""
    # Keep a 600 m apron inside the 750 m sky box. Coarsen distant sand on long songs to bound the mesh.
    lo, hi = deck.centre.min(axis=0)-600., deck.centre.max(axis=0)+600.
    # On a pass keep 10 m cells for twice the area: two road edges 30 m
    # apart can share a corner at coarser pitches, cutting into the higher one.
    cells = 300000 if rims is not None else 150000
    pitch = max(10., np.sqrt((hi[0]-lo[0])*(hi[2]-lo[2])/cells))
    x, z = (np.linspace(lo[i], hi[i], int(np.ceil((hi[i]-lo[i])/pitch))+1) for i in (0, 2))
    clearance, ceiling = _corridor(deck, x, z, closed=rims is None)
    alpine = world == "alpine"
    relief, ridge = songalpine.relief(x, z, clearance, seed) if alpine else _dunes(x, z, clearance, seed)
    steepest = songalpine.STEEPEST if alpine else .67
    # Blend in the dunes between 50 and 120 m, beyond the garage apron.
    follow = np.clip((120.-clearance)/70., 0., 1.)
    if rims is not None:
        # A long pass can lose hundreds of metres before doubling back.
        # Limit the dunes alone: the hillside must reach both roads.
        heights = _route_heights(deck, rims, x, z)
        fade = 1.-follow
        detail = _slopes(relief+ridge, x, z, steepest)*fade**2*(3.-2.*fade)
        return x, z, _mountainside(heights)+np.where(np.isfinite(heights), 0., detail), clearance
    surface = deck.centre[:, 1].mean()+relief+ridge
    # Bring the basin up with the road grade. Blend back to the song's dunes beyond the walls.
    surface += follow*(ceiling-surface)
    # Keep dune profiles below 34 degrees along each grid axis.
    surface = _slopes(np.minimum(surface, ceiling), x, z, steepest)
    # Ease the cutoff into the ground beyond the field. The average cannot exceed the road ceiling.
    for axis in (0, 1):
        p = np.pad(surface, ((1, 1), (0, 0)) if axis == 0 else ((0, 0), (1, 1)), mode="edge")
        a, b = (p[:-2], p[2:]) if axis == 0 else (p[:, :-2], p[:, 2:])
        surface = np.minimum(ceiling, .6*surface+.2*(a+b))
    return x, z, surface, clearance


def _rocks(x, z, y, clearance, seed, material):
    """Embed the four layered Blender outcrops in the sand, keeping every footprint off the road."""
    rng = songorbit._random(seed, "outcrops")
    nodes = []
    # Broad mesas in the distance, fins and spires closer in, broken talus at the foot of the banks.
    for role, count, low, high, size in (("rock0", 16, 170., 520., 6.), ("rock1", 22, 95., 340., 3.),
                                         ("rock2", 25, 75., 265., 3.), ("rock3", 68, 55., 170., 2.5)):
        verts, faces = songstructures._parts("mars")[role]
        a, b, c = verts["pos"].T
        radius = np.hypot(a, c).max()*size
        cells = np.flatnonzero((clearance > max(low, radius+50.)) & (clearance < high))
        if not len(cells):
            continue
        j, i = np.unravel_index(rng.choice(cells, min(len(cells), count), replace=False), y.shape)
        angle = rng.uniform(0., 2*np.pi, (len(i), 1))
        scale = rng.uniform(.32, 1., (len(i), 1))*size
        dx, dz = np.cos(angle)*scale, np.sin(angle)*scale
        height = rng.uniform(.58, 1.12, (len(i), 1))*scale
        points = np.stack((x[i, None]+dx*a-dz*c, y[j, i, None]+height*(b-.45),
                           z[j, None]+dz*a+dx*c), axis=2)
        # Extend only the buried ring beneath its local cell. A mesa on a crest can span several
        # metres of relief, exposing a horizontal base on the downhill side. The cap and first
        # ring share the bottom strip of the rock artwork, below the visible bedding.
        foot = verts["uv"][:, 1] > .92
        # Classify cell boundaries at the same precision as the exported KN5.
        points = points.astype("f")
        songlandscape.embed(points, foot, x, z, y, depth=.1)
        nodes += songlandscape.instances("mars_"+role, material, points, verts["uv"], faces)
    return nodes


def _sand_map(y, dx, dz, salt, seed):
    """Bake continuous wind streaks, fine ripples and the shadowed sides of the dune crests. Pure."""
    rng = songorbit._random(seed, "sand")
    # Keep one sheet for the whole basin. Bicubic sampling removes changes of tint along triangle edges.
    size = 2048
    def enlarge(values):
        return songlandscape.resize(values, (size, size))

    # Mix broad bands of different minerals with finer, wind-aligned ridges and grains.
    light = enlarge(.48+.40*dx-.55*dz+.055*np.sin(y/3.)).copy()
    wind = enlarge(rng.normal(size=(27, 35)))
    ripple = np.arange(size, dtype="f")[:, None]*.98+5.*wind
    light += .042*wind+.032*np.sin(ripple)+.018*np.sin(2.1*ripple)
    light += .041*enlarge(rng.normal(size=(216, 92)))
    light += .025*rng.standard_normal(light.shape, dtype="f")
    colours = np.array([[65, 41, 45], [113, 62, 45], [154, 97, 60], [197, 138, 82],
                        [228, 172, 103], [242, 199, 144], [255, 228, 183]])
    crust = np.clip(enlarge(salt)+.07*wind, 0., 1.)
    pixels = np.empty((*light.shape, 3), dtype="uint8")
    for channel, ramp in enumerate(colours.T):
        sand = np.interp(light, np.linspace(0., 1., len(ramp)), ramp)
        chalk = (213, 200, 176)[channel]+(light-.5)*53.
        pixels[:, :, channel] = np.clip(sand+(chalk-sand)*crust, 0., 255.)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "JPEG", quality=91)
    return stream.getvalue()


def _sand_uv(points, x, z):
    """Project the same basin texture across the dunes and banks. Pure."""
    return np.column_stack(((points[:, 0]-x[0])/np.ptp(x), -(points[:, 2]-z[0])/np.ptp(z)))


def _runoff(pit, left, right, x, z, y, material, loose, *, ice=False, meadow=False):
    """Continue the banked shoulders to the walls and close the ground behind each barrier. Pure.

    meadow: the verge is grass in the ground material (the Alpine pass) instead of loose gravel in material loose."""
    deck = pit.deck
    nodes = []
    cells = _grid(len(deck.centre), 2).reshape(-1, 3)
    for sign, label, rim in ((-1, "left", left), (1, "right", right)):
        # Reuse both seams exactly. One GRAVEL face strip supplies the sand and tyre contact.
        edge = songscenery.runoff_edge(pit, sign)
        # The outer bank only closes the vista behind the wall. Extend it below the lowest
        # corner of the local dune cell so the high side never shows a slit of sky.
        toe = rim+sign*(5. if pit.circuit else ROUTE_BANK)*deck.right
        i, j = np.searchsorted(x, toe[:, 0]), np.searchsorted(z, toe[:, 2])
        toe[:, 1] = np.minimum.reduce([y[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)])-.15
        verge, surface = ("1GRASS_alpine_verge_", material) if meadow else ("1GRAVEL_music_sand_", loose)
        for name, a, b, slot in ((verge, edge, rim, surface), ("nocol_mars_bank_", rim, toe, material)):
            points = np.stack((a, b), axis=1).reshape(-1, 3)
            triangles = cells
            if ice and slot == material:
                bank = songice.drift(rim, toe)
                points = bank.reshape(-1, 3)
                triangles = _grid(*bank.shape[:2]).reshape(-1, 3)
            if slot == loose:
                uv = songground.snow_uv(points) if ice else points[:, (0, 2)]*[1., -1.]/songground.RUNOFF_TILE
            else:
                uv = _sand_uv(points, x, z)
            nodes += obj_to_kn5.mesh_nodes(name+label, slot, True, points, uv,
                                           triangles if sign > 0 else triangles[:, ::-1])
    return nodes


def _desert(x, z, y, clearance, seed, material):
    """Wind-swept dunes and layered sandstone outcrops in the desert basin."""
    salt = songdesert.sculpt(x, z, y, clearance, seed)
    dz, dx = np.gradient(y, z, x)
    paint = [songscenery._light_material("music_mars_sand", (.39, .32, .34), "music_sand.jpg", lit=True),
             songscenery._light_material("music_mars_rock", (.34, .29, .29), "music_strata.png", lit=True),
             songscenery._light_material("music_dryland", (.6, .55, .51), songdesert.SHEET, lit=True)]
    images = [songstructures.diffuse_texture("mars", "rock0", "music_strata.png"),
              songstructures.diffuse_texture("wasteland", "mesa", songdesert.SHEET),
              ("music_sand.jpg", _sand_map(y, dx, dz, salt, seed))]
    nodes = _rocks(x, z, y, np.where(salt > .65, 0., clearance), seed, material+1)
    nodes += songdesert.cliffs(x, z, y, clearance, salt, seed, material+2)
    return paint, images, nodes


LANDSCAPES = {"lava": songlava.landscape, "alien": songalien.landscape, "desert": _desert,
              "jungle": songjungle.landscape, "ocean": songocean.landscape, "ice": songice.landscape,
              "alpine": songalpine.landscape}
# The worlds an auto-design Circuit gets, by hash. The order and size determine which planet an existing song gets
# when it is rebuilt: never change them. Newer worlds (Alpine) are only chosen, never assigned.
PLANETS = ("lava", "alien", "desert", "jungle", "ocean", "ice")


def planet(seed):
    """Stable landscape for a song, independent of lane changes or shuffle. Pure."""
    return PLANETS[songsky._seed(f"planet/{seed}") % len(PLANETS)]


def race_finish():
    """The shared red and white kerb paint and the planet furniture atlas."""
    race = songscenery._light_material("music_mars_race", (.68, .69, .74), SHEET, lit=True)
    return race, songstructures.diffuse_texture("mars", "protection", SHEET)


def _race_furniture(pit, left, right, first_material, world, layout):
    """Racing finishes, shared atlas and track furniture for closed loops and Ocean."""
    wire = songscenery._light_material("music_mars_wire", (.23, .25, .31), SHEET, lit=True)
    wire.shader, wire.alpha_tested = "ksPerPixelAT", 1
    wire.props.append(("ksAlphaRef", .4, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)))
    race, sheet = race_finish()
    nodes = _furniture(pit, left, right, first_material, submerged=world == "ocean", layout=layout)
    return [race, wire], [sheet], nodes


def scenery(pit, left, right, first_material, seed, world="desert", *, swim_paths=None, layout=None, effects=None,
            plan=None):
    """Build the track furniture and the landscape up to both shoulders.

    plan: a dict the Alpine landscape fills with what the extension folder needs (songalpine.write)."""
    if not pit.circuit and (world in songbarriers.KINDS or world == "alpine"):
        # CSP places the barrier library from songtrack. The Alpine pass has no planet furniture.
        finishes, atlases, nodes = [], [], []
    else:
        finishes, atlases, nodes = _race_furniture(pit, left, right, first_material, world, layout)
    ground = first_material+len(finishes)
    x, z, y, clearance = terrain(pit.deck, seed, rims=None if pit.circuit else (left, right), world=world)
    # Each planet sculpts the same grid in place. Its first material also covers the bank.
    options = dict(paths=swim_paths) if world == "ocean" else {}
    if world == "ice":
        options["outposts"] = True
    if world == "alpine":
        options["plan"] = {} if plan is None else plan
        options["verge"] = (pit, left, right)
    paint, images, props = LANDSCAPES[world](x, z, y, clearance, seed, ground, **options)
    xx, zz = np.meshgrid(x, z)
    points = np.stack((xx, y, zz), axis=2).reshape(-1, 3)
    triangles = _grid(len(z), len(x)).reshape(-1, 3)[:, ::-1]
    name = "nocol_mars_dunes" if world == "desert" else f"nocol_{world}_terrain"
    if world == "alien":
        deck = pit.deck
        edges = np.column_stack([np.linalg.norm(line-deck.centre, axis=1) for line in (left, right)])
        field = edges-deck.width[:, None]-songscenery.SHOULDER_WIDTH
        layout = layout or songstructures.tunnel_layout(deck, pit.circuit, pit, field)
        nodes += songalien.crossings(deck, layout, edges, seed, ground+1, terrain=(x, z, y), pit=pit)
    if world == "desert":
        layout = layout or songstructures.tunnel_layout(pit.deck, pit.circuit, pit)
        nodes += songdesert.roadside(pit, left, right, layout, seed, ground+2, (x, z, y), effects, ground)
    # Lava tunnels carry their own basalt mass (songlavatube), so no ejecta mantle covers them.
    if world == "jungle":
        layout = layout or songstructures.tunnel_layout(pit.deck, pit.circuit, pit)
        zones = songjungle.stretches(layout)
        fittings, sheets, verge = songjungle.roadside(pit, left, right, zones, seed, ground+len(paint), (x, z, y))
        paint.extend(fittings)
        images.extend(sheets)
        nodes.extend(verge)
        fittings, sheets, spans = songcanopy.crossings(pit, left, right, seed, ground+len(paint), layout=layout)
        paint.extend(fittings)
        images.extend(sheets)
        nodes.extend(spans)
    if world == "ocean":
        layout = layout or songstructures.tunnel_layout(pit.deck, pit.circuit, pit)
        nodes += songocean.crossings(pit, left, right, layout, seed, ground+len(paint))
        atlas = songstructures.diffuse_texture("oceanpass", "bow", "music_ocean_passages.png")
        images.append(atlas)
        paint.append(songscenery._light_material("music_ocean_passages", (.65, .82, .88), atlas[0], lit=True))
        fittings, sheets, tube = songaquarium.tube(left, right, ground+len(paint), closed=pit.circuit)
        paint.extend(fittings)
        images.extend(sheets)
        water, panorama, backdrop = songaquarium.backdrop(pit.deck.centre, seed, ground+len(paint))
        paint.append(water)
        images.append(panorama)
        nodes.extend(tube+backdrop)
    # The Alpine landscape meshes its own refined terrain (props).
    if world != "alpine":
        nodes += obj_to_kn5.mesh_nodes(name, ground, True, points, _sand_uv(points, x, z), triangles)
    if world == "alpine":
        # A mountain road runs between meadows: its verge is grass in the terrain's own material.
        paint[0], extra = songalpine.finish(paint[0], np.ptp(x), np.ptp(z))
        runoff = None
    else:
        paint[0], runoff, extra = songground.finish(world, paint[0], np.ptp(x), np.ptp(z))
    images.extend(extra)
    nodes += _runoff(pit, left, right, x, z, y, ground, ground+len(paint), ice=world == "ice",
                     meadow=world == "alpine")
    if runoff:
        paint.append(runoff)
    if world != "alpine":
        nodes += props
    for node in nodes:
        node.cast_shadows = 0
    if world == "alpine":
        # Long shadows of its ridges at a low sun (songalpine.CONFIG keeps them away by day).
        nodes += props
    return finishes+paint, atlases+images, nodes
