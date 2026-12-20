"""Non-colliding trackside light strips and a star field for music races."""
import io

import numpy as np
from PIL import Image

from scenery import lamps
from track import kn5, obj_to_kn5, songcassette, songglacier, songlavatube, songpit, songportal, songpresets, songrails, songspace, songstructures, songunderpass


LAMP_GLASS = "music_lamp_glass"
SODIUM_GLASS = "music_sodium_glass"
SHOULDER_WIDTH = 1.8
DECK_DEPTH = .28
# The glowing rim along the outer edge of a Space shoulder: its width, and how far it lies above the shoulder so it
# never flickers into it.
RIM_WIDTH, RIM_LIFT = .14, .015
# About two car lengths to recover between the shoulder and the wall.
FIELD = 12.
# The low side of a bank must still illuminate the uphill approach to a tunnel.
LIGHTING = lamps.config([LAMP_GLASS], colour="0.70, 0.84, 1", spot=169, range_m=48)
# Keep some white in the light falling on the road so the lane markings stay legible.
VAULT_LIGHTS = {"desert": (1, .68, .36), "ice": (.41, .81, 1), "lava": (1, .34, .15)}
ALIEN_LIGHT = (1, .39, .87)  # Live lamps and tunnel lighting in older installs.
# Amber light covers the half interval to the next mast plus the reach across wide lanes.
SODIUM_LIGHTING = lamps.config([SODIUM_GLASS], include=False, colour="1, 0.51, 0.18", spot=152, range_m=32)
# Short downward cones cover the car below each 3.8 m cantilever, not the next stop 9.6 m away.
# A cluster covers the full 4.22 m diffuser but stays smaller than the gap between neighbouring lights.
BOX_LIGHTING = lamps.config([songpit.BOX_LIGHT], include=False, colour="1, 0.87, 0.69",
                            spot=94, range_m=7, cluster_m=4.5)
# Open designs have no tunnel lights to supply NIGHT_SMOOTH for the pit lamps and their glass.
STANDALONE_BOX_LIGHTING = lamps.CONDITIONS + BOX_LIGHTING


def _light_material(name, colour, texture="music_light.png", lit=False):
    """A self-lit RGB material modulated by its diffuse texture. Pure."""
    props = [(key, value if lit else 0., (0., 0.), (0., 0., 0.), (0., 0., 0., 0.))
             for key, value in (("ksAmbient", .18), ("ksDiffuse", .30), ("ksSpecular", .22), ("ksSpecularEXP", 32.))]
    props.append(("ksEmissive", 0., (0., 0.), colour, (0., 0., 0., 0.)))
    return kn5.Material(name, "ksPerPixel", 0, 0, 0, props, [("txDiffuse", 0, texture)])


def _quads(name, material, corners):
    """KN5 nodes for independent quads with corners in inward-facing winding order. Pure."""
    count = len(corners)
    faces = np.array([[0, 1, 2], [0, 2, 3]]) + np.arange(count)[:, None, None] * 4
    uv = np.tile([[0., 0.], [1., 0.], [1., 1.], [0., 1.]], (count, 1))
    nodes = obj_to_kn5.mesh_nodes(name, material, True, np.reshape(corners, (-1, 3)), uv, faces.reshape(-1, 3))
    for node in nodes:
        node.cast_shadows = 0
    return nodes


def _sky(vertices, sky_material):
    """An inward-facing, shadow-free dark box around the whole drive, including its runout. Pure.

    map2lap_moon.lua draws the moon and the stars on it from the view direction at all hours, so
    they keep their angular size and do not drift as the camera moves, as they would on the box's faces."""
    low, high = vertices.min(axis=0) - 750., vertices.max(axis=0) + 750.
    mid, half = (low+high)/2, (high-low)/2
    faces = []
    for axis in range(3):
        for sign in (-1, 1):
            # A right-handed basis as seen from inside this face of the skybox.
            u, v = np.eye(3)[[(axis+1) % 3, (axis+2) % 3]]
            v *= -sign
            origin = mid.copy()
            origin[axis] += sign * half[axis]
            width, height = abs(u @ half), abs(v @ half)
            faces.append([origin - width*u - height*v, origin + width*u - height*v,
                          origin + width*u + height*v, origin - width*u + height*v])
    return _quads("nocol_music_sky", sky_material, faces)


def _edge_strip(edge, centre, distance, pit=None):
    """Corners of the neon strip along one road edge, open in the gaps beside the pit mouths. Pure.

    edge, centre: the edge and centre rows; distance: metres along the centre at each row; pit: the PitLane beside
    this edge, or None for a solid strip. The strip covers songpit.EDGE_STRIP of the half road."""
    inner = edge + (centre-edge)*songpit.EDGE_STRIP
    stations = distance if pit is None else np.union1d(distance, pit.mouth_breaks())
    def along(rows):
        return np.column_stack([np.interp(stations, distance, rows[:, k]) for k in range(3)])
    edge, inner = along(edge), along(inner)
    strip = np.stack((edge[:-1], inner[:-1], inner[1:], edge[1:]), axis=1)
    if pit is not None:
        strip = strip[~pit.mouth_gap((stations[:-1]+stations[1:])/2)]
    return strip


def runoff_edge(pit, sign):
    """Inner seam of the gravel on one side of the pit deck, including the apron on the right. Pure."""
    deck = pit.deck
    width = deck.width+SHOULDER_WIDTH
    if sign > 0:
        width += pit.width(deck.distance)
    return deck.centre+sign*width[:, None]*deck.right


def field_edges(centre, edge, pit_width=0., field=FIELD):
    """Left and right perimeter lines in driving order, shared by collision and contact effects. Pure.

    field: metres of gravel, constant or a (left, right) pair per row. None puts concrete at the shoulder."""
    if field is None:
        # The City barrier follows the whole pit apron through both tapers. Cutting the usual
        # eleven metres off its width here would put the collider inside occupied garage stalls.
        direction = edge/np.linalg.norm(edge, axis=1)[:, None]
        return (centre-edge-SHOULDER_WIDTH*direction,
                centre+edge+(np.asarray(pit_width)[..., None]+SHOULDER_WIDTH)*direction)
    length = np.linalg.norm(edge, axis=1)[:, None]
    left, right = (edge + (SHOULDER_WIDTH+side[:, None])*edge/length for side in np.broadcast_to(field, (len(edge), 2)).T)
    # Behind the occupied garages only one metre of gravel is needed. This keeps
    # the outer boundary inside the turn radius, including on the shortest circuits.
    expansion = np.asarray(pit_width)*(1-11./23.5)
    return centre-left, centre+right+expansion[..., None]*edge/length


def _boundary(line, side, material, height=6.):
    """Invisible, double-sided vertical collision ribbon at a runoff edge. Pure."""
    # Sink the toe below the tyres on banked seams; six metres also catches an overturned car.
    points = np.stack((line - [0., .4, 0.], line + [0., height, 0.]), axis=1).reshape(-1, 3)
    starts = (2*np.arange(len(line)-1))[:, None, None]
    faces = (starts + np.array([[0, 1, 2], [1, 3, 2]])).reshape(-1, 3)
    nodes = obj_to_kn5.mesh_nodes("1WALL_music_boundary_"+side, material, True,
                                  points, np.zeros((len(points), 2)), faces)
    for node in nodes:
        front = node.indices.reshape(-1, 3)
        node.indices = np.concatenate((front, front[:, ::-1])).ravel()
        node.renderable = node.cast_shadows = 0
    return nodes


# A metre-high parapet catches a car at door height and leaves the shop signs in view.
BARRIER = 1.05


def _concrete(line, side, material, *, closed=True):
    """Visible faces of a City parapet against its vertical collision plane. Pure."""
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    # A closed loop shares the same horizontal normal on both sides of the lap seam.
    along = np.roll(line[:-1], -1, 0) - np.roll(line[:-1], 1, 0) if closed else np.gradient(line, axis=0)
    out = songstructures._unit(np.cross(along, [0., 1., 0.]))
    if side == "left":
        out *= -1
    # A service ledge behind the 24 cm wall supports lamp feet and meets the shops at 85 cm.
    normal = np.vstack((out, out[0])) if closed else out
    outer = line + .24*normal
    ledge = line + .9*normal
    top = [0., BARRIER, 0.]
    toe = [0., .4, 0.]
    nodes = []
    # Repeat whole pairs of red/white panels around the lap, about 4 metres per pair.
    u = np.repeat(distance/distance[-1]*round(distance[-1]/4.), 2)
    row = (np.arange(len(line)-1)*2)[:, None, None]
    faces = (row+[[0,1,2],[1,3,2]]).reshape(-1, 3)
    if side == "left":
        faces = faces[:, ::-1]
    for part, a, b, v in (("", line-toe, line+top, (1., 0.)), ("_cap", line+top, outer+top, (.06, .16)),
                          ("_back", outer+top, outer-toe, (0., 1.)),
                          ("_ledge", outer, ledge, (.22, .45)), ("_lip", ledge, ledge-toe, (.45, .6))):
        points = np.stack((a,b), axis=1).reshape(-1, 3)
        uv = np.column_stack((u, -np.tile(v, len(line))))
        nodes.extend(obj_to_kn5.mesh_nodes("nocol_music_concrete_"+side+part, material, True, points, uv, faces))
    for node in nodes:
        node.cast_shadows = 0
    return nodes


def _concrete_texture():
    """Stained precast panels with painted curb stripes, joints and amber reflectors. Pure."""
    rng = np.random.default_rng(85)
    y, x = np.indices((128, 512))
    colour = np.full((*x.shape, 3), [121., 119., 124.])
    # The bottom 40 cm sits below the edge of the road.
    colour[(y >= 64) & (y < 89)] = [202,188,154]
    colour[(y >= 64) & (y < 89) & (x%128 < 64)] = [153,36,23]
    colour[y < 6] = [207,196,177]
    colour[(y >= 6) & (y < 10)] = [76,72,78]
    colour *= 1.-rng.uniform(0., .32, (1,512,1))*np.exp(-y[:,:,None]/29)
    colour += rng.normal(0., 8., (*x.shape,1))
    colour[x%256 < 4] = [48,42,49]
    colour[(x%256 >= 16) & (x%256 < 43) & (y >= 16) & (y < 32)] = [37,31,38]
    colour[(x%256 >= 19) & (x%256 < 40) & (y >= 19) & (y < 28)] = [255,163,43]
    stream = io.BytesIO()
    Image.fromarray(colour.clip(0,255).astype("uint8")).save(stream, "PNG")
    return "music_concrete.png", stream.getvalue()


def _underside(left, right, up, distance, material):
    """Bottom of the deck between both shoulder lips, seen where a road passes above another. Pure.

    AC draws only front faces: without it the road above is missing from below."""
    points = np.stack((left, right), axis=1) - DECK_DEPTH*up[:, None]
    uv = np.column_stack((np.tile([0., 1.], len(left)), np.repeat(distance/songcassette.UNDERSIDE_TILE, 2)))
    row = (np.arange(len(left)-1)*2)[:, None, None]
    faces = (row + np.array([[0, 2, 1], [1, 2, 3]])).reshape(-1, 3)
    nodes = obj_to_kn5.mesh_nodes("nocol_music_underside", material, True, points.reshape(-1, 3), uv, faces)
    for node in nodes:
        node.cast_shadows = 0
    return nodes


def _shoulders(centre, edge, material, circuit, pit_width, pit_material, underside_material, field=FIELD,
               rim_materials=None, concrete=None, racing_shoulder=None, planet=False):
    """Banked shoulders, optionally partitioned into ROAD and KERB, and invisible GRAVEL beyond. Pure.

    field: see field_edges. rim_materials: (left, right) for the glowing rims of a Space shoulder, or None."""
    nodes = []
    direction = edge/np.linalg.norm(edge, axis=1)[:, None]
    up = np.cross(direction, np.gradient(centre, axis=0))
    up /= np.linalg.norm(up, axis=1)[:, None]
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(centre, axis=0), axis=1))]
    uv = np.column_stack((np.tile([0., 1.], len(centre)), np.repeat(distance/3.6, 2)))
    row = (np.arange(len(centre)-1)*2)[:, None, None]
    faces = (row + np.array([[0, 1, 2], [1, 3, 2]])).reshape(-1, 3)
    left, right = field_edges(centre, edge, pit_width, field)
    if not planet:
        nodes.extend(_underside(centre - edge - SHOULDER_WIDTH*direction,
                                centre + edge + (np.reshape(pit_width, (-1, 1))+SHOULDER_WIDTH)*direction, up, distance, underside_material))
    for sign, side, rim in ((-1, "left", left), (1, "right", right)):
        inside = centre + sign*edge
        # Join the right-hand traffic stream. Oncoming cars use the left lanes.
        if sign > 0 and np.any(pit_width):
            race = inside
            inside = race+pit_width[:, None]*direction
            active = (pit_width[:-1] > 0) | (pit_width[1:] > 0)
            triangles = faces.reshape(-1, 2, 3)[active].reshape(-1, 3)
            points = np.stack((race, inside), axis=1).reshape(-1, 3)
            corners = points[triangles]
            area = np.cross(corners[:, 1]-corners[:, 0], corners[:, 2]-corners[:, 0])
            # One repeat per shoulder width across the apron, as on the shoulder itself.
            lane_uv = uv.copy()
            lane_uv[1::2, 0] = pit_width/SHOULDER_WIDTH
            nodes.extend(obj_to_kn5.mesh_nodes("1PIT_music_lane", pit_material, True, points, lane_uv,
                                               triangles[np.linalg.norm(area, axis=1) > 1e-8]))
        outside = inside + sign*SHOULDER_WIDTH*direction
        # Share both seams with the adjacent surface to keep tyres supported through a bank change.
        for prefix, a, b in (("1ROAD_deck_music_shoulder", inside, outside),
                             ("1GRAVEL_ground_music_field", outside, rim),
                             ("nocol_music_shoulder_lip", outside + RIM_LIFT*(rim_materials is not None)*up,
                              outside - DECK_DEPTH*up)):
            if prefix.startswith("1ROAD"):
                if racing_shoulder is not None:
                    nodes.extend(racing_shoulder(a, b, sign, material))
                    continue
            elif planet:
                # The planet terrain supplies the runoff and covers the deck edge.
                continue
            if concrete is not None and prefix.startswith("1GRAVEL"):
                continue
            vertices = np.stack((a, b), axis=1).reshape(-1, 3)
            batch = obj_to_kn5.mesh_nodes(prefix+"_"+side, material, True, vertices, uv,
                                          faces if sign > 0 else faces[:, ::-1])
            for node in batch:
                node.cast_shadows = 0
                node.renderable = int(not prefix.startswith("1GRAVEL"))
            nodes.extend(batch)
        if rim_materials is not None:
            # On Space the outer edge of each shoulder is a glowing line in the colour of the road's neon edge on
            # that side: magenta on the left, cyan on the right. The lip glows with it, seen from outside.
            rim_material = rim_materials[(sign+1)//2]
            for node in nodes:
                if node.name.startswith("nocol_music_shoulder_lip_"+side):
                    node.material = rim_material
            strip = np.stack((outside - sign*RIM_WIDTH*direction + RIM_LIFT*up, outside + RIM_LIFT*up), axis=1)
            nodes.extend(obj_to_kn5.mesh_nodes("nocol_music_shoulder_rim_"+side, rim_material, True,
                                               strip.reshape(-1, 3), uv, faces if sign > 0 else faces[:, ::-1]))
        if concrete is None:
            nodes.extend(_boundary(rim, side, material))
        else:
            nodes.extend(_boundary(rim, side, material, BARRIER))
            nodes.extend(_concrete(rim, side, concrete, closed=circuit))
    if not circuit:
        for index, label in ((0, "start"), (-1, "end")):
            nodes.extend(_boundary(np.stack((left[index], right[index])), label, material))
    return nodes


def tunnel_lighting(world):
    """CSP light series for the two diffusers per 18 m bay. Pure."""
    if world in ("ocean", "jungle", "alien", "space", "alpine"):
        return ""
    if world is None:
        return LIGHTING
    colour = ", ".join(map(str, VAULT_LIGHTS[world]))
    return lamps.config([LAMP_GLASS], colour=colour, spot=150, range_m=27)


def refresh_lighting(config):
    """Supply missing pit light conditions and restore full-length tunnel cones on older builds. Pure."""
    if b"common/conditions.ini" not in config:
        for newline in (b"\n", b"\r\n"):
            block = BOX_LIGHTING.encode().replace(b"\n", newline)
            if block in config:
                return config.replace(block, STANDALONE_BOX_LIGHTING.encode().replace(b"\n", newline), 1)
    # Some installs predate the planet field in ui_track.json. Match both complete
    # generated blocks by tint, leaving hand-tuned lights and the pit lane alone.
    if b"SPOT = 118" not in config:
        return config
    for tint in (*VAULT_LIGHTS.values(), ALIEN_LIGHT):
        colour = ", ".join(map(str, tint))
        for gain in (1.4, 6):
            dim = lamps.config([LAMP_GLASS], colour=colour, spot=118, range_m=16, cluster_m=4.6,
                               intensity=gain, glass=2.4, specular=.1)
            for newline in (b"\n", b"\r\n"):
                block = dim.encode().replace(b"\n", newline)
                if block in config:
                    fresh = lamps.config([LAMP_GLASS], colour=colour, spot=150, range_m=27)
                    return config.replace(block, fresh.encode().replace(b"\n", newline), 1)
    return config


def _vault_finish(name, colour, sheet, textures):
    """Give tunnel liners, ribs and the turbine parts sharing them a matte finish."""
    if sheet == "music_light.png":
        # White headlights pick up txDiffuse. Give bare metal the kit's pigment
        # and compensate ksEmissive so its original night colour stays intact.
        scale = .52/max(.52, *colour)
        rgb = tuple(max(1, round(255*scale*c)) for c in colour)
        sheet = name+".png"
        stream = io.BytesIO()
        Image.new("RGB", (4, 4), rgb).save(stream, "PNG")
        textures.append((sheet, stream.getvalue()))
        colour = tuple(255*c/value for c, value in zip(colour, rgb))
    material = _light_material(name, colour, sheet, lit=True)
    # The inward-facing liner catches both headlights and both ceiling lights.
    matte = {"ksDiffuse": .12, "ksSpecular": .025}
    material.props = [(key, matte.get(key, value), *rest) for key, value, *rest in material.props]
    return material


def _vault_paint(world, first, materials, textures, roles, *, live=False):
    """Append the selected Circuit vault's finishes and map their Blender roles to KN5 slots."""
    def add(tag, colour, sheet="music_light.png", lit=True):
        roles[tag] = first+len(materials)
        name = "music_"+asset+"_"+tag
        if tag in ("arch", "bronze", "trim", "liner"):
            materials.append(_vault_finish(name, colour, sheet, textures))
        else:
            materials.append(_light_material(name, colour, sheet, lit=lit))

    if world == "desert":
        from track import songdesert
        asset = "wasteland"
        textures.append(songstructures.diffuse_texture(asset, "arch", songdesert.SHEET))
        add("oxide", (.68, .64, .62), songdesert.SHEET)
        add("arch", (.11, .13, .17))
        add("bronze", (.58, .24, .085))
        add("amber", (3.4, 1.28, .18), lit=False)
        return
    if world == "ice":
        asset = "glacier"
        sheet = "music_glacier.jpg"
        textures.append(songstructures.diffuse_texture(asset, "liner", sheet))
        add("cliff", (.29, .45, .64), sheet)
        add("liner", (.32, .62, .92), sheet)
        add("icicle", (.75, 1.18, 1.48), sheet)
        add("socket", (.025, .049, .095))
        add("alloy", (.27, .38, .49))
        add("signal", (1.66, .53, .095), lit=False)
        roles.update(trim=roles["alloy"], grille=roles["socket"], baffle=roles["socket"],
                     cowl=roles["alloy"], fan_rotor=roles["alloy"], fan_tip=roles["signal"],
                     collar=roles["cliff"])
        add("gate", (.014, .04, .09))
        add("beacon", (.12, 1.72, 2.45), lit=False)
        roles.update(face=roles["cliff"], teeth=roles["icicle"])
        return
    # Live still mounts the rigid vault_lava GLB, whose portals and fans need arch and trim.
    if world == "lava" and not live:
        # A basalt lava tube. map2lap_magma.lua redraws its meshes with flowing glow; these
        # self-lit finishes are what reflections and mirrors show.
        asset = "lavatube"
        for role, sheet in (("liner", "tube"), ("cliff", "rock"), ("drip", "drip")):
            textures.append(songstructures.diffuse_texture(asset, role, f"music_lavatube_{sheet}.png"))
        add("liner", (.9, .82, .86), "music_lavatube_tube.png")
        add("cliff", (.95, .86, .9), "music_lavatube_rock.png")
        add("drip", (1.1, .95, .95), "music_lavatube_drip.png")
        roles.update(socket=roles["liner"], face=roles["cliff"], lip=roles["drip"])
        return
    asset = "vault_"+world
    sheet = "music_"+asset+".jpg"
    textures.append(songstructures.diffuse_texture(asset, "liner", sheet))
    light = 1.1  # Live lava vault.
    add("cliff", (light,)*3, sheet)
    add("liner", (.86*light,)*3, sheet)
    for surface in songstructures._model(asset).materials:
        tag = surface["name"]
        if tag in ("arch", "trim", "glow", "sprout"):
            colour = surface["pbrMetallicRoughness"]["baseColorFactor"][:3]
            # Narrow luminous seams are visible at speed without adding more CSP lamps.
            power = 2.45 if tag == "glow" else .85
            add(tag, tuple(c*power for c in colour), lit=tag != "glow")


def scenery(vertices, first_material, circuit=False, base_lanes=None, pit=None, preset=songpresets.SPACE,
            field=FIELD, racing_shoulder=None, world=None, seed="", effects=None):
    """Light materials, textures and meshes from three road vertices per station.

    base_lanes: usual lane count for the merge rails. field: see field_edges. Pure."""
    shoulder = ("music_cassette_shoulder.png", songcassette.shoulder()) if preset.starfield else None
    glow = preset.space_structures and world in (None, "space")
    panel = None
    if preset.space_structures and world is None:
        panel = songstructures.diffuse_texture("tunnel", "panel", "music_tunnel.png")
    bulb = tuple(1.9*c for c in VAULT_LIGHTS[world]) if world in VAULT_LIGHTS else (.55, .8, 1.2)
    materials = [_light_material("music_midnight", (.008, .012, .032)),
                 _light_material("music_starlight", (1.35, 1.66, 2.)),
                 _light_material("music_neon", (.08, 2.4, 3.8)),
                 _light_material("music_arch", (.21, .24, .33), lit=True),
                 _light_material(LAMP_GLASS, bulb),
                 _light_material("music_magenta", (3.4, .065, 1.55)),
                 _light_material("music_pearl", (2.1, 1.9, 2.2)),
                 _light_material("music_tunnel_panel", (.87, .92, 1.1), panel[0] if panel else "music_light.png", lit=True),
                 _light_material("music_shoulder", (.84, .89, 1.08) if shoulder else (.10, .22, .20),
                                 shoulder[0] if shoulder else "music_light.png", lit=True),
                 _light_material("music_rotor", (.32, .39, .52), lit=True)]
    underside = first_material + 8
    if glow:
        # Brighter than the neon edges, so that it blooms: the bottom is the glowing face of a drive.
        underside = first_material + len(materials)
        materials.append(_light_material("music_underside", (5., 5., 5.4), "music_cassette_underside.png"))
        # The neon edges' magenta and cyan, brighter so the rims bloom like the bottom.
        materials.append(_light_material("music_rim_magenta", (5., .1, 2.3)))
        materials.append(_light_material("music_rim_cyan", (.1, 3.2, 5.)))
    stream = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(stream, "PNG")
    textures = [("music_light.png", stream.getvalue())] + [image for image in (panel, shoulder) if image]
    # The Alpine pass is daylight: its own sky, white edge lines and a paved shoulder instead of the neon deck.
    alpine = world == "alpine"
    edges = (first_material+5, first_material+2)
    if alpine:
        from track import songalpine
        paved, asphalt = songalpine.shoulder_material()
        materials[8] = paved
        line, white = songalpine.paint_material()
        edges = (first_material+len(materials),)*2
        materials.append(line)
        textures += [asphalt, white]
    nodes = _sky(vertices, first_material) if preset.starfield and world not in ("ocean", "alpine") else []
    left, centre, right = vertices.reshape(-1, 3, 3).transpose(1, 0, 2)
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(centre, axis=0), axis=1))]
    # A rail-sized strip along each edge, offset above the shared road geometry to avoid z-fighting. The pit lane
    # lies beside the right one.
    for edge, name, material in ((left, "nocol_music_edge_magenta", edges[0]),
                                 (right, "nocol_music_edge", edges[1])):
        strip = _edge_strip(edge, centre, distance, pit if edge is right else None)
        if edge is right:
            strip = strip[:, ::-1]
        nodes.extend(_quads(name, material, strip + [0., .035, 0.]))
    if glow:
        textures.append(("music_cassette_underside.png", songcassette.underside()))
    width = 0.
    if pit is not None:
        width = pit.width(distance)
        asphalt = io.BytesIO()
        Image.new("RGB", (4, 4), (57, 64, 91)).save(asphalt, "PNG")
        textures.append(("music_pit.png", asphalt.getvalue()))
        # Like the cyan stall marks, only the paint itself emits light. A separate halo shows its quad at night.
        yellow = io.BytesIO()
        Image.new("RGB", (4, 4), (245, 224, 30)).save(yellow, "PNG")
        textures.append(("music_pit_paint.png", yellow.getvalue()))
        paint = _light_material("music_pit_paint", songpit.PAINT, "music_pit_paint.png")
        paint.props = [(key, songpit.PIT_LIGHT.get(key, value), *rest) for key, value, *rest in paint.props]
        materials.append(paint)
        materials.append(_light_material("music_pit_asphalt", (.22, .24, .33), "music_pit.png", lit=True))
    pit_material = first_material+len(materials)-1
    concrete = None
    if field is None:
        concrete = first_material+len(materials)
        textures.append(_concrete_texture())
        materials.append(_light_material("music_concrete", (.36, .38, .52), textures[-1][0], lit=True))
    nodes += _shoulders(centre, right-centre, first_material + 8, circuit, width, pit_material,
                        underside, field, (underside+1, underside+2) if glow else None, concrete, racing_shoulder,
                        planet=world not in (None, "space"))
    roles = {role: first_material+i for role, i in (("housing", 3), ("glass", 4), ("panel", 7),
             ("magenta", 5), ("cyan", 2), ("pearl", 6), ("rotor", 9))}
    # The outer tunnel plates and the rail housings share the same two finishes.
    if preset.space_structures or base_lanes or pit is not None:
        for role, colour in (("graphite", (.035, .043, .075)), ("ceramic", (.38, .485, .584))):
            roles[role] = first_material + len(materials)
            materials.append(_light_material("music_rail_"+role, colour, lit=True))
    if concrete is not None:
        roles["sodium"] = first_material + len(materials)
        materials.append(_light_material(SODIUM_GLASS, (1., .51, .18)))
    portals = []
    deck = songstructures.Deck(centre, right-centre, SHOULDER_WIDTH)
    if world == "space":
        layout = songstructures.tunnel_layout(deck, circuit, pit, field)
        if layout[1]:
            paint, image = songspace.paint()
            nodes += songspace.build(deck, layout, field, seed, first_material+len(materials))
            materials.extend(paint)
            textures.append(image)
    elif preset.space_structures and world not in ("ocean", "jungle", "alien", "alpine"):
        layout = songstructures.tunnel_layout(deck, circuit, pit, field)
        stations, spans = layout
        portals = [(stations[a], stations[b]) for a, b in spans]
        if world and spans:
            _vault_paint(world, first_material, materials, textures, roles)
        if world == "ice":
            nodes += songglacier.build(deck, layout, roles, field)
        elif world == "lava":
            nodes += songlavatube.build(deck, layout, roles, field)
        else:
            nodes += songstructures.structures(deck, roles, layout, circuit=circuit, pit=pit, world=world,
                                               seed=seed, effects=effects)
        if concrete is not None and portals:
            paint, sheets, buildings = songunderpass.build(deck, layout, first_material+len(materials))
            materials.extend(_light_material("music_underpass_"+role, colour, songunderpass.SHEET,
                                             lit=role == "concrete") for role, colour in paint)
            textures.extend(sheets)
            nodes.extend(buildings)
        if portals:
            texture, signs = songportal.signs(deck, portals, pit.origin if pit else 0.,
                                                first_material+len(materials), ice=world == "ice",
                                                lava=world == "lava")
            textures.append(("music_portals.png", texture))
            materials.append(_light_material("music_portals", (1.7, 1.7, 1.85), "music_portals.png"))
            nodes += signs
    # The merge rails' screens glow magenta and cyan: the Alpine pass shows its lanes by paint alone.
    if base_lanes and not alpine:
        signal = songstructures.diffuse_texture("rail_twin", "screen", "music_rail_signal.png")
        textures.append(signal)
        for side, tint in (("left", (2.6, .08, 1.3)), ("right", (.07, 1.85, 2.9))):
            roles["screen_"+side] = first_material + len(materials)
            screen = _light_material("music_rail_screen_"+side, tint, signal[0])
            screen.blend = 1
            materials.append(screen)
        nodes += songrails.merge_rails(deck, base_lanes, portals, roles, pit, circuit=circuit)
    if pit is not None:
        nodes += songrails.pit_rails(deck, pit, roles)
    return materials, textures, nodes
