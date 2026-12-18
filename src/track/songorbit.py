"""Generate the Space sky, orbital landmarks and drifting dust for a song's driving deck."""
from functools import lru_cache
import io
import json
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from app import modeldata, modelmesh
from app.paths import ROOT
from track import kn5, songsky, songstructures, songwear, textures


def _random(song, layer):
    """Independent random stream for one layer of a recording. Pure."""
    return np.random.default_rng(songsky._seed(f"orbit/{layer}/{song}"))


def _noise(rng, w, h):
    """Continuous cloud detail, with a matching first and last longitude."""
    field = np.zeros((h, w), np.float32)
    for i in range(8):
        n = 8 << i
        cells = rng.standard_normal((n, 2*n), dtype=np.float32)
        # Pad both sides before interpolation to keep the back of the sky seamless.
        tile = np.pad(cells, ((0, 0), (2, 2)), mode="wrap")
        smooth = Image.fromarray(tile).resize((w, h), Image.Resampling.BICUBIC, box=(2, 0, 2*n+2, n))
        field += np.asarray(smooth)*(.58**i)
    return field


def _panorama(song):
    """Paint a tilted band of clouds, dark dust lanes, clusters and spiral galaxies. Pure."""
    rng = _random(song, "sky")
    # About one texture sample per two cockpit pixels. The sharp stars are drawn separately.
    w, h = 4096, 2048
    x = np.linspace(-np.pi, np.pi, w, endpoint=False, dtype='f')[None, :]
    y = np.linspace(np.pi/2, -np.pi/2, h, dtype='f')[:, None]
    band = rng.uniform(.19, .32) + rng.uniform(.27, .56)*np.sin(x + rng.uniform(-np.pi, np.pi))
    a, b = _noise(rng, w, h), _noise(rng, w, h)
    d = (y-band) + .048*a + .026*b
    gas = np.exp(-(d/rng.uniform(.13, .24))**2)*np.maximum(0, .86+.34*a-.29*b)**2
    gas *= 1-.85*np.exp(-((d-.04*a)/.036)**2)
    pink = np.clip(.46+.44*np.sin(3*x + rng.uniform(0, 6.28))+.21*b, 0, 1)
    rgb = np.empty((h, w, 3), dtype='f')
    for ch, (base, blue, red) in enumerate(((4, 14, 53), (7, 42, 12), (18, 83, 68))):
        rgb[:, :, ch] = base + (blue + (red-blue)*pink)*gas
    # Keep whole galaxy discs away from the seam and the poles.
    for _ in range(rng.integers(3, 7)):
        cx, cy = rng.uniform(-2.87, 2.87), rng.uniform(.09, .55)
        col, row = np.abs(x[0]-cx)<.26, np.abs(y[:, 0]-cy)<.26
        rect = np.ix_(row, col)
        dx, dy = x[:, col]-cx, y[row]-cy
        angle = rng.uniform(-.75, .75)
        u = dx*np.cos(angle)+dy*np.sin(angle)
        v = (dy*np.cos(angle)-dx*np.sin(angle))*rng.uniform(1.7, 3.3)
        r = np.hypot(u, v)/rng.uniform(.06, .14)
        arms = .5+.5*np.cos(2*np.arctan2(v, u)+r*8+.7*b[rect])
        glow = 209*np.exp(-r*9)+np.exp(-r*2)*(24+105*arms**2)*np.maximum(0, .85+.39*a[rect])
        rgb[rect] += glow[:, :, None]*[1., 1.12, 1.5]
    for _ in range(56):
        j = rng.integers(w)
        i = h*(.5-(band[0,j]+rng.normal(0,.15))/np.pi)
        ix = (j+rng.normal(0, 24, 320)).astype(int) % w
        iy = (i+rng.normal(0, 16, 320)).astype(int).clip(0, h-1)
        rgb[iy, ix] += rng.uniform(10, 112, (len(ix), 1))*[.79, .93, 1.3]
    stream = io.BytesIO()
    Image.fromarray(rgb.clip(0, 255).astype('uint8')).save(stream, 'JPEG', quality=96, subsampling=0)
    return stream.getvalue()


def _template(asset, frame=None, markings=None):
    """Bake a model into a unit sphere, sharing the detailed mesh's frame across LODs."""
    model = modeldata.load(Path(ROOT, 'assets/music/orbit', asset+'.glb').read_bytes())
    pieces = modelmesh.geometry(model, {"anchor": [0., 0., 0.], "metres_per_unit": 1.})
    if frame is None:
        # Include the raised lights in the original frame so the rotation axis stays put.
        points = np.concatenate([p['vertices']['pos'] for p in pieces])
        centre = (points.max(0)+points.min(0))/2
        frame = centre, 2*np.linalg.norm(points-centre, axis=1).max()
    centre, diameter = frame
    vertices, faces, offset = [], [], 0
    panel = None
    for part in pieces:
        v = part['vertices'].copy()
        v['pos'] -= centre
        v['pos'] /= diameter
        surface = model.materials[part['material']]
        if markings is not None and surface['name'] in ('accent_left', 'accent_right', 'Core'):
            markings.append((surface['name'], v['pos'][part['faces']]))
            continue
        if surface.get('name') == 'Photovoltaics':
            index = surface['pbrMetallicRoughness']['baseColorTexture']['index']
            panel = model.images[model.document['textures'][index]['source']]
            # Reserve negative U for actual panel UVs. Packed hull colours are nonnegative.
            v['uv'][:, 0] -= 2
        else:
            v['uv'] = _hull_colour(surface, v['normal'])
        vertices.append(v)
        faces.append(part['faces']+offset)
        offset += len(v)
    v = np.concatenate(vertices)
    if len(v)>65535:
        raise ValueError(f"Oversized orbit mesh {asset}")
    node = kn5.Node(2, 'nocol_orbit_'+asset, 1, visible=1, renderable=1, vertices=v,
                    indices=np.concatenate(faces).astype('<u2').ravel(), material=0, bs_center=(0.,0.,0.), bs_radius=.5)
    return node, frame, panel


def _hull_colour(surface, normals):
    """Pack a material with its key and rim lighting into the mesh UV channels. Pure."""
    base = np.array(surface['pbrMetallicRoughness'].get('baseColorFactor', [1]*4)[:3])
    strength = surface.get('extensions', {}).get('KHR_materials_emissive_strength', {}).get('emissiveStrength', 1.)
    glow = np.array(surface.get('emissiveFactor', [0]*3))*strength
    key, rim = np.maximum(0, normals @ np.array([[-.7, .6], [.64, -.6], [.3, -.5]])).T
    shade = .08 + key[:, None]*[.63, .76, 1.] + rim[:, None]*[.63, .04, .31]
    colour = base*shade + glow
    # One exact 16-bit integer carries red and green.
    r, g, b = np.rint(np.sqrt(np.clip(colour/4, 0, 1))*255).T
    return np.c_[r+256*g, b]


def _runes(markings):
    """Project the Blender light strips onto the monolith's front, with coverage at each mip. Pure."""
    # Each strip is only 24 cm deep on the 160 m model. At kilometre range the depth
    # buffer can alternate between strip and hull. Keep the bevels, bake the lights.
    masks = []
    for name in ('accent_left', 'accent_right', 'Core'):
        mask = Image.new('L', (1024, 2048))
        draw = ImageDraw.Draw(mask)
        for material, triangles in markings:
            if material == name:
                # The keel is twice as tall as the UV rectangle is wide.
                for face in triangles[:, :, :2]*[2048, -2048]+[512, 1024]:
                    draw.polygon(face.ravel().tolist(), fill=255)
        masks.append(mask.resize((512, 1024), Image.Resampling.BOX))
    return textures.dds_mipmaps(Image.merge('RGB', masks), smallest=1)


def _fragment(theme, index):
    """Unit-diameter fragment with the original surface UVs. Pure."""
    vertices, faces = songstructures._parts("ejecta")[theme+str(index)]
    if len(vertices) > 65535:
        raise ValueError(f"Oversized orbit mesh {theme}{index}")
    v = vertices.copy()
    pos = v["pos"]
    pos -= (pos.min(axis=0)+pos.max(axis=0))*.5
    pos /= 2.*np.linalg.norm(pos, axis=1).max()
    return kn5.Node(2, f"nocol_orbit_rock{index}", 1, visible=1, vertices=v, indices=faces.astype("<u2").ravel(),
                    material=0, bs_center=(0., 0., 0.), bs_radius=.5)


@lru_cache(maxsize=1)
def _shared():
    """Bake the station and monolith once for all skies."""
    station, frame, panel = _template('station')
    distant, _, far_panel = _template('station-far', frame)
    if not panel or panel != far_panel:
        raise ValueError('Both station models must share the solar array texture')
    solar = textures.dds_mipmaps(Image.open(io.BytesIO(panel)), smallest=1)
    markings = []
    monolith, _, _ = _template('monolith', markings=markings)
    return (station, distant, monolith), _runes(markings), solar


@lru_cache(maxsize=7)
def _library(theme):
    """Bundle the shared landmarks and only the three fragments for this sky."""
    common, _, _ = _shared()
    nodes = [*common, *(_fragment(theme, i) for i in (1, 2, 3))]
    _, image = songstructures.diffuse_texture("ejecta", theme+"1", "rocks.jpg")
    rocks = textures.dds_mipmaps(Image.open(io.BytesIO(image)), smallest=1)
    return _models(nodes), rocks


def _models(nodes):
    """Pack the supplied orbital models into one hidden KN5 library."""
    mat = kn5.Material('orbit', 'ksPerPixel', 0, 0, 0, [], [('txDiffuse', 0, 'orbit.png')])
    root = kn5.Node(1, 'M2L_ORBIT', 1, matrix=tuple(np.eye(4).ravel()), children=nodes)
    white = io.BytesIO()
    Image.new('RGB', (4, 4), 'white').save(white, 'PNG')
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp, 'orbit.kn5')
        kn5.write(path, [('orbit.png', white.getvalue())], [mat], root)
        return path.read_bytes()


def live_library(extension):
    """Share both station LODs and the monolith across every leg of the session."""
    nodes, markings, solar = _shared()
    (extension/'map2lap_orbit.kn5').write_bytes(_models(list(nodes)))
    (extension/'map2lap_runes.dds').write_bytes(markings)
    (extension/'map2lap_solar.dds').write_bytes(solar)


def _open_rows(pit, field):
    """Road rows in the timed section, excluding the enclosed bays and pit access. Pure."""
    deck = pit.deck
    stations, spans = songstructures.tunnel_layout(deck, pit.circuit, pit, field)
    distance = deck.distance
    keep = np.abs(pit.offset(distance)) > pit.access_end
    if not pit.circuit:
        keep &= (distance >= pit.origin) & (distance < distance[-1]-songstructures.RUNOUT)
    for start, end in spans:
        keep &= (distance < stations[start]) | (distance > stations[end])
    return np.flatnonzero(keep)


def _place(asset, centre, diameter, angle, roll):
    """One world placement for a unit mesh, rotation about vertical then the facing axis. Pure."""
    return [asset, *np.round(centre, 3), round(diameter, 3), round(angle, 5), round(roll, 5)]


def _landmarks(deck, rows, song):
    """Face a spaced set of silhouettes toward the driving headings along the course. Pure."""
    rng = _random(song, 'landmarks')
    objects, occupied = [], []
    # Roughly one new skyline every minute at 150 km/h. Distant objects stay visible across bends.
    count = min(8, 2+int(np.ptp(deck.distance[rows])/2500))
    types = rng.permutation(['station', 'monolith'])
    for k, group in enumerate(np.array_split(rows, count)):
        for i in rng.permutation(group)[:32]:
            right = deck.right[i]
            heading = np.arctan2(-right[2], right[0])
            angle = heading+rng.choice([-1, 1])*rng.uniform(.24, .61)
            # Seen at 10–16 degrees, above the racing line and below the top of the cockpit.
            distance = rng.uniform(1400, 2900)
            diameter = distance*rng.uniform(.18, .28)
            pos = deck.centre[i]+distance*np.array([-np.sin(angle), rng.uniform(.18, .29), -np.cos(angle)])
            # Check every level, including the grid approach and the return side of a loop.
            if np.min(np.linalg.norm(deck.centre-pos, axis=1)) < diameter*1.6:
                continue
            if any(np.linalg.norm(pos-p) < (diameter+d) for p,d in occupied):
                continue
            occupied.append((pos, diameter))
            objects.append(_place(types[k%2], pos, diameter, angle, rng.uniform(-.31, .31)))
            break
    return objects


def _belts(deck, rows, song):
    """Loose tilted bands of rocks, with independent inclinations and gaps. Pure."""
    rng = _random(song, 'belts')
    objects = []
    # A belt spans several kilometres. Cap the total visible even from the far side of a loop.
    for group in np.array_split(rows, min(5, 1+int(np.ptp(deck.distance[rows])/3500))):
        i = rng.choice(group)
        right = deck.right[i]
        ahead = np.cross(deck.up[i], right)
        slope = rng.uniform(-.32, .32)
        for _ in range(rng.integers(60, 110)):
            x, d = rng.uniform(-1650, 1650), rng.uniform(440, 1900)
            centre = deck.centre[i]+x*right+d*ahead+[0, slope*x+rng.normal(100, 105), 0]
            size = d*(.003+.041*rng.random()**4)
            if np.min(np.linalg.norm(deck.centre-centre, axis=1)) > 120+size:
                objects.append(_place('rock'+str(rng.integers(1,4)), centre, size, *rng.uniform(-np.pi,np.pi,2)))
    return objects


def _clouds(song, pit, rows, analysis, kind, setting, left, right, design):
    """Banked particle ribbons grouped by road position, with more specks in energetic passages. Pure."""
    rng = _random(song, 'dust')
    deck = pit.deck
    d = deck.distance-pit.origin
    end = d[-1] if pit.circuit else d[-1]-songstructures.RUNOUT
    t = songwear.song_seconds(analysis, kind, setting, d, (0, end))
    energy = np.asarray(analysis['energy'])
    power = np.interp(t, np.arange(len(energy))*analysis['window_dt'], energy)
    clouds, debris = [], []
    # A rock stays outside the full force-field corridor, including adjacent returns at other heights.
    left_span = np.linalg.norm(left-deck.centre, axis=1)
    right_span = np.linalg.norm(right-deck.centre, axis=1)
    clearance = np.maximum(left_span, right_span)
    # Sample about every eight metres. A packet is short enough to follow the bank through a hairpin.
    # Each packet reaches four metres forward and back. Keep that whole span in open air.
    open_mask = np.zeros(len(d), dtype=bool)
    open_mask[rows] = True
    ends = np.flatnonzero(np.diff(np.r_[False, open_mask, False])).reshape(-1, 2)
    for start, stop in ends:
        open_mask[start:stop] &= (d[start:stop] >= d[start]+4) & (d[start:stop] <= d[stop-1]-4)
    for i in rows[::4]:
        p, r, up = deck.centre[i], deck.right[i], deck.up[i]
        density = float(np.clip(.4 + power[i], .4, 1.4))
        # Consume the packet seed on planets too so the nearby rocks keep their positions.
        seed = int(rng.integers(1, 2**24))
        if design == "space" and open_mask[i]:
            clouds.append([*np.round(p, 3), *np.round(r, 5), *np.round(up, 5), round(deck.width[i], 2),
                           round(density, 2), seed, round(left_span[i], 2), round(right_span[i], 2)])
        # In the city the buildings occupy the strip where close debris would float.
        if design != "city" and rng.random() < .32*density:
            pos = p+r*rng.choice([-1,1])*rng.uniform(clearance[i]+4, clearance[i]+23)+up*rng.uniform(-4, 14)
            size = rng.uniform(.35, 3.2)
            if np.all(np.linalg.norm(deck.centre-pos,axis=1) > clearance+size+2):
                debris.append(_place('rock'+str(rng.integers(1,4)), pos, size, *rng.uniform(-np.pi,np.pi,2)))
    return clouds, debris


def music_curves(analysis):
    """Slow song energy and low-frequency accents at the soundtrack playhead. Pure."""
    notes = analysis.get("notes") or analysis
    bands = notes.get("band_energy") or []
    energy = np.asarray(notes["energy"], dtype=float)
    dt = float(notes["window_dt"])
    # Match the recording's quieter and louder parts even on a heavily compressed master.
    # A nearly flat passage should not turn tiny measurement changes into full swings.
    floor, top = np.quantile(energy, [.1, .9])
    energy = np.clip((energy-(top+floor)/2)/max(.25, top-floor)+.5, 0, 1)
    # 50 Hz follows a kick's attack. Interpolate between samples at the actual FMOD playhead.
    step = .02
    time = np.arange(0, float(notes.get("duration", len(energy)*dt)), step)
    low = np.interp(time, np.arange(len(bands[0]))*dt, bands[0]) if bands and bands[0] else np.zeros_like(time)
    pulse = np.zeros_like(low)
    for hit in notes.get("source_onsets", ()):
        if hit["band"] != 0 or hit["source"] != "perc":
            continue
        start = float(hit["t"])
        # Rise over 60 ms, fade over 260 ms. Overlapping hits share a peak instead of adding flashes.
        span = slice(*np.searchsorted(time, (start, start+.32)))
        age = time[span]-start
        phase = np.clip(np.minimum(age/.06, (.32-age)/.26), 0., 1.)
        shape = phase**2*(3-2*phase)
        pulse[span] = np.maximum(pulse[span], shape*np.sqrt(np.clip(hit["strength"], 0., 1.)))
    return {"energy_dt": dt, "energy": energy.round(3).tolist(),
            "bass_dt": step, "bass": np.round(.28*np.clip(low, 0, 1)+.72*pulse, 3).tolist()}


def write(extension, song, pit, field, left, right, analysis, kind, setting, *, design):
    """Generate an independent sky per song and place its scenery along the selected deck."""
    rows = _open_rows(pit, field)
    landmarks, rocks, clouds = [], [], []
    if len(rows):
        landmarks = _landmarks(pit.deck, rows, song)
    if len(rows) and design != "ice":
        rocks = _belts(pit.deck, rows, song)
        clouds, debris = _clouds(song, pit, rows, analysis, kind, setting, left, right, design)
        rocks.extend(debris)
        if design in ("jungle", "alien"):
            # Limit the same random roll to 15 degrees so vines hang down and caps grow up.
            for rock in rocks:
                rock[6] = round(rock[6]/12., 5)
    # Blender material names predate the independent design selector.
    theme = {"space": "route", "city": "highway"}.get(design, design)
    if design == "ice":
        live_library(extension)
    else:
        _, markings, solar = _shared()
        models, surface = _library(theme)
        (extension/'map2lap_rocks.dds').write_bytes(surface)
        (extension/'map2lap_orbit.kn5').write_bytes(models)
        (extension/'map2lap_runes.dds').write_bytes(markings)
        (extension/'map2lap_solar.dds').write_bytes(solar)
    (extension/'map2lap_nebula.jpg').write_bytes(_panorama(song))
    scene = dict(objects=landmarks+rocks, clouds=clouds, music=music_curves(analysis), rocks=theme, design=design)
    (extension/'map2lap_orbit.json').write_text(json.dumps(scene, separators=(',', ':'), allow_nan=False),
                                               encoding='utf-8')
    return f"Space: {len(landmarks)} landmarks, {len(rocks)} asteroids, {len(clouds)} dust packets"
